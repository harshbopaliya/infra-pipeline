#!/usr/bin/env bash
# Runs every validation that works without cloud credentials and writes the output to reports/.
#   PYTHON   python with `pip install -e ".[dev]"` done          (default: python)
#   CHECKOV  checkov command (own venv; it pins many dependencies) (default: checkov; skipped if absent)
# terraform fmt/validate and tflint run in CI (.github/workflows/terraform.yml), or here if the
# binaries / Docker are available.
set -uo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
CK="${CHECKOV:-checkov}"
mkdir -p reports
strip() { sed 's/\x1b\[[0-9;]*m//g'; }
stamp() { echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ)  $*"; }

{ stamp "ruff check ."; $PY -m ruff check . 2>&1; echo "exit=$?"; } > reports/ruff.txt
{ stamp "pytest -v"; $PY -m pytest -v -p no:cacheprovider 2>&1 | strip; echo "exit=${PIPESTATUS[0]}"; } > reports/pytest.txt
{ stamp "python -m tfpolicy bootstrap modules envs   (expect: 0 findings, exit 0)"; $PY -m tfpolicy bootstrap modules envs; echo "exit=$?"; } > reports/policy-modules.txt
{ stamp "python -m tfpolicy examples/insecure   (expect: every rule fires, exit 1)"; $PY -m tfpolicy examples/insecure; echo "exit=$?"; } > reports/policy-insecure.txt
{ stamp "python -m tfpolicy.fmtcheck (approximation of terraform fmt -check)"; $PY -m tfpolicy.fmtcheck bootstrap modules envs examples; echo "exit=$?"; } > reports/fmtcheck.txt

if command -v terraform >/dev/null 2>&1; then
  {
    stamp "terraform fmt -check + validate"
    terraform fmt -check -recursive -diff; echo "fmt exit=$?"
    for d in bootstrap envs/dev envs/prod modules/*; do
      terraform -chdir="$d" init -backend=false -input=false >/dev/null && terraform -chdir="$d" validate -no-color
    done
  } > reports/terraform-validate.txt 2>&1
else
  { stamp "terraform validate"; echo "SKIPPED: terraform binary not available on this machine (Docker not running either)."; echo "CI runs it: .github/workflows/terraform.yml job 'static'."; } > reports/terraform-validate.txt
fi

if $CK --version >/dev/null 2>&1; then
  { stamp "checkov $($CK --version) -d . --framework terraform --skip-path examples --compact"; $CK -d . --framework terraform --skip-path examples --compact -o cli 2>&1 | strip; echo "exit=${PIPESTATUS[0]}"; } > reports/checkov-modules.txt
  { stamp "checkov -d examples/insecure --framework terraform --compact (expect many failures)"; $CK -d examples/insecure --framework terraform --compact -o cli 2>&1 | strip | grep -E "Passed checks|^Check:" ; } > reports/checkov-insecure.txt
fi
grep -h "^exit=\|Passed checks\|passed\|findings" reports/*.txt
