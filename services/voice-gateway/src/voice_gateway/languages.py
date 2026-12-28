"""The languages Sahayak speaks, and how to tell them apart by script."""

import re

NAMES = {
    "hi-IN": "Hindi",
    "en-IN": "English",
    "bn-IN": "Bengali",
    "gu-IN": "Gujarati",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "od-IN": "Odia",
    "pa-IN": "Punjabi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
}
_ALIASES = {"or-IN": "od-IN"}  # speech recognition and speech output name Odia differently

# Unicode gives each script one block of 128 characters.
_BLOCKS = {
    0x0900: "hi-IN",
    0x0980: "bn-IN",
    0x0A00: "pa-IN",
    0x0A80: "gu-IN",
    0x0B00: "od-IN",
    0x0B80: "ta-IN",
    0x0C00: "te-IN",
    0x0C80: "kn-IN",
    0x0D00: "ml-IN",
}
_DANDA = "।॥"  # full stops shared by several scripts, so they say nothing about the language
_INDIC = re.compile(r"[\u0900-\u0963\u0966-\u0d7f]")


def normalise(code: str | None) -> str | None:
    """A code from speech recognition as one we can speak, or None if we cannot."""
    code = _ALIASES.get(code or "", code)
    return code if code in NAMES else None


def has_indic(text: str) -> bool:
    return _INDIC.search(text) is not None


def of_text(text: str, default: str) -> str:
    """The language a text is written in. English letters alone keep the default."""
    for ch in text:
        if ch in _DANDA or not has_indic(ch):
            continue
        found = _BLOCKS[ord(ch) & ~0x7F]
        # Marathi and Hindi share a script.
        return default if found == "hi-IN" and default == "mr-IN" else found
    return default
