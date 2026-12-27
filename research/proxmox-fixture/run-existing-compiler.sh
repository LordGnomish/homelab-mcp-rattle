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
src="$app/research/proxmox-fixture"
test "$app" != "$out" && test -d "$out" && test -z "$(ls -A "$out")"
test "$(git -C "$app" rev-parse HEAD)" = 214b40958782cc730038229f62e6c385f8b39352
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
  '3b52e63f8ac05971404a2b597e5ca3cab167ea8626b06b32fcc8ac0f9b7f6d13  src/main.rs' \
  'adde34d3376878f6c786843f33cbeb691c76c53cbf9982c12bbe94aa35d453d7  conformance.py' \
  '3e85f8541aae2556a6ca1645362ddc6bb0659ac3aed19ba271627ca22adf4269  public-tool-contract.json' | sha256sum --check)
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
  "$compiler" build --unproved --crate-name proxmox_fixture --output "$out/proxmox-fixture" \
  --library-crates core,os,access,heap,global,alloc,std "${args[@]}" \
  "proxmox_fixture=$src/src/main.rs,core,std" 2>&1 | tee "$out/native-build.txt"
test -x "$out/proxmox-fixture"
file "$out/proxmox-fixture" | tee "$out/native-file.txt"
sha256sum "$out/proxmox-fixture" | tee "$out/native-executable.sha256"
grep -Eq 'ELF 64-bit LSB (pie )?executable, x86-64' "$out/native-file.txt"
timeout 30s python3 -I "$src/conformance.py" "$out/proxmox-fixture" | tee "$out/proxmox-conformance.json"
python3 - "$out/proxmox-conformance.json" <<'PY'
import json,pathlib,sys
report=json.loads(pathlib.Path(sys.argv[1]).read_text())
if report != {'total':342,'pass':342,'failures':[]}:
    raise SystemExit(f'proxmox gate mismatch: {report!r}')
PY
