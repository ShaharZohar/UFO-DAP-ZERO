"""Interactive 320x170-friendly TUI Dashboard for UFO-DAP-ZERO."""

from __future__ import annotations

import json
import os
import select
import socket
import sys
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import psutil
from rich.console import Console
from rich.panel import Panel

from .. import __version__
from ..camera import create_camera
from ..config import AppConfig, save_config
from ..sensors import detect_location_by_ip, fetch_nearby_flights
from ..storage.disk_guard import get_free_mb
from .web import start_web_viewer


def get_local_ip() -> str:
    """Return the primary LAN IPv4 address without making external connections."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _read_key(timeout: float = 0.2) -> str:
    """Read a single keypress using unbuffered os.read so escape sequences aren't lost."""
    if not sys.stdin.isatty():
        time.sleep(timeout)
        return ""
    fd = sys.stdin.fileno()
    rlist, _, _ = select.select([fd], [], [], timeout)
    if not rlist:
        return ""
    data = os.read(fd, 16)
    if not data:
        return ""

    if data.startswith((b"\x1b[A", b"\x1bOA")):
        return "UP"
    if data.startswith((b"\x1b[B", b"\x1bOB")):
        return "DOWN"
    if data.startswith((b"\x1b[C", b"\x1bOC")):
        return "RIGHT"
    if data.startswith((b"\x1b[D", b"\x1bOD")):
        return "LEFT"
    if data == b"\x1b":
        return "ESC"

    ch = data.decode("utf-8", errors="ignore")[:1]
    if ch in ("\r", "\n"):
        return "ENTER"
    if ch in ("\x7f", "\x08"):
        return "BACK"
    return ch


