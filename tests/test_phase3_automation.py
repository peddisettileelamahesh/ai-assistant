"""Unit and integration tests for Phase 3 command parsing, risk checks, files, and Playwright browser."""

from __future__ import annotations

import functools
import http.server
import socketserver
import threading
from pathlib import Path

import pytest

from browser.browser_manager import BrowserManager
from browser.navigation import BrowserNavigator
from browser.tab_manager import TabManager
from computer.app_controller import AppController
from computer.screen_reader import ScreenReader
from core.command_parser import CommandParser
from core.execution_engine import ExecutionEngine
from core.task_planner import TaskPlanner
from memory.database import DatabaseManager
from security.permission_manager import PermissionManager
from security.risk_checker import RiskChecker, RiskLevel


def test_risk_checker_tiers_and_blocks() -> None:
    assert RiskChecker.classify("browser", "open_url") == RiskLevel.LEVEL_1_LOW
    assert RiskChecker.classify("files", "create_folder") == RiskLevel.LEVEL_2_MODERATE
    assert RiskChecker.classify("files", "delete") == RiskLevel.LEVEL_3_HIGH

    bad_url = RiskChecker.assess("browser", "open_url", {"url": "javascript:alert(1)"})
    assert bad_url.allowed is False

    sys_path = RiskChecker.assess("files", "delete", {"path": r"C:\Windows\System32\drivers"})
    assert sys_path.allowed is False


def test_command_parser_compound_ambiguity_and_conversation() -> None:
    parser = CommandParser(ai_engine=None)

    # Compound Google search + open first 3 results
    cmd1 = parser.parse(
        "Open Chrome, go to Google, search for Java tutorials and open the first 3 results in separate tabs"
    )
    assert cmd1.kind == "actions"
    assert len(cmd1.actions) == 2
    assert (cmd1.actions[0].tool, cmd1.actions[0].action) == ("browser", "launch")
    assert (cmd1.actions[1].tool, cmd1.actions[1].action) == ("browser", "search")
    assert cmd1.actions[1].args["engine"] == "google"
    assert cmd1.actions[1].args["open_top_n"] == 3
    assert "Java tutorials" in cmd1.actions[1].args["query"]

    # Ambiguous command asks clarification instead of guessing
    amb = parser.parse("rename the file")
    assert amb.kind == "clarification"
    assert amb.clarification_question

    # Plain website names resolve cleanly without requiring full URLs
    yt = parser.parse("open youtube")
    assert yt.kind == "actions"
    assert yt.actions[0].tool == "browser"
    assert yt.actions[0].action == "open_url"
    assert yt.actions[0].args["url"] == "https://www.youtube.com"

    li = parser.parse("Go to LinkedIn website")
    assert li.kind == "actions"
    assert li.actions[0].args["url"] == "https://www.linkedin.com"

    so = parser.parse("visit stack overflow")
    assert so.kind == "actions"
    assert so.actions[0].args["url"] == "https://stackoverflow.com"

    assert BrowserNavigator.normalize_url("github") == "https://github.com"
    assert BrowserNavigator.normalize_url("someblog") == "https://www.someblog.com"

    # Normal conversational query stays conversation
    conv = parser.parse("Why is SQL indexing useful for large tables?")
    assert conv.kind == "conversation"


def test_execution_engine_file_verification_and_approval_gate(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "cossito.db")
    pm = PermissionManager(db)
    planner = TaskPlanner(pm)
    bm = BrowserManager(screenshots_dir=tmp_path / "shots", headless=True)
    nav = BrowserNavigator(bm)
    tm = TabManager(bm)
    app_ctrl = AppController(default_base_dir=tmp_path)
    sr = ScreenReader(screenshots_dir=tmp_path / "shots")
    engine = ExecutionEngine(db, bm, nav, tm, app_ctrl, sr)

    parser = CommandParser()
    parsed = parser.parse("Create folder Java Projects")
    assert parsed.kind == "actions"

    # 1. Denied approval cancels Level 2 step without mutating filesystem
    plan_denied = planner.build_plan("Create folder Java Projects", parsed)
    res_denied = engine.execute_plan(plan_denied, approval_callback=lambda _s: False)
    assert res_denied.status == "Cancelled"
    assert not (tmp_path / "Java Projects").exists()

    # 2. Approved execution creates folder, verifies existence, and records evidence in SQLite
    plan_ok = planner.build_plan("Create folder Java Projects", parsed)
    res_ok = engine.execute_plan(plan_ok, approval_callback=lambda _s: True)
    assert res_ok.status == "Completed"
    assert (tmp_path / "Java Projects").is_dir()

    tasks = db.list_tasks()
    assert len(tasks) == 2
    steps = db.get_task_steps(tasks[0].id)
    assert steps[0].status == "Completed"
    assert "Java Projects" in steps[0].verification_evidence

    # 3. Unsupported app fails cleanly without crashing
    bad_app = app_ctrl.open_app("nonexistent_app_xyz")
    assert bad_app.ok is False


def test_playwright_browser_tabs_verification_and_screenshot(tmp_path: Path) -> None:
    # Serve real local HTML pages on an ephemeral localhost port
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        "<html><head><title>Cossito Test Page</title></head><body><h1>Welcome</h1></body></html>",
        encoding="utf-8",
    )
    (site_dir / "login.html").write_text(
        "<html><head><title>Sign In</title></head><body><form><input type='password'/></form></body></html>",
        encoding="utf-8",
    )
    (site_dir / "captcha.html").write_text(
        "<html><head><title>Security Check</title></head><body><p>Please verify you are human (CAPTCHA)</p></body></html>",
        encoding="utf-8",
    )

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site_dir))

    class _QuietServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    server = _QuietServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()

    bm = BrowserManager(screenshots_dir=tmp_path / "shots", headless=True)
    nav = BrowserNavigator(bm)
    tm = TabManager(bm)

    try:
        r_open = nav.open_url(f"http://127.0.0.1:{port}/index.html")
        assert r_open.ok is True
        assert "Cossito Test Page" in r_open.summary

        # Open a duplicate tab and a login tab, then verify tab management + deduplication
        tm.new_tab(f"http://127.0.0.1:{port}/index.html")
        r_login = nav.open_url(f"http://127.0.0.1:{port}/login.html")
        assert r_login.ok is True
        assert r_login.requires_user_action is True  # detected password login form

        tabs_before = tm.list_tabs()
        assert len(tabs_before) == 2  # initial tab navigated to login, plus new_tab duplicate

        # Add one more duplicate tab and verify deduplication removes it
        tm.new_tab(f"http://127.0.0.1:{port}/index.html")
        assert len(tm.list_tabs()) == 3
        dedup = tm.close_duplicate_tabs()
        assert dedup.ok is True
        assert len(tm.list_tabs()) == 2

        # Extract text & take screenshot
        r_shot = nav.take_screenshot("test_page")
        assert r_shot.ok is True
        assert Path(r_shot.evidence).exists()

        # Verify CAPTCHA page is flagged and never bypassed
        r_cap = nav.open_url(f"http://127.0.0.1:{port}/captcha.html")
        assert r_cap.ok is False
        assert r_cap.requires_user_action is True
    finally:
        bm.close_browser()
        bm.shutdown()
        server.shutdown()
        server.server_close()
