# Phase 0: Foundations Implementation Plan

> **For agentic workers:** use superpowers:executing-plans, inline in the main session. Zkaria's rule: no subagents without asking. Steps use checkbox (`- [ ]`) syntax for tracking. **Every task ends at a STOP: show Zkaria the diff and the test output, wait for his OK, then commit.**

**Goal:** Put the plan in git, mark the end of v1 with a tag, create the `shared/` package (command policy and `strip_think_tags`) and the `v2/` skeleton (`ai --version`), and add CI, without changing any v1 file.

**Architecture:** Two new src-layout Python packages next to v1: `shared/src/zkzk_shared` and `v2/src/linux_ai`. Each is split into DDD layers (`domain/`, `application/`, `infrastructure/`, plus `interfaces/` in v2), uses only the standard library, and is checked by an import-scanning test. Tests run without installing anything, through pytest's `pythonpath` setting.

**Tech Stack:** Python ≥3.10 standard library; pytest 9.1.1; setuptools ≥77 (only for `pip install -e`); GitHub Actions; pip-tools (`pip-compile --generate-hashes`); bandit; semgrep.

**Spec:** [plan/2026-12-07-linux-ai-v2-design.md](2026-12-07-linux-ai-v2-design.md), plus [CLAUDE.md](../CLAUDE.md).

## Global Constraints

- Python `>=3.10`. Dev machine: 3.10.12. CI also runs 3.13 (Debian 13).
- `shared/src/` imports only the standard library and `zkzk_shared`. `v2/src/` imports only the standard library, `zkzk_shared` and `linux_ai`.
- No v1 file changes: nothing tracked at `3df38ae` changes, except the root `.gitignore`.
- No network code in `shared/src` or `v2/src` (CLAUDE.md §10).
- `zkzk_shared` is **never** declared as a pip dependency of `linux-ai`. The name isn't on PyPI, so anyone could register it and `pip install -e v2` would fetch theirs (dependency confusion). Dev installs both folders explicitly: `pip install -e shared -e v2`.
- License for `shared/` and `v2/`: Apache-2.0, text copied from `/usr/share/common-licenses/Apache-2.0`.
- Branch: `v2-phase-0-foundations`. No pushes; Zkaria merges and pushes.
- Commit trailer, exactly: `Co-Authored-By: Claude <noreply@anthropic.com>`.
- Each test suite runs from its own folder: `python3 -m pytest tests` (v1, repo root), `cd shared && python3 -m pytest`, `cd v2 && python3 -m pytest`.

## Review Focus

Inputs no task's main tests cover that are most likely to bite. Each has a test in the task named.

1. **Odd whitespace and quoting** in a command: `"  df -h  "` must run as `("df", "-h")`; `"ls 'unterminated"` must ask, never crash. (Task 4)
2. **Path-qualified programs** (`/bin/ls`, `./ls`): could be anything, so they must ask, never count as the allow-listed `ls`. (Task 4)
3. **A newline hidden in a command** (`"ls\nrm x"`): must ask. (Task 4)
4. **Model output cut off mid-thought** (`"Answer<think>cut off"`) or reasoning with no opening tag (`"…</think>Answer"`): only the answer is shown. (Task 3)
5. **Sneaky layer breaks** in the scanner: relative imports (`from ..infrastructure import x`) and `from zkzk_shared import application` inside `domain/` must be caught. (Task 2)

---

### Task 1: Branch, plan files in git, tag `v1`

**Files:**
- Add (already written): `CLAUDE.md`, `plan/2026-12-07-linux-ai-v2-design.md`, `plan/2026-12-07-phase-0-foundations.md`, `plan/CHECKLIST.md`, `plan/diagrams/*.svg`

**Interfaces:**
- Produces: branch `v2-phase-0-foundations`; annotated tag `v1` on `3df38ae`.

- [ ] **Step 1: Create the branch**

Run: `git switch -c v2-phase-0-foundations`
Expected: `Switched to a new branch 'v2-phase-0-foundations'`

- [ ] **Step 2: Check the new files for hidden Unicode (CLAUDE.md §10)**

Run: `grep -rnP "[\x{200B}-\x{200F}\x{202A}-\x{202E}\x{2060}-\x{2064}\x{FEFF}]" CLAUDE.md plan/`
Expected: no output.

