"""English and Telugu language utilities for COSSITO AI."""

from __future__ import annotations

import re

TELUGU_SCRIPT_RE = re.compile(r"[\u0C00-\u0C7F]")

# Common Romanized Telugu (Tenglish) words to assist auto-detection when typed in Latin script
ROMAN_TELUGU_MARKERS = {
    "namaskaram",
    "ela",
    "unnaru",
    "unnavu",
    "unnava",
    "cheppu",
    "cheppandi",
    "ledu",
    "avunu",
    "kadhu",
    "kadu",
    "enti",
    "emiti",
    "ekkada",
    "eppudu",
    "enduku",
    "bagunnara",
    "bagunnanu",
    "manchidi",
    "chala",
    "dhanyavadalu",
    "telugu",
    "sahayam",
    "cheyandi",
    "cheyi",
    "teruvu",
    "pampu",
}

LANGUAGE_LABELS = {
    "auto": "Auto (English & Telugu)",
    "en": "English",
    "te": "Telugu (తెలుగు)",
}


class LanguageManager:
    """Handles language detection, UI greetings, and prompt instructions."""

    @staticmethod
    def detect_language(text: str) -> str:
        """Detect whether input text is Telugu ('te') or English ('en')."""
        if not text:
            return "en"
        if TELUGU_SCRIPT_RE.search(text):
            return "te"

        words = set(re.findall(r"[a-zA-Z]+", text.lower()))
        if len(words & ROMAN_TELUGU_MARKERS) >= 2 or (
            len(words) <= 4 and len(words & ROMAN_TELUGU_MARKERS) >= 1
        ):
            return "te"
        return "en"

    @classmethod
    def resolve_response_language(cls, preference: str, user_text: str) -> str:
        """Determine target response language code ('en' or 'te')."""
        if preference in ("en", "te"):
            return preference
        return cls.detect_language(user_text)

    @classmethod
    def build_language_instruction(cls, preference: str, user_text: str) -> str:
        """Build clear system instruction telling the model how to respond linguistically."""
        if preference == "te":
            return (
                "Respond naturally in Telugu (తెలుగు). Use clear, friendly Telugu script, "
                "keeping technical terms (like Python, API, SQL, Chrome) in clear English where natural."
            )
        if preference == "en":
            return "Respond in clear, natural English."

        detected = cls.detect_language(user_text)
        if detected == "te":
            return (
                "The user is communicating in Telugu (or Tenglish). Respond naturally in friendly "
                "Telugu (matching Telugu script if they used Telugu script, or clear accessible Telugu/Tenglish "
                "if they typed in Romanized Telugu), keeping technical terms clear."
            )
        return (
            "Respond in clear, natural English. You are fluent in both English and Telugu and "
            "switch seamlessly if the user writes in Telugu."
        )

    @staticmethod
    def get_greeting(language: str, hour: int, user_name: str = "Friend") -> tuple[str, str]:
        """Return (primary_greeting, subtitle) appropriate for time of day and language."""
        name = user_name.strip() or "Friend"
        if 5 <= hour < 12:
            en_greet = f"Good morning, {name}"
            te_greet = f"శుభోదయం, {name}"
        elif 12 <= hour < 17:
            en_greet = f"Good afternoon, {name}"
            te_greet = f"శుభ మధ్యాహ్నం, {name}"
        elif 17 <= hour < 22:
            en_greet = f"Good evening, {name}"
            te_greet = f"శుభ సాయంత్రం, {name}"
        else:
            en_greet = f"Welcome back, {name}"
            te_greet = f"స్వాగతం, {name}"

        if language == "te":
            return te_greet, "నేను కోసిటో (COSSITO AI) — మీ వ్యక్తిగత AI సహాయకుడిని. ఈ రోజు మీకు ఎలా సహాయం చేయగలను?"
        if language == "auto":
            return en_greet, "I'm Cossito, your personal AI companion in English & తెలుగు. Ready when you are."
        return en_greet, "I'm Cossito, your personal AI companion. What would you like to work on today?"
