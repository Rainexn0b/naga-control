#!/usr/bin/env bash

# Naga Control installer dispatcher (keyRGB pattern).
#
# Works both:
# - from a repo checkout (runs ./scripts/install_user.sh directly)
# - via curl downloads (bootstraps scripts/ from GitHub raw from main by default)

set -euo pipefail
umask 077

REPO_OWNER="${NAGA_CONTROL_REPO_OWNER:-Rainexn0b}"
REPO_NAME="${NAGA_CONTROL_REPO_NAME:-naga-control}"
BOOTSTRAP_REF="${NAGA_CONTROL_BOOTSTRAP_REF:-main}"

usage() {
  cat <<EOF
Usage:
  install.sh [--prerelease] [--ref <git-ref>] [...install_user.sh args]

Bootstrap (curl installs): downloads scripts/ from GitHub raw at the pinned
ref (default: ${BOOTSTRAP_REF}); override with --ref or
NAGA_CONTROL_BOOTSTRAP_REF. By default, a checkout runs its local scripts.
--prerelease selects the latest published non-draft prerelease, then uses that
same tag for both bootstrap source and app version; it requires curl and Python 3.
App-only by default; offers consented OpenRazer setup if absent on eligible Arch
or named Ubuntu/Debian, Fedora, openSUSE Leap/Tumbleweed, existing/manual/unknown
unchanged. Forward --install-openrazer for explicit first-install setup
(reviewed reinstall or partial inventory only on Arch; existing, partial,
manual, or unknown native backends need manual matching-cohort migration);
NAGA_CONTROL_INSTALL_OPENRAZER=0 hard skips, =1 opts in.

Examples:
  (umask 077; d=\$(mktemp -d) && trap 'rm -rf "\$d"' EXIT && trap 'exit 130' INT && trap 'exit 143' HUP TERM && curl -fsSL https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/v0.4.0/install.sh -o "\$d/install.sh" && bash "\$d/install.sh" --ref v0.4.0 --version v0.4.0)
  # Add --install-openrazer to that bash command for explicit opt-in.
  # New checkout installer safety is not retroactive to published older scripts.
  ./install.sh --version v0.4.0
EOF
}

REF_OVERRIDE=""
REF_OVERRIDE_SET=0
VERSION_OVERRIDE_SET=0
VERSION_MISSING=0
PRERELEASE=0
args=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --prerelease) PRERELEASE=1; shift ;;
    --ref)
      [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "error: --ref requires a ref" >&2; exit 1; }
      REF_OVERRIDE="$2"; REF_OVERRIDE_SET=1; shift 2 ;;
    --version)
      if [ "$#" -ge 2 ]; then
        VERSION_OVERRIDE_SET=1
        args+=("$1" "$2"); shift 2
      else
        VERSION_MISSING=1; args+=("$1"); shift
      fi ;;
    -h|--help) usage; exit 0 ;;
    *) args+=("$1"); shift ;;
  esac
done
[ -n "$REF_OVERRIDE" ] && BOOTSTRAP_REF="$REF_OVERRIDE"
export NAGA_CONTROL_BOOTSTRAP_REF="$BOOTSTRAP_REF"

die() { echo "error: $*" >&2; exit 1; }

if [ "$PRERELEASE" -eq 1 ]; then
  [ "$VERSION_MISSING" -eq 0 ] || die "--version requires a tag"
  if [ "$REF_OVERRIDE_SET" -eq 1 ] || [ "$VERSION_OVERRIDE_SET" -eq 1 ]; then
    die "explicit --ref/--version pins cannot be combined with --prerelease"
  fi
fi

case "${NAGA_CONTROL_INSTALL_OPENRAZER-}" in
  0|1) ;;
  "") [ "${NAGA_CONTROL_INSTALL_OPENRAZER+x}" != x ] || die "NAGA_CONTROL_INSTALL_OPENRAZER must be 0, 1, or unset" ;;
  *) die "NAGA_CONTROL_INSTALL_OPENRAZER must be 0, 1, or unset" ;;
esac

run_local() {
  local script="$1"; shift
  exec bash "$script" "$@"
}

validate_repo() {
  printf '%s' "$REPO_OWNER" | grep -Eq '^[a-zA-Z0-9-]{1,39}$' \
    || die "invalid NAGA_CONTROL_REPO_OWNER '$REPO_OWNER'"
  printf '%s' "$REPO_NAME" | grep -Eq '^[a-zA-Z0-9._-]{1,100}$' \
    || die "invalid NAGA_CONTROL_REPO_NAME '$REPO_NAME'"
}

run_bootstrap_child() {
  local script="$1"; shift
  # Preserve terminal stdin even for the owned child used to relay interruption.
  # Signal only this installer child, never GUI/daemon processes or arbitrary PIDs.
  exec 8<&0
  bash "$script" "$@" 0<&8 8<&- &
  BOOTSTRAP_CHILD=$!
  trap 'kill -TERM "$BOOTSTRAP_CHILD" 2>/dev/null || true; wait "$BOOTSTRAP_CHILD" || true; exit 130' INT
  trap 'kill -TERM "$BOOTSTRAP_CHILD" 2>/dev/null || true; wait "$BOOTSTRAP_CHILD" || true; exit 143' TERM
  trap 'kill -TERM "$BOOTSTRAP_CHILD" 2>/dev/null || true; wait "$BOOTSTRAP_CHILD" || true; exit 129' HUP
  wait "$BOOTSTRAP_CHILD"
}

