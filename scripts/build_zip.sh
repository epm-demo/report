#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="${PROJECT_ROOT}/dist"
ZIP_PATH="${DIST_DIR}/report-lambda.zip"
PYTHON="${PYTHON:-python3}"

BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "${BUILD_DIR}"' EXIT

"${PYTHON}" -m pip install \
  --quiet \
  --platform manylinux_2_28_x86_64 \
  --implementation cp \
  --python-version 3.13 \
  --only-binary=:all: \
  --target "${BUILD_DIR}" \
  -r "${PROJECT_ROOT}/requirements.txt"

cp -R "${PROJECT_ROOT}/src/report" "${BUILD_DIR}/report"
find "${BUILD_DIR}" -type d -name __pycache__ -prune -exec rm -rf {} +

mkdir -p "${DIST_DIR}"
rm -f "${ZIP_PATH}"
(cd "${BUILD_DIR}" && zip --quiet --recurse-paths "${ZIP_PATH}" .)

echo "Built ${ZIP_PATH} ($(du -h "${ZIP_PATH}" | cut -f1))"
