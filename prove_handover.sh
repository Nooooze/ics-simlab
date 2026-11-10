#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ -n "${SWAT_PROOF_PYTHON:-}" ]]; then
    python_command="$SWAT_PROOF_PYTHON"
elif [[ -x .venv/Scripts/python.exe ]]; then
    python_command=".venv/Scripts/python.exe"
elif [[ -x .venv/bin/python ]]; then
    python_command=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    python_command="python3"
elif command -v python >/dev/null 2>&1; then
    python_command="python"
else
    echo "Python is required; install requirements-dev.txt in a virtual environment." >&2
    exit 2
fi

exec "$python_command" -m src.tools.handover_proof "$@"
