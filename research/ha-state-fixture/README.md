# Synthetic HA get_state Rattle Rust-dialect fixture

Source-derived read-only compatibility slice matching the independent Blood
fixture. Public Rust source revision 975519c139b3dd1c315767230f5d208bd7bd2100
and exact tool/validate/projection Git blobs are recorded in
public-tool-contract.json. Reviewed Rattle draft #2 base
61419e2d4c2d5d07e187860d735eac5c05a92f5b. This program only reads stdin and
emits fictional JSON projections/receipts on stdout. A GET receipt is
a literal string, never a network request. No HA/device/provider, credentials,
HTTP/TLS/auth, real entity values, or production control.

The bounded parser, framing and JSON encoder follow the existing independent
reviewed synthetic AdGuard Rattle fixture source SHA256
6c6a95f31db25e5b8341aec21c42bdf93f463c2852aa8ae5fbd0a468bbebf3a2.
HA-specific UTF8 whitespace trimming, entity grammar, source-derived ASCII
secret-field classifier, helper code detection, redaction of state/initial/
options, grouped omission notes, null versus zero/false, and projection were
implemented against the unchanged shared Blood candidate oracle. Strict
synthetic scope includes printable ASCII dynamic attribute names/titles,
simple scalar/list nesting, deny URL-like ?, #, @ strings, exact fixture
entity binding, duplicate rejection, 64 KiB frame limit and bounded parse
depth/member/array/node counts. It deliberately omits general Unicode secret
regex, arbitrary URL sanitization, complex generic object/array projection,
quoted omission keys, Rust wire error envelope and exact 3000-byte note
truncation. Do not send live household/provider data to this fixture.

Actual local comparator: Rust 1.85.1, -D warnings, 826/826 unchanged independent
process vectors (811 synthetic GET receipts, 15 validation no-receipt), plus
10 framing/fence cases in edge_cases.py. This is Rust-dialect comparator
evidence, NOT a native Rattle result or full source equivalence. The extra
10 cases are separate and do not inflate the shared 826 count.

The additive BUILD.bazel declares the existing unproved Rust-dialect
fixture mode, same as the prior AdGuard fixture. The staged script runs
only a previously verified pinned Rattle native compiler/artifacts on
isolated scratch, checks exact commit/module/source SHA and ELF output,
then requires the unchanged 826 process results plus ten extra cases.
It performs no compiler fetch, install, VM/prod operation or live I/O.
No formal proof or physical protocol support is claimed. The separately
verified native operator evidence below is distinct from hosted Rust CI.

Commands for the isolated compiler operator:
    bash research/ha-state-fixture/run-existing-compiler.sh /isolated/repo EXPECTED_UPSTREAM_GIT_SHA EXPECTED_COMPILER_SHA256 /isolated/empty-output

For comparator-only validation with a local Rust executable:
    python3 conformance.py /path/to/fixture
    python3 edge_cases.py /path/to/fixture


## Isolated native operator evidence (not hosted comparator)

The authorized pinned native VM124 operator reported the source-only build
completed 2026-12-27 19:05:13 UTC, exact source SHA256
af4cafaa4c8db11d2e25f269ec486bfaf256c9bc183513cf4e466a1e3335047a, native
ELF SHA256 b2ff6f02988109e990260af9b346564d972aa6d5afb9ffa108ea05244fcbf244.
Actual operator results: 826/826 shared process vectors plus 10/10 independent
framing/fence vectors. Same unproved Rust-dialect fixture scope as prior
native MCP fixture; no theorem-proof claim. This records the operator's
verified result; does not publish the binary or imply a clean public native
toolchain bootstrap.

Separate GitHub hosted workflow builds only standard Rust 1.85.1 portability
comparators and runs the same fictional fixtures in a disconnected namespace
(loopback down, no default routes). This is not a hosted Rattle-native result.
