"""Select the Windows UI language and translate application-owned text."""

import ctypes

from .english import ENGLISH

TITLE = "Pet Converter from Codex to Antigravity"
LANGUAGE_LABELS = {"en": "English", "ja": "日本語"}
_language = "en"


def set_language(preference: str = "") -> str:
    global _language
    if preference in LANGUAGE_LABELS:
        _language = preference
    else:
        language_id = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        _language = "ja" if language_id == 0x11 else "en"
    return _language


def tr(message: str, *values) -> str:
    text = ENGLISH.get(message, message) if _language == "en" else message
    return text.format(*values) if values else text
