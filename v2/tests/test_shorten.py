"""Shortening command output for a small model on a weak CPU (Phase 3 design §5 and §7)."""

import random
import re

import pytest

from linux_ai.domain.shorten import (
    FIRST_LOOK_CHARS,
    STEP_CHARS,
    Kind,
    cut,
    group_repeats,
    kind_of,
    safe,
    shares,
    shorten,
    squeeze,
)


def test_limits():
    assert (FIRST_LOOK_CHARS, STEP_CHARS) == (1_600, 1_000)


@pytest.mark.parametrize("text, shown", [
    ("\x1b[31mred", "\\x1b[31mred"),  # a terminal code can't repaint the user's screen
    ("rm \u202egol.old", "rm \\u202egol.old"),  # a hidden character that reverses the text after it
    ("a\u2028b\U000e0041", "a\\u2028b\\U000e0041"),
    ("10%\r100%", "10%\\x0d100%"),
    ("one\r\ntwo\n", "one\ntwo\n"),
    ("a\tb\nc", "a\tb\nc"),
    ("\u0645\u0644\u0641 caf\u00e9", "\u0645\u0644\u0641 caf\u00e9"),  # visible letters of any script stay
])
def test_safe(text, shown):
    assert safe(text) == shown


def test_repeats_become_one_line():
    log = "\n".join(f"Dec 17 10:{minute:02}:10 app[{900 + minute}]: retry {minute}" for minute in range(22, 53))
    assert group_repeats(log) == "Dec 17 10:22:10 app[922]: retry 22 (31 times, last 10:52:10)"


def test_groups_keep_the_order_of_their_first_line():
    log = "disk error 1\nnginx failed\ndisk error 2\n\ndisk error 3"
    assert group_repeats(log) == "disk error 1 (3 times)\nnginx failed"  # no time in the lines, so none shown


def test_last_time_on_another_day_shows_the_day():
    log = "Dec 30 23:59:01 cron[1]: no space\nJan  2 00:10:05 cron[7]: no space"
    assert group_repeats(log) == "Dec 30 23:59:01 cron[1]: no space (2 times, last Jan  2 00:10:05)"


def test_other_time_formats_and_ids_are_grouped():
    log = (
        "2026-12-17T10:00:01.12+02:00 app: 0xffff8a of 3fa94b2c01\n"
        "2026-12-17T11:30:00.99+02:00 app: 0xffff9b of 77aa4b2c0f"
    )
    assert group_repeats(log).endswith("(2 times, last 11:30:00)")
    log = "2026/12/17 10:00:01 [error] 88#88: refused\n2026/12/17 10:00:09 [error] 90#90: refused"
    assert group_repeats(log).endswith("(2 times, last 10:00:09)")


def test_different_words_are_not_grouped():
    log = "nginx: port in use\nnginx: bad config\napache2: port in use"
    assert group_repeats(log) == log


def test_squeeze():
    assert squeeze("  PID USER   %CPU\n    1 root    0.0\n") == "PID USER %CPU\n1 root 0.0"


def test_cut_keeps_both_ends():
    text = "\n".join(f"line {n}" for n in range(1, 501))
    short = cut(text, 200)
    assert len(short) <= 200
    lines = short.split("\n")
    assert (lines[0], lines[-1]) == ("line 1", "line 500")
    marker = [line for line in lines if line.startswith("\u2026")]
    assert marker == [f"\u2026 (cut {500 - (len(lines) - 1)} lines here)"]  # the number is right


def test_cut_leaves_short_text_alone():
    assert cut("one\ntwo", 60) == "one\ntwo"
    assert cut("x" * 60, 60) == "x" * 60


def test_cut_one_line():
    text = "a" * 30 + "\n" + "b" * 500 + "\n" + "c" * 30
    assert cut(text, 100) == "a" * 30 + "\n\u2026 (cut 1 line here)\n" + "c" * 30


