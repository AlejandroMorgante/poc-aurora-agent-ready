#!/bin/sh
set -eu
export EMULATOR_RUN_DIR
EMULATOR_RUN_DIR=$(mktemp -d "${TMPDIR:-/tmp}/aurora-validation.XXXXXXXX")
echo "Local validation evidence: $EMULATOR_RUN_DIR"
project="aurora-validation-$$"
compose() {
    docker compose -p "$project" -f emulator/compose.yaml "$@"
}
trap 'compose down --volumes --rmi local' EXIT
compose up --build --abort-on-container-exit --exit-code-from validator
