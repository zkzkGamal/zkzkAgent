"""Following a path on this machine, with a time limit: a network disk that is gone never answers."""

import os
import time

import pytest

from linux_ai.domain.read_only import classify
from linux_ai.infrastructure.paths import TimedPaths
from zkzk_shared.domain.command_policy import Tier


class NeverAnswers:
    """A disk that is gone: the lookup goes on for ever. It writes down which process asks."""

    def __init__(self, note):
        self.note = note

    def real(self, path):
        self.note.write_text(str(os.getpid()))
        while True:
            time.sleep(60)

    def below(self, folder, most):
        self.real(folder)


def test_links_are_followed_as_the_command_will(tmp_path):
    (tmp_path / "link").symlink_to("/etc/shadow")
    here = os.getcwd()
    assert TimedPaths().real(f"{tmp_path}/link") == "/etc/shadow"
    assert TimedPaths().real("/proc/self/cwd/etc/shadow") == "/etc/shadow"  # commands run in /
    assert TimedPaths().real("etc/hostname") == "/etc/hostname"
    assert os.getcwd() == here


def test_a_folder_is_looked_through(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "link").symlink_to("/etc/shadow")
    found = TimedPaths().below(str(tmp_path), 10)
    assert sorted(found) == sorted((f"{tmp_path}/sub", f"{tmp_path}/sub/link", "/etc/shadow"))
    assert TimedPaths().below(str(tmp_path), 1) is None  # too many


def test_a_long_list_and_strange_names_come_back_whole(tmp_path):
    names = {f"{i:04}-{'x' * 200}" for i in range(1500)} | {os.fsdecode(b"not-utf8-\xff"), "two\nlines"}
    for name in names:
        (tmp_path / name).touch()
    assert set(TimedPaths().below(str(tmp_path), 5000)) == {f"{tmp_path}/{name}" for name in names}


@pytest.mark.parametrize("ask", [lambda paths: paths.real("/mnt/nas/x"), lambda paths: paths.below("/mnt/nas", 9)])
def test_a_disk_that_never_answers_is_given_up(ask, tmp_path):
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        ask(TimedPaths(NeverAnswers(tmp_path / "pid"), timeout=0.5))
    assert 0.4 < time.monotonic() - start < 3
    asking = int((tmp_path / "pid").read_text())
    assert asking != os.getpid()
    with pytest.raises(ProcessLookupError):  # nothing is left behind
        os.kill(asking, 0)


def test_a_lookup_that_fails_is_an_error_and_not_an_answer():
    with pytest.raises(OSError):
        TimedPaths().real("/tmp/\0")


@pytest.mark.parametrize("command", ["cat /mnt/nas/list", "head -n 5 /mnt/nas/list", "grep -r x /mnt/nas"])
def test_a_command_whose_path_cannot_be_followed_is_not_read_only(command, tmp_path):
    verdict = classify(command, TimedPaths(NeverAnswers(tmp_path / "pid"), timeout=0.3))
    assert verdict.tier is Tier.DANGEROUS
    assert verdict.argv is None
    assert "did not answer" in verdict.reason and "/mnt/nas" in verdict.reason
