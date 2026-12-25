"""Talking to the desktop: notifications, Hyprland, hyprpaper.

Everything here shells out, so everything here is a process spawn, which is why
the wallpaper push is something the window does off the main thread.
"""

from __future__ import annotations

import contextlib
import json
import subprocess
from pathlib import Path

# --- plumbing -------------------------------------------------------------


def notify(summary: str, body: str = "", urgent: bool = False) -> None:
    with contextlib.suppress(OSError):
        subprocess.run(
            ["notify-send", "-a", "Wallpaper",
             "-u", "critical" if urgent else "low", summary, body],
            check=False, capture_output=True,
        )


def hyprctl(*args: str) -> str:
    try:
        out = subprocess.run(
            ["hyprctl", *args], capture_output=True, text=True, timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def focused_monitor() -> str | None:
    try:
        for m in json.loads(hyprctl("monitors", "-j") or "[]"):
            if m.get("focused"):
                return m["name"]
    except (json.JSONDecodeError, KeyError, TypeError):
        pass
    return None


def active() -> dict[str, str]:
    """monitor -> displayed image path, from hyprpaper."""
    out = {}
    for line in hyprctl("hyprpaper", "listactive").splitlines():
        name, sep, path = line.partition(":")
        if sep and path.strip():
            out[name.strip()] = path.strip()
    return out


def push_wallpaper(image: Path) -> None:
    """Show the photograph on every output, including one that arrives later.

    No name before the comma is hyprpaper's wildcard. Never push to an
    output by name: hyprpaper remembers that setting after the output is
    unplugged and prefers it to the wildcard from then on, so the output
    would come back showing an old photograph.

    hyprpaper decodes the photograph before it answers, so this blocks for
    the best part of a tenth of a second. The window runs it off the main
    loop; the CLI just waits."""
    # hyprctl splits its argument at every comma that has no backslash.
    path = str(image).replace(",", "\\,")
    hyprctl("hyprpaper", "wallpaper", f",{path}")
