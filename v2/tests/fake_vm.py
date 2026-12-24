"""Stands in for QEMU in the tests of lab/machine.py: it answers over the two pipes and never runs a line.

  fake_vm.py MODE SERIAL PIPE

A line's answer is the line itself, so a test sees what arrived.
"""

import json
import sys
import time

mode, serial, pipe = sys.argv[1:]
requests, answers = open(f"{pipe}.in", "rb"), open(f"{pipe}.out", "wb", buffering=0)
boots = 0


def say(**fields):
    answers.write(json.dumps(fields).encode() + b"\n")


def ready(name=serial):
    global boots
    boots += 1
    say(ready=name, boot=f"boot-{boots}")


if mode == "never starts":
    time.sleep(60)
if mode == "ends at once":
    sys.exit("qemu: a made-up reason")
ready("linux-ai-another" if mode == "another machine" else serial)
for text in requests:
    request = json.loads(text)
    if "terminal" in request:
        folder = pipe.removesuffix("lab")
        with open(f"{folder}shell.in", "rb", buffering=0) as keys, open(f"{folder}shell.out", "wb", buffering=0) as screen:
            screen.write(b"%(term)s %(rows)d %(columns)d\n" % {name.encode(): value if type(value) is int else value.encode()
                                                              for name, value in request["terminal"].items()})
            while (typed := keys.read(4096)) not in (b"exit", b"reboot", b"poweroff"):
                screen.write(typed.upper())
            screen.write(b"bye\n")
        if typed == b"poweroff":
            sys.exit(0)
        ready() if typed == b"reboot" else say(id=request["id"], code=0, output="")
        continue
    line, number = request["line"], request["id"]
    if line == "systemctl reboot --no-block":
        if mode == "ends at a restart":
            sys.exit(0)
        if mode == "does not come back":
            time.sleep(60)
        if mode == "its program starts twice":
            say(ready=serial, boot=f"boot-{boots}")  # still the old start of the machine
        ready()
    elif line == "systemctl poweroff --no-block":
        sys.exit(0)
    elif line == "no answer":
        say(id=number, note=f"no answer after {request['seconds']:g} seconds", output="so far")
    elif line == "silence":
        time.sleep(60)
    elif line == "end":
        sys.exit(0)
    elif line == "odd":
        answers.write(b"\xff{not json\n")
    elif line == "restarts on its own":
        ready()
    elif line == "ends the helper":
        say(ready=serial, boot=f"boot-{boots}")  # it started again, the machine did not
    elif line == "late answer":
        say(id=number - 1, code=9, output="of an earlier line")
        say(id=number, code=0, output="its own")
    else:
        say(id=number, code=0, output=line)
