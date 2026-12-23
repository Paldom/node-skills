#!/usr/bin/env bash
# Publish-readiness gate: tarball inspection + publint --strict + arethetypeswrong,
# all run against the SAME packed artifact — packed by the package manager the repo
# actually publishes with (pnpm rewrites workspace: specifiers on pack; npm would not).
# Usage: check_package.sh [package-dir] [existing.tgz]   (default: pack the dir)
# Exits non-zero on any finding. Requires Node >= 20 with npx (no Python needed).
# ESM-only packages are checked with attw's `esm-only` profile; a committed .attw.json wins.
set -uo pipefail

dir="${1:-.}"
given="${2:-}"
# A tarball path is relative to the caller, not to the package dir we are about to enter.
case "$given" in ''|/*) ;; *) if [ -f "$given" ]; then given="$PWD/$given"; fi ;; esac
cd "$dir" || { echo "ERROR: cannot cd to $dir" >&2; exit 1; }
[ -f package.json ] || { echo "ERROR: no package.json in $dir" >&2; exit 1; }
command -v npx >/dev/null 2>&1 || { echo "ERROR: npx (Node.js >= 20) required" >&2; exit 1; }

# Exact pins: the gate that teaches pinning must not float its own tooling.
# Bump deliberately (check npm for the current release), keep the two in step with CI.
PUBLINT_VERSION="0.3.25"
ATTW_VERSION="0.18.6"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fail=0

if [ -n "$given" ]; then
  tarball="$given"
  [ -f "$tarball" ] || { echo "ERROR: no such tarball: $tarball" >&2; exit 1; }
  echo "== using existing tarball $tarball =="
else
  # The nearest lockfile upwards decides: a workspace member shares the root's.
  pm=npm; up="$PWD"
  while :; do
    if [ -f "$up/pnpm-lock.yaml" ]; then pm=pnpm; break; fi
    if [ -f "$up/yarn.lock" ]; then pm=yarn; break; fi
    if [ -f "$up/package-lock.json" ] || [ -e "$up/.git" ] || [ "$up" = / ]; then break; fi
    up="$(dirname "$up")"
  done
  echo "== $pm pack (tarball contents) =="
  case "$pm" in
    pnpm) pnpm pack --pack-destination "$tmp" >"$tmp/pack.out" 2>&1 ;;
    yarn)
      # Yarn Classic ignores --out and would leave its tarball in the repository.
      case "$(yarn --version 2>/dev/null)" in 1.*) out=--filename ;; *) out=--out ;; esac
      yarn pack "$out" "$tmp/package.tgz" >"$tmp/pack.out" 2>&1 ;;
    npm)  npm pack --pack-destination "$tmp" >"$tmp/pack.out" 2>&1 ;;
  esac || { cat "$tmp/pack.out" >&2; echo "ERROR: $pm pack failed" >&2; exit 1; }
  tarball="$(ls "$tmp"/*.tgz 2>/dev/null | head -1)"
  [ -n "$tarball" ] || { echo "ERROR: $pm pack produced no tarball" >&2; exit 1; }
fi

# The tarball itself is the source of truth for what ships — not `files`, not the PM's summary.
files="$(tar -tzf "$tarball" | sed 's#^package/##')"
echo "$(printf '%s\n' "$files" | grep -c .) files in tarball"
bad="$(printf '%s\n' "$files" | grep -E '(^|/)(\.env[^/]*$|\.local/|node_modules/|\.github/|coverage/|\.DS_Store$)|\.(test|spec)\.[cm]?[jt]sx?$' || true)"
if [ -n "$bad" ]; then
  echo "ERROR: tarball contains files that should not ship:"
  printf '%s\n' "$bad" | sed 's/^/  - /'
  echo "ERROR: fix the files whitelist (package.json#files)" >&2
  fail=1
fi

echo "== publint --strict (against the packed tarball) =="
if ! npx -y "publint@${PUBLINT_VERSION}" --strict "$tarball"; then
  echo "ERROR: publint --strict reported problems" >&2
  fail=1
fi

# An ESM-only package has no CommonJS entry by design; attw's default profile fails on that.
# ESM-only: no `require` condition and no .cjs target, in a "type": "module" or .mjs-only package.
profile=""
if [ ! -f .attw.json ] && tar -xzOf "$tarball" package/package.json 2>/dev/null | node -e '
  const p = JSON.parse(require("fs").readFileSync(0, "utf8"));
  const map = JSON.stringify([p.exports, p.main]);
  const esm = p.type === "module" || (/\.mjs"/.test(map) && !/\.js"/.test(map));
  process.exit(esm && !/"require"|\.c[jt]s"/.test(map) ? 0 : 1);
' 2>/dev/null; then
  profile=esm-only
  echo "ESM-only package: CommonJS consumers need require(esm), so engines.node must be >= 20.19 / 22.12"
fi

echo "== arethetypeswrong (against the same tarball${profile:+, profile $profile}) =="
if ! npx -y "@arethetypeswrong/cli@${ATTW_VERSION}" "$tarball" ${profile:+--profile "$profile"}; then
  echo "ERROR: arethetypeswrong reported resolution problems" >&2
  fail=1
fi

[ "$fail" -eq 0 ] && echo "OK: tarball, publint --strict, and attw all clean"
exit "$fail"