- [ ] **Step 3: STOP. Show Zkaria `git status` and the file list; wait for OK.**

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md plan/
git commit -m "docs(plan): add Linux AI v2 design, Phase 0 plan, checklist, diagrams and CLAUDE.md

Co-Authored-By: Claude <noreply@anthropic.com>"
```

- [ ] **Step 5: Tag the end of v1**

Run: `git tag -a v1 3df38ae -m "zkzkAgent v1: last commit before Linux AI (v2). Same commit as v3.3."`
Then: `git rev-list -n1 v1`
Expected: `3df38ae…` (same as `git rev-list -n1 v3.3`). The tag stays local until Zkaria runs `git push origin v1`.

---

### Task 2: `shared/` package skeleton and the import rules

**Files:**
- Create: `shared/pyproject.toml`, `shared/LICENSE`, `shared/README.md`
- Create: `shared/src/zkzk_shared/__init__.py`, `shared/src/zkzk_shared/{domain,application,infrastructure}/__init__.py`
- Create: `shared/src/zkzk_shared/infrastructure/import_rules.py`
- Test: `shared/tests/test_shared_architecture.py`
- Modify: `.gitignore` (append `.venv/` and `*.egg-info/`)

**Interfaces:**
- Produces:
  - `zkzk_shared.__version__ = "0.1.0"`
  - `zkzk_shared.infrastructure.import_rules.stdlib_violations(package_dir: pathlib.Path, allowed_roots: frozenset[str]) -> list[str]`
  - `zkzk_shared.infrastructure.import_rules.layer_violations(package_dir: pathlib.Path, layers: tuple[str, ...]) -> list[str]`
  - Each violation is the string `"<path relative to package_dir, posix> imports <name>"`, sorted, no duplicates. For `stdlib_violations`, `<name>` is the offending top-level module (`requests`). For `layer_violations`, it is the forbidden layer as `<package>.<layer>` (`pkg.infrastructure`), once per file and layer, however many names are imported from it.

`import_rules` is the one piece of new code in `shared/` that v1 doesn't have. It's here because both `shared/tests` and `v2/tests` check the same rules (design §6). It reads files, so it lives in `infrastructure/`.

- [ ] **Step 1: Write `shared/pyproject.toml`**

```toml
[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "zkzk-shared"
dynamic = ["version"]
description = "Code shared by zkzkAgent (v1) and Linux AI (v2). Standard library only."
requires-python = ">=3.10"
license = "Apache-2.0"
license-files = ["LICENSE"]
dependencies = []

[tool.setuptools.dynamic]
version = {attr = "zkzk_shared.__version__"}

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

Copy the license: `cp /usr/share/common-licenses/Apache-2.0 shared/LICENSE`. Each layer's `__init__.py` holds only a docstring saying what belongs there and what it may import (design §6). `shared/README.md`: what the package is, the three rules, the table of what's in it and who uses it (copy from design §6).

- [ ] **Step 2: Write the failing tests** in `shared/tests/test_shared_architecture.py`

```python
PKG = pathlib.Path(__file__).resolve().parents[1] / "src" / "zkzk_shared"
LAYERS = ("domain", "application", "infrastructure")

def test_shared_imports_only_stdlib():
    assert stdlib_violations(PKG, frozenset({"zkzk_shared"})) == []

def test_shared_layers_point_inward():
    assert layer_violations(PKG, LAYERS) == []

def test_scanner_catches_third_party_import(tmp_path):
    # tmp_path/pkg/domain/a.py contains "import requests"
    assert stdlib_violations(tmp_path / "pkg", frozenset({"pkg"})) == ["domain/a.py imports requests"]

def test_scanner_catches_outward_imports(tmp_path):
    # tmp_path/pkg/domain/b.py contains "from ..infrastructure import x" and "from pkg import application"
    assert layer_violations(tmp_path / "pkg", LAYERS) == [
        "domain/b.py imports pkg.application",
        "domain/b.py imports pkg.infrastructure",
    ]

def test_scanner_allows_inward_imports(tmp_path):
    # tmp_path/pkg/infrastructure/c.py contains "from ..domain import d" and "import pkg.application"
    assert layer_violations(tmp_path / "pkg", LAYERS) == []
```

Each `tmp_path` test builds its tiny package with `__init__.py` files.

- [ ] **Step 3: Run the tests and watch them fail**

Run: `cd shared && python3 -m pytest -q`
Expected: errors, `ModuleNotFoundError: No module named 'zkzk_shared.infrastructure.import_rules'`

- [ ] **Step 4: Implement `stdlib_violations` and `layer_violations`** in `import_rules.py`

Parse each `*.py` under `package_dir` with `ast`. A file's own dotted package comes from its path (`package_dir.name` plus folders; `__init__.py` is its folder's package). Resolve relative imports against it. For `from X import a, b`, record `X`, `X.a` and `X.b` (so `from pkg import application` is caught). A stdlib violation is a module whose first part is in neither `sys.stdlib_module_names` nor `allowed_roots`. A layer violation is a module in layer `layers[i]` importing `<pkg>.<layers[j]>…` with `j > i`. Files directly in the package root (`__init__.py`, `__main__.py`) are outside the layers and not checked for layers.

