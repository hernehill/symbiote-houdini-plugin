"""Houdini's hop to its main thread; the rest of the tool plumbing is the core's (``symbiote_dcc.tool_support``).

The tool server calls a tool on its own thread; ``hou`` may only be used on the main thread,
so each tool hands its work over with ``on_main_thread``. Any tool that changes the scene uses
``checked_on_main_thread``: the panel can switch its tier off between the tool server's check
and the moment the main thread gets to the work, and a confirmation dialog can open meanwhile;
then the work must not run.
"""

from __future__ import annotations

from typing import Any

import hdefereval
from symbiote_dcc.tool_support import CONFIRMATION_OPEN, MainThread, ToolError

from symbiote_houdini.ui import HOUDINI_UI

__all__ = [
    "CONFIRMATION_OPEN",
    "MAIN_THREAD",
    "ToolError",
    "checked_on_main_thread",
    "on_main_thread",
    "refuse_if_switched_off",
]


def _marshal(handler: Any, *args: Any) -> Any:
    # hdefereval is untyped, so its result is Any; it is always ``handler``'s own result.
    return hdefereval.executeInMainThreadWithResult(handler, *args)


MAIN_THREAD = MainThread(_marshal, HOUDINI_UI)
on_main_thread = MAIN_THREAD.run
checked_on_main_thread = MAIN_THREAD.checked
refuse_if_switched_off = MAIN_THREAD.refuse_if_switched_off
