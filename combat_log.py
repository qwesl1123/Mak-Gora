"""Viewer-independent participant and damage references for string combat logs."""
import re
from typing import Any, Mapping

from .damage_types import damage_school


# Private-use delimiters survive strip(), str.format() and damage substitution.
# Match even invalid payloads so none are copied into the viewer's log.
_REFERENCE = re.compile(r"\ue000[^\ue000\ue001]*\ue001")


def participant_ref(sid: str) -> str:
    """Encode the whole SID without introducing template or markup characters."""
    return f"\ue000{sid.encode('utf-8').hex()}\ue001"


def format_participants(line: str, labels: Mapping[str, str]) -> str:
    """Resolve only complete references in the supplied match's label map."""
    formatted = _REFERENCE.sub(lambda match: labels.get(match[0], "Unknown"), line)
    # With an unmatched delimiter we cannot safely locate the payload boundary.
    if "\ue000" in formatted or "\ue001" in formatted:
        return "Unknown participant."
    return formatted


# Keep damage references intact through joins, participant expansion and item FX.
# Only the payload builder separates the readable text from its color ranges.
_DAMAGE = re.compile(r"\ue002([a-z]+):([0-9]+(?: [A-Z][a-z]+)? damage)\ue003")


def damage_phrase(amount: int, packet: Mapping[str, Any]) -> str:
    """Mark a single resolved component. Untyped damage must be explicit."""
    school = damage_school(packet.get("school"), packet.get("subschool"))
    label = "" if school == "none" else f" {school.title()}"
    return f"\ue002{school}:{amount}{label} damage\ue003"


def damage_text(line: str) -> tuple[str, list[tuple[int, int, str]]]:
    """Return plain text and half-open Unicode code point ranges for this line."""
    if "\ue002" not in line:
        return line, []
    ranges: list[tuple[int, int, str]] = []
    removed = 0

    def unpack(match):
        nonlocal removed
        school, phrase = match.groups()
        start = match.start() - removed
        colored = phrase.removesuffix(" damage")
        ranges.append((start, start + len(colored), school))
        removed += len(match[0]) - len(phrase)
        return phrase

    return _DAMAGE.sub(unpack, line), ranges
