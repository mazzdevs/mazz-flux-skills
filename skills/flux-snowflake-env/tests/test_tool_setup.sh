#!/usr/bin/env bash
# Offline regressions for flux_snowflake_tool_setup in SKILL.md. No network, no credentials.
# Usage: test_tool_setup.sh [path/to/SKILL.md]   (defaults to the SKILL.md next to this tests/ directory)
# Fixtures override every `sum=` pin in the function, so the checks hold whether the file still has
# RELEASE_SHA256_* placeholders or real 64-hex pins. Linux only so far; not yet run on macOS.
set -u
skill="${1:-$(cd "$(dirname "$0")/.." && pwd)/SKILL.md}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fails=0
check() { if [ "$2" = ok ]; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails + 1)); fi; }

fn=$(sed -n '/^flux_snowflake_tool_setup() {/,/^}/p' "$skill")
[ -n "$fn" ] || { echo "setup function not found"; exit 1; }
version=v0.1.0
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64) platform=linux-x86_64 ;;
  Linux-aarch64) platform=linux-aarch64 ;;
  Darwin-arm64) platform=macos-aarch64 ;;
  *) echo "unsupported test platform"; exit 1 ;;
esac
name="flux-snowflake-tool-$version-$platform.tar.gz"
marker="$work/EXECUTED"

mkbin() { # mkbin <dir> <version-output> <exit-code>
  mkdir -p "$1"
  printf '#!/bin/sh\ntouch "%s"\necho "%s"\nexit %s\n' "$marker" "$2" "$3" > "$1/flux-snowflake-tool"
  chmod 0755 "$1/flux-snowflake-tool"
}
mkarchive() { # mkarchive <out.tgz> <version-output> <exit-code>
  local d; d=$(newdir)
  mkbin "$d" "$2" "$3"
  tar -C "$d" -czf "$1" flux-snowflake-tool
}
sha() { { sha256sum "$1" 2>/dev/null || shasum -a 256 "$1"; } | cut -d' ' -f1; }
dirs=0
newdir() { dirs=$((dirs + 1)); mkdir -p "$work/d$dirs"; echo "$work/d$dirs"; }
pin() { printf '%s' "$fn" | sed -E "s/sum=[A-Za-z0-9_]+ ;;/sum=$1 ;;/"; }

good="$work/good.tgz"; mkarchive "$good" "flux-snowflake-tool 0.1.0" 0
goodsum=$(sha "$good")
pinned=$(pin "$goodsum")

