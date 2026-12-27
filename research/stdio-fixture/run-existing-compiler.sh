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
src="$app/research/stdio-fixture"
test "$app" != "$out" && test -d "$out" && test -z "$(ls -A "$out")"
test "$(git -C "$app" rev-parse HEAD)" = e08f3b19c98f2ab0eec1e48e3466044498283008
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
test -f "$src/src/main.rs" && test -f "$src/stdio_conformance.py" && test -f "$src/interactive_edges.py"
(cd "$src"; printf '%s\n' \
  '05f4208d24f9af7d3aa523095cd1b898cfb47e2b107df675723858d152a7610f  src/main.rs' \
  '7e13150d9d6f0ad22954e6bb2341396d2d55ebd15bcf97e9a14875c5a2650996  stdio_conformance.py' \
  'facbc0af59b2a752646bf4c9171d27bd29ad99f110c881f8b395b03012221cb6  interactive_edges.py' | sha256sum --check)
libs=(core os access heap global alloc std)
args=()
evidence="$out/identity.sha256"
sha256sum "$compiler" "$src/src/main.rs" "$src/stdio_conformance.py" "$src/interactive_edges.py" > "$evidence"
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
  "$compiler" build --unproved --crate-name stdio_fixture --output "$out/stdio-fixture" \
  --library-crates core,os,access,heap,global,alloc,std "${args[@]}" \
  "stdio_fixture=$src/src/main.rs,core,std" 2>&1 | tee "$out/native-build.txt"
test -x "$out/stdio-fixture"
file "$out/stdio-fixture" | tee "$out/native-file.txt"
sha256sum "$out/stdio-fixture" | tee "$out/native-executable.sha256"
timeout 30s python3 -I "$src/stdio_conformance.py" "$out/stdio-fixture" | tee "$out/stdio-conformance.txt"
grep -Fxq '18 wire responses; 2 silent notifications' "$out/stdio-conformance.txt"
timeout 30s python3 -I "$src/interactive_edges.py" "$out/stdio-fixture" | tee "$out/stdio-interactive.txt"
grep -Fxq '277 additional wire assertions passed (includes 256 bounded ID responses)' "$out/stdio-interactive.txt"
