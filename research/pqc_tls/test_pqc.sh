#!/usr/bin/env bash
set -euo pipefail
umask 077
src="$(cd "$(dirname "$0")"&&pwd)/pqc_fixture.c"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
openssl version
pkg-config --atleast-version=3.5 openssl
pkg-config --modversion openssl
openssl req -x509 -newkey rsa:2048 -sha256 -days 1 -nodes -subj /CN=Fixture-CA -addext 'basicConstraints=critical,CA:TRUE' -keyout ca.key -out ca.crt 2>/dev/null
openssl req -x509 -newkey rsa:2048 -sha256 -days 1 -nodes -subj /CN=Other-CA -addext 'basicConstraints=critical,CA:TRUE' -keyout other-ca.key -out other-ca.crt 2>/dev/null
mk_cert() {
  local name="$1" host="$2" usage="$3" serial="$4"
  openssl req -new -newkey rsa:2048 -sha256 -nodes -subj "/CN=$host" -keyout "$name.key" -out "$name.csr" 2>/dev/null
  printf 'subjectAltName=DNS:%s\nextendedKeyUsage=%s\nkeyUsage=digitalSignature,keyEncipherment\n' "$host" "$usage" >"$name.ext"
  openssl x509 -req -in "$name.csr" -CA ca.crt -CAkey ca.key -set_serial "$serial" -days 1 -sha256 -extfile "$name.ext" -out "$name.crt" 2>/dev/null
}
mk_cert service service.test serverAuth 1001
mk_cert wrong wrong.test serverAuth 1002
mk_cert agent agent.test clientAuth 1003
mk_cert wrong-agent wrong.test clientAuth 1004
cc -std=c11 -O2 -Wall -Wextra -Werror "$src" -o fixture $(pkg-config --cflags --libs openssl)
timeout 15 ./fixture
