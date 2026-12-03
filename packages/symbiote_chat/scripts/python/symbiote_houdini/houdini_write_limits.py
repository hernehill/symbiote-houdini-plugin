"""What Houdini's write tools may touch: contexts, node types, parms and values that can't carry code.

Pure: it reads facts (``TypeFacts``, ``ParmFacts``, ``ParentFacts``) the write tools take from
``hou``, so plain Python tests and the Houdini 22 census (``tests/fixtures/houdini22_census.json``,
written by ``tools/measure_hou.py``) can check every rule without Houdini.

Each check returns the reason a thing is refused, or ``None`` when it is allowed. The reasons
reach the chat, so they say what was refused and why.

These rules are the second layer. The first is ``houdini_allowlist``: the types, parms and menu
tokens measured in this Houdini version, so anything the census never saw is refused.

Where the line is: a write tool never runs code the model chose, never writes files, and never
touches a digital asset (HDA). It can't stop the studio's own code from running as a result of a
change: a delete runs any OnDeleted script the studio installed for that node type, and an edit
upstream of an HDA makes Houdini cook that HDA, Python included.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Union

from symbiote_dcc import values

from symbiote_houdini.houdini_denylist import denial

OBJECT = "Object"
SOP = "Sop"
VOP = "Vop"
# A node is created only under an OBJ or SOP network, or a VOP inside a material network.
_CREATABLE_CATEGORIES = frozenset({OBJECT, SOP, VOP})
# The node types that are material networks: the /mat manager and a matnet at OBJ or SOP level.
MATERIAL_NETWORKS = frozenset({"mat", "matnet"})
# The categories a created node may hold. Anything else (ROP/Driver, TOP, DOP, LOP, COP, CHOP,
# SHOP, VOP outside materials, and their *Net managers) cooks, renders or runs code.
_SAFE_CHILD_CATEGORIES = frozenset({OBJECT, SOP})
# A type's name says it runs code: Python, OpenCL, VEX snippets and wrangles, scripts, kernels.
CODE_TYPE_NAME = re.compile(r"python|opencl|snippet|inline|wrangle|script|kernel|(?<!con)vex", re.IGNORECASE)
# Buttons that render, write files or cook an output network: their type is an output node.
OUTPUT_BUTTONS = frozenset({"execute", "executebackground", "executeforeground", "renderdialog", "cookbutton"})
# The parm template types whose values may be set; Button, Data, Ramp, Label and the rest never.
SETTABLE_TYPES = frozenset({"Int", "Float", "Toggle", "Menu", "String"})
FILE_REFERENCE = "FileReference"
# Tags that put a code editor on a parm (editor, editorlang, editorlines), or paste its value
# unquoted into the scene description a renderer runs (script_unquoted). Measured in Houdini 22.
# The other script_* tags are harmless here: script_action runs only when the artist clicks the
# parm's action button, script_callback_language names the callback's language (a callback is
# refused on its own), and script_ritype/script_rienable describe RenderMan parameters.
CODE_TAGS = frozenset({"editor", "editorlang", "editorlines", "script_unquoted"})
CHOOSER_TAG = "filechooser_mode"
CODE_PARM_NAME = re.compile(r"script|cmd|command|^l?t?pre|^l?t?post|soho_|code|snippet|kernel|python", re.IGNORECASE)
# A menu entry or toggle label that makes the node write files ("Write Files", "Save to Disk").
WRITES_FILES = re.compile(r"\b(write|save|export)\b.*\b(files?|disk)\b", re.IGNORECASE)
# A plain string named or labelled for a file ("strokefilepath", "Output File"). Refuses more than
# it must: a node reference (a material path) is judged apart, so it isn't caught here.
FILE_STRING = re.compile(r"path|file|save|export|cache|output|write", re.IGNORECASE)
_NODE_REFERENCES = frozenset({"NodeReference", "NodeReferenceList"})
# A toggle that saves something to disk ("Save mesh sequence", "Save Strokes to Disk").
_SAVES = re.compile(r"save|write|export|cache|bake|output", re.IGNORECASE)
_TO_DISK = re.compile(r"disk|file|mesh|sequence", re.IGNORECASE)
# A mode menu (one with an entry that writes files, or a file-chooser tag) may be set only to
# these: a File SOP's "auto" writes on cook when the node has an input, so only read and none.
READ_ONLY_MODE_TOKENS = frozenset({"read", "none"})
# A string named or labelled for code: a compiler command (vop_compiler), a callback script, a
# shader the renderer runs, a program, an executable, a command or a script. Refuses more than it
# must (a "Shader Name" may be harmless). Node references count too: a fur SOP's guideshader names
# the shader the renderer runs.
CODE_STRING = re.compile(r"compiler|callback|shader|program|exec|command|script", re.IGNORECASE)
# A compiler command parm: the type runs it as a shell command (a VOP builder's vop_compiler).
COMPILER_PARM = re.compile(r"compiler", re.IGNORECASE)
# A parm that holds a shell command: the type runs it (the Unix SOP's cmd).
COMMAND_PARM = re.compile(r"(^|_)(unix|shell)?(cmd|command)s?[0-9#]*$", re.IGNORECASE)
# A parm that names a host, port, address or URL: the type talks to the network. Labels are
# matched by whole word, so "Viewport", "Export" and "Import" don't count as a port.
NETWORK_LABEL = re.compile(r"\b(host|hosts|hostname|port|ports|url|uri|socket|server|ip)\b", re.IGNORECASE)
NETWORK_NAME = re.compile(r"^(host|hostname|hostip|ip|ipaddr|ipaddress|url|uri|socket|server|address|port)$")
MANAGER_ROOTS = frozenset({"/", "/obj", "/stage", "/out", "/mat", "/shop", "/ch", "/img", "/tasks", "/vex"})
MAX_STRING_LENGTH = 1024
_LITERAL_TOGGLE_DEFAULTS = frozenset({"", "on", "off", "0", "1"})
# The suffixes Houdini gives each component of a parm tuple, by naming scheme (hou.parmNamingScheme).
_SCHEME_SUFFIXES = {
    "XYZW": ("x", "y", "z", "w"),
    "XYWH": ("x", "y", "w", "h"),
    "UVW": ("u", "v", "w"),
    "RGBA": ("r", "g", "b", "a"),
    "MinMax": ("min", "max"),
    "MaxMin": ("max", "min"),
    "StartEnd": ("start", "end"),
    "BeginEnd": ("begin", "end"),
}

Value = Union[bool, int, float, str]


@dataclass(frozen=True)
class ParmFacts:
    """One parm template, as the limits need it."""

    name: str
    type: str  # the hou.parmTemplateType name: "Float", "String", "Button", ...
    label: str = ""
    string_type: str | None = None  # the hou.stringParmType name, for a String
    tags: Mapping[str, str] = field(default_factory=dict)
    has_callback: bool = False
    menu_items: tuple[str, ...] = ()
    menu_labels: tuple[str, ...] = ()
    # Per component; "" where the default is a plain value. A Toggle or Menu has one, its token.
    default_expressions: tuple[str, ...] = ()
    in_multiparm: bool = False


@dataclass(frozen=True)
class TypeFacts:
    """One node type: its category, whether an HDA defines it, what it holds, and its parm templates."""

    category: str
    name: str
    hda: bool
    child_category: str | None
    parms: tuple[ParmFacts, ...] = ()


@dataclass(frozen=True)
class ParentFacts:
    """The network a node is created in, or the network an edited node sits in."""

    path: str
    type_name: str
    child_category: str | None
    in_hda: bool  # inside a locked HDA, or the parent or an ancestor is an HDA instance
    # (type name, child category) of each network the parent sits in, up to the manager:
    # a SOP network inside a DOP or LOP node is still inside a DOP or LOP network.
    outer: tuple[tuple[str, str | None], ...] = ()


def _holds_allowed(type_name: str, child_category: str | None) -> bool:
    return child_category in (OBJECT, SOP) or (child_category == VOP and type_name in MATERIAL_NETWORKS)


def is_material_network(parent: ParentFacts) -> bool:
    return parent.child_category == VOP and parent.type_name in MATERIAL_NETWORKS


def parent_refusal(parent: ParentFacts) -> str | None:
    """Why nothing may be created or edited in ``parent``, or ``None``."""
    if parent.path == "/":
        return "nothing is created at the scene root /"
    if parent.in_hda:
        return f"{parent.path} is inside a digital asset (HDA), which write tools never change"
    if not _holds_allowed(parent.type_name, parent.child_category):
        held = parent.child_category or "no"
        return (
            f"{parent.path} holds {held} nodes; write tools work only in OBJ and SOP networks, "
            "and with VOPs inside a material network"
        )
    for type_name, outer_held in parent.outer:
        if not _holds_allowed(type_name, outer_held):
            return f"{parent.path} is inside a {outer_held} network ({type_name}), where write tools don't work"
    return None


def is_code_type(node_type: TypeFacts) -> bool:
    """Python, OpenCL, VEX snippet/inline, wrangle and script types, and any with a code-language parm."""
    return bool(CODE_TYPE_NAME.search(node_type.name)) or any("editorlang" in p.tags for p in node_type.parms)


def is_output_type(node_type: TypeFacts) -> bool:
    """A type that renders or writes files: it has a render/execute button or an output file parm."""
    return any(
        (p.type == "Button" and p.name in OUTPUT_BUTTONS) or p.tags.get(CHOOSER_TAG) == "write" for p in node_type.parms
    )


def runs_a_command(node_type: TypeFacts) -> bool:
    """A shell-command parm (cmd), or a compiler command string (vop_compiler)."""
    return any(
        (p.type != "Button" and COMMAND_PARM.search(p.name))
        or (p.type == "String" and (COMPILER_PARM.search(p.name) or COMPILER_PARM.search(p.label)))
        for p in node_type.parms
    )


def uses_the_network(node_type: TypeFacts) -> bool:
    return any(
        p.type != "Button" and (NETWORK_NAME.match(p.name) or NETWORK_LABEL.search(p.label)) for p in node_type.parms
    )


def type_refusal(node_type: TypeFacts, parent: ParentFacts) -> str | None:
    """Why a node of ``node_type`` may not be created (or edited) in ``parent``, or ``None``."""
    refused = parent_refusal(parent)
    if refused is not None:
        return refused
    label = f"{node_type.category} type {node_type.name}"
    if node_type.category not in _CREATABLE_CATEGORIES or node_type.category != parent.child_category:
        return f"{label} doesn't belong in {parent.path}"
    if node_type.category == VOP and not is_material_network(parent):
        return f"{label}: VOPs may be created only inside a material network"
    if node_type.hda:
        return f"{label} is defined by a digital asset (HDA), which can run Python; write tools never create one"
    denied = denial(node_type.category, node_type.name)
    if denied is not None:
        return f"{label} is on this plugin's hand-reviewed denylist: {denied}"
    if is_code_type(node_type):
        return f"{label} runs code (Python, VEX, OpenCL or script)"
    if runs_a_command(node_type):
        return f"{label} runs a shell command (it has a command or compiler parm)"
    if uses_the_network(node_type):
        return f"{label} talks to the network (it has a host, port or address parm)"
    if is_output_type(node_type):
        return f"{label} renders or writes files"
    child = node_type.child_category
    if child is None or child in _SAFE_CHILD_CATEGORIES:
        return None
    if child == VOP and (node_type.name in MATERIAL_NETWORKS or is_material_network(parent)):
        return None
    return f"{label} holds {child} nodes, which cook, render or run code"


def _names_code(parm: ParmFacts, name: str) -> bool:
    return any(CODE_STRING.search(text) for text in (parm.name, name, parm.label))


def _names_a_file(parm: ParmFacts, name: str) -> bool:
    return any(FILE_STRING.search(text) for text in (parm.name, name, parm.label))


def _saves_to_disk(parm: ParmFacts, name: str) -> bool:
    return any(_SAVES.search(text) and _TO_DISK.search(text) for text in (parm.name, name, parm.label))


def is_mode_menu(parm: ParmFacts) -> bool:
    """A menu that chooses whether the node reads or writes files: only read-only tokens are allowed."""
    return parm.type == "Menu" and (CHOOSER_TAG in parm.tags or bool(writing_entries(parm)))


def writing_entries(parm: ParmFacts) -> frozenset[str]:
    """The menu tokens that make the node write files (a File SOP's "write")."""
    return frozenset(item for item, label in zip(parm.menu_items, parm.menu_labels) if WRITES_FILES.search(label))


def parm_refusal(parm: ParmFacts, name: str | None = None) -> str | None:
    """Why ``parm`` may never be set, whatever the value, or ``None``.

    ``name`` is the parm's own name when it differs from its template's (tx of the tuple t).
    """
    name = name or parm.name
    if parm.type not in SETTABLE_TYPES:
        return f"{name} is a {parm.type} parm; only int, float, toggle, menu and plain string parms can be set"
    if parm.type == "String" and parm.string_type == FILE_REFERENCE:
        return f"{name} is a file path; write tools never set file paths (use houdini_import_asset to bring a file in)"
    if parm.type == "String" and CHOOSER_TAG in parm.tags:
        return f"{name} chooses a file; write tools never set file paths"
    if parm.type == "String" and parm.string_type not in _NODE_REFERENCES and _names_a_file(parm, name):
        return f"{name} looks like a file path or output setting; write tools never set those"
    if parm.has_callback:
        return f"{name} runs a callback script when it changes"
    code_tags = sorted(CODE_TAGS & set(parm.tags))
    if code_tags:
        return f"{name} holds code (tagged {', '.join(code_tags)})"
    if CODE_PARM_NAME.search(parm.name) or CODE_PARM_NAME.search(name):
        return f"{name} is named like a parm that holds a script or command"
    if parm.type == "String" and _names_code(parm, name):
        return f"{name} holds code (a compiler, callback, shader, program or command string)"
    if parm.type == "Toggle" and (WRITES_FILES.search(parm.label) or _saves_to_disk(parm, name)):
        return f"{name} makes the node write files"
    if parm.type == "Int" and writing_entries(parm):
        return f"{name} has a menu entry that makes the node write files"
    return None


def value_refusal(parm: ParmFacts, value: object, name: str | None = None) -> str | None:
    """Why ``value`` may not be set on ``parm`` (already allowed by ``parm_refusal``), or ``None``."""
    name = name or parm.name
    if parm.type == "Int" and not (isinstance(value, int) and not isinstance(value, bool)):
        return f"{name} takes a whole number"
    if parm.type == "Float" and not values.finite_number(value):
        return f"{name} takes a finite number"
    if parm.type == "Toggle" and not values.is_strict_bool(value):
        return f"{name} takes true or false"
    if parm.type in ("Menu", "String") and not isinstance(value, str):
        return f"{name} takes a string"
    if parm.type == "Menu" and value not in parm.menu_items:
        return f"{name} takes one of {', '.join(parm.menu_items)}"
    if parm.type in ("Menu", "String") and value in writing_entries(parm):
        return f"{name} set to {value} makes the node write files"
    if is_mode_menu(parm) and value not in READ_ONLY_MODE_TOKENS:
        allowed = ", ".join(sorted(READ_ONLY_MODE_TOKENS & set(parm.menu_items)))
        return (
            f"{name} set to {value} can make the node write files; only {allowed or 'none of its entries'} is allowed"
        )
    if parm.type == "String":
        return _string_refusal(name, str(value))
    return None


def _string_refusal(name: str, value: str) -> str | None:
    if "`" in value:
        return f"{name}: a backtick runs an expression in Houdini, so values with one are refused"
    if len(value) > MAX_STRING_LENGTH:
        return f"{name}: values are limited to {MAX_STRING_LENGTH} characters"
    return None


def component_names(name: str, components: int, scheme: str) -> tuple[str, ...]:
    """The parm names Houdini makes for a template: ``t`` with XYZW and 3 components is tx, ty, tz."""
    if components == 1:
        return (name,)
    suffixes = _SCHEME_SUFFIXES.get(scheme)
    if suffixes is None or components > len(suffixes):
        return tuple(f"{name}{index}" for index in range(1, components + 1))  # Base1
    return tuple(name + suffix for suffix in suffixes[:components])


def setting_refusals(
    parms: Mapping[str, tuple[ParmFacts, int]], values: Mapping[str, object], *, fresh: bool
) -> list[str]:
    """Every reason the ``values`` can't be set, checked all before any is set.

    ``parms`` maps each parm name to its template and component index. ``fresh`` means a
    node not created yet: a parm whose default is an expression is refused, since setting
    it would replace code with a value the artist didn't see. (An existing node's parms are
    checked for expressions by the write tools, which can see them.)
    """
    reasons = []
    for name, value in values.items():
        found = parms.get(name) or _multiparm_instance(parms, name)
        if found is None:
            reasons.append(f"there is no parm named {name}")
            continue
        parm, component = found
        reason = parm_refusal(parm, name) or value_refusal(parm, value, name)
        if reason is None and fresh and _default_is_expression(parm, component):
            reason = f"{name}'s default may be an expression, which a write tool won't replace"
        if reason is not None:
            reasons.append(reason)
    return reasons


def _multiparm_instance(parms: Mapping[str, tuple[ParmFacts, int]], name: str) -> tuple[ParmFacts, int] | None:
    """The multiparm template (``name#``) that ``name`` (``name1``) is an instance of, if any."""
    for key, found in parms.items():
        if "#" in key and re.fullmatch(re.escape(key).replace("\\#", "#").replace("#", "[0-9]+"), name):
            return found
    return None


def _default_is_expression(parm: ParmFacts, component: int) -> bool:
    """Whether a fresh node's parm will hold an expression, judged from its template.

    Measured in Houdini 22 against every non-HDA OBJ and SOP type: a Float, Int or String
    default expression is always an expression on the new node. A Toggle's or Menu's is
    usually a literal ("on", a menu token); anything else is treated as an expression, which
    refuses a few literals but never lets an expression through.
    """
    expressions = parm.default_expressions
    text = expressions[component] if component < len(expressions) else ""
    if parm.type == "Toggle":
        return text not in _LITERAL_TOGGLE_DEFAULTS
    if parm.type == "Menu":
        return not (text == "" or text in parm.menu_items or text.isdigit())
    return bool(text)


def delete_refusal(path: str, *, is_hda: bool, in_hda: bool, holds_hda: bool) -> str | None:
    """Why the node at ``path`` may not be deleted, or ``None``."""
    trimmed = path.rstrip("/")
    if trimmed in MANAGER_ROOTS or trimmed.count("/") <= 1:  # / and every network directly under it
        return f"{path} is one of Houdini's top-level networks; write tools never delete it"
    if is_hda or in_hda:
        return f"{path} is or is inside a digital asset (HDA), which write tools never change"
    if holds_hda:
        return f"{path} holds a digital asset (HDA), whose delete scripts would run"
    return None
