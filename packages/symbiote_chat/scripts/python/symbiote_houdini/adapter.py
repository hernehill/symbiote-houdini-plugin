"""The Houdini adapter: names, tools and dialog host handed to the shared panel."""

from __future__ import annotations

import hou
from symbiote_dcc.adapter import DccAdapter

from symbiote_houdini import version_label
from symbiote_houdini.tools import TOOLS
from symbiote_houdini.ui import DCC_NAME, HOUDINI_UI

HOUDINI = DccAdapter(
    DCC_NAME,
    HOUDINI_UI,
    TOOLS,
    version_label(),
    "houdini_scene_info",
    trust_base="certifi",  # Houdini ships certifi on every platform
    host_version=lambda: hou.applicationVersionString(),
)