bootstrap_and_run() {
  local script="$1"; shift
  command -v curl >/dev/null || die "curl is required for curl installs"
  validate_repo
  case "$BOOTSTRAP_REF" in
    main|master|HEAD|develop)
      echo "warning: bootstrap ref '$BOOTSTRAP_REF' is a mutable branch; prefer a tagged release for reproducible installs" >&2
      ;;
  esac
  BOOTSTRAP_TMP="$(mktemp -d "${TMPDIR:-/tmp}/naga-bootstrap.XXXXXX")"
  trap 'rm -rf "$BOOTSTRAP_TMP"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  mkdir -p "$BOOTSTRAP_TMP/scripts"
  local base="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${BOOTSTRAP_REF}"
  curl -fsSL "$base/scripts/install_user.sh" -o "$BOOTSTRAP_TMP/scripts/install_user.sh" \
    || die "could not bootstrap install_user.sh from $BOOTSTRAP_REF"
  curl -fsSL "$base/scripts/uninstall.sh" -o "$BOOTSTRAP_TMP/scripts/uninstall.sh" \
    || die "could not bootstrap uninstall.sh from $BOOTSTRAP_REF"
  # Shared session helper follows the same ref only when the downloaded inner
  # script requires it. Old tags/stubs lacking the marker keep working without
  # the helper. Never source the installed helper as installer control.
  if grep -qF '# NAGA_SESSION_HELPER_REQUIRED' "$BOOTSTRAP_TMP/scripts/install_user.sh" 2>/dev/null \
    || grep -qF '# NAGA_SESSION_HELPER_REQUIRED' "$BOOTSTRAP_TMP/scripts/uninstall.sh" 2>/dev/null; then
    curl -fsSL "$base/scripts/session_service.sh" -o "$BOOTSTRAP_TMP/scripts/session_service.sh" \
      || die "could not bootstrap session_service.sh from $BOOTSTRAP_REF"
  fi
  # The optional prerequisite helper is fetched by install_user.sh only on
  # explicit opt-in or consented offer, from the selected release tag for Arch
  # and from the source bootstrap ref for native (not the AppImage version).
  run_bootstrap_child "$BOOTSTRAP_TMP/$script" "$@"
}

prerelease_and_run() {
  command -v curl >/dev/null || die "curl is required for prerelease selection"
  command -v python3 >/dev/null || die "Python 3 is required for prerelease selection"
  validate_repo

  BOOTSTRAP_TMP="$(mktemp -d "${TMPDIR:-/tmp}/naga-bootstrap.XXXXXX")"
  trap 'rm -rf "$BOOTSTRAP_TMP"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  trap 'exit 129' HUP

  local releases_file="$BOOTSTRAP_TMP/releases.json"
  local api="https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases?per_page=100"
  curl -fsSL "$api" -o "$releases_file" \
    || die "could not fetch the latest published prereleases"
  local tag
  tag="$(
    python3 -I -B -c '
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

MARKER = "NAGA_RELEASE_CANDIDATE_JSON_V1"
try:
    releases = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if not isinstance(releases, list) or len(releases) > 100:
        raise ValueError("expected at most 100 release records")
    candidates = []
    timestamp_pattern = re.compile(
        r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]+)?(?:Z|\+00:00)$"
    )
    for release in releases:
        if not isinstance(release, dict):
            raise ValueError("release record is not an object")
        if release.get("draft") is not False or release.get("prerelease") is not True:
            continue
        published = release.get("published_at")
        if not isinstance(published, str) or not timestamp_pattern.fullmatch(published):
            raise ValueError("prerelease has an invalid UTC published_at")
        instant = datetime.fromisoformat(published.replace("Z", "+00:00"))
        if instant.utcoffset() != timedelta(0):
            raise ValueError("prerelease published_at is not UTC")
        tag = release.get("tag_name")
        if not isinstance(tag, str):
            raise ValueError("prerelease has no string tag_name")
        candidates.append((instant, tag))
    if not candidates:
        raise ValueError("no published non-draft prerelease found")
    selected_tag = max(candidates, key=lambda candidate: candidate[0])[1]
    if re.fullmatch(r"v[0-9][A-Za-z0-9._+-]*", selected_tag) is None or ".." in selected_tag:
        raise ValueError("unsafe prerelease tag")
    print(selected_tag)
except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError) as error:
    print(f"prerelease selection failed: {error}", file=sys.stderr)
    sys.exit(1)
' "$releases_file"
  )" || die "could not select a published prerelease"
  [[ "$tag" =~ ^v[0-9][a-zA-Z0-9._+-]*$ && "$tag" != *..* ]] \
    || die "unsafe prerelease tag; no installer was run"

  local installer_url="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${tag}/install.sh"
  curl -fsSL "$installer_url" -o "$BOOTSTRAP_TMP/install.sh" \
    || die "could not download prerelease installer for $tag"

  # A selected prerelease is an atomic source+artifact choice. Environment
  # overrides cannot send helper source or the AppImage version to another tag.
  BOOTSTRAP_REF="$tag"
  export NAGA_CONTROL_BOOTSTRAP_REF="$tag"
  export NAGA_CONTROL_VERSION="$tag"
  local forwarded=()
  local index=0
  while [ "$index" -lt "${#args[@]}" ]; do
    case "${args[$index]}" in
      --version) index=$((index + 2)) ;;
      *) forwarded+=("${args[$index]}"); index=$((index + 1)) ;;
    esac
  done
  run_bootstrap_child "$BOOTSTRAP_TMP/install.sh" --ref "$tag" --version "$tag" "${forwarded[@]}"
}

SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

if [ "$PRERELEASE" -eq 1 ]; then
  prerelease_and_run
elif [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/scripts/install_user.sh" ]; then
  run_local "$SCRIPT_DIR/scripts/install_user.sh" ${args+"${args[@]}"}
else
  bootstrap_and_run "scripts/install_user.sh" ${args+"${args[@]}"}
fi