- [ ] **Step 5: Run the tests and watch them pass**

Run: `cd shared && python3 -m pytest -q`
Expected: `5 passed`

- [ ] **Step 6: Append to the root `.gitignore`**: `.venv/` and `*.egg-info/`

- [ ] **Step 7: STOP. Show Zkaria the diff and test output; wait for OK.**

- [ ] **Step 8: Commit**

```bash
git add shared/ .gitignore
git commit -m "feat(shared): add zkzk_shared package with DDD layers and import rule checks

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 3: `strip_think_tags` in `shared`, with the stray-tag fix

**Files:**
- Create: `shared/src/zkzk_shared/domain/text.py`
- Test: `shared/tests/test_text.py`

**Interfaces:**
- Produces: `zkzk_shared.domain.text.strip_think_tags(text: str) -> str`. v1 switches to it in Phase 9 (same name and signature as `preprocessing/strip_think_tags.py`).

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.parametrize("raw, clean", [
    ("<think>plan\nsteps</think>Hello", "Hello"),                    # same as v1
    ("  plain answer \n", "plain answer"),                             # same as v1
    ("<think>a</think>A<think>b</think>B", "AB"),                      # same as v1
    ("reasoning with no opening tag</think>Answer", "Answer"),         # fix: v1 kept the reasoning
    ("x</think>y<think>z</think>w", "yw"),                             # stray close after full blocks
    ("Answer<think>cut off mid-thought", "Answer"),                    # unclosed: drop the rest
    ("<think>\n\n</think>\n\nAnswer", "Answer"),                       # Qwen3 with thinking off (/no_think)
    ("", ""),
])
def test_strip_think_tags(raw, clean):
    assert strip_think_tags(raw) == clean
```

- [ ] **Step 2: Run it and watch it fail**

Run: `cd shared && python3 -m pytest tests/test_text.py -q`
Expected: `ModuleNotFoundError: No module named 'zkzk_shared.domain.text'`

- [ ] **Step 3: Implement `strip_think_tags(text: str) -> str`**

In this order: remove complete `<think>…</think>` blocks (non-greedy, `re.DOTALL`); if a `</think>` is left, keep only the text after the last one; if a `<think>` is left, keep only the text before the first one; `strip()`.

- [ ] **Step 4: Run it and watch it pass**

