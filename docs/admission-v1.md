# Synthetic MCP admission model

Scope: pure typed decision only, no parser, credential check, network, session store, replay detector, or upstream invocation. This is not a real MCP server. Only two fictional read-only tools are known (IDs 1 and 2). The caller must establish trusted facts outside the model; neither a client assertion nor a language proof establishes them. The returned diagnostic code is internal; do not expose auth/debug details to clients. Denial precedence: 1 auth; 2 malformed schema or length outside 1..65536 bytes; 3 session; 4 replay; 5 non-read-only (never writes); 6 unknown tool; 0 admit. No actual writes or credentials.

Shared neutral test fixture: 32 boolean combinations × 5 byte lengths × 5 tool IDs = 800 assertions in 32 native tests. Both use identical values and expected codes (u32 boundary). The fixture is finite, not proof of actual transport or universal correctness. Native execution and independent source review must be verified before claims. Rattle pure Bazel target uses an existing verified toolchain checkout next to this repo. CI workflow not yet established; isolated research smoke is not a public self-hosted runner or production.

No network service or device is launched by this draft. Companion language project and Rust public reference remain separate. Part of #1.