class DashboardUI:
    """Compact menu dashboard: Connect Camera, Demo, Logs, Settings."""

    MENU_ITEMS = [
        ("1", "Radar"),
        ("2", "Camera"),
        ("3", "Demo"),
        ("4", "Logs"),
        ("5", "Settings"),
    ]

    def __init__(
        self,
        cfg: AppConfig,
        config_path: str | Path,
        run_capture_fn: Callable[[AppConfig], int],
    ) -> None:
        self.cfg = cfg
        self.config_path = Path(config_path)
        self.run_capture_fn = run_capture_fn
        self.console = Console()
        self.selected = 0
        self.status_msg = "Ready"
        self.camera_status = "Idle"
        self._web_started = False

    def _draw(self, renderable: Any, clear_first: bool = False) -> None:
        """Render without full-screen clear flicker unless switching screens."""
        if clear_first:
            self.console.clear()
        else:
            sys.stdout.write("\x1b[H")
            sys.stdout.flush()
        self.console.print(renderable)

    def _show_loading(self) -> None:
        """Show a simple Loading... screen without probing the camera."""
        self._draw(
            Panel(
                "\n[bold cyan]Loading...[/]\n",
                title="[bold white]UFO-DAP-ZERO[/]",
                border_style="bright_blue",
                padding=(0, 1),
            ),
            clear_first=True,
        )

    def _render_main(self) -> Panel:
        if self.cfg.ui.web_enabled:
            web_line = f"[bold green]WEB: ON[/] [cyan]{get_local_ip()}:{self.cfg.ui.web_port}[/]"
        else:
            web_line = "[dim]WEB: OFF[/]"
        lines: List[str] = [web_line]
        for idx, (num, label) in enumerate(self.MENU_ITEMS):
            if idx == self.selected:
                lines.append(f"[black on cyan] > {num}. {label:<16} [/]")
            else:
                lines.append(f"   [bold white]{num}. {label}[/]")
        lines.append(f"[dim]{self.camera_status} | 1-5/Enter q:Quit[/]")
        return Panel(
            "\n".join(lines),
            title=f"[bold white]UFO-DAP-ZERO v{__version__}[/]",
            border_style="bright_blue",
            padding=(0, 1),
        )

    def run(self) -> int:
        """Run the interactive dashboard loop."""
        self._show_loading()
        if self.cfg.ui.web_enabled and not self._web_started:
            start_web_viewer(
                Path(self.cfg.logging.base_dir),
                host=self.cfg.ui.web_host,
                port=self.cfg.ui.web_port,
                location_cfg=self.cfg.location,
            )
            self._web_started = True

        is_tty = sys.stdin.isatty()
        old_termios = None
        if is_tty:
            import termios
            import tty

            fd = sys.stdin.fileno()
            old_termios = termios.tcgetattr(fd)
            tty.setcbreak(fd)

        try:
            dirty = True
            clear_next = True
            while True:
                if dirty:
                    self._draw(self._render_main(), clear_first=clear_next)
                    dirty = False
                    clear_next = False
                key = _read_key(0.5)
                if not key:
                    continue

                if key.lower() == "q":
                    return 0
                if key in ("UP", "k", "w", ";"):
                    self.selected = (self.selected - 1) % len(self.MENU_ITEMS)
                    dirty = True
                elif key in ("DOWN", "j", "s", "."):
                    self.selected = (self.selected + 1) % len(self.MENU_ITEMS)
                    dirty = True
                elif key in ("1", "2", "3", "4", "5"):
                    self.selected = int(key) - 1
                    self._dispatch(self.selected, is_tty, old_termios)
                    dirty = True
                    clear_next = True
                elif key == "ENTER":
                    self._dispatch(self.selected, is_tty, old_termios)
                    dirty = True
                    clear_next = True
        finally:
            if is_tty and old_termios is not None:
                import termios

                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_termios)

    def _dispatch(self, idx: int, is_tty: bool, old_termios: Any) -> None:
        if idx == 0:
            self._show_nearby_flights()
        elif idx == 1:
            self._action_connect_camera(is_tty, old_termios)
        elif idx == 2:
            self._action_demo(is_tty, old_termios)
        elif idx == 3:
            self._action_logs()
        elif idx == 4:
            self._action_settings(is_tty, old_termios)

    def _action_connect_camera(self, is_tty: bool, old_termios: Any) -> None:
        self.console.clear()
        self.console.print(
            Panel(
                f"Connecting ({self.cfg.camera.source})...\n[dim]Checking CSI / USB / RTSP...[/]",
                title="[bold cyan]Connect Camera[/]",
                border_style="cyan",
            )
        )
        try:
            cam = create_camera(self.cfg.camera)
            self.camera_status = f"[green]{cam.name[:22]}[/]"
            cam.release()
        except Exception as exc:
            self.camera_status = "[red]Disconnected[/]"
            self.status_msg = "Camera connect failed"
            self.console.clear()
            self.console.print(
                Panel(
                    f"[red]Camera unavailable:[/]\n{str(exc)[:100]}\n\n[dim]Press any key...[/]",
                    title="[bold red]Camera Error[/]",
                    border_style="red",
                )
            )
            _read_key(15.0)
            return

        # Restore terminal before entering capture TUI, then re-enable cbreak on return
        if is_tty and old_termios is not None:
            import termios

            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_termios)
        try:
            cam_cfg = deepcopy(self.cfg)
            cam_cfg.ui.web_enabled = False  # already started by dashboard if enabled
            self.run_capture_fn(cam_cfg)
            self.status_msg = "Capture session ended"
        finally:
            if is_tty:
                import tty

                tty.setcbreak(sys.stdin.fileno())

    def _find_sample_videos(self) -> List[Path]:
        search_roots = [
            Path("samples"),
            Path.home() / "Videos",
            Path.home(),
            Path("/media"),
            Path("/mnt"),
        ]
        found: List[Path] = []
        seen: set[Path] = set()
        for root in search_roots:
            if not root.exists():
                continue
            pattern = "*.mp4" if root == Path.home() else "**/*.mp4"
            try:
                for p in root.glob(pattern):
                    rp = p.resolve()
                    if rp not in seen and p.is_file():
                        seen.add(rp)
                        found.append(p)
                    if len(found) >= 12:
                        return found
            except PermissionError:
                continue
        return found

    def _action_demo(self, is_tty: bool, old_termios: Any) -> None:
        videos = self._find_sample_videos()
        idx = 0
        dirty = True
        clear_next = True
        while True:
            if dirty:
                lines: List[str] = []
                for i, vp in enumerate(videos):
                    mark = ">" if i == idx else " "
                    style = "black on cyan" if i == idx else "white"
                    lines.append(f"[{style}]{mark} {vp.name[:28]}[/]")
                lines.append(
                    f"[{'black on cyan' if idx == len(videos) else 'cyan'}]"
                    f"{'>' if idx == len(videos) else ' '} Enter custom path...[/]"
                )
                lines.append("\n[dim]↑↓ Pick  Enter Run  b Back[/]")
                self._draw(
                    Panel("\n".join(lines), title="[bold cyan]Demo Video[/]", border_style="cyan", padding=(0, 1)),
                    clear_first=clear_next,
                )
                dirty = False
                clear_next = False
            key = _read_key(0.5)
            if not key:
                continue
            if key.lower() in ("b", "q") or key in ("ESC", "BACK", "LEFT", ","):
                return
            if key in ("UP", "k", "w", ";"):
                idx = (idx - 1) % (len(videos) + 1)
                dirty = True
            elif key in ("DOWN", "j", "s", "."):
                idx = (idx + 1) % (len(videos) + 1)
                dirty = True
            elif key == "ENTER":
                if idx < len(videos):
                    chosen = str(videos[idx])
                else:
                    if is_tty and old_termios is not None:
                        import termios

                        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_termios)
                    try:
                        chosen = input("Video path (.mp4): ").strip()
                    finally:
                        if is_tty:
                            import tty

                            tty.setcbreak(sys.stdin.fileno())
                    if not chosen or not Path(chosen).exists():
                        self.status_msg = "Video file not found"
                        return

                demo_cfg = deepcopy(self.cfg)
                demo_cfg.camera.source = "video"
                demo_cfg.camera.video_path = chosen
                demo_cfg.ui.tui_enabled = True
                demo_cfg.ui.web_enabled = False  # already started by dashboard if enabled

                if is_tty and old_termios is not None:
                    import termios

                    termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_termios)
                try:
                    self.run_capture_fn(demo_cfg)
                    self.status_msg = f"Demo done: {Path(chosen).name[:18]}"
                finally:
                    if is_tty:
                        import tty

                        tty.setcbreak(sys.stdin.fileno())
                return

    def _load_log_entries(self, limit: int = 30) -> List[Dict[str, Any]]:
        base_dir = Path(self.cfg.logging.base_dir)
        if not base_dir.exists():
            return []
        dirs = sorted(
            (p for p in base_dir.glob("*/event_*") if p.is_dir()),
            key=lambda p: (p.parent.name, p.name),
            reverse=True,
        )[:limit]
        entries: List[Dict[str, Any]] = []
        for d in dirs:
            meta = d / "metadata.json"
            if not meta.exists():
                continue
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                data["_dir"] = str(d)
                entries.append(data)
            except Exception:
                continue
        return entries

    def _action_logs(self) -> None:
        entries = self._load_log_entries()
        idx = 0
        dirty = True
        clear_next = True
        while True:
            if not entries:
                self._draw(
                    Panel(
                        "No captured events yet.\n\n[dim]Press any key to go back...[/]",
                        title="[bold cyan]Logs (0)[/]",
                        border_style="cyan",
                    ),
                    clear_first=True,
                )
                _read_key(15.0)
                return

            if dirty:
                # Show 6 rows at a time to fit 320x170 LCD
                start = max(0, idx - 3)
                window = entries[start : start + 6]
                lines: List[str] = []
                for offset, ev in enumerate(window):
                    real_i = start + offset
                    ai = ev.get("ai_verdict") or {}
                    cls = ai.get("classification", "?")
                    badge = "!" if ai.get("is_anomaly") else ("?" if ai.get("status") == "pending_ai" else " ")
                    ts = str(ev.get("timestamp", ""))[11:19]
                    row = f"{badge} {ts} {cls[:11]:<11} {ai.get('confidence', 0):.2f}"
                    if real_i == idx:
                        lines.append(f"[black on cyan]> {row}[/]")
                    else:
                        lines.append(f"  {row}")
                lines.append("\n[dim]↑↓ Scroll  Enter Detail  b Back[/]")
                self._draw(
                    Panel(
                        "\n".join(lines),
                        title=f"[bold cyan]Logs ({len(entries)})[/]",
                        border_style="cyan",
                        padding=(0, 1),
                    ),
                    clear_first=clear_next,
                )
                dirty = False
                clear_next = False
            key = _read_key(0.5)
            if not key:
                continue
            if key.lower() in ("b", "q") or key in ("ESC", "BACK", "LEFT", ","):
                return
            if key in ("UP", "k", "w", ";"):
                idx = (idx - 1) % len(entries)
                dirty = True
            elif key in ("DOWN", "j", "s", "."):
                idx = (idx + 1) % len(entries)
                dirty = True
            elif key == "ENTER":
                self._show_log_detail(entries[idx])
                dirty = True
                clear_next = True

    def _show_log_detail(self, ev: Dict[str, Any]) -> None:
        ai = ev.get("ai_verdict") or {}
        mot = ev.get("motion") or {}
        body = (
            f"[cyan]ID:[/] {ev.get('event_id')}  [cyan]Cam:[/] {str(ev.get('camera_source',''))[:16]}\n"
            f"[cyan]AI:[/] {ai.get('classification')} ({ai.get('confidence',0):.2f}) [{ai.get('status')}]\n"
            f"[cyan]Anom:[/] {ai.get('is_anomaly')}  [cyan]Vel:[/] {mot.get('velocity_px_per_sec')} px/s\n"
            f"[cyan]Desc:[/] {str(ai.get('description',''))[:56]}\n"
            f"[dim]{ev.get('_dir','')[-34:]}[/]\n"
            "[dim]Press any key...[/]"
        )
        self.console.clear()
        self.console.print(Panel(body, title="[bold white]Event Detail[/]", border_style="bright_blue"))
        _read_key(30.0)

    def _action_settings(self, is_tty: bool, old_termios: Any) -> None:
        sources = ["auto", "csi", "usb", "rtsp", "video"]
        idx = 0
        dirty = True
        clear_next = True
        while True:
            if dirty:
                free_mb = get_free_mb(Path(self.cfg.logging.base_dir))
                ram_pct = psutil.virtual_memory().percent
                loc = self.cfg.location
                loc_str = (
                    f"{loc.latitude:.2f},{loc.longitude:.2f}"
                    if loc.latitude is not None and loc.longitude is not None
                    else "Not set"
                )
                adsb_tag = "ON" if self.cfg.logging.sensor_hooks.adsb_enabled else "OFF"
                rows = [
                    ("Cam Source", self.cfg.camera.source),
                    ("AI Enabled", "ON" if self.cfg.ai.enabled else "OFF"),
                    ("Location/ADS-B", f"{loc_str} [{adsb_tag}]"),
                    ("Web Viewer", f"ON :{self.cfg.ui.web_port}" if self.cfg.ui.web_enabled else "OFF"),
                    ("Save Config", "Write config.yaml"),
                ]
                lines: List[str] = []
                for i, (k, v) in enumerate(rows):
                    style = "black on cyan" if i == idx else "white"
                    mark = ">" if i == idx else " "
                    lines.append(f"[{style}]{mark} {k:<14}: {v[:18]}[/]")
                lines.append(f"[dim]RAM:{ram_pct:.0f}% Disk:{free_mb:.0f}MB v{__version__}[/]")
                lines.append("[dim]↑↓ Move  Enter Select  b Back[/]")
                self._draw(
                    Panel("\n".join(lines), title="[bold cyan]Settings[/]", border_style="cyan", padding=(0, 1)),
                    clear_first=clear_next,
                )
                dirty = False
                clear_next = False
            key = _read_key(0.5)
            if not key:
                continue
            if key.lower() in ("b", "q") or key in ("ESC", "BACK", "LEFT", ","):
                return
            if key in ("UP", "k", "w", ";"):
                idx = (idx - 1) % len(rows)
                dirty = True
            elif key in ("DOWN", "j", "s", "."):
                idx = (idx + 1) % len(rows)
                dirty = True
            elif key == "ENTER":
                dirty = True
                if idx == 0:
                    cur = self.cfg.camera.source
                    nxt = sources[(sources.index(cur) + 1) % len(sources)] if cur in sources else "auto"
                    self.cfg.camera.source = nxt
                elif idx == 1:
                    self.cfg.ai.enabled = not self.cfg.ai.enabled
                elif idx == 2:
                    self._action_location(is_tty, old_termios)
                    clear_next = True
                elif idx == 3:
                    self.cfg.ui.web_enabled = not self.cfg.ui.web_enabled
                    if self.cfg.ui.web_enabled and not self._web_started:
                        start_web_viewer(
                            Path(self.cfg.logging.base_dir),
                            host=self.cfg.ui.web_host,
                            port=self.cfg.ui.web_port,
                        )
                        self._web_started = True
                elif idx == 4:
                    save_config(self.cfg, self.config_path)
                    self.status_msg = "Saved config.yaml"
                    return

    def _action_location(self, is_tty: bool, old_termios: Any) -> None:
        idx = 0
        dirty = True
        clear_next = True
        msg = ""
        while True:
            if dirty:
                loc = self.cfg.location
                coord = (
                    f"{loc.latitude:.4f}, {loc.longitude:.4f} ({loc.source})"
                    if loc.latitude is not None and loc.longitude is not None
                    else "Not set"
                )
                adsb_on = "ON" if self.cfg.logging.sensor_hooks.adsb_enabled else "OFF"
                opts = [
                    "1. Auto IP Location",
                    "2. Manual Lat,Lon",
                    f"3. ADS-B Radar: {adsb_on}",
                    "4. Check Flights Now",
                ]
                lines = [f"[cyan]Loc:[/] {coord[:30]}"]
                for i, label in enumerate(opts):
                    style = "black on cyan" if i == idx else "white"
                    mark = ">" if i == idx else " "
                    lines.append(f"[{style}]{mark} {label}[/]")
                if msg:
                    lines.append(f"[yellow]{msg[:34]}[/]")
                lines.append("[dim]↑↓/Enter Select  b Back[/]")
                self._draw(
                    Panel("\n".join(lines), title="[bold cyan]Location & Flights[/]", border_style="cyan", padding=(0, 1)),
                    clear_first=clear_next,
                )
                dirty = False
                clear_next = False
            key = _read_key(0.5)
            if not key:
                continue
            if key.lower() in ("b", "q") or key in ("ESC", "BACK", "LEFT", ","):
                return
            if key in ("UP", "k", "w", ";"):
                idx = (idx - 1) % 4
                dirty = True
            elif key in ("DOWN", "j", "s", "."):
                idx = (idx + 1) % 4
                dirty = True
            elif key == "ENTER":
                dirty = True
                if idx == 0:
                    res = detect_location_by_ip()
                    if res is not None:
                        self.cfg.location.latitude = res.lat
                        self.cfg.location.longitude = res.lon
                        self.cfg.location.source = "ip"
                        self.cfg.location.label = res.label
                        self.cfg.logging.sensor_hooks.adsb_enabled = True
                        msg = f"IP: {res.label or 'OK'}"
                    else:
                        msg = "IP lookup failed"
                elif idx == 1:
                    if is_tty and old_termios is not None:
                        import termios

                        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_termios)
                    try:
                        raw = input("Enter lat,lon: ").strip()
                    finally:
                        if is_tty:
                            import tty

                            tty.setcbreak(sys.stdin.fileno())
                    clear_next = True
                    try:
                        parts = [float(p.strip()) for p in raw.split(",")]
                        if len(parts) == 2 and -90 <= parts[0] <= 90 and -180 <= parts[1] <= 180:
                            self.cfg.location.latitude = round(parts[0], 5)
                            self.cfg.location.longitude = round(parts[1], 5)
                            self.cfg.location.source = "manual"
                            self.cfg.logging.sensor_hooks.adsb_enabled = True
                            msg = "Manual coords set"
                        else:
                            msg = "Invalid lat,lon"
                    except Exception:
                        msg = "Use format: 32.08,34.78"
                elif idx == 2:
                    self.cfg.logging.sensor_hooks.adsb_enabled = not self.cfg.logging.sensor_hooks.adsb_enabled
                elif idx == 3:
                    self._show_nearby_flights()
                    clear_next = True

    def _show_flight_detail(self, f: Any) -> None:
        pos = f"{f.lat:.3f},{f.lon:.3f}" if f.lat is not None and f.lon is not None else "?"
        alt = f"{f.altitude_ft} ft" if f.altitude_ft is not None else "?"
        spd = f"{f.speed_kts} kt" if f.speed_kts is not None else "?"
        hdg = f"{f.heading_deg}°" if f.heading_deg is not None else "?"
        body = (
            f"[bold cyan]{f.callsign}[/] ({f.aircraft_type or 'Aircraft'})\n"
            f"Dist: [green]{f.distance_km:.1f} km[/] @ {f.bearing_deg}°\n"
            f"Alt : {alt}  Spd: {spd}\n"
            f"Hdg : {hdg}  Pos: {pos}\n"
            "[dim]Press any key to return...[/]"
        )
        self._draw(
            Panel(body, title="[bold cyan]Flight Detail[/]", border_style="cyan", padding=(0, 1)),
            clear_first=True,
        )
        _read_key(30.0)

    def _show_nearby_flights(self) -> None:
        loc = self.cfg.location
        if loc.latitude is None or loc.longitude is None:
            self._draw(
                Panel("Detecting location via IP...", title="[bold cyan]Radar[/]", border_style="cyan"),
                clear_first=True,
            )
            res = detect_location_by_ip()
            if res is not None:
                loc.latitude = res.lat
                loc.longitude = res.lon
                loc.source = "ip"
                loc.label = res.label
                self.cfg.logging.sensor_hooks.adsb_enabled = True
            else:
                self._draw(
                    Panel(
                        "No location set.\nSet in Settings -> Location.\n\n[dim]Press any key...[/]",
                        title="[bold yellow]Radar[/]",
                        border_style="yellow",
                    ),
                    clear_first=True,
                )
                _read_key(15.0)
                return

        last_fetch = 0.0
        flights: List[Any] = []
        sel = 0
        dirty = True
        clear_next = True

        while True:
            now = time.monotonic()
            if now - last_fetch >= 5.0:
                flights = fetch_nearby_flights(
                    loc.latitude,
                    loc.longitude,
                    radius_km=loc.radius_km,
                    limit=15,
                    force_refresh=(last_fetch > 0),
                )
                last_fetch = time.monotonic()
                if flights:
                    sel = min(sel, len(flights) - 1)
                else:
                    sel = 0
                dirty = True

            if dirty:
                if not flights:
                    body = f"No flights within {loc.radius_km}km.\n\n[dim]r:Refresh  b:Back[/]"
                else:
                    start = max(0, sel - 2)
                    window = flights[start : start + 5]
                    lines: List[str] = []
                    for off, f in enumerate(window):
                        i = start + off
                        alt = f"{f.altitude_ft // 1000}kft" if f.altitude_ft else "?ft"
                        spd = f"{f.speed_kts}kt" if f.speed_kts else "?kt"
                        row = f"{f.callsign[:8]:<8} {f.distance_km:4.1f}km {alt:>5} {spd:>5}"
                        lines.append(f"[black on cyan]>{row}[/]" if i == sel else f" {row}")
                    lines.append("[dim]↑↓ Move  Enter:Info  r:Scan  b:Back[/]")
                    body = "\n".join(lines)
                self._draw(
                    Panel(
                        body,
                        title=f"[bold cyan]Radar ({len(flights)}/{loc.radius_km}km)[/]",
                        border_style="cyan",
                        padding=(0, 1),
                    ),
                    clear_first=clear_next,
                )
                dirty = False
                clear_next = False

            key = _read_key(0.5)
            if not key:
                continue
            if key.lower() in ("b", "q") or key in ("ESC", "BACK", "LEFT", ","):
                return
            if key.lower() == "r":
                last_fetch = 0.0
                dirty = True
            elif flights and key in ("UP", "k", "w", ";"):
                sel = (sel - 1) % len(flights)
                dirty = True
            elif flights and key in ("DOWN", "j", "s", "."):
                sel = (sel + 1) % len(flights)
                dirty = True
            elif flights and key == "ENTER":
                self._show_flight_detail(flights[sel])
                dirty = True
                clear_next = True