def test_cut_inside_an_enormous_line():
    text = "start " + "x" * 1_000_000 + " end"
    short = cut(text, 1_000)
    assert len(short) <= 1_000
    assert short.startswith("start x") and short.endswith("x end")
    marker = re.search("\u2026 \\(cut ([0-9]+) characters here\\) \u2026", short)
    assert int(marker[1]) == len(text) - (len(short) - len(marker[0]))  # the number is right


def test_cut_keeps_an_end_that_is_one_long_line():
    text = "\n".join(["first", *["middle"] * 100, "x" * 5_000 + " last words"])
    short = cut(text, 300)
    assert len(short) <= 300
    assert short.startswith("first\nmiddle") and short.endswith("x last words")


def test_cut_needs_room_for_its_marker():
    with pytest.raises(ValueError):
        cut("x" * 100, 59)


@pytest.mark.parametrize("limit, sizes, given", [
    (1600, [20, 20, 900, 900], (20, 20, 780, 780)),  # what the short ones leave goes to the long ones
    (1000, [100, 200, 300], (100, 200, 300)),
    (1600, [5000, 10], (1590, 10)),
    (100, [], ()),
])
def test_shares(limit, sizes, given):
    assert shares(limit, sizes) == given


def test_shares_never_give_more_than_there_is():
    assert sum(shares(10, [5, 5, 5])) == 10


@pytest.mark.parametrize("command, kind", [
    ("journalctl -u nginx -n 30", Kind.LOG),
    ("tail -n 50 /var/log/nginx/error.log", Kind.LOG),
    ("grep -i error /var/log/syslog", Kind.LOG),
    ("journalctl --list-boots", Kind.TABLE),  # its lines differ only in numbers, and each one matters
    ("journalctl -F _SYSTEMD_UNIT", Kind.EXACT),
    ("journalctl --disk-usage", Kind.EXACT),
    ("df -h", Kind.TABLE), ("free -m", Kind.TABLE), ("ps aux", Kind.TABLE), ("ss -tulnp", Kind.TABLE),
    ("ip -br a", Kind.TABLE), ("lsblk -f", Kind.TABLE), ("findmnt", Kind.TABLE), ("top -bn1", Kind.TABLE),
    ("swapon --show", Kind.TABLE), ("lsof -i", Kind.TABLE), ("lvs", Kind.TABLE),
    ("systemctl list-units", Kind.TABLE), ("systemctl --failed", Kind.TABLE), ("systemctl status nginx", Kind.TABLE),
    ("systemctl cat nginx", Kind.EXACT),  # a file: the model needs its exact text to repair it
    ("cat /etc/nginx/nginx.conf", Kind.EXACT), ("ls -l /var/log/nginx", Kind.EXACT), ("nginx -t", Kind.EXACT),
])
def test_kind_of(command, kind):
    assert kind_of(tuple(command.split())) is kind


def test_settings_files_keep_their_spaces():
    text = "network:\n  ethernets:\n    eth0:\n      dhcp4: true\n"
    assert shorten(text, Kind.EXACT, 1_000) == text.rstrip("\n")


def test_rare_error_survives():
    lines = [f"Dec 17 10:00:00 app[{n}]: still waiting" for n in range(10_000)]
    lines.insert(5_000, "Dec 17 10:00:00 kernel: I/O error on sda")
    short = shorten("\n".join(lines), Kind.LOG, 1_000)
    assert "I/O error on sda" in short and "(10000 times" in short
    assert len(short) <= 1_000


def test_any_text_fits():
    rng = random.Random(20261223)
    letters = "ab 1\n\n\t\r\x1b\x00\u202e\u2028\u0645\U000e0041\ud800[]"
    for _ in range(2_000):
        text = "".join(rng.choices(letters, k=rng.randint(0, 400)))
        limit = rng.randint(60, 200)
        for kind in Kind:
            short = shorten(text, kind, limit)
            assert len(short) <= limit
            assert not set(short) & set("\r\x1b\x00\u202e\u2028\U000e0041\ud800")
