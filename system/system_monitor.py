"""Real-time Windows system telemetry via psutil."""

from __future__ import annotations

import os
import platform
import time
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class SystemSnapshot:
    """Point-in-time hardware and OS metrics."""

    cpu_percent: float
    ram_percent: float
    ram_used_gb: float
    ram_total_gb: float
    disk_percent: float
    disk_used_gb: float
    disk_total_gb: float
    battery_percent: float | None
    battery_plugged: bool | None
    uptime_hours: float
    os_summary: str
    health_label: str


class SystemMonitor:
    """Collects authentic local system telemetry without modifying system state."""

    def __init__(self) -> None:
        # Prime cpu_percent so subsequent non-blocking calls return meaningful deltas
        psutil.cpu_percent(interval=None)

    def get_snapshot(self) -> SystemSnapshot:
        """Gather current CPU, memory, disk, battery, and uptime metrics."""
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        gb = 1024 ** 3

        drive_anchor = os.path.abspath(os.sep)
        disk = psutil.disk_usage(drive_anchor)

        battery_pct: float | None = None
        battery_plugged: bool | None = None
        try:
            bat = psutil.sensors_battery()
            if bat is not None:
                battery_pct = round(float(bat.percent), 1)
                battery_plugged = bool(bat.power_plugged)
        except (AttributeError, NotImplementedError, OSError):
            pass

        boot_time = psutil.boot_time()
        uptime_hours = max(0.0, (time.time() - boot_time) / 3600.0)

        health = "Healthy"
        if cpu > 90 or mem.percent > 92 or disk.percent > 95:
            health = "High Load"
        elif cpu > 75 or mem.percent > 82 or disk.percent > 88:
            health = "Moderate Load"

        return SystemSnapshot(
            cpu_percent=round(float(cpu), 1),
            ram_percent=round(float(mem.percent), 1),
            ram_used_gb=round(mem.used / gb, 1),
            ram_total_gb=round(mem.total / gb, 1),
            disk_percent=round(float(disk.percent), 1),
            disk_used_gb=round(disk.used / gb, 1),
            disk_total_gb=round(disk.total / gb, 1),
            battery_percent=battery_pct,
            battery_plugged=battery_plugged,
            uptime_hours=round(uptime_hours, 1),
            os_summary=f"{platform.system()} {platform.release()}",
            health_label=health,
        )
