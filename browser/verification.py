"""Browser page verification, login wall detection, and CAPTCHA recognition."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

CAPTCHA_INDICATORS = (
    "recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "captcha",
    "verify you are human",
    "i am not a robot",
    "unusual traffic",
)

LOGIN_INDICATORS = (
    "sign in",
    "log in",
    "login",
    "signin",
    "create an account",
)


@dataclass(frozen=True)
class PageVerification:
    """Verified state of a Playwright page."""

    loaded: bool
    url: str
    title: str
    requires_login: bool
    has_captcha: bool
    evidence: str


def verify_page_state(page: Any, expected_host_substr: str = "") -> PageVerification:
    """Inspect real DOM/URL/title state of a Playwright page without bypassing any gates."""
    try:
        url = str(page.url or "")
        title = str(page.title() or "").strip()
    except Exception as exc:
        return PageVerification(
            loaded=False,
            url="",
            title="",
            requires_login=False,
            has_captcha=False,
            evidence=f"Failed to read page metadata: {exc}",
        )

    if not url or url == "about:blank":
        return PageVerification(
            loaded=False,
            url=url,
            title=title,
            requires_login=False,
            has_captcha=False,
            evidence="Page remained at about:blank.",
        )

    body_sample = ""
    has_password_input = False
    has_captcha_frame = False
    try:
        body_sample = str(page.evaluate("() => (document.body?.innerText || '').slice(0, 2500)") or "")
        has_password_input = bool(page.locator("input[type='password']").count() > 0)
        has_captcha_frame = bool(
            page.locator(
                "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile']"
            ).count()
            > 0
        )
    except Exception:
        pass

    lower_blob = f"{title}\n{body_sample}\n{url}".lower()
    has_captcha = has_captcha_frame or any(ind in lower_blob for ind in CAPTCHA_INDICATORS)
    requires_login = has_password_input or (
        ("accounts.google.com" in url.lower() or "linkedin.com/login" in url.lower() or "/login" in url.lower())
        and any(ind in lower_blob for ind in LOGIN_INDICATORS)
    )

    host_ok = True
    if expected_host_substr:
        host_ok = expected_host_substr.lower() in url.lower()

    loaded = bool(url.startswith("http") and host_ok and "err_" not in title.lower())
    evidence_parts = [f"URL={url}", f"Title='{title or '(untitled)'}'"]
    if has_captcha:
        evidence_parts.append("CAPTCHA/anti-bot challenge detected")
    if requires_login:
        evidence_parts.append("Authentication/sign-in required")

    return PageVerification(
        loaded=loaded,
        url=url,
        title=title,
        requires_login=requires_login,
        has_captcha=has_captcha,
        evidence=" | ".join(evidence_parts),
    )
