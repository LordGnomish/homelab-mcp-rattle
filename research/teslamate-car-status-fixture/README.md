# Rattle MCP-03 synthetic TeslaMate get_car_status typed row projection

Exact source pin: [tools.rs lines 176–242](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/teslamate-mcp/src/tools.rs#L176-L242), blob f327e36f43a767252fb5925a1275fe7703eb90cc, [public PostgreSQL test fixture](https://github.com/LordGnomish/homelab-mcp-rs/blob/975519c139b3dd1c315767230f5d208bd7bd2100/crates/teslamate-mcp/tests/postgres.rs), blob 70114326da356d2b0db943407ecc1d3b497f77d2. Exact 29 shared vectors, conformance harness and public fictional answer byte-identical with Blood.

Only typed fictional SQL row is accepted; receipt `query:"get_car_status_v1"`, `bind_car_id` and row are asserted synthetic input, not a SQL query or actual database receipt. Positive lexical integer i32 only for argument and exact matched bind. Missing row receipt invalid; null row notfound; non-object row upstream error; source typed id fallback if invalid/missing or null, independently reject a valid mismatch. i16 battery fields retain source's typed values even outside 0–100; wrong type or i16 overflow null. Nullable source f64-like fields and strings emitted unchanged in represented scope; missing/null/invalid type null, observed zero/signed values retained; old source timestamp preserved with no freshness inference. Exactly 14 payload fields, unknown extra row keys ignored; known string fixture fence (URL-ish, control, marker, >1024 bytes), not production data sanitization; actual positions/coordinates private. Every success synthetic=true, trusted=false, read_only=true, write_calls=0. No SQL, DB access, sorting execution, endpoint, credentials, actual vehicle commands or freshness inference.

Numeric implementation restriction for the seven projected f64-like fields: exact bounded decimal lexical shape, magnitude <= 1,000,000,000 and <=6 fractional digits, no exponent notation; outside scope explicitly returns fixture_scope rather than silently creating a null/zero. This is a conservative synthetic-only limitation, not broad floating point parity. Integer IDs handled separately with true i32 bounds. Parser/stdio scaffold inherited from audited Rattle Proxmox synthetic fixture; bounds 64 KiB, depth 16, 512 list items, 128 members/object, 8192 parsed nodes, strict UTF-8/duplicate rejection.

Actual distribution Rust comparator `--edition=2021 -D warnings`: 29/29 exact shared full JSON tests (12 projections and 17 denials) and 7/7 Rattle-only numeric/parser fence cases. **Not native Rattle.** Existing Rattle Rust-dialect stdio fixture uses unproved target; native compiler validation requires separately permitted pinned operator build with exact source, then both `conformance.py` and `fence_conformance.py` against actual native executable. Source-based SQL ordering and bind contract reviewed; no actual PostgreSQL query and no DB integration claim. No source or remote change beyond scratch candidate.

## Isolated native operator evidence (not hosted comparator)

The authorized pinned native VM124 operator reported completion
2026-12-27 19:11:25 UTC, exact source SHA256
d21cf4ba67a144ce204bb3906ddcc366ba3e986c360be1068a10272209932c78,
native ELF SHA256
00f7a9ed90a14be820a7ba5c740d321f34f788cf62ec3066fe658bb96d69e5d9.
Verified operator results: 29/29 exact shared process vectors plus 7/7
additional parser/decimal fence vectors. Same unproved Rust-dialect fixture
mode; no theorem-proof claim. This records the operator's separately verified
native result, without releasing the binary or implying public compiler bootstrap.

Separate GitHub hosted comparator workflow compiles only the source using
official ordinary Rust 1.85.1 and executes these same fictional fixtures
in a disconnected network namespace (loopback down, no IPv4/IPv6 default
routes). This is not a hosted Rattle-native result. Actual SQL, PostgreSQL,
vehicle, live coordinates, authentication and device control are absent.
