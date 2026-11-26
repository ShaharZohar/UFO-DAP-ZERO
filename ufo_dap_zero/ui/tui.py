"""Compact, high-contrast Rich TUI dashboard for 320x170 LCD and SSH."""

from __future__ import annotations

import os
import select
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import psutil
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text


@dataclass
class AppState:
    """Shared telemetry snapshot rendered by the TUI."""

    camera_name: str = "init"
    fps: float = 0.0
    paused: bool = False
    total_events: int = 0
    anomaly_events: int = 0
    active_tracks: int = 0
    ai_queue_depth: int = 0
    last_verdict: str = "none"
    last_status: str = "idle"
    web_url: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def update(self, **kwargs) -> None:
        with self._lock:
            for k, v in kwargs.items():
                if hasattr(self, k):
                    setattr(self, k, v)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "camera_name": self.camera_name,
                "fps": self.fps,
                "paused": self.paused,
                "total_events": self.total_events,
                "anomaly_events": self.anomaly_events,
                "active_tracks": self.active_tracks,
                "ai_queue_depth": self.ai_queue_depth,
                "last_verdict": self.last_verdict,
                "last_status": self.last_status,
                "web_url": self.web_url,
            }


class TerminalUI:
    """Renders a compact dashboard and polls single-key shortcuts (q/p/s)."""

    def __init__(
        self,
        state: AppState,
        refresh_hz: int = 2,
        on_quit: Optional[Callable[[], None]] = None,
        on_toggle_pause: Optional[Callable[[], None]] = None,
        on_snapshot: Optional[Callable[[], None]] = None,
    ) -> None:
        self.state = state
        self.refresh_hz = max(1, min(10, refresh_hz))
        self.on_quit = on_quit
        self.on_toggle_pause = on_toggle_pause
        self.on_snapshot = on_snapshot
        self._proc = psutil.Process(os.getpid())
        self._console = Console()

    def _render(self) -> Panel:
        s = self.state.snapshot()
        rss_mb = self._proc.memory_info().rss / (1024.0 * 1024.0)
        ram_pct = psutil.virtual_memory().percent
        cpu_pct = psutil.cpu_percent(interval=None)

        table = Table.grid(expand=True, padding=(0, 1))
        table.add_column(style="bold cyan", no_wrap=True)
        table.add_column(style="white", overflow="ellipsis")

        status_txt = Text("PAUSED", style="bold yellow") if s["paused"] else Text("LIVE", style="bold green")
        table.add_row("CAM:", f"{s['camera_name'][:24]} [{status_txt.plain}]")
        table.add_row("FPS:", f"{s['fps']:.1f}  TRK:{s['active_tracks']}  AIQ:{s['ai_queue_depth']}")
        table.add_row("SYS:", f"RSS {rss_mb:.0f}M | RAM {ram_pct:.0f}% | CPU {cpu_pct:.0f}%")
        table.add_row("EVT:", f"{s['total_events']} (Anom:{s['anomaly_events']})")
        table.add_row("AI :", str(s["last_verdict"])[:34])
        if s["web_url"]:
            table.add_row("WEB:", s["web_url"][:34])
        table.add_row("KEY:", "[q]uit  [p]ause  [s]nap")

        title = "[bold white]UFO-DAP-ZERO[/]"
        return Panel(table, title=title, border_style="bright_blue", padding=(0, 1))

    def run(self, stop_event: threading.Event) -> None:
        """Run TUI loop until stop_event is set."""
        is_tty = sys.stdin.isatty()
        old_termios = None
        if is_tty:
            import termios
            import tty

            fd = sys.stdin.fileno()
            old_termios = termios.tcgetattr(fd)
            tty.setcbreak(fd)

        interval = 1.0 / self.refresh_hz
        try:
            with Live(
                self._render(),
                console=self._console,
                refresh_per_second=self.refresh_hz,
                screen=False,
            ) as live:
                while not stop_event.is_set():
                    live.update(self._render())
                    if is_tty:
                        rlist, _, _ = select.select([sys.stdin], [], [], interval)
                        if rlist:
                            ch = sys.stdin.read(1).lower()
                            if ch == "q":
                                if self.on_quit:
                                    self.on_quit()
                                break
                            elif ch == "p" and self.on_toggle_pause:
                                self.on_toggle_pause()
                            elif ch == "s" and self.on_snapshot:
                                self.on_snapshot()
                    else:
                        time.sleep(interval)
        finally:
            if is_tty and old_termios is not None:
                import termios

                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_termios)
