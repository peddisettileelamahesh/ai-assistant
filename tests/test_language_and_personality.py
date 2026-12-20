"""Tests for English/Telugu detection and personality prompt building."""

from __future__ import annotations

from config.settings import AppConfig
from core.personality import (
    PERSONALITY_MODES,
    build_system_prompt,
    detect_quick_command,
)
from language.language_manager import LanguageManager


def test_telugu_script_and_roman_detection() -> None:
    assert LanguageManager.detect_language("Hello, how are you?") == "en"
    assert LanguageManager.detect_language("నమస్కారం కోసిటో, ఎలా ఉన్నారు?") == "te"
    assert LanguageManager.detect_language("Namaskaram ela unnaru") == "te"


def test_greeting_by_language_and_hour() -> None:
    en_g, _ = LanguageManager.get_greeting("en", 9, "Kiran")
    assert "Good morning, Kiran" == en_g

    te_g, te_sub = LanguageManager.get_greeting("te", 19, "Kiran")
    assert "శుభ సాయంత్రం, Kiran" == te_g
    assert "కోసిటో" in te_sub


def test_build_system_prompt_contains_mode_and_honesty_rules() -> None:
    for mode_key, mode in PERSONALITY_MODES.items():
        prompt = build_system_prompt(mode_key, "auto", "నమస్కారం")
        assert mode.label in prompt
        assert "Telugu" in prompt
        assert "never pretend to be human" in prompt.lower()


def test_default_profile_is_personalized_for_leela() -> None:
    assert AppConfig().user_name == "Leela"
    prompt = build_system_prompt("friend", "auto", "Hi Cossito!")
    assert "P. Leelamahesh" in prompt
    assert "he/him" in prompt
    assert "Vishnu Institute of Technology" in prompt
    assert "AI&DS" in prompt
    assert "Java" in prompt and "Python" in prompt
    assert "not a scripted chatbot" in prompt.lower()

    custom_prompt = build_system_prompt("friend", "en", "Hello", user_name="Guest")
    assert "Name: Guest" in custom_prompt
    assert "P. Leelamahesh" not in custom_prompt


def test_quick_command_detection_and_prompt_directives() -> None:
    assert detect_quick_command("/explain recursion") == ("explain", "recursion")
    assert detect_quick_command("/assignment palindrome in Java") == (
        "assignment",
        "palindrome in Java",
    )
    assert detect_quick_command("/verify") == ("verify", "")
    assert detect_quick_command("verify") == ("verify", "")
    assert detect_quick_command("short") == ("short", "")
    assert detect_quick_command("explain arrays") == ("explain", "arrays")
    assert detect_quick_command("assignment is due tomorrow") is None
    assert detect_quick_command("plan my weekend gently") is None

    prompt = build_system_prompt("learning", "auto", "/assignment factorial in Java")
    assert "Quick Command '/assignment' active" in prompt
    assert "7 College Coding Assignment steps" in prompt
