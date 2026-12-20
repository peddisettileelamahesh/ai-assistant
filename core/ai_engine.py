"""OpenAI Responses API & Google Gemini (OpenAI-compatible) engine with streaming and cancellation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)

from security.secret_manager import SecretManager

GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


@dataclass(frozen=True)
class ChatTurn:
    """Minimal turn structure passed into the AI engine."""

    role: str
    content: str


@dataclass(frozen=True)
class AIResult:
    """Outcome of a single AI generation request."""

    ok: bool
    text: str
    model: str
    cancelled: bool = False
    error_code: str = ""
    error_message: str = ""


class AIEngine:
    """Wraps OpenAI Responses API and Google Gemini Chat Completions with clean diagnostics."""

    def __init__(
        self,
        secret_manager: SecretManager,
        client_factory: Callable[..., OpenAI] | None = None,
        timeout_seconds: float = 45.0,
    ) -> None:
        self._secret_manager = secret_manager
        self._timeout_seconds = timeout_seconds
        self._custom_client_factory = client_factory

    def _create_client(self, api_key: str, base_url: str | None = None) -> OpenAI:
        if self._custom_client_factory is not None:
            return self._custom_client_factory(api_key)
        kwargs: dict[str, object] = {
            "api_key": api_key,
            "timeout": self._timeout_seconds,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return OpenAI(**kwargs)  # type: ignore[arg-type]

    def _build_client(self, provider: str = "openai") -> tuple[OpenAI | None, AIResult | None]:
        if provider == "gemini":
            api_key = self._secret_manager.get_gemini_api_key()
            if not api_key:
                return None, AIResult(
                    ok=False,
                    text="",
                    model="",
                    error_code="missing_api_key",
                    error_message=(
                        "Google Gemini API key is not configured. Open Settings (or the Local Companion API Key panel) "
                        "to save your Gemini key in Windows Credential Manager, or set GEMINI_API_KEY in .env."
                    ),
                )
            return self._create_client(api_key, base_url=GEMINI_OPENAI_BASE_URL), None

        api_key = self._secret_manager.get_openai_api_key()
        if not api_key:
            return None, AIResult(
                ok=False,
                text="",
                model="",
                error_code="missing_api_key",
                error_message=(
                    "OpenAI API key is not configured. Open Settings -> AI & Security to save your "
                    "API key in Windows Credential Manager, or set OPENAI_API_KEY in .env."
                ),
            )
        return self._create_client(api_key), None

    def generate_response(
        self,
        *,
        model: str,
        instructions: str,
        history: Iterable[ChatTurn],
        provider: str = "openai",
        on_delta: Callable[[str], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> AIResult:
        """Stream a response via OpenAI Responses API or Google Gemini."""
        client, err = self._build_client(provider=provider)
        if err is not None:
            return err
        assert client is not None

        input_items = [
            {"role": turn.role, "content": turn.content}
            for turn in history
            if turn.role in ("user", "assistant") and turn.content.strip()
        ]
        if not input_items:
            return AIResult(
                ok=False,
                text="",
                model=model,
                error_code="empty_input",
                error_message="Cannot send an empty message.",
            )

        collected: list[str] = []
        cancelled = False
        label = "Google Gemini" if provider == "gemini" else "OpenAI"

        try:
            if provider == "gemini":
                messages = [{"role": "system", "content": instructions}, *input_items]
                stream = client.chat.completions.create(
                    model=model,
                    messages=messages,  # type: ignore[arg-type]
                    stream=True,
                )
                for chunk in stream:
                    if should_cancel and should_cancel():
                        cancelled = True
                        close_fn = getattr(stream, "close", None)
                        if callable(close_fn):
                            close_fn()
                        break
                    choices = getattr(chunk, "choices", None) or []
                    if choices:
                        delta_obj = getattr(choices[0], "delta", None)
                        delta_text = getattr(delta_obj, "content", None) or ""
                        if delta_text:
                            collected.append(delta_text)
                            if on_delta:
                                on_delta(delta_text)
            else:
                stream = client.responses.create(
                    model=model,
                    instructions=instructions,
                    input=input_items,
                    stream=True,
                )
                for event in stream:
                    if should_cancel and should_cancel():
                        cancelled = True
                        close_fn = getattr(stream, "close", None)
                        if callable(close_fn):
                            close_fn()
                        break

                    event_type = getattr(event, "type", "")
                    if event_type == "response.output_text.delta":
                        delta = getattr(event, "delta", "")
                        if delta:
                            collected.append(delta)
                            if on_delta:
                                on_delta(delta)
                    elif event_type == "error":
                        err_obj = getattr(event, "error", None)
                        msg = getattr(err_obj, "message", None) or "OpenAI stream reported an error."
                        return AIResult(
                            ok=False,
                            text="".join(collected),
                            model=model,
                            error_code="stream_error",
                            error_message=str(msg),
                        )

            final_text = "".join(collected).strip()
            if cancelled:
                return AIResult(
                    ok=True,
                    text=final_text,
                    model=model,
                    cancelled=True,
                )

            if not final_text:
                return AIResult(
                    ok=False,
                    text="",
                    model=model,
                    error_code="empty_response",
                    error_message="The model returned an empty response.",
                )

            return AIResult(ok=True, text=final_text, model=model, cancelled=False)

        except AuthenticationError:
            return AIResult(
                ok=False,
                text="".join(collected),
                model=model,
                error_code="auth_error",
                error_message=(
                    f"Authentication failed: your {label} API key appears invalid or revoked. "
                    "Please update it in Settings."
                ),
            )
        except RateLimitError:
            return AIResult(
                ok=False,
                text="".join(collected),
                model=model,
                error_code="rate_limit",
                error_message=f"{label} rate limit or quota exceeded. Please wait a moment or check your quota.",
            )
        except APITimeoutError:
            return AIResult(
                ok=False,
                text="".join(collected),
                model=model,
                error_code="timeout",
                error_message=f"The request to {label} timed out. Please check your connection and try again.",
            )
        except APIConnectionError:
            return AIResult(
                ok=False,
                text="".join(collected),
                model=model,
                error_code="connection_error",
                error_message=f"Could not connect to {label}. Please verify your internet connection.",
            )
        except APIError as exc:
            return AIResult(
                ok=False,
                text="".join(collected),
                model=model,
                error_code="api_error",
                error_message=f"{label} API error: {exc}",
            )
        except Exception as exc:
            return AIResult(
                ok=False,
                text="".join(collected),
                model=model,
                error_code="unexpected_error",
                error_message=f"Unexpected error while generating response: {exc}",
            )

    def test_connection(self, model: str, provider: str = "openai") -> tuple[bool, str]:
        """Run a minimal real API call to verify key and model access."""
        client, err = self._build_client(provider=provider)
        if err is not None:
            return False, err.error_message
        assert client is not None
        label = "Google Gemini" if provider == "gemini" else "OpenAI"

        try:
            if provider == "gemini":
                response = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": "Reply with only: OK"}],
                    max_tokens=16,
                )
                choices = getattr(response, "choices", None) or []
                output_text = ""
                if choices:
                    msg_obj = getattr(choices[0], "message", None)
                    output_text = (getattr(msg_obj, "content", None) or "").strip()
                return True, f"Connected successfully to {label} ({model}) (response: {output_text or 'OK'})."

            response = client.responses.create(
                model=model,
                input="Reply with only: OK",
                max_output_tokens=16,
            )
            output_text = getattr(response, "output_text", "") or ""
            return True, f"Connected successfully to {model} (response: {output_text.strip() or 'OK'})."
        except AuthenticationError:
            return False, f"Authentication failed: API key was rejected by {label}."
        except RateLimitError:
            return False, f"{label} API key authenticated, but rate limit or quota was exceeded."
        except APITimeoutError:
            return False, f"{label} connection test timed out."
        except APIConnectionError:
            return False, f"Network error: unable to reach {label} API."
        except APIError as exc:
            return False, f"{label} API error for model '{model}': {exc}"
        except Exception as exc:
            return False, f"{label} connection test failed: {exc}"
