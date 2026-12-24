"""Looking at the machine and fitting what was seen into the budget (Phase 3 design §5 and §6)."""

import random

import pytest

from linux_ai.application.observe import command_blocks, first_look, look
from linux_ai.domain.collectors import COLLECTOR_SPECS
from linux_ai.domain.ran import Ran
from linux_ai.domain.read_only import classify
from linux_ai.domain.reply import COLLECTORS
from linux_ai.domain.shorten import FIRST_LOOK_CHARS, STEP_CHARS
from fake_paths import NO_LINKS
from samples import HEALTHY, FakeShell, ok


def heads(text):
    """The first word of each block."""
    return tuple(block.split("\n")[0].split(":")[0] for block in text.split("\n\n"))


def test_first_look_at_a_healthy_machine():
    text = first_look(FakeShell())
    assert heads(text) == COLLECTORS
    assert "errors: none\n\nfailed_units: none\n\nkernel: none\n\ndisk\nFilesystem Size Used " in text
    assert "Mem: 7941 1200 5100 12 1641 6500" in text  # tables lose the spaces that align them
    assert len(text) < 1_000  # a healthy machine doesn't fill the budget


def test_first_look_runs_each_command_once():
    shell = FakeShell()
    first_look(shell)
    assert shell.ran == [command for spec in COLLECTOR_SPECS.values() for command in spec.commands]


def flood(lines):
    words = ("disk", "net", "app", "bus", "usb", "gpu", "fan", "cron", "mail", "print")
    rng = random.Random(1)
    return "".join(f"Dec 17 10:00:00 app[1]: {' '.join(rng.choices(words, k=9))}\n" for _ in range(lines))


def test_one_loud_collector_does_not_push_the_others_out():
    quiet = first_look(FakeShell())
    loud = first_look(FakeShell(errors=(ok(flood(500)),)))
    assert len(loud) <= FIRST_LOOK_CHARS == 2_000
    assert heads(loud) == COLLECTORS
    without_errors = [block for block in quiet.split("\n\n") if not block.startswith("errors")]
    assert [block for block in loud.split("\n\n") if not block.startswith("errors")] == without_errors  # nothing lost
    assert len(loud) > FIRST_LOOK_CHARS - 150  # and the loud one gets what the others leave


def test_everything_loud_still_fits():
    rans = {name: tuple(Ran(0, flood(300)) for _ in spec.commands) for name, spec in COLLECTOR_SPECS.items()}
    text = first_look(FakeShell(**rans))
    assert len(text) <= FIRST_LOOK_CHARS
    assert heads(text) == COLLECTORS


def test_looking_again_has_the_limit_of_a_step():
    shell = FakeShell(errors=(ok(flood(500)),))
    text = look(shell, ("errors", "disk"))
    assert heads(text) == ("errors", "disk")
    assert STEP_CHARS - 150 < len(text) <= STEP_CHARS


def test_a_name_given_twice_is_looked_at_once():
    shell = FakeShell()
    assert look(shell, ("disk", "errors") * 20) == look(FakeShell(), ("disk", "errors"))
    assert len(shell.ran) == len(set(shell.ran))


def test_command_blocks():
    shell = FakeShell(commands={
        ("nginx", "-t"): Ran(1, 'nginx: [emerg] unexpected "}" in /etc/nginx/sites-enabled/app:13\n'),
        ("systemctl", "is-active", "nginx"): ok("inactive\n"),
        ("cat", "/mnt/nas/list"): Ran(None, "first line\n", "stopped after 10 seconds: the end may be missing"),
    })
    assert command_blocks(shell, [
        ("nginx  -t", ("nginx", "-t")),
        ("systemctl is-active nginx", ("systemctl", "is-active", "nginx")),
        ("cat /mnt/nas/list", ("cat", "/mnt/nas/list")),
    ]) == (
        '$ nginx  -t\nexit 1\nnginx: [emerg] unexpected "}" in /etc/nginx/sites-enabled/app:13\n\n'
        "$ systemctl is-active nginx\nexit 0\ninactive\n\n"
        "$ cat /mnt/nas/list\nstopped after 10 seconds: the end may be missing\nfirst line"
    )


