"""Viewer-independent participant references for string combat logs."""
import re
from typing import Mapping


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
