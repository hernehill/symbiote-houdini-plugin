"""Node types the write tools never create or change, reviewed by hand against Houdini 22.

The census allowlist admits a type when nothing in its parms or name says it runs code or writes
files. These types pass that test but still do something a write tool must not cause: run a shell
command, open a network connection, or run a graph, program or model that comes from geometry or
a file. Each entry says why. Keys are "Category/name" without a version, so every version of a
denied type is denied. Pure: no ``hou``.
"""

from __future__ import annotations

import re

DENIED_TYPES = {
    # Runs its `cmd` parm through the shell on every cook; a new one runs a default gconvert.
    "Sop/unix": "it runs a shell command when it cooks",
    # Connects from the workstation to a mocap server at a host and port the model could set.
    "Sop/kinefx::mocapstream": "it opens network connections to a mocap server",
    # Executes the APEX graph carried on its input geometry: a program built from data.
    "Sop/apex::invokegraph": "it runs an APEX graph read from its input geometry",
    "Sop/apex::sceneinvoke": "it runs the APEX graphs of a packed scene read from its input",
    "Sop/invokegraph": "it runs a graph read from its input geometry",
    # Runs the compiled block at a node path it is given, wherever that block lives.
    "Sop/invoke": "it runs a compiled block found at a node path",
    # Its premise and rules are an L-system program, with expressions, evaluated on cook.
    "Sop/lsystem": "it evaluates L-system rules, a small language with expressions",
    # Its strings are shader invocations passed to the renderer as text.
    "Sop/rishader": "it writes RenderMan shader strings that the renderer runs",
    "Sop/shop": "it writes shader strings that the renderer runs",
    # Its vop_compiler string is a shell command (vcc, hrmanshader -cc oslc ...) that Houdini runs
    # when the shader compiles at render time; set to "touch <file>", it ran at a Mantra render.
    "Vop/materialbuilder": "its compiler command runs as a shell command when the shader compiles",
    "Vop/oslbuilder": "its compiler command runs as a shell command when the shader compiles",
    "Vop/ris_RSLmaterial": "its compiler command runs as a shell command when the shader compiles",
    # The same compiler string; both are already refused for holding VOPs outside a material network.
    "Sop/vopsop": "its compiler command runs as a shell command when its VEX compiles",
    "Sop/volumerasterize": "its compiler command runs as a shell command when its VEX compiles",
    # Names a shader the renderer runs, like rishader and shop below.
    "Vop/genericshader": "it names a shader that the renderer runs",
    # Runs a neural-network model loaded from a file, on the CPU or GPU.
    "Sop/onnx": "it runs a machine-learning model loaded from a file",
    "Sop/ml_regressioninferencecore": "it runs a machine-learning model loaded from a file",
}

_VERSION = re.compile(r"::\d+(\.\d+)*$")


def denial(category: str, name: str) -> str | None:
    """Why the type is denied, or ``None``. ``apex::sceneinvoke::2.0`` matches ``apex::sceneinvoke``."""
    return DENIED_TYPES.get(f"{category}/{_VERSION.sub('', name)}")
