#!/usr/bin/env bash
# Run on this machine what CI runs (.github/workflows/ci.yml), so you see results without pushing.
#
#   scripts/check.sh
#
# Runs every check even when one fails, then prints a summary; exits 1 if any failed.
# bandit, semgrep and zizmor run only if installed. semgrep downloads its p/python
# rules from semgrep.dev on each run (metrics off); zizmor runs --offline.
set -u
cd "$(dirname "$0")/.." || exit 1

passed=()
failed=()
skipped=()

run() {
    local name=$1
    shift
    echo
    echo "=== $name"
    if "$@"; then passed+=("$name"); else failed+=("$name"); fi
}

optional() {
    local name=$1 tool=$2
    shift 2
    if command -v "$tool" >/dev/null 2>&1; then
        run "$name" "$@"
    else
        echo
        echo "=== $name: skipped ($tool not installed)"
        skipped+=("$name")
    fi
}

# grep exits 1 when nothing matches and 2 on an error: an error must fail the check, not pass it.
no_network_code() {
    local hits status=0
    hits=$(grep -rnE "https?://|socket\.|requests\.|urllib" shared/src v2/src v2/data_engine --include=*.py) || status=$?
    [ "$status" -le 1 ] || return 1
    hits=$(printf '%s\n' "$hits" | grep -v "127.0.0.1" || true)
    [ -z "$hits" ] || { echo "$hits"; return 1; }
}

no_hidden_unicode() {
    local status=0
    grep -rnP "[\x{061C}\x{200B}-\x{200F}\x{202A}-\x{202E}\x{2060}-\x{206F}\x{FEFF}\x{E0000}-\x{E007F}]" --include="*.md" --include="*.py" --include="*.sh" --include="*.yml" --include="*.toml" --include="*.json" . || status=$?
    [ "$status" -eq 1 ]
}

v1_untouched() {
    local files changed
    files=$(git diff --name-only 3df38ae HEAD) || return 1
    changed=$(printf '%s\n' "$files" | grep -vE '^(CLAUDE\.md$|\.gitignore$|plan/|shared/|v2/|\.github/|scripts/|LICENSE$|readme\.md$|install\.sh$|\.env\.example$|models/LLM\.py$|tests/test_default_model\.py$|agent_nodes/(execute|plan)_node\.py$|models/selector\.py$|preprocessing/trim_context\.py$|benchmark/(README\.md|check_app\.py|context_report\.py|context_test\.py|run_all\.py|run_one\.py|tasks\.py)$|benchmark/results/2026-12-27-context(-check)?/|tests/test_(check_app|context_test|trim_context)\.py$|$)' || true)
    [ -z "$changed" ] || { echo "v1 files changed before Phase 9:"; echo "$changed"; return 1; }
}

run "shared tests" bash -c "cd shared && python3 -m pytest -q"
run "v2 tests" bash -c "cd v2 && python3 -m pytest -q"
run "v1 tests" python3 -m pytest tests -q
run "no unexpected network code" no_network_code
run "no hidden Unicode in text files" no_hidden_unicode
run "v1 untouched" v1_untouched
optional "bandit" bandit bandit -q -r shared/src v2/src v2/data_engine
optional "semgrep" semgrep semgrep scan --config p/python --metrics=off --error shared/src v2/src v2/data_engine
optional "zizmor" zizmor zizmor --offline .github/workflows/ .github/dependabot.yml

echo
echo "=== summary"
for name in "${passed[@]}"; do echo "  pass  $name"; done
for name in "${skipped[@]}"; do echo "  skip  $name"; done
for name in "${failed[@]}"; do echo "  FAIL  $name"; done
[ ${#failed[@]} -eq 0 ]
