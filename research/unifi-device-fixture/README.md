# Rattle MCP-04 synthetic UniFi Network device projection

Exact public source pinned at `LordGnomish/homelab-mcp-rs` main commit `975519c139b3dd1c315767230f5d208bd7bd2100`:
- [read.rs DEVICE_FIELDS and get_device_details](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/unifi-mcp/src/tools/read.rs) blob 3502619a859931b0fd1c7cf722c92f47aeca00e5.
- [client.rs integration prefix, explicit/default/discovery site selection and meta error](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/unifi-mcp/src/client.rs) blob 2dbb900d31fabba6f33eeddb29007082db086d1b.
- [validate.rs device validation](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/mcp-core/src/validate.rs) blob 727c0eaa9be8f3fa696abea45389b163077562d8; [args.rs optional string](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/mcp-core/src/args.rs) blob 18e1966bd049ab83c1690aaa9f47282002d71473.
- [project.rs projection and finish](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/mcp-core/src/project.rs) blob d40c392001f8b557cbb695959a4d6e07679cd121; [main.rs fictional seed](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/unifi-mcp/src/main.rs#L359-L360) blob e311966ff5b3e084bc0a886b98993260d3ee56e8.

Input fixture contains fabricated default site, site discovery and device JSON receipts. No actual request; result `calls` is a synthetic trace, not transport evidence. Prefix exact. Device ID Rust-compatible Unicode whitespace trim and ASCII allowlist; reject traversal/slash/backslash/percent and malformed ID before trace. Explicit site trimmed wins; null/blank falls to configured default (no trim) then first site only. Optional console string validated but ignored, no target selection. UTF-8 bytes percent-encoded as path segments. Site additionally fenced to nonempty <=256 bytes, no control, literal . or .. denied; source itself does not validate site string. Discovery missing/invalid first ID notfound, no device trace. Receipt status exact 200 lexical, meta.rc error rejected, no upstream body/message echoed.

Bounded trie implements all declared DEVICE_FIELDS nested interfaces/ports/PoE/radio/lag metadata/uplink and page fields, bare list/object/page. Empty arrays remain valid, all unknown result fails instead of falsely empty; scalar/complex leaf semantics preserve source-compatible omissions. Fixture `omitted` sorted unique safe dotted path tokens incl arrays rather than literal production finish notes. Unknown values omitted; known strings URL-ish/control/marker/length fenced instead of claiming full redaction. Conservative projected numeric finite decimal scope (abs<=1e9, <=6 fractional digits, no exponent notation) returns fixture_scope on unrepresented numeric field rather than pass through nonfinite; omitted unknown numbers not emitted. Parser scaffold inherited from audited Rattle Proxmox synthetic fixture; input 64 KiB, parse depth16, array512, object128, nodes8192. Not a complete private-data or production security boundary.

Restored shared file hashes exactly equal initial immutable Blood test files; 49 shared full JSON projections and synthetic trace comparisons (18 successes,31 denials,31 synthetic GET receipts). Local Rust compiler with `--edition=2021 -D warnings`: 49/49 plus 7/7 Rattle-only numeric/parser fence cases. **Not actual native Rattle execution**. Existing Rust-dialect stdio fixture unproved target; separately authorized pinned native Rattle compiler must build exact hash then execute `conformance.py` and `fence_conformance.py`. No network, provider credential, data, device commands, runtime integration or GitHub writes. No implied UniFi device management or firewall/VLAN changes.

## Isolated native operator evidence (not hosted comparator)

The authorized pinned native VM124 operator reported completion
2026-12-27 19:23:35 UTC, exact source SHA256
dfd82d78a73a3ef78a42d5e2738c8ad2f7e87ec45abd42403b2bcbf6b6206f2e,
native ELF SHA256
d1daf409fc52400fa053c66370c0eeea1b4a1f860fa956dd009a34f1fbeecac5.
Verified operator results: 49/49 exact shared process vectors (18 full
projections, 31 denials, 31 synthetic GET receipts) plus 7/7 parser/decimal
fence vectors. Same proof-disabled Rust-dialect fixture scope; no theorem
proof claim. The supplied native operator evidence does not publish an ELF,
establish public compiler bootstrap, or imply actual GET/UniFi access.

Separate hosted comparator workflow compiles only the source using official
ordinary Rust 1.85.1 and executes these same fabricated fixtures in a
disconnected network namespace (loopback down, no IPv4/IPv6 default routes).
This is not hosted Rattle-native evidence. No live UniFi, site, device,
authentication, inventory, credentials, actual GET, or configuration access.
