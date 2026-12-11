#!/bin/sh
# Cheap local validation: no model is loaded. Run from anywhere. Tests run against temporary roots only.
set -e
here="$(cd "$(dirname "$0")/../.." && pwd -P)"
cd "$here"
for name in $(env | sed -n 's/^\(\(DWARFSTAR\|DSQ4\)_[A-Za-z0-9_]*\)=.*/\1/p'); do unset "$name"; done
python="${DSINK_PYTHON:-$(command -v python3.12 || command -v python3)}"
scratch="$(mktemp -d)"; trap 'rm -rf "$scratch"' EXIT
mkdir -p "$scratch/assets" "$scratch/data" "$scratch/cache" "$scratch/logs"
export PYTHONPATH="$here/src" PYTHONDONTWRITEBYTECODE=1
export DSINK_ASSETS="$scratch/assets" DSINK_DATA="$scratch/data" DSINK_CACHE="$scratch/cache" DSINK_LOGS="$scratch/logs"
echo "== unit and isolation tests"
"$python" -B -m unittest discover -s tests -t . -q
echo "== python syntax"
"$python" -B - <<'PY'
import ast, pathlib
files = [p for root in ("src", "agent-tools", "scripts", "tests", "app") for p in pathlib.Path(root).rglob("*.py") if "node_modules" not in p.parts]
for path in files:
    ast.parse(path.read_text(), str(path))
print(len(files), "files parse")
PY
if command -v uvx >/dev/null 2>&1; then echo "== lint"; uvx --offline --quiet ruff check .; fi  # cached ruff only: validation never downloads
echo "== catalog and generated configuration"
bin/dsink models >/dev/null && echo "catalog valid"
bin/dsink generate >/dev/null   # into the scratch roots only
"$python" -B -c "
from dsink import catalog, instance
for model in catalog.models():
    problems = instance.check(model)
    print(model, 'generated configuration matches' if not problems else problems)
    assert not problems
"
echo "== repository hygiene (large files, weights, secrets, home paths, chats)"
out="$("$python" -B scripts/validate/repo_hygiene.py)" || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== documentation links"
out="$("$python" -B scripts/validate/doc_links.py)" || { echo "$out"; exit 1; }; echo "$out" | tail -1
echo "== JavaScript and TypeScript syntax"
for file in agent-tools/bin/*.mjs agent-tools/lib/*.mjs app/workstation/web/*.js; do node --check "$file"; done
# The TypeScript transpile check runs the global Bun only when asked (DSINK_TS_CHECK=1): Inkling never touches the
# global Bun or Oh My Pi install by default.
if [ "${DSINK_TS_CHECK:-0}" = 1 ] && [ -x "$HOME/.bun/bin/bun" ]; then
  out="$(mktemp -d)"
  for file in acp/*.ts agent-tools/extension.ts; do "$HOME/.bun/bin/bun" build --no-bundle "$file" --outdir "$out" >/dev/null; done
  rm -rf "$out"; echo "typescript transpiles"
fi
echo "ALL CHECKS PASSED"
