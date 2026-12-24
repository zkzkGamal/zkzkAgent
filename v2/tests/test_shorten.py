"""Shortening command output for a small model on a weak CPU (Phase 3 design §5 and §7)."""

import random
import re
import time

import pytest

from linux_ai.domain.shorten import (
    FIRST_LOOK_CHARS,
    STEP_CHARS,
    Kind,
    cut,
    fold_traces,
    group_repeats,
    kind_of,
    safe,
    shares,
    shorten,
    squeeze,
)


def test_limits():
    assert (FIRST_LOOK_CHARS, STEP_CHARS) == (2_000, 1_000)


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


@pytest.mark.parametrize("words, also", [
    (["EXT4-fs error (device sda1): bad", "EXT4-fs error (device sda2): bad"], "sda2"),
    (["eth0: link is down", "eth1: link is down", "eth0: link is down"], "eth1"),
    (["mount /dev/nvme0n1p2 failed", "mount /dev/nvme1n1p2 failed"], "/dev/nvme1n1p2"),
    (["no answer from 10.0.0.1:53", "no answer from 10.0.0.9:53"], "10.0.0.9:53"),
    (["usb 1-2: device not accepting address 5", "usb 3-1: device not accepting address 7"], "3-1"),
    (["usb 1-1.2: reset", "usb 1-1.4: reset"], "1-1.4"),
    (["php7.4-fpm.service: failed", "php8.2-fpm.service: failed"], "php8.2-fpm.service"),
    (["sda1 full", "sda2 full", "sda3 full", "sda4 full"], "sda2, sda3, sda4"),
    (["sda1 full", "sda2 full", "sda3 full", "sda4 full", "sda5 full", "sda6 full"], "sda2, sda3, sda4 and 2 more"),
    ([f"/srv/{'x' * 60}/1 full", f"/srv/{'x' * 60}/2 full"], "1 more"),  # too long to show
    (["no route to 2001:db8::1", "no route to 2001:db8::2"], "2001:db8::2"),
    (["from 2001:db8:0:1:1:1:1:1/64", "from 2001:db8:0:1:1:1:1:9/64"], "2001:db8:0:1:1:1:1:9/64"),
    # A name with an id or a date in it is only counted: often it is another one in every line
    (["enx001122334455: link is down", "enx001122334466: link is down"], "1 more"),
    (["backup-20261201.tar is broken", "backup-20261202.tar is broken"], "1 more"),
    (["run-r3fa94b2c11.scope failed", "run-r3fa94b2c12.scope failed", "run-r3fa94b2c13.scope failed"], "2 more"),
    (["sda1 of vg-3fa94b2c11 full", "sda2 of vg-3fa94b2c12 full"], "sda2 and 1 more"),
])
def test_a_joined_line_names_the_other_devices_and_addresses(words, also):
    # without this, the line says that sda1 has every error, and sda2 is never seen
    log = "\n".join(f"Dec 17 10:00:0{second} kernel: {text}" for second, text in enumerate(words))
    first = f"Dec 17 10:00:00 kernel: {words[0]}"
    assert group_repeats(log) == f"{first} ({len(words)} times, last 10:00:0{len(words) - 1}, also {also})"


@pytest.mark.parametrize("text", [
    "app[{n}]: retry {n}", "took {n}ms", "sector {n}, {n}.5MB left", "at 0xffff8{n}", "id 3fa94b{n}c",
    "pid={n} uid={n}", "id fa94b2c{n}", "[{n}.104] slow", "on 2026-12-{n} at 10:00:{n}",
    "uuid fa94b2c1-77aa-4b2c-8f01-3fa94b2c01{n}",
])
def test_a_joined_line_does_not_name_plain_numbers_and_ids(text):
    log = "\n".join(f"Dec 17 10:00:01 x: {text.format(n=n)}" for n in (11, 12, 13))
    assert group_repeats(log).endswith("(3 times, last 10:00:01)")


@pytest.mark.parametrize("lines", [
    ["a" * 24_000 + " 1", "a" * 24_000 + " 2"],
    ["x " + "1" * 100_000, *["x 1"] * 6_000],
    [" ".join(f"sd{letter}{n}" for n in range(3_000) for letter in "abc") + f" sdd{last}" for last in range(8)],
    ["1" + ":" * 24_000 + "x 1", "1" + ":" * 24_000 + "x 2"],
], ids=["one long word", "a long first line", "many names", "almost an address"])
def test_no_log_makes_it_slow(lines):
    """Any program can write such lines, and nothing stops the shortening after a time."""
    start = time.monotonic()
    shorten("\n".join(f"Dec 17 10:00:01 app: {line}" for line in lines), Kind.LOG, STEP_CHARS)
    assert time.monotonic() - start < 2  # it takes about a tenth of a second


