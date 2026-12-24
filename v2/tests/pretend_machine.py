"""A pretend machine for the tests of the lab: no VM is started and no recipe is run."""

from data_engine.lab.case import MachineError, Result

INSTALL = "DEBIAN_FRONTEND=noninteractive apt-get install -y --no-download "


class PretendMachine:
    """A tiny machine that is only a set of facts. Its lines: `set X`, `unset X`, `is X`, `not X`, `end N`, `hang`.
    A restart forgets every fact whose name starts with `temporary`."""

    def __init__(self, seconds_per_line=0, comes_back=True):
        self.facts = set()
        self.ran = []
        self.now = 0
        self.seconds_per_line = seconds_per_line
        self.comes_back = comes_back

    def run(self, line, seconds):
        assert seconds == 180
        self.ran.append(line)
        self.now += self.seconds_per_line
        if line.startswith(INSTALL):
            return Result(100 if "nowhere" in line else 0, "apt says something\n")
        word, _, fact = line.partition(" ")
        if word == "hang":
            return Result(None, "so far", "no answer after 180 seconds")
        if word == "end":
            return Result(int(fact), "went wrong\n")
        if word == "set":
            self.facts.add(fact)
        elif word == "unset":
            self.facts.discard(fact)
        return Result(int((fact not in self.facts) if word == "is" else (fact in self.facts) if word == "not" else 0), "")

    def restart(self):
        self.ran.append("RESTART")
        if not self.comes_back:
            raise MachineError("it did not come back after a restart")
        self.facts = {fact for fact in self.facts if not fact.startswith("temporary")}
