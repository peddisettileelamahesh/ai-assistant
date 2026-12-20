"""Thread-safe Playwright browser lifecycle manager using a dedicated actor thread."""

from __future__ import annotations

import queue
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class BrowserActionResult:
    """Structured outcome returned by any browser automation call."""

    ok: bool
    summary: str
    evidence: str = ""
    data: dict[str, Any] | None = None
    requires_user_action: bool = False
    error_message: str = ""


class BrowserManager:
    """Owns a single persistent Playwright worker thread so greenlets never cross threads."""

    def __init__(self, screenshots_dir: Path, headless: bool = False) -> None:
        self.screenshots_dir = Path(screenshots_dir)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.headless = headless

        self._cmd_queue: queue.Queue[tuple[Callable[[], Any], Future[Any]] | None] = queue.Queue()
        self._worker_thread: threading.Thread | None = None
        self._start_lock = threading.Lock()

        # Owned exclusively by the actor thread
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._active_page: Any = None
        self._channel_used: str = ""

    def _ensure_worker(self) -> None:
        with self._start_lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return
            self._worker_thread = threading.Thread(
                target=self._actor_loop,
                name="CossitoPlaywrightActor",
                daemon=True,
            )
            self._worker_thread.start()

    def _actor_loop(self) -> None:
        while True:
            item = self._cmd_queue.get()
            if item is None:
                self._teardown_on_actor()
                break
            fn, fut = item
            if fut.set_running_or_notify_cancel():
                try:
                    res = fn()
                    fut.set_result(res)
                except Exception as exc:
                    fut.set_exception(exc)

    def run_on_browser(self, fn: Callable[[], T], timeout: float = 45.0) -> T:
        """Execute a callable on the dedicated Playwright actor thread."""
        self._ensure_worker()
        fut: Future[T] = Future()
        self._cmd_queue.put((fn, fut))
        return fut.result(timeout=timeout)

    def _ensure_browser_on_actor(self, preferred_channel: str = "chrome") -> tuple[bool, str]:
        if self._browser is not None and self._context is not None:
            try:
                if self._browser.is_connected():
                    return True, f"Browser already running ({self._channel_used})."
            except Exception:
                self._teardown_on_actor()

        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()

        channels_to_try: list[str | None] = []
        if not self.headless:
            if preferred_channel in ("chrome", "msedge"):
                channels_to_try.append(preferred_channel)
            if "chrome" not in channels_to_try:
                channels_to_try.append("chrome")
            if "msedge" not in channels_to_try:
                channels_to_try.append("msedge")
        channels_to_try.append(None)  # Bundled Playwright Chromium fallback

        last_err = ""
        for ch in channels_to_try:
            try:
                launch_kwargs: dict[str, Any] = {"headless": self.headless}
                if ch is not None:
                    launch_kwargs["channel"] = ch
                self._browser = self._playwright.chromium.launch(**launch_kwargs)
                self._context = self._browser.new_context(viewport={"width": 1320, "height": 840})
                self._active_page = self._context.new_page()
                self._channel_used = ch or "chromium"
                return True, f"Launched {self._channel_used} browser."
            except Exception as exc:
                last_err = str(exc)

        self._teardown_on_actor()
        return False, f"Could not launch browser: {last_err}"

    def _get_active_page_on_actor(self) -> Any:
        if self._context is None:
            return None
        pages = [p for p in self._context.pages if not p.is_closed()]
        if not pages:
            self._active_page = self._context.new_page()
            return self._active_page
        if self._active_page is None or self._active_page.is_closed():
            self._active_page = pages[-1]
        return self._active_page

    def _teardown_on_actor(self) -> None:
        for obj_name in ("_context", "_browser", "_playwright"):
            obj = getattr(self, obj_name, None)
            if obj is not None:
                try:
                    if obj_name == "_playwright":
                        obj.stop()
                    else:
                        obj.close()
                except Exception:
                    pass
                setattr(self, obj_name, None)
        self._active_page = None
        self._channel_used = ""

    def launch(self, preferred_channel: str = "chrome") -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            ok, msg = self._ensure_browser_on_actor(preferred_channel=preferred_channel)
            if not ok:
                return BrowserActionResult(ok=False, summary="Browser launch failed", error_message=msg)
            return BrowserActionResult(
                ok=True,
                summary=msg,
                evidence=f"Browser connected={self._browser.is_connected()}, channel={self._channel_used}",
                data={"channel": self._channel_used},
            )

        return self.run_on_browser(_op)

    def is_running(self) -> bool:
        if self._worker_thread is None or not self._worker_thread.is_alive():
            return False

        def _check() -> bool:
            return bool(self._browser is not None and self._browser.is_connected())

        try:
            return self.run_on_browser(_check, timeout=5.0)
        except Exception:
            return False

    def close_browser(self) -> BrowserActionResult:
        if self._worker_thread is None or not self._worker_thread.is_alive():
            return BrowserActionResult(ok=True, summary="Browser is not running.")

        def _op() -> BrowserActionResult:
            self._teardown_on_actor()
            return BrowserActionResult(ok=True, summary="Browser closed.", evidence="All contexts closed")

        return self.run_on_browser(_op, timeout=15.0)

    def shutdown(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._cmd_queue.put(None)
            self._worker_thread.join(timeout=5.0)
