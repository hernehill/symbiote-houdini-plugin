"""Houdini's read tools: the scene summary, a node's details, a viewport capture and framing a node.

None of them changes the scene. Each runs its work on Houdini's main thread. ``node_info``
reports what the write tools would refuse on a node, using their own checks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import hou
from symbiote_dcc import capture, consent

from symbiote_houdini import hou_facts, houdini_allowlist
from symbiote_houdini.asset_helpers import node_view_box, visible_scene_viewer
from symbiote_houdini.houdini_write_limits import SETTABLE_TYPES, parm_refusal
from symbiote_houdini.houdini_write_tools import edit_refusal
from symbiote_houdini.main_thread import ToolError, on_main_thread
from symbiote_houdini.ui import DCC_NAME, HOUDINI_UI

_MAX_LISTED_NODES = 200

# The core's lock, so the scene-changing tools' dialog check sees Houdini's capture dialog too.
_capture_open = capture.CAPTURE_OPEN


def _scene_info() -> dict[str, Any]:
    objects = hou.node("/obj").children()
    return {
        "hip_file": hou.hipFile.path(),
        "unsaved_changes": hou.hipFile.hasUnsavedChanges(),
        "fps": hou.fps(),
        "frame": hou.frame(),
        "frame_range": list(hou.playbar.frameRange()),
        "selected_nodes": [n.path() for n in hou.selectedNodes()][:_MAX_LISTED_NODES],
        "obj_nodes": [n.name() for n in objects][:_MAX_LISTED_NODES],
        "houdini_version": hou.applicationVersionString(),
    }


def scene_info() -> dict[str, Any]:
    return on_main_thread(_scene_info)


def _find_viewer() -> capture.Viewer | None:
    viewer = visible_scene_viewer(hou.ui.curDesktop().paneTabs(), hou.paneTabType.SceneViewer)
    return None if viewer is None else capture.Viewer(viewer.name(), viewer)


def _render(viewer: Any, target: Path) -> None:
    frame = hou.frame()
    settings = viewer.flipbookSettings().stash()
    settings.frameRange((frame, frame))
    settings.outputToMPlay(False)
    settings.output(str(target))
    settings.useResolution(True)
    settings.resolution(capture.DEFAULT_RESOLUTION)
    viewer.flipbook(viewer.curViewport(), settings)


def _metadata(viewer: Any) -> dict[str, Any]:
    viewport = viewer.curViewport()
    camera = viewport.camera()
    return {"frame": hou.frame(), "viewport": viewport.name(), "camera": camera.path() if camera is not None else None}


def _capture_viewport(include_image: bool, deadline_seconds: int, deadline_unix: float) -> dict[str, Any]:
    return capture.capture_tool(
        HOUDINI_UI,
        DCC_NAME,
        find_viewer=_find_viewer,
        render=_render,
        metadata=_metadata,
        to_rgb_png=None,  # a flipbook PNG is already what the artist sees
        include_image=include_image,
        deadline_seconds=deadline_seconds,
        deadline_unix=deadline_unix,
    )


def capture_viewport(
    include_image: bool = False, deadline_seconds: int = 0, deadline_unix: float = 0.0
) -> dict[str, Any]:
    """Capture the viewport; a picture that leaves the machine needs the artist's yes."""
    with capture.one_capture_at_a_time(HOUDINI_UI, "capture"):
        return on_main_thread(_capture_viewport, include_image, deadline_seconds, deadline_unix)


def _frame_node(node_path: str) -> dict[str, Any]:
    node = hou.node(node_path)
    if node is None:
        raise ToolError("There is no node at that path in this Houdini scene.")
    try:
        box = node_view_box(node)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    viewer = visible_scene_viewer(hou.ui.curDesktop().paneTabs(), hou.paneTabType.SceneViewer)
    if viewer is None:
        raise ToolError("Houdini has no 3D viewport open to frame.")
    viewport = viewer.curViewport()
    if viewport.camera() is not None:
        raise ToolError(
            "This viewport is looking through a camera, and framing could move that camera. "
            "Switch it to the perspective view first."
        )
    viewport.frameBoundingBox(box)
    consent.POLICY.require_ask_after_reframe(node.path())
    return {"framed": True, "node": node.path(), "viewer": viewer.name()}


def frame_node(node_path: str) -> dict[str, Any]:
    """Move the visible viewport to look at a node; nothing in the scene changes."""
    with capture.one_capture_at_a_time(HOUDINI_UI, "frame"):
        return on_main_thread(_frame_node, node_path)


_MAX_LISTED_PARMS = 300


def _parm_value(parm: Any, kind: str) -> dict[str, Any]:
    """The parm's value as stored: an expression's text and a string's raw text, never evaluated."""
    if parm.keyframes():
        try:
            return {"expression": parm.expression()}
        except hou.OperationFailed:
            return {"animated": True}  # keys without an expression
    if kind == "String":
        return {"value": parm.unexpandedString()}
    if kind == "Menu":
        return {"value": parm.evalAsString()}
    return {"value": parm.eval()}


def _parm_info(parm: Any, node_refusal: str | None) -> dict[str, Any] | None:
    template = parm.parmTemplate()
    facts = hou_facts.parm_facts(template, parm.isMultiParmInstance())
    if facts.type not in SETTABLE_TYPES:
        return None  # buttons, folders, ramps and data: nothing to read or set
    node_type = parm.node().type()
    listed = houdini_allowlist.CURRENT.parm_refusal(node_type.category().name(), node_type.name(), parm.name())
    refused = node_refusal or parm_refusal(facts, parm.name()) or listed or hou_facts.live_refusal(parm)
    info: dict[str, Any] = {"name": parm.name(), "type": facts.type, **_parm_value(parm, facts.type)}
    info["settable"] = refused is None
    if refused is not None:
        info["refused"] = refused
    return info


def _node_info(node_path: str) -> dict[str, Any]:
    node = hou.node(node_path) if isinstance(node_path, str) else None
    if node is None:
        raise ToolError(f"There is no node at {node_path} in this Houdini scene.")
    refusal = edit_refusal(node)
    parms = [info for parm in node.parms() if (info := _parm_info(parm, refusal)) is not None]
    children = node.children()
    return {
        "ok": True,
        "path": node.path(),
        "type": node.type().name(),
        "category": node.type().category().name(),
        "hda": node.type().definition() is not None,
        "inside_hda": hou_facts.inside_hda(node),
        "write_refusal": refusal,
        "child_count": len(children),
        "children": [child.name() for child in children][:_MAX_LISTED_NODES],
        "parm_count": len(parms),
        "parms": parms[:_MAX_LISTED_PARMS],
    }


def node_info(node_path: str) -> dict[str, Any]:
    """Describe one node and what the write tools may set on it; changes nothing."""
    return on_main_thread(_node_info, node_path)
