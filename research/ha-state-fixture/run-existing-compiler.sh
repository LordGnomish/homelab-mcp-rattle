#!/usr/bin/env bash
# Synthetic research only. Never bootstraps or fetches a compiler, never runs Bazel,
# never touches devices or production. Requires pre-existing verified compiler/artifacts.
set -euo pipefail
umask 077
if [ "$#" -ne 4 ]; then
  echo "usage: $0 /isolated/app-checkout EXPECTED_UPSTREAM_GIT_SHA EXPECTED_COMPILER_SHA256 /isolated/output-directory" >&2
  exit 2
fi
app=$(realpath "$1")
expected_upstream=$2
expected_compiler=$3
out=$(realpath "$4")
upstream=$(realpath "$app/../rattle")
module="$upstream/rattle"
src="$app/research/ha-state-fixture"
test "$app" != "$out" && test -d "$out" && test -z "$(ls -A "$out")"
test "$(git -C "$app" rev-parse HEAD)" = 61419e2d4c2d5d07e187860d735eac5c05a92f5b
test "$(git -C "$upstream" rev-parse HEAD)" = "$expected_upstream"
test "$expected_upstream" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
test "$(git -C "$app" hash-object MODULE.bazel)" = 3d914f5eb409ea4f2f86970c32cdd9ce79406176 || {
  echo "Module hash differs from reviewer-approved base; inspect before running." >&2
  exit 2
}
test "$(uname -m)" = x86_64
compiler="$module/build/rattle"
test -x "$compiler"
printf '%s  %s\n' "$expected_compiler" "$compiler" | sha256sum --check
test -f "$src/src/main.rs" && test -f "$src/conformance.py" && test -f "$src/public-tool-contract.json"
(cd "$src"; printf '%s\n' \
  'af4cafaa4c8db11d2e25f269ec486bfaf256c9bc183513cf4e466a1e3335047a  src/main.rs' \
  'c9ba18cb059d5b8c79be37d4107fc9c993218e558ac277a19822a909ba92f6a2  conformance.py' \
  '428586b6d34dff060ed25a8b9ec5ae5b9f08802872e3b51681478c76bfea3e18  public-tool-contract.json' \
  '095c50777a3993a047fc47e30c836ff55d949bc437dd5a95299a56678981a0f3  edge_cases.py' | sha256sum --check)
libs=(core os access heap global alloc std)
args=()
evidence="$out/identity.sha256"
sha256sum "$compiler" "$src/src/main.rs" "$src/conformance.py" "$src/public-tool-contract.json" > "$evidence"
for c in "${libs[@]}"; do
  iface="$module/bazel-bin/library/$c/$c.rti"
  # Decline to build anything missing; these are the prebuilt library artifacts
  # required by the pinned documented direct unproved build path.
  test -s "$iface" && test -s "${iface%.rti}.rts" && test -s "${iface%.rti}.rtc"
  sha256sum "$iface" "${iface%.rti}.rts" "${iface%.rti}.rtc" >> "$evidence"
  args+=("$c=$iface")
done
mkdir "$out/home"
printf 'research-only; source=%s; upstream=%s; proof=disabled\n' "$(git -C "$app" rev-parse HEAD)" "$expected_upstream" | tee "$out/scope.txt"
timeout --signal=TERM --kill-after=10s 180s env -i PATH=/usr/bin:/bin LANG=C HOME="$out/home" \
  "$compiler" build --unproved --crate-name ha_state_fixture --output "$out/ha-state-fixture" \
  --library-crates core,os,access,heap,global,alloc,std "${args[@]}" \
  "ha_state_fixture=$src/src/main.rs,core,std" 2>&1 | tee "$out/native-build.txt"
test -x "$out/ha-state-fixture"
file "$out/ha-state-fixture" | tee "$out/native-file.txt"
sha256sum "$out/ha-state-fixture" | tee "$out/native-executable.sha256"
grep -Eq 'ELF 64-bit LSB (pie )?executable, x86-64' "$out/native-file.txt"
timeout 30s python3 -I "$src/conformance.py" "$out/ha-state-fixture" | tee "$out/ha-state-conformance.json"
python3 - "$out/ha-state-conformance.json" <<'PY'
import json,pathlib,sys
report=json.loads(pathlib.Path(sys.argv[1]).read_text())
if report != {'total':826,'pass':826,'validation_no_call':15,'synthetic_get_receipts':811,'failures':[]}:
    raise SystemExit(f'HA get_state gate mismatch: {report!r}')
PY

timeout 30s python3 -I "$src/edge_cases.py" "$out/ha-state-fixture" | tee "$out/ha-state-edges.txt"
grep -Fx "10 Rattle-dialect framing/fence vectors passed; synthetic only" "$out/ha-state-edges.txt"
