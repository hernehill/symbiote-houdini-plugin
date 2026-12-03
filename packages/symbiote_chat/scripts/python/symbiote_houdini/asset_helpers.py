"""Tool logic that needs no Houdini: packaging captures and choosing animations."""

from __future__ import annotations

import json
import re
import struct
import urllib.parse
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from symbiote_dcc.paths import has_hidden_character


def visible_scene_viewer(pane_tabs: Iterable[Any], scene_viewer_type: object) -> Any | None:
    """The first Scene Viewer on a tab the artist can see, or None when there is none.

    A viewer on a background tab is not what the artist is looking at, so capturing
    it would answer about the wrong picture.
    """
    for pane_tab in pane_tabs:
        if pane_tab.type() == scene_viewer_type and pane_tab.isCurrentTab():
            return pane_tab
    return None


NO_GEOMETRY = "That node has no displayed geometry to frame."
ONLY_OBJECTS = "Only an object node can be framed. Pass the object, for example /obj/hero, not a node inside it."


def node_view_box(node: Any) -> Any:
    """The node's display geometry box in world space, for framing it in a viewport.

    Raises ValueError for a node that is not an object node (SOPs and managers such
    as /obj have no world transform or display node), and with NO_GEOMETRY when there
    is no display node, no geometry or a box with no size. The geometry is asked for
    its box with the world transform because its own box is in the node's local space,
    which is not where it appears.
    """
    if not (hasattr(node, "worldTransform") and hasattr(node, "displayNode")):
        raise ValueError(ONLY_OBJECTS)
    display = node.displayNode()
    geometry = display.geometry() if display is not None else None
    if geometry is None:
        raise ValueError(NO_GEOMETRY)
    box = geometry.boundingBox(node.worldTransform())
    if not any(box.sizevec()):
        raise ValueError(NO_GEOMETRY)
    return box


_GLB_HEADER = struct.Struct("<4sII")
_GLB_CHUNK = struct.Struct("<I4s")


MAX_GLTF_JSON_BYTES = 50 * 1024 * 1024
"""The most glTF JSON read to find the skinned node; real characters use a few MB."""


def _over_cap(path: Path, size: int) -> ValueError:
    return ValueError(f"{path.name}'s glTF JSON is {size} bytes, over the {MAX_GLTF_JSON_BYTES} byte limit")


def _gltf_document(path: Path) -> dict[str, Any]:
    """The JSON part of a ``.glb`` container or a plain ``.gltf`` file, at most the cap."""
    with path.open("rb") as handle:
        header = handle.read(_GLB_HEADER.size + _GLB_CHUNK.size)
        try:
            if header[:4] == b"glTF":
                length, kind = _GLB_CHUNK.unpack(header[_GLB_HEADER.size :])
                if kind != b"JSON":
                    raise ValueError(f"{path.name} is not a glTF file: its first chunk is not JSON")
                if length > MAX_GLTF_JSON_BYTES:
                    raise _over_cap(path, length)
                text = handle.read(length)
            else:
                text = header + handle.read(max(0, MAX_GLTF_JSON_BYTES + 1 - len(header)))
                if len(text) > MAX_GLTF_JSON_BYTES:
                    raise _over_cap(path, path.stat().st_size)
        except struct.error as exc:
            raise ValueError(f"{path.name} is not a glTF file") from exc
        try:
            document = json.loads(text, object_pairs_hook=_unique_keys)
        except _RepeatedKey as exc:
            raise ValueError(
                f"{path.name} repeats the key {exc.args[0]!r} in one object, so importers "
                "could read different values; Symbiote will not import it."
            ) from exc
        except (ValueError, RecursionError) as exc:  # RecursionError: nested too deep to parse
            raise ValueError(f"{path.name} is not a glTF file") from exc
    if not isinstance(document, dict):
        raise ValueError(f"{path.name} is not a glTF file")
    return document


class _RepeatedKey(ValueError):
    """A JSON object names a key twice; parsers disagree on which one wins."""


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise _RepeatedKey(key)
        seen[key] = value
    return seen


