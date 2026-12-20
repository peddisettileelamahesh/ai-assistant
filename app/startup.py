"""Dependency initialization and service container for COSSITO AI."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from browser.browser_manager import BrowserManager
from browser.navigation import BrowserNavigator
from browser.tab_manager import TabManager
from computer.app_controller import AppController
from computer.screen_reader import ScreenReader
from config.settings import ConfigManager
from core.ai_engine import AIEngine
from core.command_parser import CommandParser
from core.execution_engine import ExecutionEngine
from core.orchestrator import Orchestrator
from core.task_planner import TaskPlanner
from memory.database import DatabaseManager
from security.permission_manager import PermissionManager
from security.privacy_manager import PrivacyManager
from security.secret_manager import SecretManager
from system.system_monitor import SystemMonitor
from voice.voice_manager import VoiceManager


@dataclass
class AppContext:
    """Central service container shared across the desktop application."""

    config_manager: ConfigManager
    secret_manager: SecretManager
    permission_manager: PermissionManager
    privacy_manager: PrivacyManager
    db: DatabaseManager
    ai_engine: AIEngine
    browser_manager: BrowserManager
    browser_nav: BrowserNavigator
    tab_manager: TabManager
    app_controller: AppController
    screen_reader: ScreenReader
    command_parser: CommandParser
    task_planner: TaskPlanner
    execution_engine: ExecutionEngine
    orchestrator: Orchestrator
    system_monitor: SystemMonitor
    voice_manager: VoiceManager


def _configure_logging(logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "cossito.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    # Prevent HTTP client libraries from logging Authorization headers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)


def build_app_context(project_root: Path | None = None) -> AppContext:
    """Initialize configuration, database, secret storage, AI engine, and orchestrator."""
    config_manager = ConfigManager(project_root=project_root)
    _configure_logging(config_manager.logs_dir)

    secret_manager = SecretManager()
    db = DatabaseManager(config_manager.data_dir / "cossito.db")
    permission_manager = PermissionManager(db=db, config_manager=config_manager)
    privacy_manager = PrivacyManager(
        config_manager=config_manager,
        db=db,
        secret_manager=secret_manager,
    )
    ai_engine = AIEngine(secret_manager=secret_manager)

    screenshots_dir = config_manager.data_dir / "screenshots"
    browser_manager = BrowserManager(screenshots_dir=screenshots_dir, headless=False)
    browser_nav = BrowserNavigator(browser_manager)
    tab_manager = TabManager(browser_manager)
    app_controller = AppController()
    screen_reader = ScreenReader(screenshots_dir=screenshots_dir)

    command_parser = CommandParser(ai_engine=ai_engine)
    task_planner = TaskPlanner(permission_manager=permission_manager)
    execution_engine = ExecutionEngine(
        db=db,
        browser_manager=browser_manager,
        browser_nav=browser_nav,
        tab_manager=tab_manager,
        app_controller=app_controller,
        screen_reader=screen_reader,
    )

    orchestrator = Orchestrator(
        config_manager=config_manager,
        db=db,
        ai_engine=ai_engine,
        command_parser=command_parser,
        task_planner=task_planner,
        execution_engine=execution_engine,
    )
    system_monitor = SystemMonitor()
    voice_manager = VoiceManager(
        config_manager=config_manager,
        db=db,
        orchestrator=orchestrator,
    )

    db.log_activity(
        category="System",
        action="Application initialized",
        status="completed",
        details=f"Model: {config_manager.config.ai_model}, Mode: {config_manager.config.personality_mode}",
    )

    return AppContext(
        config_manager=config_manager,
        secret_manager=secret_manager,
        permission_manager=permission_manager,
        privacy_manager=privacy_manager,
        db=db,
        ai_engine=ai_engine,
        browser_manager=browser_manager,
        browser_nav=browser_nav,
        tab_manager=tab_manager,
        app_controller=app_controller,
        screen_reader=screen_reader,
        command_parser=command_parser,
        task_planner=task_planner,
        execution_engine=execution_engine,
        orchestrator=orchestrator,
        system_monitor=system_monitor,
        voice_manager=voice_manager,
    )
