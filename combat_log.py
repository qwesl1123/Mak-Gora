"""Viewer-independent participant, damage, status and resource references for string combat logs."""
from contextvars import ContextVar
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
_DAMAGE = re.compile(r"\ue002([a-z]+)(!?):([0-9]+(?: [A-Z][a-z]+)? damage)\ue003")
DamageRange = tuple[int, int, str] | tuple[int, int, str, bool]


def displayed_damage(packet: Mapping[str, Any]) -> int:
    """Full hit shown in the log. Only hp_damage counts toward damage dealt."""
    return sum(int(packet.get(key) or 0) for key in ("hp_damage", "absorbed", "mindgames_healing", "overkill"))


def damage_phrase(amount: int, packet: Mapping[str, Any], *, critical: bool = False) -> str:
    """Mark a single resolved component. Untyped damage must be explicit."""
    school = damage_school(packet.get("school"), packet.get("subschool"))
    label = "" if school == "none" else f" {school.title()}"
    return f"\ue002{school}{'!' if critical else ''}:{amount}{label} damage\ue003"


def damage_text(line: str) -> tuple[str, list[DamageRange]]:
    """Half-open code point ranges, with an optional fourth field for critical hits."""
    if "\ue002" not in line:
        return line, []
    ranges: list[DamageRange] = []
    removed = 0

    def unpack(match):
        nonlocal removed
        school, critical, phrase = match.groups()
        start = match.start() - removed
        colored = phrase.removesuffix(" damage")
        span = (start, start + len(colored), school)
        ranges.append((*span, True) if critical else span)
        removed += len(match[0]) - len(phrase)
        return phrase

    return _DAMAGE.sub(unpack, line), ranges


# Action fragments pass through joins, damage substitution and ordering before
# they receive a sequence. Carry only a turn-local index through those steps.
_STATUS_MARK = re.compile(r"\ue004(\d+)\ue005")
status_changes = ContextVar("status_changes", default=None)


def without_marks(text: str) -> str:
    """The text a player will read. Ask this, and never the marked text, how a sentence ends."""
    return _STATUS_MARK.sub("", text)


def _join_pet_update(row, offset, sid, view):
    """Add an update to the one the same pet already has at this number. Two hits in one number read as one."""
    same = [each[3] for each in row if each[:3] == (offset, sid, "log_pets") and each[3]["id"] == view["id"]]
    if view["op"] != "update" or not same or same[-1]["op"] != "update":
        return False
    shown = same[-1]
    shown["changes"].update(view["changes"])
    if event := view.get("event"):
        critical = event.get("critical") or shown.get("event", {}).get("critical")
        shown["event"] = {**shown.get("event", event), **({"critical": True} if critical else {})}
    return True


def sequence_status_changes(line, sequence, cues):
    """Detach marks before storage and apply them in presentation order."""
    if "\ue004" not in line or status_changes.get() is None:
        return line
    changes = status_changes.get()
    removed = 0

    def unpack(mark):
        nonlocal removed
        offset = mark.start() - removed
        removed += len(mark[0])
        for sid, kind, view in changes.reveal(int(mark[1])):
            row = cues.setdefault(sequence, [])
            if kind == "log_pets" and _join_pet_update(row, offset, sid, view):
                continue
            # Shield layers and HP changed by one packet reveal as one update,
            # which keeps the packet's event.
            if row and kind == "log_resources" and row[-1][:3] == (offset, sid, kind):
                shield = row.pop()[3]
                if "event" in shield:
                    view = {"event": shield["event"], **view}
            row.append((offset, sid, kind, view))
        return ""

    return _STATUS_MARK.sub(unpack, line)