def test_names_without_a_time():
    assert group_repeats("sda1 full\nsda2 full") == "sda1 full (2 times, also sda2)"


# As Debian 13 writes them (measured in a VM); the functions are fewer here.
TRACE = ["Call Trace:", " <TASK>", " dump_stack_lvl+0x5d/0x80", " ? __pfx_kthread+0x10/0x10",
         "RIP: 0033:0x7f4410357c00", " </TASK>"]


def kernel(*lines, host=""):
    return [f"Dec 24 13:50:27 {host}kernel: {line}" for line in lines]


def test_a_kernel_error_in_the_middle_of_a_trace_stays():
    error = "EXT4-fs error (device sda1): reading lblock 0"  # another processor can write at the same time
    log = "\n".join(kernel(*TRACE[:3], error, *TRACE[3:]))
    assert fold_traces(log).split("\n") == kernel("(stack trace, 6 lines not shown)", error)


def test_the_place_of_the_next_crash_stays():
    crash = "RIP: 0010:nv_open+0x1/0x2 [nvidia]"  # a trace that never ended must not swallow it
    log = "\n".join(kernel(*TRACE[:3], "BUG: kernel NULL pointer dereference", crash, *TRACE))
    assert fold_traces(log).split("\n") == kernel(
        "(stack trace, 3 lines not shown)", "BUG: kernel NULL pointer dereference", crash,
        "(stack trace, 6 lines not shown)",
    )


def test_real_trace_lines_are_recognized():
    log = "\n".join(kernel(
        "Call Trace:", " <IRQ>", " nf_hook+0x1/0x2 [nf_tables]", " </IRQ>", " <TASK>", " do_idle+0x269/0x2a0",
        "RIP: 0033:0x7f44", "Code: Unable to access opcode bytes at 0x7f44.", "RSP: 002b:00007ffd EFLAGS: 00000246",
        "RAX: ffff RBX: 0000 RCX: 0000", "RDX: 0", "RBP: 0", "R10: 0", "R13: 0", " </TASK>",
    ))
    assert fold_traces(log).split("\n") == kernel("(stack trace, 15 lines not shown)")


# the journal without the name of the machine, /var/log/kern.log with it
@pytest.mark.parametrize("host", ["", "laptop "])
def test_a_stack_trace_becomes_one_line(host):
    log = kernel("python3 invoked oom-killer", *TRACE, "Memory cgroup out of memory: Killed process 9", host=host)
    assert fold_traces("\n".join(log)).split("\n") == kernel(
        "python3 invoked oom-killer", "(stack trace, 6 lines not shown)",
        "Memory cgroup out of memory: Killed process 9", host=host,
    )


def test_a_stack_trace_with_the_kernels_own_clock():
    log = kernel(*(f"[   12.34567{at}] {line}" for at, line in enumerate(TRACE)))
    assert fold_traces("\n".join(log)).split("\n") == kernel("[   12.345670] (stack trace, 6 lines not shown)")


def test_a_trace_without_an_end_hides_only_its_functions():
    functions = [" dump_backtrace+0x9c/0x128", " show_stack+0x20/0x38"]
    log = kernel("Call trace:", *functions, "EXT4-fs error (device sda1)", *TRACE)
    assert fold_traces("\n".join(log)).split("\n") == kernel(
        "(stack trace, 3 lines not shown)", "EXT4-fs error (device sda1)", "(stack trace, 6 lines not shown)",
    )


def test_a_trace_hides_no_line_of_another_program():
    trace = kernel(*TRACE)
    other = "Dec 24 13:50:27 nginx[7]: bind() to 0.0.0.0:80 failed"
    log = "\n".join([*trace[:3], other, *trace[3:]])
    assert fold_traces(log).split("\n") == [*kernel("(stack trace, 6 lines not shown)"), other]
    assert fold_traces("\n".join(["app: Call Trace:", "app:  <TASK>"])) == "app: Call Trace:\napp:  <TASK>"


def test_traces_are_folded_in_logs_only():
    log = "\n".join(kernel(*TRACE, *TRACE))
    assert shorten(log, Kind.LOG, 500) == (
        "Dec 24 13:50:27 kernel: (stack trace, 6 lines not shown) (2 times, last 13:50:27)"
    )
    assert shorten(log, Kind.EXACT, 5000) == log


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
