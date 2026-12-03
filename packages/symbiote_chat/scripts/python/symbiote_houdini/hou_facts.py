"""Read the facts ``houdini_write_limits`` judges from live ``hou`` objects. Main thread only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import hou

from symbiote_houdini.houdini_write_limits import ParentFacts, ParmFacts, TypeFacts, component_names

_MENU_TYPES = ("Int", "Menu", "String")
_SINGLE_DEFAULT_TYPES = ("Toggle", "Menu")  # their defaultExpression() is one string, not a tuple


def _kind(template: Any) -> str:
    return str(template.type().name())


def _default_expressions(template: Any, kind: str) -> tuple[str, ...]:
    if kind in _SINGLE_DEFAULT_TYPES:
        return (str(template.defaultExpression()),)
    if kind in ("Int", "Float", "String"):
        return tuple(str(text) for text in template.defaultExpression())
    return ()


def parm_facts(template: Any, in_multiparm: bool = False) -> ParmFacts:
    kind = _kind(template)
    has_menu = kind in _MENU_TYPES
    return ParmFacts(
        name=template.name(),
        type=kind,
        label=template.label(),
        string_type=template.stringType().name() if kind == "String" else None,
        tags=dict(template.tags()),
        has_callback=bool(template.scriptCallback()),
        menu_items=tuple(template.menuItems()) if has_menu else (),
        menu_labels=tuple(template.menuLabels()) if has_menu else (),
        default_expressions=_default_expressions(template, kind),
        in_multiparm=in_multiparm,
    )


def _templates(entries: Any, in_multiparm: bool = False) -> Iterator[tuple[Any, bool]]:
    """Every parm template under ``entries``, folders opened, with whether it is in a multiparm block."""
    multiparms = (
        hou.folderType.MultiparmBlock,
        hou.folderType.ScrollingMultiparmBlock,
        hou.folderType.TabbedMultiparmBlock,
    )
    for template in entries:
        kind = _kind(template)
        if kind == "Folder":
            yield from _templates(template.parmTemplates(), in_multiparm or template.folderType() in multiparms)
        elif kind != "FolderSet":
            yield template, in_multiparm


def type_facts(node_type: Any) -> TypeFacts:
    child = node_type.childTypeCategory()
    entries = node_type.parmTemplateGroup().entries()
    return TypeFacts(
        category=node_type.category().name(),
        name=node_type.name(),
        hda=node_type.definition() is not None,
        child_category=None if child is None else child.name(),
        parms=tuple(parm_facts(template, multi) for template, multi in _templates(entries)),
    )


def settable_parms(node_type: Any) -> dict[str, tuple[ParmFacts, int]]:
    """Each parm name a new node of ``node_type`` may have, with its template and component.

    A multiparm template keeps its ``#`` (``name#``): ``setting_refusals`` matches an instance
    name (``name1``) to it. Whether the new node has that instance is known only once it exists;
    the create tool then undoes the whole call if it doesn't.
    """
    found: dict[str, tuple[ParmFacts, int]] = {}
    for template, in_multiparm in _templates(node_type.parmTemplateGroup().entries()):
        facts = parm_facts(template, in_multiparm)
        names = component_names(template.name(), template.numComponents(), template.namingScheme().name())
        for index, name in enumerate(names):
            found[name] = (facts, index)
    return found


def in_hda(node: Any) -> bool:
    """Inside a locked HDA, or the node or any ancestor is an HDA instance."""
    if node.isInsideLockedHDA():
        return True
    while node is not None:
        if node.type().definition() is not None:
            return True
        node = node.parent()
    return False


def inside_hda(node: Any) -> bool:
    """Inside an HDA (locked, or under an HDA instance), whether or not the node is one itself."""
    parent = node.parent()
    return bool(node.isInsideLockedHDA()) or (parent is not None and in_hda(parent))


def holds_hda(node: Any) -> bool:
    return any(child.type().definition() is not None for child in node.allSubChildren())


def _holds(node: Any) -> str | None:
    child = node.childTypeCategory()
    return None if child is None else str(child.name())


def _outer(node: Any) -> tuple[tuple[str, str | None], ...]:
    """Each network ``node`` sits in, up to the manager under /: a SOP network in a DOP net sits in Dop."""
    found = []
    ancestor = node.parent()
    while ancestor is not None and ancestor.parent() is not None:
        found.append((str(ancestor.type().name()), _holds(ancestor)))
        ancestor = ancestor.parent()
    return tuple(found)


def parent_facts(node: Any) -> ParentFacts:
    """``node`` as the network a node is created in (or an edited node sits in)."""
    return ParentFacts(
        path=node.path(),
        type_name=node.type().name(),
        child_category=_holds(node),
        in_hda=in_hda(node),
        outer=_outer(node),
    )


def live_refusal(parm: Any) -> str | None:
    """Why an existing node's ``parm`` may not be overwritten now: it holds code or is locked."""
    name = parm.name()
    if parm.isLocked():
        return f"{name} is locked"
    if parm.keyframes():
        return f"{name} holds an expression or animation, which a write tool won't replace"
    if _kind(parm.parmTemplate()) == "String" and "`" in parm.unexpandedString():
        return f"{name} holds a backtick expression, which a write tool won't replace"
    return None
