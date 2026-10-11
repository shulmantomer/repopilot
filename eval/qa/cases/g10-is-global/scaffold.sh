#!/usr/bin/env bash
# Seeds the empty workspace with netaddr at the golden set's commit, without a remote.
# A template: the qa-smoke harness fills in the local mirror and the commit when it stages the
# case under .work/, so this committed copy names no local path.
set -euo pipefail
git -c core.autocrlf=false clone --quiet --no-hardlinks --single-branch --branch master \
  --no-tags "@MIRROR@" .
git config core.autocrlf false
git -c advice.detachedHead=false checkout --quiet --detach "@COMMIT@"
git remote remove origin
