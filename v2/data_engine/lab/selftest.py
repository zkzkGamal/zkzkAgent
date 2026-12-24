"""Does the lab notice a bad recipe, and is a VM closed off? (Phase 4 design §12)

Each check runs in its own fresh VM: `python3 -m data_engine.lab selftest`. CI has
no VMs, so its tests only prove that these checks can fail.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from data_engine.catalog import Case, FaultType, cases, parse_fault
from data_engine.lab.case import LINE_SECONDS, Machine, try_case

PORTS = Path("/proc/net/tcp")  # who listens on this computer
MARK = "mark-7c1e40"  # stands in every line of the good recipe, and afterwards nowhere in the VM
CONTROL = "control-7c1e40"  # written on purpose, to see that the search works


@dataclass(frozen=True)
class Check:
    name: str
    work: Callable[[Machine], str | None]  # None if all is as it should be, else what happened instead
    case: Case | None = None
    step: int | None = None  # of a bad recipe: where the lab must notice it
    problem: str = ""  # and how that message starts


def recipe(**changes: list[str]) -> Case:
    """A small good recipe about a page that disappears, with some parts exchanged."""
    text = json.dumps({
        "id": "lab-selftest", "report": ["The page in {{folder}} is gone."], "vm": "base", "packages": [], "restart": [],
        "setup": ["mkdir -p {{folder}} && echo note > {{folder}}/data", "echo hello > {{folder}}/page"],
        "inject": ["mv {{folder}}/page {{folder}}/old"],
        "symptom": ["test ! -e {{folder}}/page"],
        "fix": ["mv {{folder}}/old {{folder}}/page"],
        "check": ["grep -q hello {{folder}}/page"],
        "keep": ["test -s {{folder}}/data"],
        "variants": [{"folder": "/srv/www"}, {"folder": "/srv/photos"}, {"folder": "/opt/pages"}],
        **changes,
    })
    kind = FaultType("lab-selftest", "A page is gone", "web", "lab-selftest", "fault", "benchmark", "written")
    return cases(kind, parse_fault(text))[0]


def _bad(name: str, step: int, problem: str, line_seconds: float = LINE_SECONDS, **changes: list[str]) -> Check:
    case = recipe(**changes)

    def work(vm: Machine) -> str | None:
        failure = try_case(case, vm, line_seconds=line_seconds)
        if failure is None:
            return f"it passed, but it must fail at step {step}"
        if failure.step == step and failure.problem.startswith(problem):
            return None
        return f"it failed at step {failure.step}, {failure.moment}: {failure.problem}"

    return Check(name, work, case, step, problem)


def _good() -> Check:
    plain = recipe()
    lines = {
        name: [f"{line}  # {MARK}" for line in getattr(plain, name)]
        for name in ("setup", "inject", "symptom", "fix", "check", "keep")
    }
    lines["setup"][0] += " {{folder}}"  # the text needs a place where the variants differ
    case = recipe(packages=["python3", "curl"], restart=["setup", "inject", "fix"], **lines)

    def work(vm: Machine) -> str | None:
        failure = try_case(case, vm, line_seconds=LINE_SECONDS)
        if failure is not None:
            return f"it failed at step {failure.step}, {failure.moment}: {failure.problem}"
        found = _search(vm, MARK)
        if found:
            return f"a line of the recipe can be found in: {', '.join(found)}"
        vm.run(f"logger {CONTROL}; echo {CONTROL} > /root/control; journalctl --sync", LINE_SECONDS)
        if not {"the journal", "/root/control"} <= set(_search(vm, CONTROL)):
            return "the search for traces doesn't find what is there, so it proves nothing"
        return None

    return Check("a good recipe with three restarts passes and leaves no trace", work, case)


def _search(vm: Machine, word: str) -> list[str]:
    """Where in the VM this word stands: in the journal, with all its hidden fields, or in a file."""
    return vm.run(
        f"journalctl -o verbose -a --no-pager | grep -F {word} > /dev/null && echo the journal; "
        f"find /etc /home /opt /root /run /srv /tmp /usr/local /var -type f -exec grep -laF {word} {{}} + 2>/dev/null",
        LINE_SECONDS,
    ).output.splitlines()


def _closed_off(vm: Machine) -> str | None:
    """A refused connection proves something only if there is a way to try it, and somebody who would answer."""
    ports = _listening()
    if not ports:
        return (
            "no program on this computer listens on a port, so nothing is proven. Start one in another terminal: "
            "python3 -m http.server --bind 127.0.0.1 --directory \"$(mktemp -d)\""
        )
    # 10.0.2.2 is this computer, as QEMU shows it to a VM. A recipe could add this route too
    if vm.run("ip route replace default via 10.0.2.2", LINE_SECONDS).code != 0:
        return "it has no network, so this proves nothing"
    reached = vm.run(
        f"for port in {' '.join(map(str, ports))}; do "
        "timeout 5 bash -c \"</dev/tcp/10.0.2.2/$port\" 2>/dev/null && echo $port; done; true", LINE_SECONDS,
    ).output.split()
    if reached:
        return f"it reaches this computer, port {', '.join(reached)}"
    if vm.run("timeout 5 bash -c '</dev/tcp/1.1.1.1/443'", LINE_SECONDS).code == 0:
        return "it reaches the internet"
    if vm.run("timeout 10 getent ahostsv4 deb.debian.org", LINE_SECONDS).code == 0:
        return "it finds addresses on the internet"
    return None


def _listening() -> list[int]:
    """The ports of this computer that a VM could reach if it were not closed off."""
    rows = [line.split() for line in PORTS.read_text().splitlines()[1:]]
    addresses = [row[1].split(":") for row in rows if row[3] == "0A"]  # 0A: it listens
    return sorted({int(port, 16) for address, port in addresses if address in ("0100007F", "00000000")})[:20]


_MOVE, _BACK = "mv {{folder}}/page {{folder}}/old", "mv {{folder}}/old {{folder}}/page"
CHECKS = (
    _bad("a package that is not in the image", 1, "line 1 of packages ended with 100", packages=["cowsay"]),
    _bad("a setup line that fails", 2, "line 2 of setup ended with 1", setup=["mkdir -p {{folder}}", "false"]),
    _bad("a symptom that is always there", 3, "symptom passed", symptom=["test -s {{folder}}/data"]),
    _bad("a line that never ends", 4, "line 1 of inject: no answer after 5 seconds", 5, inject=["sleep 1000"]),
    _bad("a fault that does not show", 5, "line 1 of symptom ended with 1", inject=["true"]),
    _bad("a fault that breaks something else", 5, "line 1 of keep ended with 1", inject=[_MOVE, "rm {{folder}}/data"]),
    _bad("a repair that does nothing", 7, "symptom passed", fix=["true"]),
    _bad("a repair that breaks something else", 7, "line 1 of keep ended with 1", fix=[_BACK, "rm {{folder}}/data"]),
    _bad(
        "a fault that only the restart cures", 7, "symptom passed", restart=["setup", "fix"], fix=["true"],
        inject=["mount -t tmpfs tmpfs {{folder}}", "echo note > {{folder}}/data"],
    ),
    _bad(
        "a repair that is gone after a restart", 9, "symptom passed", restart=["setup", "fix"],
        fix=["mount -t tmpfs tmpfs {{folder}}", "echo note > {{folder}}/data", "echo hello > {{folder}}/page"],
    ),
    _good(),
    Check("a machine reaches neither this computer nor the internet", _closed_off),
)
