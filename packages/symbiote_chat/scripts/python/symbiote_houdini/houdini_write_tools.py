"""Houdini's write tools: create a node, set parms, assign a material, delete a node.

Two layers decide what they may touch. First ``houdini_allowlist``: only the node types, parms
and menu tokens measured in this Houdini version. Then ``houdini_write_limits``: contexts, types,
parms and values that can't carry code or write files. Each tool checks every part of a call
before changing anything, and runs in one undo group, so one Ctrl-Z reverts it; a change that
fails partway is undone. A refusal names every reason and changes nothing.

Each re-checks its tier on Houdini's main thread before it starts, through
``checked_on_main_thread``; delete, which asks the artist first, checks again after Confirm.

The line: never code the model chose. A delete still runs any OnDeleted script the studio
installed for that node type, and an edit upstream of an HDA makes Houdini cook it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, TypeVar

import hou
from symbiote_dcc import undo
from symbiote_dcc.flows import ChangeDialog, confirmed_change
from symbiote_dcc.mcp_protocol import tier_recheck
from symbiote_dcc.tool_support import (
    REFUSED_CREATE_NEXT,
    checked_values,
    refusal_text,
    refuse_while_a_dialog_is_open,
)

from symbiote_houdini import hou_facts, houdini_allowlist
from symbiote_houdini.houdini_write_limits import (
    OBJECT,
    SOP,
    delete_refusal,
    parent_refusal,
    parm_refusal,
    setting_refusals,
    type_refusal,
    value_refusal,
)
from symbiote_houdini.main_thread import MAIN_THREAD, ToolError, checked_on_main_thread
from symbiote_houdini.ui import HOUDINI_UI

MAX_PARMS_PER_CALL = 64
_NODE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
# A parm name, never a path: hou.Node.parm("../../out/rop1/trange") returns another node's parm.
_PARM_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MATERIAL_SOP = "material"
_MATERIAL_PARMS = {OBJECT: "shop_materialpath", SOP: "shop_materialpath1"}
_Result = TypeVar("_Result")


def _node(path: object) -> Any:
    if not isinstance(path, str) or not path.startswith("/"):
        raise ToolError("Node paths are absolute, for example /obj/geo1.")
    node = hou.node(path)
    if node is None:
        raise ToolError(f"There is no node at {path} in this Houdini scene.")
    return node


def _checked_values(parms: object) -> dict[str, Any]:
    return checked_values(parms, "parm", MAX_PARMS_PER_CALL)


def _category(node_type: Any) -> str:
    return str(node_type.category().name())


def version_refusal() -> str | None:
    return houdini_allowlist.CURRENT.version_refusal(hou.applicationVersion())


def edit_refusal(node: Any) -> str | None:
    """Why a write tool may not change ``node`` (its parms or material), or ``None``."""
    parent = node.parent()
    if parent is None:
        return f"{node.path()} is the scene root"
    if hou_facts.in_hda(node):
        return f"{node.path()} is or is inside a digital asset (HDA), which write tools never change"
    node_type = node.type()
    return (
        version_refusal()
        or type_refusal(hou_facts.type_facts(node_type), hou_facts.parent_facts(parent))
        or houdini_allowlist.CURRENT.type_refusal(_category(node_type), node_type.name(), "change")
    )


def _own_parm(node: Any, name: str) -> tuple[Any, str | None]:
    """``node``'s own parm called ``name``, or why there is none to set."""
    if not _PARM_NAME.fullmatch(name):
        return None, f"{name} isn't a parm name (letters, digits and underscores; never a path)"
    parm = node.parm(name)
    if parm is None:
        return None, f"there is no parm named {name}"
    if parm.node().sessionId() != node.sessionId():
        return None, f"{name} belongs to another node"
    return parm, None


def _set_all(node: Any, values: Mapping[str, Any]) -> None:
    for name, value in values.items():
        parm, refused = _own_parm(node, name)
        if refused is not None:  # checked already; a second guard right where the value is written
            raise ToolError(refused)
        parm.set(value, follow_parm_reference=False)  # never write through a channel reference


class _HoudiniUndo:
    """``hou.undos`` as the core's ``undo.UndoApi``, one per call.

    Besides the core's label check, the top entry counts only if the stack changed since the
    group opened: the whole-stack guard Houdini's tools had before the core's.
    """

    def __init__(self) -> None:
        self._before: tuple[str, ...] = ()

    @contextmanager
    def group(self, label: str) -> Iterator[None]:
        self._before = tuple(hou.undos.undoLabels())
        with hou.undos.group(label):
            yield

    def top_label(self) -> str:
        after = tuple(hou.undos.undoLabels())
        return str(after[0]) if after and after != self._before else ""

    def undo_last(self) -> None:
        hou.undos.performUndo()


def _undoable(label: str, work: Callable[[], _Result]) -> _Result:
    """Run ``work`` in one undo group; if it fails partway, undo what it changed and re-raise."""
    return undo.undoable(label, work, _HoudiniUndo())


