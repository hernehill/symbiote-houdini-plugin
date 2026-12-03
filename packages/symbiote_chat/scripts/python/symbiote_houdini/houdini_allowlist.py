"""The write tools' first layer: only node types, parms and menu tokens measured in this Houdini.

The list (``houdini_allowlist_data``) is derived from a census of a real Houdini by
``tools/derive_allowlist.py``. Anything the census never saw, such as a type added in a later
release or a studio's own node, is refused, even where ``houdini_write_limits`` would allow it.
A new Houdini version, or a studio that wants its own nodes, needs the census re-run (see the
plugin's README). Pure: no ``hou``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Optional

from symbiote_houdini import houdini_allowlist_data

Tokens = Optional[Sequence[str]]  # a menu's allowed tokens; None: any value of the parm's type


@dataclass(frozen=True)
class Allowlist:
    houdini: str  # the version the census measured, for example 22.0.498
    types: Mapping[str, Mapping[str, Tokens]]  # "Sop/box" -> {"sizex": None, "type": ["mesh", ...]}
    _patterns: dict[str, list[tuple[re.Pattern[str], str]]] = field(default_factory=dict, compare=False)

    @property
    def version(self) -> str:
        """Major.minor, as an artist names it: 22.0."""
        return ".".join(self.houdini.split(".")[:2])

    def version_refusal(self, running: Sequence[int]) -> str | None:
        """Refuse every write on another Houdini major: its types and parms weren't measured."""
        if str(running[0]) == self.houdini.split(".")[0]:
            return None
        here = ".".join(str(part) for part in running[:2])
        return (
            f"this plugin's list of nodes it may change is for Houdini {self.version}; this is Houdini {here}, "
            "so the write tools stay off until the census is re-run for it"
        )

    def type_refusal(self, category: str, name: str, verb: str) -> str | None:
        if f"{category}/{name}" in self.types:
            return None
        return f"{name} isn't on this plugin's list of nodes it may {verb} for Houdini {self.version}"

    def _key(self, category: str, type_name: str, parm_name: str) -> str | None:
        """The list's entry for ``parm_name``: itself, or the multiparm template it is an instance of."""
        parms = self.types.get(f"{category}/{type_name}", {})
        if parm_name in parms:
            return parm_name
        for pattern, key in self._multiparm_patterns(category, type_name, parms):
            if pattern.fullmatch(parm_name):
                return key
        return None

    def _multiparm_patterns(
        self, category: str, type_name: str, parms: Mapping[str, Tokens]
    ) -> list[tuple[re.Pattern[str], str]]:
        cache_key = f"{category}/{type_name}"
        if cache_key not in self._patterns:
            self._patterns[cache_key] = [
                (re.compile(re.escape(key).replace("\\#", "#").replace("#", "[0-9]+")), key)
                for key in parms
                if "#" in key
            ]
        return self._patterns[cache_key]

    def parm_refusal(self, category: str, type_name: str, parm_name: str) -> str | None:
        if self._key(category, type_name, parm_name) is not None:
            return None
        return f"{parm_name} isn't on this plugin's list of parms it may set on {type_name} for Houdini {self.version}"

    def value_refusal(self, category: str, type_name: str, parm_name: str, value: object) -> str | None:
        key = self._key(category, type_name, parm_name)
        if key is None:
            return self.parm_refusal(category, type_name, parm_name)
        tokens = self.types[f"{category}/{type_name}"][key]
        if tokens is None or value in tokens:
            return None
        return f"{parm_name} set to {value} isn't on this plugin's list for Houdini {self.version}; it may be {', '.join(tokens)}"


def load() -> Allowlist:
    types = json.loads(houdini_allowlist_data.TYPES_JSON)
    return Allowlist(houdini_allowlist_data.HOUDINI_VERSION, types)


CURRENT = load()
