"""Desktop screenshot capture and screen verification helper."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from computer.window_manager import DesktopActionResult


class ScreenReader:
    """Captures desktop screenshots into an isolated data directory with verification."""

    def __init__(self, screenshots_dir: Path) -> None:
        self.screenshots_dir = Path(screenshots_dir)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)

    def capture_desktop(self, prefix: str = "desktop") -> DesktopActionResult:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = self.screenshots_dir / f"{prefix}_{ts}.png"
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=True)
            img.save(str(out_path), format="PNG")
            exists = out_path.exists() and out_path.stat().st_size > 0
            return DesktopActionResult(
                ok=exists,
                summary=f"Captured desktop screenshot ({img.width}x{img.height})." if exists else "Screenshot save failed.",
                evidence=str(out_path),
                data={"path": str(out_path), "width": img.width, "height": img.height},
                error_message="" if exists else "Saved screenshot file is missing or empty.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Desktop screenshot failed", error_message=str(exc))
