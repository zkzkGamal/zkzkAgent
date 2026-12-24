"""Looking at the sound must not start it.

On Debian 13, `wpctl status` and `pactl info` start a stopped sound service through its
socket, so looking would hide the problem (measured in Phase 4). Asking systemd whether
the service is running starts nothing. Pure: no I/O.
"""

from __future__ import annotations

# program -> the question to ask first; it ends with 0 if one of the services is running
SOUND_RUNNING: dict[str, tuple[str, ...]] = {
    "wpctl": ("systemctl", "--user", "is-active", "pipewire.service"),
    "pactl": ("systemctl", "--user", "is-active", "pipewire-pulse.service", "pulseaudio.service"),
}
SOUND_STOPPED = "not run: the sound service is not running for this user, and this command would start it"
