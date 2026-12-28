# homelab-mcp-rattle

**Research prototype — native synthetic stdio executable, not an installable or deployed MCP service.** This project explores a native Rattle admission and security core for local-first homelab integrations. The production aim is a standalone, offline-capable MCP server with provider-bound identity, read-only adapters first, and explicit authorization for future writes.

## Repository layout and maturity

The current default branch is the project entry point. The implementation is under development on [`prototype-rattle-mcp-admission-v1`](https://github.com/LordGnomish/homelab-mcp-rattle/tree/prototype-rattle-mcp-admission-v1); the evidence discussed here is tied to [commit `e08f3b19`](https://github.com/LordGnomish/homelab-mcp-rattle/commit/e08f3b19c98f2ab0eec1e48e3466044498283008), not necessarily to the moving branch tip.

| Layer | Current evidence |
| --- | --- |
| Typed admission | Native source, finite synthetic fixture tests; authenticated, schema-valid, initialized, non-replayed, read-only requests for fictional tool IDs 1–2 only |
| Service-plane PQC gate | Native policy checks caller-established TLS 1.3, hybrid key agreement, identity/binding/freshness; not a cryptography implementation |
| Hybrid mTLS | Separate OpenSSL provider fixture with synthetic certificates; no binding to live native MCP transport |
| JSON-RPC/stdio/HTTP | New bounded synthetic stdio candidate; proof-enabled local native build and process tests. Streamable HTTP and real provider authentication remain unimplemented. |
| Device adapters / production | Not implemented / no deployment or release claim |

Architecture and contracts: [admission model](https://github.com/LordGnomish/homelab-mcp-rattle/blob/e08f3b19c98f2ab0eec1e48e3466044498283008/docs/admission-v1.md), [PQC service-plane model](https://github.com/LordGnomish/homelab-mcp-rattle/blob/e08f3b19c98f2ab0eec1e48e3466044498283008/docs/pqc-admission-v1.md). Language parity: [homelab-mcp-blood](https://github.com/LordGnomish/homelab-mcp-blood).

**Trust boundary:** a future transport authenticates a peer and derives schema, session, replay and tool facts. The policy core consumes trusted facts, never client-supplied booleans. A separate bounded dispatcher may return fixed synthetic read results first. Device integration must remain outside the research fixture. Hybrid key agreement does not imply post-quantum signatures, and a passing provider test does not imply a deployed PQC service.

## Reproduce the research

There is no production installation command. Research only: use a disposable Linux x86-64 workspace without production data, credentials, or device-network access.

```sh
git clone https://github.com/LordGnomish/homelab-mcp-rattle.git
cd homelab-mcp-rattle
git checkout --detach e08f3b19c98f2ab0eec1e48e3466044498283008
```

The [Bazel module](https://github.com/LordGnomish/homelab-mcp-rattle/blob/e08f3b19c98f2ab0eec1e48e3466044498283008/MODULE.bazel) declares a local override at `../rattle/rattle`. Obtain and independently verify the upstream Rattle toolchain checkout and its revision there before execution. The current [BUILD file](https://github.com/LordGnomish/homelab-mcp-rattle/blob/e08f3b19c98f2ab0eec1e48e3466044498283008/BUILD.bazel) declares two library/test targets, not a binary target:

```sh
bazel test //:admission_test //:pqc_admission_test
```

The bounded local development run used upstream Rattle commit `3237c1496bb7566637d2bacf51c67d8c984d4e56`, a source-bootstrapped compiler SHA-256 `f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0` and Bazel 9.3.1. Both admission test targets actually passed (32 and 65 tests). The default proof-enabled `mcp_stdio` target checked theorem and verdict, and its executable passed 20 synthetic process cases, including version negotiation and optional protocol metadata. This is bounded evidence, not proof of functional correctness, network authentication or device parity.

```sh
bazel build //:mcp_stdio
python3 -I research/native_stdio/test_stdio.py bazel-bin/mcp_stdio
```

The proposed native workflow uses GitHub-hosted Linux only. It verifies the archive digest and extracts only the exact compiler member whose bytes independently matched the source bootstrap; the official upstream source checkout is separate. Community scripts, images and build caches are not trusted or executed. Hosted CI must actually pass before claiming a reproducible hosted build. Do not use a private home runner for a public repository.

Hosted [PQC provider research run 52081068381](https://github.com/LordGnomish/homelab-mcp-rattle/actions/runs/52081068381) succeeded for the audited commit; this is separate from application native execution.

The [PQC fixture](https://github.com/LordGnomish/homelab-mcp-rattle/blob/e08f3b19c98f2ab0eec1e48e3466044498283008/research/pqc_tls/test_pqc.sh) requires OpenSSL 3.5+ with development headers, pkg-config and a C compiler:

```sh
bash research/pqc_tls/test_pqc.sh
```

This creates temporary synthetic certificates and uses memory BIOs, not an external device. Prefer distribution-signed packages; no testing on home network or production systems.

## Acceptance gates before a release

- Compile native executables and run shared subprocess JSON-RPC tests against actual stdin/stdout: initialization, ping, exact synthetic read registry, valid calls, unknown/write denials, malformed data, replay and bounded request size. No connection to real devices.
- Implement Streamable HTTP separately, with admission facts derived from authenticated connection/session state, origin protection, request limits, and negative tests of actual provider-binding. Enforce one read-only route with no write path before widening scope.
- Publish CI evidence for exact commit + toolchain + executable/artifact hash, discovery/execution/pass counts, parity against the companion implementation, SBOM, and independent source review. GitHub-hosted CI for public repositories; never expose production home data or networks to public runners.
- Provide reproducible packaging, a least-privilege deployment guide, rollback and offline recovery tests; require an isolated read-only pilot and explicit operator approval before live production changes.

Contributions should use synthetic fixtures only. Do not commit household identifiers, floorplans, host addresses, passwords, device tokens, private keys or real telemetry. Changes to tool schemas/admission contracts require matching tests in both native implementations. Keep actual CI evidence separate from expected tests; do not treat a successful compile or merge as a deployed service.
