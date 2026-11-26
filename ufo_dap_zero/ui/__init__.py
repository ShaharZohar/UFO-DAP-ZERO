"""Lightweight terminal and optional web UI components."""

from .dashboard import DashboardUI
from .tui import AppState, TerminalUI
from .web import start_web_viewer

__all__ = ["AppState", "DashboardUI", "TerminalUI", "start_web_viewer"]