Run: `cd shared && python3 -m pytest -q`
Expected: `13 passed` (5 architecture + 8 text; the Qwen3 case was added at Zkaria's choice)

- [ ] **Step 5: STOP. Show Zkaria the diff and test output; wait for OK.**

- [ ] **Step 6: Commit**

```bash
git add shared/src/zkzk_shared/domain/text.py shared/tests/test_text.py
git commit -m "feat(shared): add strip_think_tags, dropping reasoning before a stray </think>

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 4: The command safety policy in `shared`

Decided with Zkaria on 2026-12-07: expanding `~` and globs reads the disk, and `domain` does no I/O. So the rules live in `domain/command_policy.py` and take a small `Paths` interface (a port); `infrastructure/command_gate.py` gives the real one, plus v1's function names.

**Files:**
- Create: `shared/src/zkzk_shared/domain/command_policy.py`, `shared/src/zkzk_shared/infrastructure/command_gate.py`
- Test: `shared/tests/test_command_policy.py` (domain, fake disk), `shared/tests/test_command_gate.py` (real disk, v1's cases)
- Modify: `shared/README.md` (the policy's row: both files)

**Interfaces:**
- Produces in `zkzk_shared.domain.command_policy`:
  - `class Tier(enum.Enum)`: `READ_ONLY = "read_only"`, `WRITES = "writes"`, `DANGEROUS = "dangerous"`
  - `@dataclass(frozen=True) class Verdict`: `tier: Tier`, `argv: tuple[str, ...] | None` (set only for `READ_ONLY`: run exactly this, without a shell), `reason: str` (one plain sentence, used later for the "why")
  - `class Paths(Protocol)`: `home(word: str) -> str` (expand a word starting with `~`), `glob(pattern: str) -> list[str]` (matches, any order)
  - `@dataclass(frozen=True) class CommandPolicy`: `read_only: frozenset[str]`, `option_rules: Mapping[str, frozenset[str]]` (default empty: per program, the only options allowed), `literal_args: frozenset[str]` (default empty: programs whose arguments are not glob-expanded), `writes: frozenset[str]` (default empty: programs that are plain writes); method `classify(self, command: str, paths: Paths) -> Verdict`
  - Constants copied verbatim from `tools_module/runCommand.py`: `SAFE_COMMANDS`, `SHELL_OPERATORS`, `EXPANSIONS`, `GLOB_CHARS`, `FIND_READ_ONLY`
  - `V1_POLICY = CommandPolicy(read_only=SAFE_COMMANDS, option_rules={"find": FIND_READ_ONLY}, literal_args=frozenset({"find"}))`. `mkdir` is in v1's list, so here it is `READ_ONLY` even though it writes; v2's own policy (Phase 3) leaves it out.
- Produces in `zkzk_shared.infrastructure.command_gate`:
  - `class LocalPaths(cwd=None)`: `os.path.expanduser`, and `glob.glob(pattern, root_dir=None if absolute else cwd)`, as v1 does
  - `classify(command: str, cwd: str | os.PathLike | None = None, policy: CommandPolicy = V1_POLICY) -> Verdict`
  - `command_argv(command: str, cwd: str | os.PathLike | None = None, policy: CommandPolicy = V1_POLICY) -> list[str] | None` and `needs_confirmation(command: str, policy: CommandPolicy = V1_POLICY) -> bool`: the same names and results as v1, so v1 imports them from here in Phase 9.

**Classification rules,** in order. Anything the policy can't prove read-only, and doesn't know as a plain write, gets the strictest tier.

1. Empty after `strip()` → `DANGEROUS` ("empty command").
2. Contains any of `SHELL_OPERATORS + EXPANSIONS` → `DANGEROUS`.
3. `shlex.split` fails → `DANGEROUS`.
4. Program in `read_only` → expand `~` (`paths.home`) and globs (`paths.glob`, sorted) exactly as v1's `command_argv` does (skip globs for `literal_args`; a glob that expands to something starting with `-` → `DANGEROUS`; no match: the word as is); an option outside `option_rules[program]` → `DANGEROUS`; otherwise `READ_ONLY` with the argv.
5. Program in `writes` → `WRITES`.
6. Anything else (including `/bin/ls`, `rm`, `dd`) → `DANGEROUS`.

- [ ] **Step 1: Write the failing tests**

`shared/tests/test_command_gate.py`, through `command_gate` on the real disk:

```python
# Copied verbatim from v1's tests/test_gate.py, as fixed expected results
V1_SAFE = ["uname -r", "mkdir -p /tmp/x/static", "find . -name project_code.txt", "ls -la ~/Desktop",
           "find . -name '*.py' -type f -maxdepth 2"]
V1_RISKY = [...]  # the 22 commands of test_risky_commands_ask (tests/test_gate.py:22-30), verbatim

@pytest.mark.parametrize("command", V1_SAFE)
def test_v1_safe_commands_run_without_asking(command):
    assert needs_confirmation(command) is False

@pytest.mark.parametrize("command", V1_RISKY)
def test_v1_risky_commands_ask(command):
    assert needs_confirmation(command) is True

def test_glob_matching_an_option_asks(tmp_path, monkeypatch):  # verbatim from tests/test_gate.py:37-44
    ...

def test_v1_argv_is_exact(tmp_path):
    assert command_argv("ls -la ~/Desktop") == ["ls", "-la", os.path.expanduser("~/Desktop")]
    assert command_argv("find . -name '*.py' -type f -maxdepth 2") == \
        ["find", ".", "-name", "*.py", "-type", "f", "-maxdepth", "2"]
    (tmp_path / "a.txt").write_text("a")
    assert command_argv("ls *.txt", cwd=tmp_path) == ["ls", "a.txt"]
```

`shared/tests/test_command_policy.py`, through `CommandPolicy.classify` with a `FakePaths` (`~` → `/home/user`, globs from a fixed table; `NO_FILES = FakePaths()`):

```python
def test_tiers():
    df = V1_POLICY.classify("df -h", NO_FILES)
    assert (df.tier, df.argv) == (Tier.READ_ONLY, ("df", "-h"))
    rm = V1_POLICY.classify("rm -rf /tmp/x", NO_FILES)
    assert (rm.tier, rm.argv) == (Tier.DANGEROUS, None)
    writes = CommandPolicy(read_only=frozenset({"ls"}), writes=frozenset({"chmod"}))
    assert writes.classify("chmod 644 f", NO_FILES).tier is Tier.WRITES
    assert writes.classify("chmod 644 f", NO_FILES).argv is None
    assert writes.classify("chmod 644 f && rm x", NO_FILES).tier is Tier.DANGEROUS

@pytest.mark.parametrize("command", V1_SAFE + V1_RISKY)
def test_every_verdict_has_a_reason(command):
    assert V1_POLICY.classify(command, NO_FILES).reason.strip()

# Review Focus 1–3
def test_odd_input():
    assert V1_POLICY.classify("  df -h  ", NO_FILES).argv == ("df", "-h")
    for command in ("ls 'unterminated", "/bin/ls", "./ls", "ls\nrm x"):
        assert V1_POLICY.classify(command, NO_FILES).tier is Tier.DANGEROUS, command

def test_glob_expanding_to_an_option_is_dangerous():
    verdict = V1_POLICY.classify("ls *", FakePaths({"*": ["a.txt", "-delete"]}))
    assert (verdict.tier, verdict.argv) == (Tier.DANGEROUS, None)
    assert "-delete" in verdict.reason

def test_home_and_globs_go_through_paths():
    paths = FakePaths({"*.txt": ["b.txt", "a.txt"]})
    assert V1_POLICY.classify("ls ~/x *.txt *.md", paths).argv == ("ls", "/home/user/x", "a.txt", "b.txt", "*.md")
    assert V1_POLICY.classify("find ~ -name *.txt", paths).argv == ("find", "/home/user", "-name", "*.txt")
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd shared && python3 -m pytest tests/test_command_policy.py tests/test_command_gate.py -q`
Expected: `ModuleNotFoundError: No module named 'zkzk_shared.infrastructure.command_gate'`

- [ ] **Step 3: Implement `command_policy.py` and `command_gate.py`** with the interfaces and rules above. The `~` and glob handling is a port of v1's `command_argv` loop (`tools_module/runCommand.py:51-64`), unchanged, with the disk reads moved behind `Paths`.

- [ ] **Step 4: Run them and watch them pass**

Run: `cd shared && python3 -m pytest -q`
Expected: `73 passed` (13 earlier + gate: 5 safe + 22 risky + 1 glob + 1 argv + policy: 1 tiers + 27 reasons + 1 odd input + 2 paths)

- [ ] **Step 5: Check exact parity with v1, from the repo root**

```bash
PYTHONPATH=shared/src:shared/tests python3 -c "
from tools_module.runCommand import command_argv as v1
from zkzk_shared.infrastructure.command_gate import command_argv as shared
from test_command_gate import V1_SAFE, V1_RISKY
cases = V1_SAFE + V1_RISKY + ['df -h', '  ls  ', '/bin/ls', 'ls \"a b\"', 'ls ~', 'cat *.md']
bad = [c for c in cases if v1(c) != shared(c)]
print('parity OK' if not bad else bad)"
```
Expected: `parity OK`. This imports v1 code (langchain), so it runs on the dev machine only and is not a committed test.

- [ ] **Step 6: Confirm v1 still passes, untouched**

Run: `python3 -m pytest tests -q` (repo root)
Expected: `85 passed`

- [ ] **Step 7: STOP. Show Zkaria the diff and test output; wait for OK.**

- [ ] **Step 8: Commit the code**

```bash
git add shared/src/zkzk_shared/domain/command_policy.py shared/src/zkzk_shared/infrastructure/command_gate.py \
        shared/tests/test_command_policy.py shared/tests/test_command_gate.py shared/README.md
git commit -m "feat(shared): add command safety policy with three tiers, matching v1's gate exactly

Co-Authored-By: Claude <noreply@anthropic.com>"
```

- [ ] **Step 9: Commit the plan update** (design §6, this plan, diagram 03: the policy is split into domain + infrastructure)

```bash
git add plan/
git commit -m "docs(plan): split the command policy into a pure domain part and a disk adapter

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 5: `v2/` skeleton with `ai --version`

**Files:**
- Create: `v2/pyproject.toml`, `v2/LICENSE`, `v2/README.md`
- Create: `v2/src/linux_ai/__init__.py`, `v2/src/linux_ai/__main__.py`
- Create: `v2/src/linux_ai/{domain,application,infrastructure,interfaces,interfaces/cli}/__init__.py`
- Create: `v2/src/linux_ai/interfaces/cli/main.py`
- Test: `v2/tests/test_cli.py`, `v2/tests/test_v2_architecture.py`

**Interfaces:**
- Consumes: `stdlib_violations`, `layer_violations` (Task 2).
- Produces: `linux_ai.__version__ = "0.0.1"`; `linux_ai.interfaces.cli.main.main(argv: list[str] | None = None) -> int`; console scripts `ai` and `linux-ai` (same `main`; `--version` and the help show the name typed, anything else shows `ai`); `python -m linux_ai`.

Decided with Zkaria on 2026-12-07, after checking the sources (design §7): DDD layer names; both commands, because `ai` is generic (no Debian 13 package ships it today); no arguments → help, exit 0; `data_engine/`, `training/` and the other later folders come with their phases.

- [ ] **Step 1: Write `v2/pyproject.toml`**

Same shape as `shared/pyproject.toml` (Task 2), with: `name = "linux-ai"`, `description = "A small local AI that finds and fixes problems on your Linux machine and explains each step."`, version from `linux_ai.__version__`, `dependencies = []` with a comment that `zkzk_shared` is installed from `../shared`, never from PyPI (see Global Constraints), `[project.scripts]` with `ai` and `linux-ai`, both `"linux_ai.interfaces.cli.main:main"`, and `[tool.pytest.ini_options] pythonpath = ["src", "../shared/src"]`, `testpaths = ["tests"]`. Copy `LICENSE` as in Task 2. `v2/README.md`: one paragraph on what Linux AI is, a link to the design, and the dev setup (`python3 -m venv .venv && .venv/bin/pip install -e shared -e v2`).

- [ ] **Step 2: Write the failing tests**

```python
# v2/tests/test_cli.py
def test_version(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--version"])
    assert exit_.value.code == 0
    assert capsys.readouterr().out == "ai 0.0.1\n"

def test_no_arguments_prints_help(capsys):
    assert main([]) == 0
    assert capsys.readouterr().out.startswith("usage: ai")

def test_linux_ai_shows_its_own_name(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["/usr/bin/linux-ai"])
    # --version prints "linux-ai 0.0.1"; main([]) prints help starting "usage: linux-ai"

def test_python_dash_m_runs():
    # subprocess: python3 -m linux_ai --version, cwd=v2/, PYTHONPATH="src:../shared/src"
    assert result.stdout == "ai 0.0.1\n" and result.returncode == 0

# v2/tests/test_v2_architecture.py
PKG = pathlib.Path(__file__).resolve().parents[1] / "src" / "linux_ai"

# each test first asserts (PKG / "__init__.py").is_file(): a wrong path would scan nothing and pass
def test_v2_runtime_imports_only_stdlib_and_shared():
    assert stdlib_violations(PKG, frozenset({"linux_ai", "zkzk_shared"})) == []

def test_v2_layers_point_inward():
    assert layer_violations(PKG, ("domain", "application", "infrastructure", "interfaces")) == []
```

- [ ] **Step 3: Run them and watch them fail**

Run: `cd v2 && python3 -m pytest -q`
Expected: `ModuleNotFoundError: No module named 'linux_ai'`

- [ ] **Step 4: Implement**

`main` builds an `argparse.ArgumentParser(prog="ai", description=…)` with `--version` (`action="version"`, `version=f"ai {__version__}"`); with no arguments it prints help and returns `0`. `__main__.py` calls `raise SystemExit(main())`. Layer `__init__.py` files hold only docstrings (design §7).

- [ ] **Step 5: Run them and watch them pass**

Run: `cd v2 && python3 -m pytest -q`
Expected: `6 passed`

- [ ] **Step 6: Check the editable install and both commands in a throwaway venv**

```bash
S=/tmp/claude-1000/-home-aloha-zkaria-zkzkAgent/f456d5f8-9e9f-48e7-b7ad-e5dc88f1a09a/scratchpad
python3 -m venv $S/venv-p0 && $S/venv-p0/bin/pip install -q -e shared -e v2 && $S/venv-p0/bin/ai --version && $S/venv-p0/bin/linux-ai --version
```
Expected: `ai 0.0.1` then `linux-ai 0.0.1`. pip downloads setuptools from PyPI to build; nothing else. An offline try (`--system-site-packages --no-index --no-build-isolation`) failed: the venv's own setuptools 59.6 comes before `~/.local`'s 81 on the import path. Zkaria chose the download.

- [ ] **Step 7: STOP. Show Zkaria the diff and test output; wait for OK.**

- [ ] **Step 8: Commit**

```bash
git add v2/
git commit -m "feat(v2): add linux_ai package skeleton with DDD layers and the ai --version command

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 6: CI

Decided with Zkaria on 2026-12-07, after checking the sources (design §11): triggers `push` to `main` + `pull_request`; Dependabot for the Actions only, monthly, 7-day cooldown; zizmor `--offline` in the security job; `scripts/check.sh` at the repo root (semgrep runs there whenever it is installed).

**Files:**
- Create: `.github/requirements/{test,security,v1-tests}.in` and the `.txt` files `pip-compile` generates from them
- Create: `.github/workflows/ci.yml`, `.github/dependabot.yml`, `scripts/check.sh`
- Modify (docs commit): `CLAUDE.md` §0 and §10, design §10 and §11, this task

**Interfaces:**
- Consumes: the three test suites (Tasks 2–5); the security commands in CLAUDE.md §10.

- [ ] **Step 1: Write the `.in` files**

- `test.in`: `pytest==9.1.1`
- `security.in`: `bandit`, `semgrep`, `zizmor` (pinned to whatever `pip-compile` resolves today)
- `v1-tests.in`, pinned to the versions on the dev machine where v1's 85 tests pass: `pytest==9.1.1`, `langchain-core==1.5.3`, `langgraph==1.0.9`, `langchain-ollama==1.0.1`, `langchain-openai==1.1.11`, `httpx==0.28.1`, `python-dotenv==1.2.1`, `ddgs==9.9.3`, `django-environ==0.12.0`, `pexpect==4.8.0`, `requests==2.32.5`, `pillow==10.4.0`, plus `langgraph-prebuilt==1.0.8` (the newest, 1.0.13, imports `langgraph.runtime.ExecutionInfo`, which langgraph 1.0.9 lacks: found in the Step 5 dry run). No torch: v1's tests only load it because `langchain_core` imports `transformers` when it happens to be installed.

- [ ] **Step 2: Lock them with hashes**

pip-tools goes in a throwaway venv, not `--user`, so nothing persists in `~/.local`: `python3 -m venv $S/venv-piptools && $S/venv-piptools/bin/pip install pip-tools`, then for each file `$S/venv-piptools/bin/pip-compile --generate-hashes --strip-extras --output-file .github/requirements/<name>.txt .github/requirements/<name>.in`
Expected: three `.txt` files, every package pinned with `--hash=sha256:`, no local paths in them.

- [ ] **Step 3: Pin the GitHub Actions to commit SHAs**

For `actions/checkout` and `actions/setup-python`: `gh release view --repo <action> --json tagName`, then `gh api repos/<action>/commits/<tag> --jq .sha`. Use `uses: <action>@<sha> # <tag>`.

- [ ] **Step 4: Write `ci.yml`, `dependabot.yml` and `scripts/check.sh`**

`ci.yml`: triggers `push: branches: [main]` and `pull_request`. `permissions: contents: read`. A newer push cancels the older run of the same pull request. Every checkout has `persist-credentials: false`; every job has a timeout; runner `ubuntu-24.04`. Four jobs:

| Job | Python | Commands |
|---|---|---|
| `shared-and-v2` | matrix `3.10`, `3.13` | `pip install --require-hashes -r .github/requirements/test.txt`; `python -m pytest -q` in `shared/`, then in `v2/` |
| `v1-tests` | `3.10` | `pip install --require-hashes -r .github/requirements/v1-tests.txt`; `python -m pytest tests -q` |
| `security` | `3.10` | `pip install --require-hashes -r .github/requirements/security.txt`; the network grep; `bandit -r shared/src v2/src`; `semgrep scan --config p/python --metrics=off --error shared/src v2/src`; `zizmor --offline .github/workflows/ .github/dependabot.yml`; the hidden-Unicode grep over `*.md` (extended to `*.py`, `*.sh`, `*.yml`, `*.toml` in the final review) |
| `v1-untouched` | none | checkout with `fetch-depth: 0`; `git diff --name-only 3df38ae HEAD`, minus lines matching `^(CLAUDE\.md$\|\.gitignore$\|plan/\|shared/\|v2/\|\.github/\|scripts/\|$)`, must be empty |

The grep checks fail on a match **and on a grep error** (exit 2), and the v1-untouched check fails if `git diff` fails: an error must never pass a security check. A bare grep pipeline, as in CLAUDE.md §10, only prints.

`dependabot.yml`: `github-actions`, directory `/`, monthly, `cooldown: default-days: 7`, commit prefix `ci`.

`scripts/check.sh`: runs the three suites, the two greps, the v1-untouched check, and bandit, semgrep (downloads its rules each run) and zizmor `--offline` when installed; runs every check even after a failure, prints a pass / skip / FAIL summary, exits 1 if anything failed.

- [ ] **Step 5: Dry-run every job locally**

- Both YAML files parse.
- `shared-and-v2`: fresh venv from `test.txt`. Expected: `73 passed`, `6 passed` (3.10 only: 3.13 is not on the dev machine).
- `v1-tests`: fresh venv from `v1-tests.txt`, `python -m pytest tests -q`. Expected: `85 passed`. On an import error, pin the package to the dev machine's version in `v1-tests.in`, recompile, rerun.
- `security`: fresh venv from `security.txt`, the job's steps exactly as written in `ci.yml`. Expected: every check passes; zizmor reports nothing.
- `v1-untouched`: the job's command. Expected: no output.
- Negative tests: zizmor flags a workflow with an unpinned action; `check.sh` fails on a planted `import urllib.request` in `v2/src` and a zero-width space in a `.md` (both removed after).
- `scripts/check.sh`, with and without the three tools on `PATH`. Expected: all pass (or skip), exit 0.

- [ ] **Step 6: STOP. Show Zkaria the diff and the dry-run output; wait for OK.**

- [ ] **Step 7: Commit**

```bash
git add .github/ scripts/
git commit -m "ci: run shared, v2 and v1 tests, security checks, and a v1-untouched check

Co-Authored-By: Claude <noreply@anthropic.com>"
git add CLAUDE.md plan/
git commit -m "docs(plan): record the CI choices: triggers, Dependabot, zizmor, scripts/check.sh

Co-Authored-By: Claude <noreply@anthropic.com>"
```

---

### Task 7: Phase 0 wrap-up

**Files:**
- Modify: `plan/CHECKLIST.md` (tick Phase 0)

- [ ] **Step 1: Run everything once more**

Run: `python3 -m pytest tests -q && (cd shared && python3 -m pytest -q) && (cd v2 && python3 -m pytest -q)`
Expected: all green; v1 `85 passed`.

Run: `git diff --name-only 3df38ae HEAD | grep -vE '^(CLAUDE\.md|\.gitignore|plan/|shared/|v2/|\.github/)'`
Expected: no output.

- [ ] **Step 2: Tick Phase 0 in `plan/CHECKLIST.md`**

- [ ] **Step 3: STOP. Show Zkaria the summary; wait for OK.**

- [ ] **Step 4: Commit**

```bash
git add plan/CHECKLIST.md
git commit -m "docs(plan): mark Phase 0 done

Co-Authored-By: Claude <noreply@anthropic.com>"
```

- [ ] **Step 5: Hand over.** Zkaria merges `v2-phase-0-foundations` into `main` and pushes the branch and the tag (`git push origin main v1`). After the push, check CI with `gh run list --branch main --limit 1`; if a job fails, that's the first step of a fix, with his OK.
