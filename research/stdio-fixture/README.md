# Rattle stdio synthetic fixture (native, proof disabled)

This separate Rust-dialect `rattle_binary` candidate implements the same fixed fictional read tools and JSON-RPC/Newline stdio research profile as the Blood fixture. It uses no foreign shim: only `std::io::Read` and `std::io::Write` over standard input/output, with a dependency-free parser/dispatcher in `src/main.rs`. There are no device adapters, identity or PQC claims, real credentials, network calls or external commands.

The audited application base is homelab-mcp-rattle commit `e08f3b19c98f2ab0eec1e48e3466044498283008`. Its existing local module override is `../rattle/rattle`. Consult the pinned upstream [Rattle guide](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md), [Rust dialect](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/dialect/README.md) and [stdio API](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/library/std/src/io.rt). Upstream requires Linux x86-64 AVX2, at least 16 GiB RAM, 10 GB disk, Bazelisk as bazel, gcc and network for source bootstrap. This staging environment cannot satisfy the compiler bootstrap.

Once independently reviewed, install these source files under `research/stdio-fixture/` of the application checkout. With the verified upstream toolchain at the pinned revision and the application module's local path override configured, run from the application root:

```sh
bazel build //research/stdio-fixture:stdio_fixture
python3 -I research/stdio-fixture/stdio_conformance.py "$PWD/bazel-bin/research/stdio-fixture/stdio_fixture"
python3 -I research/stdio-fixture/interactive_edges.py "$PWD/bazel-bin/research/stdio-fixture/stdio_fixture"
```

The proposed BUILD is intentionally `proved = False` for the first native compilation. The actual native executable and successful tests do not imply formal proof. Do not remove the proof-disabled label or claim safety/proof until scoped contracts, proof-enabled Rattle build and reviewed theorem evidence exist. The existing native admission and PQC tests are unaffected.

This candidate bounds line length at 65,536 bytes, parser depth 16, 32 members/container, conservative 4,096 total parsed nodes, replay state 256 IDs. It validates raw UTF-8 and Unicode escapes, rejects duplicate decoded keys, allows only printable ASCII string IDs of 1–64 bytes or signed 64-bit integer IDs, handles partial EOF without dispatch, and rejects unknown/write tools. The input parser is new handwritten source, not a fully certified JSON implementation. Its stricter unpaired-surrogate and node-cap choices are documented differences from Blood outside the shared synthetic suite.

Actual evidence: exact source compiled with distribution-signed Rust 1.85.1 comparator (`--edition=2021 -D warnings`); the comparator executable passed 18 response checks, 2 silent notifications and 277 interactive assertions. This comparator is portability evidence. Separate native evidence: the pinned Rattle compiler at upstream commit `3237c1496bb7566637d2bacf51c67d8c984d4e56` (compiler SHA-256 `f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0`) built the exact source SHA-256 `05f4208d24f9af7d3aa523095cd1b898cfb47e2b107df675723858d152a7610f` with prebuilt libraries and `--unproved`. Actual x86-64 static PIE binary SHA-256 `538eecd188dcd5251be7070e8409417961f713df15286ab58da8d8c547c0d4a1`; both the 20-case and 277-assertion harnesses passed. This is bounded synthetic native execution, not formal verification, hosted Rattle CI, real device parity, or a release. The reproducibility helper targets the reviewed base checkout with these fixture files applied.