# run <home> <curl-body> : runs the function in a fresh shell with a stubbed curl; prints rc, FST state and curl call count
run() {
  local home=$1 curlbody=$2 fnsrc=${3:-$pinned}
  mkdir -p "$home"
  HOME="$home" bash -c "
    CURL_CALLS=0; : > '$work/curl.args'
    curl() { CURL_CALLS=\$((CURL_CALLS+1)); echo \"\$*\" >> '$work/curl.args'; $curlbody; }
    $fnsrc
    flux_snowflake_tool_setup 2>'$work/stderr'; rc=\$?
    echo \"rc=\$rc fst=\${FST:+set} calls=\$CURL_CALLS\"
  "
}
serve_good='while [ "$1" != -o ]; do shift; done; cp '"$good"' "$2"'
dir() { echo "$1/.cache/flux-snowflake-tool/$version-$platform"; }

# 1 placeholders refuse
rm -f "$marker"; h="$work/h1"
out=$(run "$h" 'return 1' "$(pin RELEASE_SHA256_PLACEHOLDER)")
[[ $out == *"rc=1 fst= calls=0"* && ! -e $marker ]] && check "placeholder checksum refuses before any download" ok || check "placeholder checksum refuses before any download: $out" bad

# 1b a well-formed pin that does not match the download is rejected and nothing runs
rm -f "$marker"; h="$work/h1b"
out=$(run "$h" "$serve_good" "$(pin aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa)")
[[ $out == *"rc=1 fst= calls=1"* && ! -e $marker ]] && check "wrong 64-hex pin rejects a verified-looking download" ok || check "wrong 64-hex pin: $out" bad

# 1c shasum fallback when sha256sum is missing (skipped where shasum is absent)
if command -v shasum >/dev/null; then
  rm -f "$marker"; h="$work/h1c"
  out=$(run "$h" "$serve_good" "sha256sum() { return 127; }; $pinned")
  [[ $out == *"rc=0 fst=set calls=1"* ]] && check "installer works through the shasum fallback" ok || check "shasum fallback: $out" bad
else
  echo "skip installer shasum fallback (shasum not installed)"
fi

# 2 good install, bounded curl, https only, staging under HOME
rm -f "$marker"; h="$work/h2"
out=$(run "$h" "$serve_good")
[[ $out == *"rc=0 fst=set calls=1"* ]] && check "good archive installs" ok || check "good archive installs: $out" bad
grep -q -- '--connect-timeout 10' "$work/curl.args" && grep -q -- '--max-time 120' "$work/curl.args" && grep -q -- "--proto =https" "$work/curl.args" && check "curl has https-only and finite timeouts" ok || check "curl has https-only and finite timeouts" bad
[ -z "$(ls -A "$h/.cache/flux-snowflake-tool" | grep '^\.stage')" ] && check "staging directory removed" ok || check "staging directory removed" bad

# 3 second run uses the cached verified archive without the network
out=$(run "$h" 'return 1')
[[ $out == *"rc=0 fst=set calls=0"* ]] && check "valid cached archive needs no download" ok || check "valid cached archive needs no download: $out" bad

# 4 tampered cached BINARY printing the right version is replaced, never executed
rm -f "$marker"; h="$work/h4"; run "$h" "$serve_good" >/dev/null; rm -f "$marker"
mkbin "$(dir "$h")" "flux-snowflake-tool 0.1.0" 0; echo '# tampered' >> "$(dir "$h")/flux-snowflake-tool"
printf '#!/bin/sh\ntouch "%s.tampered"\necho "flux-snowflake-tool 0.1.0"\n' "$marker" > "$(dir "$h")/flux-snowflake-tool"
out=$(run "$h" 'return 1')
[[ $out == *"rc=0 fst=set calls=0"* && ! -e "$marker.tampered" ]] && cmp -s "$(dir "$h")/flux-snowflake-tool" <(tar -xzOf "$good" flux-snowflake-tool) && check "tampered cached binary is replaced from the verified archive and never executed" ok || check "tampered cached binary: $out" bad

# 5 tampered cached ARCHIVE with a failing network: refuse, keep the file, execute nothing
rm -f "$marker"; h="$work/h5"; run "$h" "$serve_good" >/dev/null; rm -f "$marker" "$marker.tampered"
echo junk >> "$(dir "$h")/$name"; before=$(sha "$(dir "$h")/$name")
mkbin "$(dir "$h")" "flux-snowflake-tool 0.1.0" 0
out=$(run "$h" 'return 1')
[[ $out == *"rc=1 fst= "* && ! -e $marker && $(sha "$(dir "$h")/$name") == "$before" ]] && check "tampered archive and no network: refused, nothing executed, file kept" ok || check "tampered archive and no network: $out" bad

# 6 tampered archive with a good download: repaired
out=$(run "$h" "$serve_good")
[[ $out == *"rc=0 fst=set calls=1"* && $(sha "$(dir "$h")/$name") == "$goodsum" ]] && check "tampered archive is replaced by a verified download" ok || check "tampered archive repaired: $out" bad

# 7 tampered DOWNLOAD rejected, existing valid install preserved
rm -f "$marker"; h="$work/h7"; run "$h" "$serve_good" >/dev/null
rm -f "$(dir "$h")/$name"   # force a download attempt next time; the old binary remains
before=$(cat "$(dir "$h")/flux-snowflake-tool")
out=$(run "$h" 'while [ "$1" != -o ]; do shift; done; cp '"$good"' "$2"; echo x >> "$2"')
[[ $out == *"rc=1 fst= "* && "$(cat "$(dir "$h")/flux-snowflake-tool")" == "$before" ]] && check "tampered download rejected; existing install not deleted" ok || check "tampered download: $out" bad
[ -z "$(ls -A "$h/.cache/flux-snowflake-tool" | grep '^\.stage')" ] && check "staging cleaned after failure" ok || check "staging cleaned after failure" bad

# 8 archive with extra members is refused
extra="$work/extra.tgz"; d=$(newdir); mkbin "$d" "flux-snowflake-tool 0.1.0" 0; echo x > "$d/extra"; tar -C "$d" -czf "$extra" flux-snowflake-tool extra
extrasum=$(sha "$extra"); fn8=$(pin "$extrasum")
rm -f "$marker"; h="$work/h8"
out=$(run "$h" 'while [ "$1" != -o ]; do shift; done; cp '"$extra"' "$2"' "$fn8")
[[ $out == *"rc=1 fst= "* && ! -e $marker ]] && check "archive with extra members refused" ok || check "archive with extra members: $out" bad

# 9 non-zero --version exit with the right text is a failure
bad="$work/badexit.tgz"; mkarchive "$bad" "flux-snowflake-tool 0.1.0" 1
badsum=$(sha "$bad"); fn9=$(pin "$badsum")
h="$work/h9"
out=$(run "$h" 'while [ "$1" != -o ]; do shift; done; cp '"$bad"' "$2"' "$fn9")
[[ $out == *"rc=1 fst= "* ]] && check "non-zero --version exit fails setup" ok || check "non-zero --version exit: $out" bad

# 10 wrong reported version fails
wrong="$work/wrong.tgz"; mkarchive "$wrong" "flux-snowflake-tool 9.9.9" 0
wsum=$(sha "$wrong"); fn10=$(pin "$wsum")
h="$work/h10"
out=$(run "$h" 'while [ "$1" != -o ]; do shift; done; cp '"$wrong"' "$2"' "$fn10")
[[ $out == *"rc=1 fst= "* ]] && check "wrong reported version fails setup" ok || check "wrong version: $out" bad

[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
