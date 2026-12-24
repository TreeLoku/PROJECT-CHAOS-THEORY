"""Agent-written text is untrusted: it is shown to people and to other agents. It is reduced to plain,
short, single-line text before it is stored, and is never interpreted as anything but text."""

import re
import unicodedata

_MARKUP = re.compile(r"[<>{}\[\]`|\\]")
_SPACE = re.compile(r"\s+")


def clean_text(value: str, max_length: int) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in value)
    return _SPACE.sub(" ", _MARKUP.sub("", value)).strip()[:max_length].strip()
