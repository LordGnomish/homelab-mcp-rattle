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
src="$app/research/adguard-fixture"
test "$app" != "$out" && test -d "$out" && test -z "$(ls -A "$out")"
test "$(git -C "$app" rev-parse HEAD)" = 8c153532ba3c6f544e2101226a223d0f5922bdf7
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
  '6c6a95f31db25e5b8341aec21c42bdf93f463c2852aa8ae5fbd0a468bbebf3a2  src/main.rs' \
  '2b38d7303ac2b07c19765687392c11067e5fc80da9ff2931ad23a3f360c72346  conformance.py' \
  '12ace674eccc5957fb2653469963c7ca9f05c4ef3f5e65f47b6c73225859d5a9  public-tool-contract.json' | sha256sum --check)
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
  "$compiler" build --unproved --crate-name adguard_fixture --output "$out/adguard-fixture" \
  --library-crates core,os,access,heap,global,alloc,std "${args[@]}" \
  "adguard_fixture=$src/src/main.rs,core,std" 2>&1 | tee "$out/native-build.txt"
test -x "$out/adguard-fixture"
file "$out/adguard-fixture" | tee "$out/native-file.txt"
sha256sum "$out/adguard-fixture" | tee "$out/native-executable.sha256"
grep -Eq 'ELF 64-bit LSB (pie )?executable, x86-64' "$out/native-file.txt"
timeout 30s python3 -I "$src/conformance.py" "$out/adguard-fixture" | tee "$out/adguard-conformance.json"
python3 - "$out/adguard-conformance.json" <<'PY'
import json,pathlib,sys
report=json.loads(pathlib.Path(sys.argv[1]).read_text())
if report != {'total':236,'pass':236,'failures':[]}:
    raise SystemExit(f'adguard gate mismatch: {report!r}')
PY