def _refused(what: str, reasons: list[str]) -> ToolError:
    return ToolError(refusal_text(what, reasons))


def _create_refused(what: str, reasons: list[str]) -> ToolError:
    return ToolError(refusal_text(what, reasons) + REFUSED_CREATE_NEXT)


# houdini_create_node


def _resolved_type(parent: Any, type_name: object) -> Any:
    if not isinstance(type_name, str) or not type_name:
        raise ToolError("type names a node type, for example box.")
    category = parent.childTypeCategory()
    node_type = None
    if category is not None and "::" in type_name:
        # A versioned or namespaced name is exact. hou.nodeType resolves the full name exactly
        # (polybevel::3.0 is that version; box::2.0, which doesn't exist, is None), so an equal
        # name() means equal nameComponents(): namespace, name and version.
        node_type = hou.nodeType(category, type_name)
        if node_type is not None and node_type.name() != type_name:
            node_type = None
    elif category is not None:
        # A bare name gets what Houdini's Tab menu gives for it: copytopoints is copytopoints::2.0
        # and boolean is boolean::2.0, not the old version or nothing.
        node_type = hou.preferredNodeType(f"{category.name()}/{type_name}", parent)
    # exact_type_name=True at creation then makes this type and no other.
    if node_type is None:
        held = "no" if category is None else category.name()
        raise ToolError(f"There is no {held} node type named {type_name} for {parent.path()}.")
    return node_type


def _checked_name(parent: Any, name: object) -> str | None:
    if name in (None, ""):
        return None
    if not isinstance(name, str) or not _NODE_NAME.fullmatch(name):
        raise ToolError("A node name is letters, digits and underscores, starting with a letter or underscore.")
    if parent.node(name) is not None:
        raise ToolError(f"{parent.path()}/{name} already exists.")
    return name


def _retired(node_type: Any) -> str | None:
    if node_type.hidden() or node_type.deprecated():
        return f"{node_type.name()} is deprecated and hidden from the Tab menu in this Houdini; use the node Tab offers"
    return None


def _creation_refusals(parent: Any, node_type: Any, values: Mapping[str, Any]) -> list[str]:
    allowlist = houdini_allowlist.CURRENT
    category, type_name = _category(node_type), node_type.name()
    refused = type_refusal(hou_facts.type_facts(node_type), hou_facts.parent_facts(parent))
    refused = refused or _retired(node_type) or allowlist.type_refusal(category, type_name, "create")
    reasons = [] if refused is None else [refused]
    settable = hou_facts.settable_parms(node_type)
    for name, value in values.items():
        rule = setting_refusals(settable, {name: value}, fresh=True)
        listed = allowlist.value_refusal(category, type_name, name, value)
        if rule:
            reasons += rule  # the rule's reason is the more specific one
        elif listed is not None:
            reasons.append(listed)
    return reasons


def _create_node(parent_path: object, type_name: object, name: object, parms: object) -> dict[str, Any]:
    parent = _node(parent_path)
    refused = version_refusal() or parent_refusal(hou_facts.parent_facts(parent))
    if refused is not None:
        raise _create_refused(f"Creating a node in {parent.path()}", [refused])
    node_type = _resolved_type(parent, type_name)
    values = _checked_values(parms)
    node_name = _checked_name(parent, name)
    reasons = _creation_refusals(parent, node_type, values)
    if reasons:
        what = f"Creating {node_type.name()} in {parent.path()}"
        if node_type.name() != type_name:
            what = f"{type_name} resolves to {node_type.name()}, as in Houdini's Tab menu. {what}"
        raise _create_refused(what, reasons)

    def create() -> Any:
        node = parent.createNode(node_type.name(), node_name, run_init_scripts=False, exact_type_name=True)
        try:
            _set_all(node, values)
        except ToolError as refused:  # a multiparm instance the new node doesn't have
            raise _create_refused(f"Creating {node_type.name()} in {parent.path()}", [str(refused)]) from refused
        node.moveToGoodPosition()
        return node

    node = _undoable(f"Symbiote: create {node_type.name()}", create)
    return {"ok": True, "node": node.path(), "type": node_type.name(), "set": sorted(values)}


