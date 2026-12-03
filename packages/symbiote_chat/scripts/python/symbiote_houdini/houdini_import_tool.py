"""houdini_import_asset: bring a geometry file or a glTF character into the scene, once the artist confirms.

Nothing on disk or the network is touched before the artist answers the dialog.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import hou
from symbiote_dcc import flows
from symbiote_dcc.mcp_protocol import tier_recheck

from symbiote_houdini.asset_helpers import animation_index, skinned_node_index
from symbiote_houdini.main_thread import MAIN_THREAD, ToolError
from symbiote_houdini.ui import HOUDINI_UI

_GLTF_EXTENSIONS = (".glb", ".gltf")
_FILE_SOP = ("file", "file")
_LOADERS = {
    ".abc": ("alembic", "fileName"),
    ".usd": ("usdimport", "filepath1"),
    ".usda": ("usdimport", "filepath1"),
    ".usdc": ("usdimport", "filepath1"),
    ".usdz": ("usdimport", "filepath1"),
    ".bgeo": _FILE_SOP,
    ".bgeo.sc": _FILE_SOP,
    ".geo": _FILE_SOP,
    ".obj": _FILE_SOP,
    ".ply": _FILE_SOP,
    ".vdb": _FILE_SOP,
}


def _is_gltf(path: str) -> bool:
    return path.lower().endswith(_GLTF_EXTENSIONS)


def _loader_for(path: str) -> tuple[str, str]:
    lowered = path.lower()
    for extension, loader in _LOADERS.items():
        if lowered.endswith(extension):
            return loader
    supported = ", ".join(sorted((*_LOADERS, *_GLTF_EXTENSIONS)))
    raise ToolError(f"Cannot import {os.path.basename(path)}: supported types are {supported}")


def _node_name(requested: str, path: str) -> str:
    """The name the new container gets: the first one free in /obj, so the dialog names the real node.

    Houdini renames a node whose name is taken (``pyramid`` becomes ``pyramid1``), so a taken
    name would show the artist one node and create another.
    """
    base = hou.text.alphaNumeric(requested or os.path.basename(path).split(".")[0]) or "symbiote_import"
    name, number = base, 0
    while hou.node(f"/obj/{name}") is not None:
        number += 1
        name = f"{base}{number}"
    return name


def _create_container(node_name: str) -> hou.Node:
    """The /obj container, under exactly the name the artist confirmed, or nothing."""
    container = hou.node("/obj").createNode("geo", node_name, run_init_scripts=False)
    if container.name() != node_name:  # taken since the dialog; Houdini renamed it
        container.destroy()
        raise ToolError(
            f"Another node took the name since you confirmed, so this would be {container.path()}, "
            f"not the /obj/{node_name} you confirmed, so nothing was imported. Ask again."
        )
    return container


_USD_EXTENSIONS = (".usd", ".usda", ".usdc", ".usdz")
_USD_NOTE = "\n\nA USD file also loads the files it references, which can be on other machines."


def _dialog(path: str, node_name: str) -> flows.ImportDialog:
    note = _USD_NOTE if path.lower().endswith(_USD_EXTENSIONS) else ""
    return flows.ImportDialog(
        "Symbiote: import asset?",
        "Symbiote wants to import this asset into your scene:",
        f"{path}\n\nNew node: /obj/{node_name}{note}",
        "Import",
    )


def _create_import(path: str, node_name: str, loader: tuple[str, str]) -> dict[str, Any]:
    sop_type, parm_name = loader
    with hou.undos.group(f"Symbiote import {node_name}"):
        container = _create_container(node_name)
        reader = container.createNode(sop_type)
        _set_path(container, reader.parm(parm_name), path)
        container.moveToGoodPosition()
        _finish_import(container, reader, path)
    return {"imported": True, "node": container.path(), "reader": reader.path(), "path": path}


def _set_path(container: hou.Node, parm: hou.Parm, path: str) -> None:
    """Write the confirmed path and check Houdini will load exactly that file.

    Houdini evaluates the parameter when it cooks (backticks and $VARs, which
    ``paths.check_local_path`` refuses); anything else that changes the path undoes the import.
    """
    parm.set(path, follow_parm_reference=False)  # never write through a channel reference
    loaded = parm.eval()
    if loaded != path:
        container.destroy()
        raise ToolError(
            f"Houdini would read {path} as {loaded}, which is not the file you confirmed, so nothing was imported."
        )


def _finish_import(container: hou.Node, output: hou.Node, path: str) -> None:
    output.setDisplayFlag(True)
    output.setRenderFlag(True)
    try:
        output.cook(force=True)
    except hou.OperationFailed:
        pass  # the node's errors below say why, and the partial import is removed
    errors = output.errors()
    if errors:
        container.destroy()
        raise ToolError(f"Houdini could not read {path}: {'; '.join(errors)}")
    container.setSelected(True, clear_all_selected=True)


def _choose_animation(character: hou.Node, requested: str) -> str:
    parm = character.parm("animid")
    labels: tuple[str, ...] = parm.menuLabels()
    if not labels:
        return ""
    try:
        index = animation_index(labels, requested)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    parm.set(parm.menuItems()[index])
    return labels[index]


def _skinned_node(path: str) -> int:
    try:
        return skinned_node_index(Path(path))
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


def _create_gltf_import(path: str, node_name: str, animation: str, skinned_node: int) -> dict[str, Any]:
    """A skinned, animated character: glTF import into a bone deform."""
    with hou.undos.group(f"Symbiote import {node_name}"):
        container = _create_container(node_name)
        character = container.createNode("kinefx::gltfcharacterimport")
        _set_path(container, character.parm("gltffile"), path)
        node_parm = character.parm("nodeid")
        is_int = node_parm.parmTemplate().type() == hou.parmTemplateType.Int
        node_parm.set(skinned_node if is_int else str(skinned_node))
        try:
            chosen = _choose_animation(character, animation)
        except ToolError:
            container.destroy()
            raise
        animated = _animation_covers_skeleton(character)
        output = _character_output(container, character, animated)
        container.layoutChildren()
        container.moveToGoodPosition()
        _finish_import(container, output, path)
    if animated:
        return {"imported": True, "node": container.path(), "animated": True, "animation": chosen, "path": path}
    return {
        "imported": True,
        "node": container.path(),
        "animated": False,
        "note": "Imported in its rest pose: Houdini read only part of this skeleton's animation.",
        "path": path,
    }


def _animation_covers_skeleton(character: hou.Node) -> bool:
    """Whether the animated pose has every joint; a partial one collapses the mesh."""
    try:
        capture, animated = character.geometry(1), character.geometry(2)
    except hou.OperationFailed:
        return False
    if capture is None or animated is None:
        return False
    return len(capture.points()) == len(animated.points())


def _character_output(container: hou.Node, character: hou.Node, animated: bool) -> hou.Node:
    if not animated:
        rest = container.createNode("null", "REST_POSE")
        rest.setInput(0, character, 0)
        return rest
    deform = container.createNode("bonedeform")
    for index in range(3):  # rest geometry, capture pose, animated pose
        deform.setInput(index, character, index)
    return deform


# Houdini evaluates a file parameter when it cooks: backticks run HScript and $VAR expands.
_EXPRESSION_CHARACTERS = "`$"
_EXPRESSION_REASON = "{display_name} would run them when it loads the file"


def _pick_loader(path: str) -> tuple[str, str] | None:
    """The SOP and parm that read ``path``, by its extension; ``None`` means a glTF character."""
    return None if _is_gltf(path) else _loader_for(path)


def _import_into_scene(path: str, loader: tuple[str, str] | None, node_name: str, animation: str) -> dict[str, Any]:
    if loader is None:
        return _create_gltf_import(path, node_name, animation, _skinned_node(path))
    return _create_import(path, node_name, loader)


def import_asset(path: str, node_name: str = "", animation: str = "") -> dict[str, Any]:
    """Import one asset once the artist confirms; nothing on disk is touched before they do.

    Even a stat of a UNC path makes Windows sign in to that server, so the file is first
    looked at once the artist has said yes (``flows.confirmed_import`` keeps that order). A
    second request is refused while a confirmation is on screen. The node is created under the
    name the dialog showed.
    """
    shown: dict[str, str] = {}

    def describe(confirmed: str) -> flows.ImportDialog:
        shown["name"] = _node_name(node_name, confirmed)
        return _dialog(confirmed, shown["name"])

    return flows.confirmed_import(
        HOUDINI_UI,
        MAIN_THREAD,
        path,
        tier_recheck(),  # taken here, on the tool server's thread, before the dialog
        windows=os.name == "nt",
        expression_chars=_EXPRESSION_CHARACTERS,
        expression_reason=_EXPRESSION_REASON,
        pick_loader=_pick_loader,
        describe=describe,
        pre_import=lambda _confirmed: None,  # nothing to scan: _skinned_node checks a glTF's references as it reads it
        do_import=lambda confirmed, loader: _import_into_scene(confirmed, loader, shown["name"], animation),
    )