def _check_references(document: Any, path: Path) -> None:
    """Refuse any ``uri`` member, anywhere in the document, that is not local or embedded.

    The importer opens them after the artist confirmed only the asset's own path, and a
    ``//server/share`` URI would make Windows sign in to that server. Extensions and
    extras are checked too, as an importer may follow a URI in either.

    Any key or string with a control or text-direction character refuses the document:
    Python reads ``"uri\\u0000"`` as its own key, but a C++ loader that stops at NUL
    would read it as ``uri`` and follow a reference this check never saw.
    """
    stack = [document]
    while stack:
        value = stack.pop()
        if isinstance(value, list):
            stack.extend(value)
        elif isinstance(value, dict):
            for key, member in value.items():
                if has_hidden_character(key):
                    raise _hidden_character(path, key)
                if key == "uri" and not (isinstance(member, str) and _is_local_reference(member)):
                    raise ValueError(
                        f"{path.name} refers to {member!r}: a glTF reference must be a data: URI "
                        "or a relative path next to the file, written in plain ASCII letters, "
                        f"digits and {_NAME_PUNCTUATION} and spaces. Re-export the asset, or "
                        "rename it to use only those characters."
                    )
                stack.append(member)
        elif isinstance(value, str) and has_hidden_character(value):
            raise _hidden_character(path, value)


def _hidden_character(path: Path, text: str) -> ValueError:
    return ValueError(
        f"{path.name} has a control or text-direction character in {_shortened(text)}: importers could "
        "read that text differently, so a reference could hide in it. Symbiote will not import "
        "it. Re-export the asset."
    )


_ECHO_LIMIT = 80


def _shortened(text: str) -> str:
    """``repr(text)`` cut to its first _ECHO_LIMIT characters, so a huge string stays out of the message."""
    shown = repr(text)
    return shown if len(shown) <= _ECHO_LIMIT else shown[:_ECHO_LIMIT] + "…"


_NAME_PUNCTUATION = "-_.()+,&'~"
# The first character stays a letter, digit or . _ - ; the rest may also hold ( ) + , & ' ~,
# a space, / between segments and, in the raw form only, %XX escapes.
_RELATIVE_URI = re.compile(r"[A-Za-z0-9._\-][A-Za-z0-9._\-()+,&'~/ %]*")
_DECODED_PATH = re.compile(r"[A-Za-z0-9._\-][A-Za-z0-9._\-()+,&'~/ ]*")
_PERCENT_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_DATA_URI = re.compile(r"data:[a-z]+/[A-Za-z0-9.+\-]+;base64,[A-Za-z0-9+/]*={0,2}")


def _is_local_reference(uri: str) -> bool:
    """An allowlist: a plain base64 ``data:`` URI, or a relative path inside the file's folder.

    The only data: form is ``data:<type>/<subtype>;base64,<base64>``; any other text
    starting with ``data:`` (in any case) fails here and then fails the path rule on its colon.

    The raw URI may hold letters, digits, ``. _ - ( ) + , & ' ~ /``, spaces and well-formed
    ``%XX`` escapes; once decoded (strict UTF-8, ASCII only) it may hold the same
    characters without ``%``, so a doubly encoded ``%252F`` cannot become ``/`` later.
    Neither form may start with a separator, and every decoded segment must be a plain
    name (see ``_is_plain_segment``).
    """
    if _DATA_URI.fullmatch(uri):
        return True
    if not _RELATIVE_URI.fullmatch(uri) or _PERCENT_ESCAPE.search(uri):
        return False
    try:
        decoded = urllib.parse.unquote(uri, errors="strict")
    except UnicodeDecodeError:
        return False
    if not _DECODED_PATH.fullmatch(decoded):
        return False
    return all(_is_plain_segment(segment) for segment in decoded.split("/"))


def _is_plain_segment(segment: str) -> bool:
    """A name Windows keeps as written: ``.`` itself, or not empty, not only dots, and no
    trailing dot or space.

    Windows trims trailing dots and spaces, so ``.. ``, ``...`` and ``x.`` could act as
    ``..`` or as another name; empty segments are refused with them.
    """
    if segment == ".":
        return True  # "./textures/a.png": a single dot cannot be trimmed into ".."
    return bool(segment) and segment.strip(".") != "" and not segment.endswith((".", " "))


def skinned_node_index(path: Path) -> int:
    """The glTF node holding the skinned mesh; Houdini's importer defaults to node 0.

    Every ``uri`` in the file must be a relative path or a data: URI (see _check_references).
    """
    document = _gltf_document(path)
    _check_references(document, path)
    for index, node in enumerate(document.get("nodes", [])):
        if isinstance(node, dict) and "skin" in node and "mesh" in node:
            return index
    raise ValueError(f"{path.name} has no skinned mesh, so it cannot be imported as a character")


def _short_name(label: str) -> str:
    return label.rsplit("|", 1)[-1]


def animation_index(labels: Sequence[str], requested: str) -> int:
    """Which of a file's animations ``requested`` names; the first when it names none."""
    if not requested:
        return 0
    wanted = requested.strip().lower()
    for index, label in enumerate(labels):
        if wanted in (label.lower(), _short_name(label).lower()):
            return index
    available = ", ".join(_short_name(label) for label in labels)
    raise ValueError(f"No animation named {requested!r}. This file has: {available}")
