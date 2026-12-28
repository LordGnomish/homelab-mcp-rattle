# Rattle MCP-02 synthetic EVCC energy projection

Exact public Rust contract: `LordGnomish/homelab-mcp-rs` main commit `975519c139b3dd1c315767230f5d208bd7bd2100`, [read.rs](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/evcc-mcp/src/tools/read.rs) blob d11a71b869e0ea4b7eb5dcae6253723f576c744e, [tools/mod.rs](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/evcc-mcp/src/tools/mod.rs) blob b283ec5b60aa6db0aef5614a035641320672d39a, [project/result.rs](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/mcp-core/src/project/result.rs) blob 26f28906de4817f38926593da5aa9d605cf40bb6, [lib.rs](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/evcc-mcp/src/lib.rs) blob bdca80f99cdf206d8db4323a2322f04f3ed05543 (public fictional seed). Parser/stdio scaffold adapted from previously audited synthetic Rattle Proxmox fixture, itself derived from the audited Rattle bounded NDJSON scaffold. No real service, HTTP/client, authentication, provider, credentials, actual device reads or charge commands.

Exact 21 shared expected JSON vectors, source seed and independent conformance script identical to Blood. Output separates full compact legacy projection from canonical typed values; absent home/charge power defaults 0 only in legacy, absent boolean false only in legacy, observed zero and false distinct, missing/invalid/partial canonical unavailable null. Source PV object/direct precedence and array sum, battery object/top-level precedence and unweighted array display average retained in scope. Plan SoC is not measured SoC, plan ID0 yields no inferred active/ready state. Signed empirical W preserved without direction interpretation. Reject malformed/missing loadpoints and non-object rows instead of empty list. No claims of freshness, trust, actual reserve, readiness or safety.

Deliberate numeric research restriction: inputs inside the fabricated response must be representable as exact signed decimal micro-units, abs value <= 1,000,000,000, maximum six fraction digits, no exponent notation. Outside scope returns fixture_scope, including omitted unknown values outside the range. Exact fixed-point sums and half-away-from-zero rounded unweighted SoC average avoid unverified Rattle float parse/format; no claim of arbitrary f64 equivalence or rounding edge parity outside the 21 fixtures. Source numeric JSON lexeme preserved for scalar values. Conservative parser fence 64 KiB, depth 16, 512 list items, 128 members/object, 8192 nodes; strict UTF-8/duplicate rejection; constrained known scalar strings. This is not a full redaction or private data ingress boundary. Strict status lexical `200` as in shared receipt.

Actual local comparison: distribution Rust compiler, `--edition=2021 -D warnings`, 21/21 byte-identical shared vector full JSON comparisons and 7/7 local candidate-only process fences. **Not actual Rattle native**. Existing pinned Rattle Rust-dialect stdio fixture uses unproved target; native compiler validation must be done via separately permitted pinned operator build with exact source hash, followed by both test scripts: `python3 conformance.py <native-program>` and `python3 fence_conformance.py <native-program>`. A subsequent isolated native operator result is recorded below. No remote writes or runtime integration.

 
## Isolated native operator evidence (not hosted comparator)

The authorized pinned native VM124 operator reported the source-only build
completed 2026-12-27 19:05:13 UTC, exact source SHA256
e1f721f5c57a6058f8e311f3790faafb4abe424cd1e5668060cb4533debe5050, native
ELF SHA256 913ad47316c5c0aca08f2f3d366bc7ed2f88836788316cb1aeee5d0dc1f908be.
Actual operator results: 21/21 shared process vectors plus 7/7 independent
numeric/parser fences. Same unproved Rust-dialect fixture scope as prior
native MCP fixture; no theorem-proof claim. This records the operator's
verified result; does not publish the binary or imply a clean public native
toolchain bootstrap.

Separate GitHub hosted workflow builds only standard Rust 1.85.1 portability
comparators and runs the same fictional fixtures in a disconnected namespace
(loopback down, no default routes). The shared script's historical "actual
native process" wording denotes actual process execution, not compiler
identity. Hosted comparator output is not hosted Rattle-native evidence.
