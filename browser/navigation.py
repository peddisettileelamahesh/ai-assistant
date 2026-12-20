"""Browser navigation, search, multi-tab result opening, page interaction, and screenshot capture."""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote_plus

from browser.browser_manager import BrowserActionResult, BrowserManager
from browser.verification import verify_page_state
from security.risk_checker import RiskChecker


class BrowserNavigator:
    """High-level verified web actions powered by Playwright."""

    def __init__(self, browser_manager: BrowserManager) -> None:
        self.bm = browser_manager

    @staticmethod
    def normalize_url(raw: str) -> str:
        text = raw.strip()
        if not text:
            return ""
        if "://" in text:
            return text
        from core.command_parser import resolve_website_name

        resolved = resolve_website_name(text)
        if resolved:
            return resolved
        # Single plain word like "medium" -> assume https://www.word.com
        if "." not in text and " " not in text and text.isalnum():
            return f"https://www.{text.lower()}.com"
        return f"https://{text}"

    def open_url(self, raw_url: str, preferred_channel: str = "chrome") -> BrowserActionResult:
        url = self.normalize_url(raw_url)
        safe, reason = RiskChecker.is_safe_url(url)
        if not safe:
            return BrowserActionResult(ok=False, summary="Blocked unsafe URL", error_message=reason)

        def _op() -> BrowserActionResult:
            ok, msg = self.bm._ensure_browser_on_actor(preferred_channel=preferred_channel)
            if not ok:
                return BrowserActionResult(ok=False, summary="Browser launch failed", error_message=msg)

            page = self.bm._get_active_page_on_actor()
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
            except Exception as exc:
                return BrowserActionResult(
                    ok=False,
                    summary=f"Failed to load {url}",
                    error_message=str(exc),
                )

            ver = verify_page_state(page)
            if ver.has_captcha:
                return BrowserActionResult(
                    ok=False,
                    summary="CAPTCHA / verification challenge encountered",
                    evidence=ver.evidence,
                    requires_user_action=True,
                    error_message=(
                        "The website displayed a CAPTCHA or anti-bot verification challenge. "
                        "Please complete it manually in the browser window; Cossito never bypasses CAPTCHAs."
                    ),
                )
            if ver.requires_login:
                return BrowserActionResult(
                    ok=True,
                    summary=f"Opened {ver.url} — sign-in required.",
                    evidence=ver.evidence,
                    requires_user_action=True,
                    data={"url": ver.url, "title": ver.title, "requires_login": True},
                )
            if not ver.loaded:
                return BrowserActionResult(
                    ok=False,
                    summary=f"Verification failed for {url}",
                    evidence=ver.evidence,
                    error_message="Page did not verify as loaded.",
                )
            return BrowserActionResult(
                ok=True,
                summary=f"Loaded {ver.title or ver.url}",
                evidence=ver.evidence,
                data={"url": ver.url, "title": ver.title},
            )

        return self.bm.run_on_browser(_op)

    def search_web(
        self,
        query: str,
        *,
        engine: str = "google",
        open_top_n: int = 0,
    ) -> BrowserActionResult:
        q = query.strip()
        if not q:
            return BrowserActionResult(ok=False, summary="Empty search query", error_message="Search query cannot be empty.")

        def _op() -> BrowserActionResult:
            ok, msg = self.bm._ensure_browser_on_actor()
            if not ok:
                return BrowserActionResult(ok=False, summary="Browser launch failed", error_message=msg)

            page = self.bm._get_active_page_on_actor()
            eng = engine.lower().strip()
            if eng == "youtube":
                search_url = f"https://www.youtube.com/results?search_query={quote_plus(q)}"
            elif eng == "duckduckgo":
                search_url = f"https://duckduckgo.com/?q={quote_plus(q)}"
            else:
                search_url = f"https://www.google.com/search?q={quote_plus(q)}"

            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1200)
            except Exception as exc:
                return BrowserActionResult(
                    ok=False,
                    summary=f"Search failed on {eng}",
                    error_message=str(exc),
                )

            ver = verify_page_state(page)
            if ver.has_captcha:
                return BrowserActionResult(
                    ok=False,
                    summary=f"{eng.title()} requested human verification (CAPTCHA)",
                    evidence=ver.evidence,
                    requires_user_action=True,
                    error_message=(
                        f"{eng.title()} displayed a CAPTCHA challenge at {ver.url}. "
                        "Please complete it in the browser window."
                    ),
                )

            if open_top_n <= 0:
                return BrowserActionResult(
                    ok=ver.loaded,
                    summary=f"Searched {eng.title()} for '{q}'.",
                    evidence=ver.evidence,
                    data={"url": ver.url, "title": ver.title},
                    error_message="" if ver.loaded else "Search results page did not load.",
                )

            # Extract top N organic result links
            links = self._extract_result_links_on_actor(page, eng, limit=open_top_n)
            if not links:
                return BrowserActionResult(
                    ok=False,
                    summary=f"Searched {eng.title()} for '{q}', but no clickable result links were found.",
                    evidence=ver.evidence,
                    error_message="No result links extracted (page layout or consent gate may have blocked results).",
                )

            opened_tabs: list[dict[str, str]] = []
            for href in links[:open_top_n]:
                tab = self.bm._context.new_page()
                try:
                    tab.goto(href, wait_until="domcontentloaded", timeout=20000)
                    t_ver = verify_page_state(tab)
                    opened_tabs.append({"url": t_ver.url, "title": t_ver.title, "loaded": str(t_ver.loaded)})
                except Exception as exc:
                    opened_tabs.append({"url": href, "title": f"Error: {exc}", "loaded": "False"})

            loaded_count = sum(1 for t in opened_tabs if t["loaded"] == "True")
            return BrowserActionResult(
                ok=loaded_count > 0,
                summary=f"Searched {eng.title()} for '{q}' and opened {loaded_count}/{len(opened_tabs)} result tab(s).",
                evidence="; ".join(f"{t['title'][:35]} ({t['url']})" for t in opened_tabs),
                data={"query": q, "tabs": opened_tabs},
                error_message="" if loaded_count > 0 else "None of the result tabs finished loading.",
            )

        return self.bm.run_on_browser(_op, timeout=60.0)

    @staticmethod
    def _extract_result_links_on_actor(page, engine: str, limit: int) -> list[str]:
        if engine == "youtube":
            js = """
            () => Array.from(document.querySelectorAll('a#video-title'))
                .map(a => a.href)
                .filter(h => h && h.includes('/watch?v='))
            """
        elif engine == "duckduckgo":
            js = """
            () => Array.from(document.querySelectorAll('a[data-testid="result-title-a"]'))
                .map(a => a.href)
                .filter(h => h && h.startsWith('http'))
            """
        else:
            js = """
            () => Array.from(document.querySelectorAll('#search a h3'))
                .map(h3 => h3.closest('a')?.href)
                .filter(h => h && h.startsWith('http') && !h.includes('google.com/search'))
            """
        try:
            raw = page.evaluate(js) or []
        except Exception:
            return []
        unique: list[str] = []
        for href in raw:
            if href not in unique:
                unique.append(href)
            if len(unique) >= limit:
                break
        return unique

    def scroll_page(self, direction: str = "down", amount: int = 600) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            page = self.bm._get_active_page_on_actor()
            if page is None:
                return BrowserActionResult(ok=False, summary="No active browser page", error_message="Open a page first.")
            delta = abs(amount) if direction != "up" else -abs(amount)
            page.evaluate(f"window.scrollBy(0, {delta})")
            return BrowserActionResult(ok=True, summary=f"Scrolled {direction} by {abs(delta)}px.", evidence=f"URL={page.url}")

        return self.bm.run_on_browser(_op)

    def extract_visible_text(self, max_chars: int = 2000) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            page = self.bm._get_active_page_on_actor()
            if page is None:
                return BrowserActionResult(ok=False, summary="No active browser page", error_message="Open a page first.")
            txt = str(page.evaluate(f"() => (document.body?.innerText || '').slice(0, {int(max_chars)})") or "").strip()
            return BrowserActionResult(
                ok=True,
                summary=f"Extracted {len(txt)} character(s) from {page.title() or page.url}.",
                evidence=f"URL={page.url}",
                data={"text": txt, "url": page.url, "title": page.title()},
            )

        return self.bm.run_on_browser(_op)

    def click_selector(self, selector_or_text: str) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            page = self.bm._get_active_page_on_actor()
            if page is None:
                return BrowserActionResult(ok=False, summary="No active browser page", error_message="Open a page first.")
            try:
                loc = page.locator(selector_or_text).first
                if loc.count() > 0:
                    loc.click(timeout=8000)
                else:
                    page.get_by_text(selector_or_text, exact=False).first.click(timeout=8000)
                return BrowserActionResult(
                    ok=True,
                    summary=f"Clicked '{selector_or_text}'.",
                    evidence=f"Current URL={page.url}",
                )
            except Exception as exc:
                return BrowserActionResult(ok=False, summary=f"Click failed for '{selector_or_text}'", error_message=str(exc))

        return self.bm.run_on_browser(_op)

    def fill_input(self, selector: str, value: str) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            page = self.bm._get_active_page_on_actor()
            if page is None:
                return BrowserActionResult(ok=False, summary="No active browser page", error_message="Open a page first.")
            try:
                loc = page.locator(selector).first
                loc.fill(value, timeout=8000)
                return BrowserActionResult(ok=True, summary=f"Filled field '{selector}'.", evidence=f"URL={page.url}")
            except Exception as exc:
                return BrowserActionResult(ok=False, summary=f"Fill failed for '{selector}'", error_message=str(exc))

        return self.bm.run_on_browser(_op)

    def take_screenshot(self, filename_prefix: str = "browser") -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            page = self.bm._get_active_page_on_actor()
            if page is None:
                return BrowserActionResult(ok=False, summary="No active browser page", error_message="Open a page first.")
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = self.bm.screenshots_dir / f"{filename_prefix}_{ts}.png"
            page.screenshot(path=str(out_path))
            exists = out_path.exists() and out_path.stat().st_size > 0
            return BrowserActionResult(
                ok=exists,
                summary=f"Saved browser screenshot to {out_path.name}." if exists else "Screenshot failed.",
                evidence=str(out_path),
                data={"path": str(out_path)},
                error_message="" if exists else "Screenshot file was not created.",
            )

        return self.bm.run_on_browser(_op)
