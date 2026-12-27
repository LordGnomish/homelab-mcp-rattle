#!/usr/bin/env bash
# Operator-run, isolated synthetic only. No fallback or network bootstrap.
set -euo pipefail
umask 077
if [ "$#" -ne 6 ]; then
  echo "usage: $0 APP_CHECKOUT EXPECTED_APP_HEAD BAZEL_EXECUTABLE EXPECTED_BAZEL_SHA256 EXISTING_BAZEL_CACHE EMPTY_OUTPUT_DIR" >&2; exit 2
fi
app=$(realpath "$1"); head=$2; bazel=$(realpath "$3"); bazel_sha=$4; cache=$(realpath "$5"); out=$(realpath "$6")
[[ "$head" =~ ^[a-f0-9]{40}$ && "$bazel_sha" =~ ^[a-f0-9]{64}$ ]]
test "$(uname -m)" = x86_64; test -x "$bazel"; test -d "$cache" && test -n "$(ls -A "$cache")"
test -d "$out" && test -z "$(ls -A "$out")"; test "$app" != "$out" && test "$cache" != "$out"
# Do not create network namespaces here; the operator must establish one.
# Reject any visible non-loopback interface and require usable IPv4 loopback.
python3 -I - <<'PY'
import socket
if {name for _,name in socket.if_nameindex()} != {'lo'}:raise SystemExit('HOLD: namespace is not loopback-only')
with socket.socket() as s:s.bind(('127.0.0.1',39073))
PY
printf '%s  %s\n' "$bazel_sha" "$bazel" | sha256sum --check
test "$(git -C "$app" rev-parse HEAD)" = "$head"
upstream=$(realpath "$app/../rattle"); test "$(git -C "$upstream" rev-parse HEAD)" = 3237c1496bb7566637d2bacf51c67d8c984d4e56
test -z "$(git -C "$upstream" status --porcelain --untracked-files=no)"
test -z "$(git -C "$app" status --porcelain --untracked-files=no)"
test "$(git -C "$app" hash-object MODULE.bazel)" = 3d914f5eb409ea4f2f86970c32cdd9ce79406176
git -C "$app" ls-files --error-unmatch research/metrics-provider-fixture/{src/main.rs,provider.c,BUILD.bazel,provider_conformance.py,public-tool-contract.json} >/dev/null
src="$app/research/metrics-provider-fixture"
(cd "$src"; sha256sum --check <<'HASHES'
0d790bf1d76381d941d4a5bcdec7a28300f612709dc4f6c42292cedf16a4a2f1  src/main.rs
5845fe70de9787ef3456348e16142c992b53bc644ee3d154b641faf1a980e412  provider.c
65c171ad65698170de3bb158599404ba65d006a0763b3f3475cc72723d9b1a35  BUILD.bazel
2d578aa33633a5297c569fd50b065eb78588ffb1a2069b0bb831e9ebfbe3365d  provider_conformance.py
83aaa7101534f433e30ca2cb7970aee58e08da5e3a5406e671347518b177baf4  public-tool-contract.json
HASHES
)
mkdir "$out/home"
printf 'proof=disabled; fallback=false; app=%s; upstream=%s; bazel_sha256=%s\n' "$head" "$(git -C "$upstream" rev-parse HEAD)" "$bazel_sha" > "$out/scope.txt"
(cd "$app"; timeout --signal=TERM --kill-after=10s 600s env -i PATH=/usr/bin:/bin LANG=C HOME="$out/home" "$bazel" --ignore_all_rc_files --batch --output_user_root="$cache" build --nofetch --repository_disable_download //research/metrics-provider-fixture:metrics_loopback_fixture) 2>&1 | tee "$out/native-build.txt"
elf="$app/bazel-bin/research/metrics-provider-fixture/metrics_loopback_fixture"
test -x "$elf"; file "$elf" | tee "$out/native-file.txt"; grep -Eq 'ELF 64-bit LSB (pie )?executable, x86-64' "$out/native-file.txt"
sha256sum "$elf" | tee "$out/native-elf.sha256"
timeout 60s python3 -I "$src/provider_conformance.py" "$elf" | tee "$out/native-conformance.json"
python3 -I - "$out/native-conformance.json" <<'PY'
import json,sys
with open(sys.argv[1]) as f:r=json.load(f)
if r!={'total':148,'pass':148,'provider_get_requests':112,'expected_provider_get_requests':112,'failures':[]}: raise SystemExit('HOLD: native conformance mismatch')
PY
