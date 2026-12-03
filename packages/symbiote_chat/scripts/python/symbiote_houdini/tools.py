"""The tools Symbiote can call inside this Houdini session, with each one's tier.

Every tool runs on Houdini's main thread. Read tools change nothing. The import tool and
the delete tool change the scene only after the artist confirms in Houdini; the other write
tools change it without a prompt, within the limits in ``houdini_write_limits``, and only
while the panel serves write tools ("Scene changes" on, and allowed for the studio).
"""

from __future__ import annotations

from typing import Any

from symbiote_dcc import capture

from symbiote_houdini.houdini_import_tool import import_asset
from symbiote_houdini.houdini_read_tools import capture_viewport, frame_node, node_info, scene_info
from symbiote_houdini.houdini_write_tools import create_node, delete_node, set_material, set_parms

_NODE_PATH = {"type": "string", "description": "Absolute node path, for example /obj/geo1"}
_PARM_VALUES = {
    "type": "object",
    "description": (
        'Parm names and values, for example {"tx": 2, "type": "mesh"}. Name each component '
        "(tx, ty, tz), not the tuple (t)."
    ),
    "additionalProperties": {"type": ["number", "integer", "boolean", "string"]},
}
_REFUSALS = (
    " Only node types, parms and menu values on the plugin's list for this Houdini version are allowed."
    " A refusal names every reason and changes nothing; it is a limit of the tool, not a missing workstation."
)

TOOLS: dict[str, dict[str, Any]] = {
    "houdini_scene_info": {
        "handler": scene_info,
        "tier": "read",
        "description": (
            "Describe the artist's open Houdini scene: file, frame range, selected nodes "
            "and the object-level nodes. Prefer this for the scene summary; "
            "microagent_query_state returns the same summary when the artist asks for it."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    "houdini_import_asset": {
        "handler": import_asset,
        "tier": "import",
        "description": (
            "Import a geometry file (bgeo, abc, usd, obj, ply, vdb) or an animated glTF "
            "character (glb, gltf) into the artist's open Houdini scene as a new /obj node. "
            "The artist confirms in Houdini first; the result says whether they accepted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path on this workstation"},
                "node_name": {"type": "string", "description": "Optional name for the new node"},
                "animation": {
                    "type": "string",
                    "description": "glTF only: animation to play, for example Dance",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    "houdini_capture_viewport": {
        "handler": capture_viewport,
        "tier": "read",
        "description": capture.describe("Houdini"),
        "inputSchema": capture.CAPTURE_INPUT_SCHEMA,
    },
    "houdini_frame_node": {
        "handler": frame_node,
        "tier": "read",
        "description": (
            "Move the artist's visible Houdini 3D viewport so a node's displayed geometry "
            "fills the view. Use it when a capture shows the object badly framed. It changes "
            "the view only: no node, parameter, selection or frame changes, and it does not "
            "capture; call houdini_capture_viewport afterwards. Because the view moved, the "
            "next capture will ask the artist again even if they chose not to be asked."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "node_path": {"type": "string", "description": "Node to frame, for example /obj/hero"},
            },
            "required": ["node_path"],
            "additionalProperties": False,
        },
    },
    "houdini_node_info": {
        "handler": node_info,
        "tier": "read",
        "description": (
            "Describe one node in the artist's Houdini scene: its type, children and parms with "
            "their values (expressions shown as text, never evaluated), and for each parm whether "
            "houdini_set_parms may set it and, if not, why. Use it before changing a node."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"node_path": _NODE_PATH},
            "required": ["node_path"],
            "additionalProperties": False,
        },
    },
    "houdini_create_node": {
        "handler": create_node,
        "tier": "write",
        "description": (
            "Create one node in the artist's Houdini scene, under an OBJ network (/obj) or a SOP network "
            "(a geo node), or a VOP inside a material network, with optional initial parm values. "
            "Refused: digital-asset (HDA) types, types that run code (Python, VEX wrangles and snippets, "
            "OpenCL, scripts), output and render nodes, file-path parms and parms that hold code. "
            "A bare type name (copytopoints) gets the version Houdini's Tab menu gives; a versioned name "
            "(copytopoints::2.0) is exact; the result names the type created. "
            "Pass all parm values here: if any is refused, nothing is created. Never create a node and set "
            "its values afterwards. "
            "No prompt; one undo reverts it." + _REFUSALS
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "parent_path": {"type": "string", "description": "Network to create in, for example /obj/geo1"},
                "type": {"type": "string", "description": "Node type name, for example box"},
                "name": {"type": "string", "description": "Optional node name"},
                "parms": _PARM_VALUES,
            },
            "required": ["parent_path", "type"],
            "additionalProperties": False,
        },
    },
    "houdini_set_parms": {
        "handler": set_parms,
        "tier": "write",
        "description": (
            "Set literal values on parms of one node in the artist's Houdini scene: numbers, toggles, "
            "menu tokens and plain strings. All are checked before any is set. Refused: file paths, "
            "parms that hold code or callbacks, parms that hold an expression, values with a backtick, "
            "menu entries that write files, and nodes that are or are inside a digital asset (HDA). "
            "For a new node, pass its values to houdini_create_node instead: if any is refused, nothing is "
            "created. "
            "No prompt; one undo reverts it." + _REFUSALS
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"node_path": _NODE_PATH, "parms": _PARM_VALUES},
            "required": ["node_path", "parms"],
            "additionalProperties": False,
        },
    },
    "houdini_set_material": {
        "handler": set_material,
        "tier": "write",
        "description": (
            "Assign an existing material node (for example /mat/principledshader1) to an OBJ node or a "
            "Material SOP in the artist's Houdini scene. It creates no material. No prompt; one undo "
            "reverts it." + _REFUSALS
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "node_path": _NODE_PATH,
                "material_path": {"type": "string", "description": "The material node's path"},
            },
            "required": ["node_path", "material_path"],
            "additionalProperties": False,
        },
    },
    "houdini_delete_node": {
        "handler": delete_node,
        "tier": "write",
        "description": (
            "Delete one node, and everything inside it, from the artist's Houdini scene. The artist "
            "confirms in Houdini first, every time; the result says whether they accepted. Refused: "
            "the top-level networks (/obj, /out, /mat and the rest), digital-asset (HDA) nodes, nodes "
            "inside one, and nodes holding one. One undo reverts it." + _REFUSALS
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"node_path": _NODE_PATH},
            "required": ["node_path"],
            "additionalProperties": False,
        },
    },
}
