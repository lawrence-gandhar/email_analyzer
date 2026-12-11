#!/usr/bin/env bash
# Run a command in the build image, from companion_app/: ./dev.sh cargo test
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
docker image inspect email-analyzer/companion-build >/dev/null 2>&1 ||
  docker build -t email-analyzer/companion-build -f "$here/Dockerfile.dev" "$here"
exec docker run --rm --user "$(id -u):$(id -g)" -v "$here:/work" -w /work \
  -v email-analyzer-cargo:/opt/cargo/registry email-analyzer/companion-build "$@"