def create_node(parent_path: str, type: str, name: str = "", parms: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create one node, with its initial parms, or nothing if any part is refused."""
    refuse_while_a_dialog_is_open(HOUDINI_UI)
    return checked_on_main_thread(_create_node, parent_path, type, name, {} if parms is None else parms)


# houdini_set_parms


def _parm_refusal(node: Any, name: str, value: object) -> str | None:
    parm, refused = _own_parm(node, name)
    if refused is not None:
        return refused
    if parm.isSpare():
        return f"{name} is a spare parm the studio added, which isn't on this plugin's list"
    facts = hou_facts.parm_facts(parm.parmTemplate(), parm.isMultiParmInstance())
    node_type = node.type()
    return (
        parm_refusal(facts, name)
        or value_refusal(facts, value, name)
        or houdini_allowlist.CURRENT.value_refusal(_category(node_type), node_type.name(), name, value)
        or hou_facts.live_refusal(parm)
    )


def _checked_parms(node: Any, values: Mapping[str, Any]) -> list[str]:
    refused = edit_refusal(node)
    if refused is not None:
        return [refused]
    return [reason for name, value in values.items() if (reason := _parm_refusal(node, name, value)) is not None]


def _set_parms(node_path: object, parms: object) -> dict[str, Any]:
    node = _node(node_path)
    values = _checked_values(parms)
    if not values:
        raise ToolError("Name at least one parm to set.")
    reasons = _checked_parms(node, values)
    if reasons:
        raise _refused(f"Setting parms on {node.path()}", reasons)
    _undoable(f"Symbiote: set parms on {node.path()}", lambda: _set_all(node, values))
    return {"ok": True, "node": node.path(), "set": sorted(values)}


def set_parms(node_path: str, parms: dict[str, Any]) -> dict[str, Any]:
    """Set parms on one node, all of them or none."""
    refuse_while_a_dialog_is_open(HOUDINI_UI)
    return checked_on_main_thread(_set_parms, node_path, parms)


# houdini_set_material


def _material(path: object) -> Any:
    material = _node(path)
    if _category(material.type()) != "Vop" or not material.isMaterialFlagSet():
        raise ToolError(f"{material.path()} isn't a material node, so it can't be assigned.")
    if hou_facts.inside_hda(material):  # it may be an HDA itself (principledshader), never inside one
        raise ToolError(f"{material.path()} is inside a digital asset (HDA); write tools never assign one.")
    return material


def _material_parm(node: Any) -> str:
    category = _category(node.type())
    if category not in _MATERIAL_PARMS or (category == SOP and node.type().name() != _MATERIAL_SOP):
        raise ToolError(f"{node.path()} can't hold a material: assign it to an OBJ, or a Material SOP.")
    return _MATERIAL_PARMS[category]


def _set_material(node_path: object, material_path: object) -> dict[str, Any]:
    node = _node(node_path)
    material = _material(material_path)
    parm_name = _material_parm(node)
    values = {parm_name: material.path()}
    reasons = _checked_parms(node, values)
    if reasons:
        raise _refused(f"Assigning {material.path()} to {node.path()}", reasons)
    _undoable(f"Symbiote: assign {material.path()} to {node.path()}", lambda: _set_all(node, values))
    return {"ok": True, "node": node.path(), "material": material.path(), "parm": parm_name}


def set_material(node_path: str, material_path: str) -> dict[str, Any]:
    """Assign an existing material node to an OBJ or a Material SOP."""
    refuse_while_a_dialog_is_open(HOUDINI_UI)
    return checked_on_main_thread(_set_material, node_path, material_path)


# houdini_delete_node


def _deletable(path: object) -> Any:
    node = _node(path)
    parent = node.parent()
    refused = version_refusal() or delete_refusal(
        node.path(),
        is_hda=node.type().definition() is not None,
        in_hda=parent is not None and hou_facts.in_hda(parent),
        holds_hda=hou_facts.holds_hda(node),
    )
    if parent is None and refused is None:
        refused = "the scene root is never deleted"
    if refused is not None:
        raise _refused(f"Deleting {node.path()}", [refused])
    return node


@dataclass(frozen=True)
class _Deleting:
    node: Any
    path: str
    session: int
    inside: int


def _delete_subject(node_path: object) -> _Deleting:
    node = _deletable(node_path)
    return _Deleting(node, node.path(), node.sessionId(), len(node.allSubChildren()))


def _inside_note(inside: int) -> str:
    if inside == 0:
        return ""
    return f"\n\nand the {inside} {'node' if inside == 1 else 'nodes'} inside it"


def _delete_dialog(subject: _Deleting) -> ChangeDialog:
    return ChangeDialog(
        title="Symbiote: delete node?",
        text="Symbiote wants to delete this node from your scene:",
        details=f"{subject.path}{_inside_note(subject.inside)}",
        accept_label="Delete",
        what=subject.path,
        verb_past="deleted",
        cancelled={"ok": True, "deleted": False, "reason": "The artist cancelled the delete."},
    )


def _still_the_same(subject: _Deleting) -> bool:
    node = _deletable(subject.path)  # the scene may have changed while the dialog was open
    return bool(node.sessionId() == subject.session and len(node.allSubChildren()) == subject.inside)


def _delete(subject: _Deleting) -> dict[str, Any]:
    _undoable(f"Symbiote: delete {subject.path}", subject.node.destroy)
    return {"ok": True, "deleted": True, "node": subject.path, "nodes_inside": subject.inside}


def delete_node(node_path: str) -> dict[str, Any]:
    """Delete one node and what's inside it, once the artist confirms."""
    return confirmed_change(
        HOUDINI_UI,
        MAIN_THREAD,
        tier_recheck(),  # taken here, on the tool server's thread, before the dialog
        check=lambda: _delete_subject(node_path),
        describe=_delete_dialog,
        revalidate=_still_the_same,
        perform=_delete,
    )
