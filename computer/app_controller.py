"""Allowlisted Windows application launcher and verified file/folder controller."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import psutil

from computer.window_manager import DesktopActionResult, WindowManager
from security.risk_checker import RiskChecker

# Allowlisted Windows applications (never arbitrary shell commands)
APP_ALIASES: dict[str, tuple[str, list[str], str]] = {
    "notepad": ("Notepad", ["notepad.exe"], "notepad"),
    "calculator": ("Calculator", ["calc.exe"], "calculator"),
    "calc": ("Calculator", ["calc.exe"], "calculator"),
    "explorer": ("File Explorer", ["explorer.exe"], "explorer"),
    "file explorer": ("File Explorer", ["explorer.exe"], "explorer"),
    "paint": ("Paint", ["mspaint.exe"], "paint"),
    "mspaint": ("Paint", ["mspaint.exe"], "paint"),
    "chrome": ("Google Chrome", ["chrome.exe"], "chrome"),
    "google chrome": ("Google Chrome", ["chrome.exe"], "chrome"),
    "edge": ("Microsoft Edge", ["msedge.exe"], "edge"),
    "msedge": ("Microsoft Edge", ["msedge.exe"], "edge"),
    "vscode": ("Visual Studio Code", ["code.cmd"], "visual studio code"),
    "vs code": ("Visual Studio Code", ["code.cmd"], "visual studio code"),
}


class AppController:
    """Safely opens allowlisted Windows apps and manages verified file/folder operations."""

    def __init__(self, default_base_dir: Path | None = None) -> None:
        self.default_base_dir = default_base_dir or (Path.home() / "Documents")

    @staticmethod
    def _resolve_executable(candidates: list[str]) -> str | None:
        for exe in candidates:
            found = shutil.which(exe)
            if found:
                return found
        # Common Windows browser locations not always on PATH
        extra_paths = {
            "chrome.exe": [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ],
            "msedge.exe": [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ],
        }
        for exe in candidates:
            for candidate_path in extra_paths.get(exe.lower(), []):
                if Path(candidate_path).exists():
                    return candidate_path
        return None

    def open_app(self, app_name: str) -> DesktopActionResult:
        key = app_name.strip().lower()
        if key not in APP_ALIASES:
            supported = ", ".join(sorted({"Notepad", "Calculator", "File Explorer", "Paint", "Chrome", "Edge", "VS Code"}))
            return DesktopActionResult(
                ok=False,
                summary=f"Unsupported application '{app_name}'.",
                error_message=f"For security, only allowlisted apps can be launched ({supported}).",
            )

        display_name, candidates, win_hint = APP_ALIASES[key]
        exe_path = self._resolve_executable(candidates)
        if not exe_path:
            return DesktopActionResult(
                ok=False,
                summary=f"{display_name} executable not found.",
                error_message=f"Could not locate {candidates[0]} on this system.",
            )

        try:
            proc = subprocess.Popen([exe_path], shell=False)
            time.sleep(0.9)
            pid_alive = psutil.pid_exists(proc.pid)
            matching_windows = WindowManager.find_windows(win_hint)
            verified = pid_alive or len(matching_windows) > 0
            evidence = f"Executable={exe_path}, PID={proc.pid} (alive={pid_alive}), Windows={len(matching_windows)}"
            return DesktopActionResult(
                ok=verified,
                summary=f"Opened {display_name}." if verified else f"Launched {display_name}, but could not verify active process/window.",
                evidence=evidence,
                data={"pid": proc.pid, "executable": exe_path},
                error_message="" if verified else "Process exited immediately without creating a window.",
            )
        except Exception as exc:
            return DesktopActionResult(
                ok=False,
                summary=f"Failed to open {display_name}",
                error_message=str(exc),
            )

    def resolve_path(self, raw_path: str, base_dir: Path | None = None) -> Path:
        p = Path(raw_path.strip()).expanduser()
        if p.is_absolute():
            return p
        return (base_dir or self.default_base_dir) / p

    def open_folder(self, raw_path: str) -> DesktopActionResult:
        target = self.resolve_path(raw_path)
        if not target.exists() or not target.is_dir():
            return DesktopActionResult(
                ok=False,
                summary=f"Folder not found: {target}",
                error_message="Directory does not exist.",
            )
        try:
            os.startfile(str(target))  # noqa: S606
            return DesktopActionResult(
                ok=True,
                summary=f"Opened folder '{target.name}'.",
                evidence=f"Exists={target.exists()}, Path={target}",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Failed to open folder", error_message=str(exc))

    def create_folder(self, raw_path: str, base_dir: Path | None = None) -> DesktopActionResult:
        target = self.resolve_path(raw_path, base_dir=base_dir)
        if RiskChecker.is_protected_system_path(target):
            return DesktopActionResult(
                ok=False,
                summary="Blocked protected system path.",
                error_message=f"Cannot create folder inside protected Windows directory: {target}",
            )
        try:
            existed_before = target.exists()
            target.mkdir(parents=True, exist_ok=True)
            exists_now = target.exists() and target.is_dir()
            name_ok = target.name == Path(raw_path.strip()).name or str(target).endswith(raw_path.strip())
            verified = exists_now and name_ok
            return DesktopActionResult(
                ok=verified,
                summary=(
                    f"Folder '{target.name}' already exists and verified."
                    if existed_before and verified
                    else f"Created and verified folder '{target.name}'."
                ),
                evidence=f"Path={target}, is_dir={exists_now}",
                data={"path": str(target)},
                error_message="" if verified else "Folder creation could not be verified.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Create folder failed", error_message=str(exc))

    def list_files(self, raw_path: str = "", limit: int = 50) -> DesktopActionResult:
        target = self.resolve_path(raw_path) if raw_path.strip() else self.default_base_dir
        if not target.exists() or not target.is_dir():
            return DesktopActionResult(
                ok=False,
                summary=f"Folder not found: {target}",
                error_message="Target directory does not exist.",
            )
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:limit]
        names = [f"{'[DIR] ' if e.is_dir() else ''}{e.name}" for e in entries]
        return DesktopActionResult(
            ok=True,
            summary=f"Listed {len(names)} item(s) in {target}.",
            evidence=", ".join(names[:8]),
            data={"path": str(target), "entries": names},
        )

    def search_files(self, pattern: str, raw_root: str = "", limit: int = 25) -> DesktopActionResult:
        root = self.resolve_path(raw_root) if raw_root.strip() else self.default_base_dir
        if not root.exists():
            return DesktopActionResult(ok=False, summary=f"Search root missing: {root}", error_message="Path not found.")
        matches: list[str] = []
        pat_lower = pattern.strip().lower()
        for dirpath, _dirnames, filenames in os.walk(root):
            for fname in filenames:
                if pat_lower in fname.lower():
                    matches.append(str(Path(dirpath) / fname))
                    if len(matches) >= limit:
                        break
            if len(matches) >= limit:
                break
        return DesktopActionResult(
            ok=True,
            summary=f"Found {len(matches)} matching file(s) for '{pattern}' in {root}.",
            evidence="; ".join(matches[:5]),
            data={"matches": matches},
        )

    def rename_path(self, src_raw: str, new_name: str, base_dir: Path | None = None) -> DesktopActionResult:
        src = self.resolve_path(src_raw, base_dir=base_dir)
        if not src.exists():
            return DesktopActionResult(ok=False, summary=f"Source not found: {src}", error_message="Path does not exist.")
        if RiskChecker.is_protected_system_path(src):
            return DesktopActionResult(ok=False, summary="Protected path", error_message="Cannot rename protected Windows files.")
        dst = src.parent / Path(new_name).name
        if dst.exists():
            return DesktopActionResult(ok=False, summary="Destination already exists", error_message=f"{dst} already exists.")
        try:
            src.rename(dst)
            verified = dst.exists() and not src.exists()
            return DesktopActionResult(
                ok=verified,
                summary=f"Renamed '{src.name}' to '{dst.name}'." if verified else "Rename verification failed.",
                evidence=f"NewPath={dst}, Exists={dst.exists()}",
                data={"path": str(dst)},
                error_message="" if verified else "Destination missing after rename.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Rename failed", error_message=str(exc))

    def move_path(self, src_raw: str, dst_dir_raw: str, base_dir: Path | None = None) -> DesktopActionResult:
        src = self.resolve_path(src_raw, base_dir=base_dir)
        dst_dir = self.resolve_path(dst_dir_raw, base_dir=base_dir)
        if not src.exists():
            return DesktopActionResult(ok=False, summary=f"Source missing: {src}", error_message="Source path not found.")
        if RiskChecker.is_protected_system_path(src) or RiskChecker.is_protected_system_path(dst_dir):
            return DesktopActionResult(ok=False, summary="Protected path", error_message="Cannot move to/from protected Windows directories.")
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / src.name
        if dst.exists():
            return DesktopActionResult(ok=False, summary="Destination already exists", error_message=f"{dst} already exists.")
        try:
            shutil.move(str(src), str(dst))
            verified = dst.exists() and not src.exists()
            return DesktopActionResult(
                ok=verified,
                summary=f"Moved '{src.name}' to '{dst_dir}'." if verified else "Move verification failed.",
                evidence=f"MovedTo={dst}, Exists={dst.exists()}",
                data={"path": str(dst)},
                error_message="" if verified else "Move could not be verified.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Move failed", error_message=str(exc))

    def copy_path(self, src_raw: str, dst_dir_raw: str, base_dir: Path | None = None) -> DesktopActionResult:
        src = self.resolve_path(src_raw, base_dir=base_dir)
        dst_dir = self.resolve_path(dst_dir_raw, base_dir=base_dir)
        if not src.exists():
            return DesktopActionResult(ok=False, summary=f"Source missing: {src}", error_message="Source path not found.")
        if RiskChecker.is_protected_system_path(dst_dir):
            return DesktopActionResult(ok=False, summary="Protected path", error_message="Cannot copy into protected Windows directory.")
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / src.name
        try:
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            verified = dst.exists()
            return DesktopActionResult(
                ok=verified,
                summary=f"Copied '{src.name}' to '{dst_dir}'." if verified else "Copy verification failed.",
                evidence=f"CopyPath={dst}, Exists={verified}",
                data={"path": str(dst)},
                error_message="" if verified else "Copy target not found.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Copy failed", error_message=str(exc))

    def read_text_file(self, raw_path: str, max_chars: int = 4000) -> DesktopActionResult:
        target = self.resolve_path(raw_path)
        if not target.exists() or not target.is_file():
            return DesktopActionResult(ok=False, summary=f"File not found: {target}", error_message="File does not exist.")
        try:
            content = target.read_text(encoding="utf-8", errors="replace")[:max_chars]
            return DesktopActionResult(
                ok=True,
                summary=f"Read {len(content)} character(s) from '{target.name}'.",
                evidence=f"Path={target}",
                data={"content": content, "path": str(target)},
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Failed reading file", error_message=str(exc))

    def delete_path(self, raw_path: str, base_dir: Path | None = None) -> DesktopActionResult:
        target = self.resolve_path(raw_path, base_dir=base_dir)
        if not target.exists():
            return DesktopActionResult(ok=False, summary=f"Path not found: {target}", error_message="Target does not exist.")
        if RiskChecker.is_protected_system_path(target):
            return DesktopActionResult(ok=False, summary="Blocked protected path", error_message="Refusing to delete Windows system path.")
        try:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            verified = not target.exists()
            return DesktopActionResult(
                ok=verified,
                summary=f"Deleted '{target.name}'." if verified else "Delete verification failed.",
                evidence=f"ExistsAfterDelete={target.exists()}",
                error_message="" if verified else "Target still exists after deletion.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary="Delete failed", error_message=str(exc))