def test_only_the_checked_words_run():
    shell = FakeShell(commands={("cat", "/srv/my file"): ok("hello\n")})
    text = command_blocks(shell, [("cat '/srv/my file'", ("cat", "/srv/my file"))])
    assert text == "$ cat '/srv/my file'\nexit 0\nhello"  # shown as typed
    assert shell.ran == [("cat", "/srv/my file")]  # run as checked


def test_command_without_output():
    shell = FakeShell(commands={("swapon", "--show"): ok("")})
    assert command_blocks(shell, [("swapon --show", ("swapon", "--show"))]) == "$ swapon --show\nexit 0"


SOUND = [
    ("wpctl status", ("systemctl", "--user", "is-active", "pipewire.service")),
    ("pactl info", ("systemctl", "--user", "is-active", "pipewire-pulse.service", "pulseaudio.service")),
]


@pytest.mark.parametrize("command, ask", SOUND)
@pytest.mark.parametrize("answer", [Ran(3, "inactive\n"), Ran(3, "failed\n"), Ran(None, "", "not installed")])
def test_looking_at_the_sound_does_not_start_it(command, ask, answer):
    # measured on Debian 13: `wpctl status` starts a stopped sound service through its socket
    words = tuple(command.split())
    shell = FakeShell(commands={ask: answer, words: ok("Audio\n")})
    assert command_blocks(shell, [(command, words)]) == (
        f"$ {command}\nnot run: the sound service is not running for this user, and this command would start it"
    )
    assert shell.ran == [ask]


@pytest.mark.parametrize("command, ask", SOUND)
def test_a_running_sound_service_is_looked_at(command, ask):
    words = tuple(command.split())
    shell = FakeShell(commands={ask: ok("active\n"), words: ok("Audio\n")})
    assert command_blocks(shell, [(command, words)]) == f"$ {command}\nexit 0\nAudio"


def test_the_question_about_the_sound_service_is_read_only():
    for _, ask in SOUND:
        assert classify(" ".join(ask), NO_LINKS).argv == ask


def test_command_output_is_shortened_by_its_kind():
    log = "".join(f"Dec 17 10:00:{n:02} app[{n}]: retry\n" for n in range(40))
    shell = FakeShell(commands={("journalctl", "-u", "app"): ok(log), ("cat", "/etc/x.yaml"): ok("a:\n  b: 1\n")})
    text = command_blocks(shell, [
        ("journalctl -u app", ("journalctl", "-u", "app")), ("cat /etc/x.yaml", ("cat", "/etc/x.yaml")),
    ])
    assert "retry (40 times, last 10:00:39)" in text
    assert text.endswith("a:\n  b: 1")


def test_three_long_commands_with_long_output_fit():
    typed = [f"grep -n {'x' * 285} /etc/f{n}" for n in range(3)]  # the longest a reply allows is 300 characters
    shell = FakeShell(commands={tuple(command.split()): ok(flood(300)) for command in typed})
    text = command_blocks(shell, [(command, tuple(command.split())) for command in typed])
    assert len(text) <= STEP_CHARS
    blocks = text.split("\n\n")
    assert len(blocks) == 3
    for block in blocks:
        lines = block.split("\n")
        assert lines[0].startswith("$ grep -n xxx") and lines[1] == "exit 0" and len(lines) > 2


def test_any_output_fits():
    rng = random.Random(20261223)
    letters = "ab 1\n\n\t\r\x1b\u202e\u0645%/:"
    for _ in range(300):
        rans = {
            name: tuple(
                Ran(rng.choice((0, 1)), "".join(rng.choices(letters, k=rng.choice((0, 5, 900))))) for _ in spec.commands
            )
            for name, spec in COLLECTOR_SPECS.items()
        }
        shell = FakeShell(**rans)
        assert len(first_look(shell)) <= FIRST_LOOK_CHARS
        assert len(look(shell, COLLECTORS)) <= STEP_CHARS
    assert set(HEALTHY) == set(COLLECTORS)
