"""Application configuration and persistent user settings for COSSITO AI."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

APP_NAME = "COSSITO AI"
APP_VERSION = "0.1.0-phase1"

AVAILABLE_PROVIDERS = [
    ("openai", "OpenAI"),
    ("gemini", "Google Gemini"),
]

AVAILABLE_MODELS = [
    "gpt-4.1-mini",
    "gpt-4.1",
    "gpt-4o-mini",
    "gpt-4o",
    "o4-mini",
]

GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
]

VALID_PROVIDERS = ("openai", "gemini")
VALID_LANGUAGES = ("auto", "en", "te")
VALID_MODES = ("friend", "professional", "learning", "execution", "research", "focus")
VALID_THEMES = ("dark_navy", "charcoal_slate")
VALID_WHISPER_MODELS = ("tiny", "base", "small", "medium")


@dataclass
class AppConfig:
    """Strongly typed non-secret application settings."""

    ai_provider: str = "openai"
    ai_model: str = "gpt-4.1-mini"
    gemini_model: str = "gemini-2.5-flash"
    language: str = "auto"
    personality_mode: str = "friend"
    theme: str = "dark_navy"
    memory_enabled: bool = True
    privacy_mode: bool = False
    notifications_enabled: bool = True
    voice_speed: float = 1.0
    voice_name: str = "en-US-AriaNeural"
    voice_name_en: str = "en-US-AriaNeural"
    voice_name_te: str = "te-IN-ShrutiNeural"
    whisper_model: str = "small"
    wake_word_enabled: bool = False
    wake_word_mode: str = "phrase"  # "phrase" ("Hey Cossito") | "openwakeword"
    wake_word_model: str = "hey_jarvis"
    continuous_voice_mode: bool = False
    auto_tts_reply: bool = True
    noise_threshold: float = 0.015
    # Phase 4: Granular Security & Privacy Controls
    browser_automation_enabled: bool = True
    desktop_control_enabled: bool = True
    file_management_enabled: bool = True
    auto_approve_low_risk: bool = True
    block_external_doc_uploads: bool = True
    blocked_domains: list[str] = field(default_factory=list)
    allowed_file_roots: list[str] = field(default_factory=list)
    user_name: str = "Leela"
    data_dir: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def normalized(self) -> "AppConfig":
        """Clamp/validate configuration values into safe defaults."""
        if self.ai_provider not in VALID_PROVIDERS:
            self.ai_provider = "openai"
        if not self.gemini_model.strip():
            self.gemini_model = "gemini-2.5-flash"
        if self.language not in VALID_LANGUAGES:
            self.language = "auto"
        if self.personality_mode not in VALID_MODES:
            self.personality_mode = "friend"
        if self.theme not in VALID_THEMES:
            self.theme = "dark_navy"
        if not self.ai_model.strip():
            self.ai_model = "gpt-4.1-mini"
        if self.whisper_model not in VALID_WHISPER_MODELS:
            self.whisper_model = "small"
        if self.wake_word_mode not in ("phrase", "openwakeword"):
            self.wake_word_mode = "phrase"
        self.voice_speed = max(0.5, min(2.0, float(self.voice_speed)))
        self.noise_threshold = max(0.002, min(0.25, float(self.noise_threshold)))
        if not isinstance(self.blocked_domains, list):
            self.blocked_domains = []
        self.blocked_domains = [str(d).strip().lower() for d in self.blocked_domains if str(d).strip()]
        if not isinstance(self.allowed_file_roots, list):
            self.allowed_file_roots = []
        self.allowed_file_roots = [str(p).strip() for p in self.allowed_file_roots if str(p).strip()]
        return self


class ConfigManager:
    """Loads, validates, and persists non-secret user settings."""

    def __init__(self, project_root: Path | None = None, config_path: Path | None = None) -> None:
        self.project_root = project_root or Path(__file__).resolve().parent.parent
        load_dotenv(self.project_root / ".env", override=False)

        env_data_dir = os.getenv("COSSITO_DATA_DIR", "").strip()
        self.data_dir = Path(env_data_dir) if env_data_dir else (self.project_root / "data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir = self.project_root / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        self.config_path = config_path or (self.data_dir / "settings.json")
        self.config = self.load()

    def load(self) -> AppConfig:
        """Load settings from JSON with environment fallbacks."""
        cfg = AppConfig(data_dir=str(self.data_dir))
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in (
                        "ai_provider",
                        "ai_model",
                        "gemini_model",
                        "language",
                        "personality_mode",
                        "theme",
                        "memory_enabled",
                        "privacy_mode",
                        "notifications_enabled",
                        "voice_speed",
                        "voice_name",
                        "voice_name_en",
                        "voice_name_te",
                        "whisper_model",
                        "wake_word_enabled",
                        "wake_word_mode",
                        "wake_word_model",
                        "continuous_voice_mode",
                        "auto_tts_reply",
                        "noise_threshold",
                        "browser_automation_enabled",
                        "desktop_control_enabled",
                        "file_management_enabled",
                        "auto_approve_low_risk",
                        "block_external_doc_uploads",
                        "blocked_domains",
                        "allowed_file_roots",
                        "user_name",
                    ):
                        if key in raw:
                            setattr(cfg, key, raw[key])
                    if isinstance(raw.get("extra"), dict):
                        cfg.extra = raw["extra"]
            except (OSError, json.JSONDecodeError):
                # Fall back cleanly to defaults if settings file is corrupted
                pass

        # Environment variables act as defaults when not yet overridden or explicitly provided
        if not self.config_path.exists():
            if os.getenv("COSSITO_MODEL"):
                cfg.ai_model = os.getenv("COSSITO_MODEL", cfg.ai_model)
            if os.getenv("COSSITO_LANGUAGE"):
                cfg.language = os.getenv("COSSITO_LANGUAGE", cfg.language)
            if os.getenv("COSSITO_MODE"):
                cfg.personality_mode = os.getenv("COSSITO_MODE", cfg.personality_mode)

        cfg.data_dir = str(self.data_dir)
        return cfg.normalized()

    def save(self, config: AppConfig | None = None) -> AppConfig:
        """Persist current settings to disk (never stores secrets)."""
        if config is not None:
            self.config = config
        self.config.data_dir = str(self.data_dir)
        self.config.normalized()
        payload = asdict(self.config)
        # Never persist secrets even if accidentally placed in extra
        payload.get("extra", {}).pop("openai_api_key", None)
        payload.get("extra", {}).pop("gemini_api_key", None)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return self.config

    def update(self, **kwargs: Any) -> AppConfig:
        """Update specific fields on the config and save immediately."""
        for key, value in kwargs.items():
            if hasattr(self.config, key) and key != "data_dir":
                setattr(self.config, key, value)
        return self.save()
