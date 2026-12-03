"""Houdini's dialog host: the parent window and stylesheet dialogs and the panel use."""

from __future__ import annotations

import hou
from symbiote_dcc.adapter import DialogHost

# The adapter's name: settings, runtime dir (~/.symbiote/houdini/) and agent name all use it.
DCC_NAME = "houdini"
HOUDINI_UI = DialogHost("Houdini", hou.qt.mainWindow, hou.qt.styleSheet)
