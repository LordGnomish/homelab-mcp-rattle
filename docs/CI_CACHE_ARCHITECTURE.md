# Public CI Performance, Cache, and QA Architecture (Design Proposal)

Status: **Draft design & source-only proposal** (does not modify PR #2, repository settings, or live runners).

---

## 1. Measured Bottleneck (Real Numbers & Sources)

### 1.1 Hosted GitHub Actions Baseline (`ubuntu-26.04`, 4 vCPU, 16 GB RAM)
- **Source 1:** GitHub Actions run `52266802383` (job `161633701575`, commit `9fc27e8e6f5c378e98f6586f5c7c487298dfd34a`, workflow `.github/workflows/research-native-stdio.yml` on draft PR #2).
- **Total job wall time:** 11m 39s (`09:31:49Z` to `09:43:28Z`; 11m 36s from run start).
- **Step breakdown:**
  - Checkouts (`project` + `anthropics/rattle@3237c149`): **13s**
  - Compiler + Bazel 9.3.1 download & SHA-256 verification: **5s**
  - Bazel `test --batch --jobs=1 //:admission_test //:pqc_admission_test`: **653.042s** (Critical Path: **315.26s**, 99 actions: 11 internal, 90 processwrapper-sandbox, **0 cache hits**)
  - Bazel `build --batch --jobs=1 //:mcp_stdio`: **21.223s** (Critical Path: **9.32s**, 55 in-run action cache hits, 10 actions)
  - 20 process stdio tests (`test_stdio.py`): **~1s**
  - Evidence upload (`rattle-native-research-evidence`, 3,867 bytes, 7-day retention): **1s**
- **Exact per-action breakdown of the 653.042s Bazel proof step:**
  - Bazel server startup + analysis (171 packages loaded, 8,033 targets configured): **~33.6s**
  - **Immutable upstream `@rattle//*` standard library actions: 587.1s (89.9% of step time)**:
    - `@rattle//library/core:core` theorem check: **223.0s** (34.1%)
    - `@rattle//library/std:std` theorem check: **200.3s** (30.7%)
    - `@rattle//library/core:core` contracts check: **41.2s** (6.3%)
    - `@rattle//library/std:std` contracts check: **34.1s** (5.2%)
    - `@rattle//bazel:checked_logic` logic check: **19.8s** (3.0%)
    - `@rattle//library/alloc:alloc` theorem check: **15.4s** (2.4%)
    - `@rattle//library/heap:heap` theorem check: **10.7s** (1.6%)
    - Remaining `@rattle//*` actions (`typing`, `os`, `access`, `checked_linux_logic`, etc.): **42.6s** (6.5%)
  - **Project `//:admission*` + `//:pqc_admission*` actions: 31.3s (4.8% of step time)**
    - Test execution itself: `//:admission_test` **0.2s**, `//:pqc_admission_test` **0.4s**
- **Source 2 (Cross-check):** Newer hosted run `52269279930` (job `161641940173`, commit `8baf92e3`) completed Bazel test in **513.093s** (Critical Path **248.25s**, 99 processes) and `mcp_stdio` build in **17.255s** (55 action cache hits).

### 1.2 Isolated Local Benchmark (Separate Hardware — Do Not Compare Cold Time Directly Against Hosted Runner)
Measured in a disposable `/tmp` directory on a separate local Linux `x86_64` AVX2 VM (8 vCPU, 16 GB RAM) using the exact baseline commits (`9fc27e8e` + `anthropics/rattle@3237c149`), verified `rattle-0.2.0` (`f33002fb...`), and `bazel-9.3.1` (`7f775b54...`), with `--jobs=2` and a persistent Bazel server within the step (shut down at step end). Sanitized raw logs are posted on PR #6 for independent inspection.

| Local Scenario (8 vCPU, `--jobs=2`) | `bazel test` Elapsed | `bazel build //:mcp_stdio` | Cache / Integrity Result |
|---|---:|---:|---|
| **Local Cold** (populate `--disk_cache`) | **343.64s** | **5.58s** | `mcp_stdio` SHA-256 `7ef98982...5963eb0ab` |
| **Local Verifier on Real Cache** (`verify-cache` + `build-manifest`) | **14.08s** (both combined) | — | **95 AC protos**, **12,508 AC-to-CAS refs**, **9,049 CAS SHA-256s**: `status: ok`, 0 violations |
| **Local Warm PR Incremental + RO Proof** (fresh `output_base`, `chmod -R a-w`, edit `src/admission.rt`, `--noremote_upload_local_results`) | **10.71s** | **0.50s** | **9,144 -> 9,144 files, `ZERO_WRITES=True`** (before/after full SHA-256 tree hash identical) |
| **Targeted Materialized-CAS Poison Test** (corrupt `cas/7e/7ef98982...`, the `mcp_stdio` binary) | Verifier RC **1**; Bazel RC **0** | **5.10s** | **Critical finding:** Bazel 9.3.1 silently materialized the poisoned 25-byte file (`825db15d...`) and reported success; `bazel_cache_key.py verify-manifest` rejected it immediately with 3 violations (CAS digest mismatch + 2 AC size mismatches) |

**Measured Archive Size & Local Compression Timing:**
- Raw uncompressed `--disk_cache`: **7,435,515,768 bytes** (6.925 GiB / 7.44 GB, 9,144 files: `ac/` 95 files / 748 KB, `cas/` 9,049 files / 6.92 GiB). Because 89.9% of the build is upstream `@rattle//library/*`, stdlib proof artifacts ARE the bulk of this size; warming only `@rattle//library/std:std` does **not** meaningfully shrink the cache.
- **Measured `zstd -3` compressed tar archive:** **1,596,715,208 bytes (1,522.75 MiB / 1.487 GiB)** — a **4.66x compression ratio**, fitting comfortably within GitHub Actions' 10 GB per-repository total cache cap (1 active exact-key entry = ~1.49 GiB).
- **Local archive / extract timing (local 8-vCPU NVMe only — NOT hosted transfer time):** local `zstd -3` archive **4.86s**, local extract **10.97s**.

**What is NOT measured locally (next step after PR #6 fixes are accepted):**
- Hosted GitHub Actions `ubuntu-26.04` cold vs. warm wall time on identical 4-vCPU runner hardware, plus hosted `actions/cache` network upload/download transfer time.

---

## 2. Public Read-Only Cache Restore & Trust Design

- **No public home runner, no private LAN exposure:** All public repo CI stays strictly on ephemeral GitHub-hosted runners.
- **Full-hash exact-input cache key (zero truncation, fail-closed lockfiles):**
  - Computed by `python3 -I security/bazel_cache_key.py compute-key`:
    `rattle-bazel-v1-<os>-<arch>-<abi>-<full_64_char_sha256_of_canonical_exact_inputs>`
  - Canonical input JSON includes full 40-char `anthropics/rattle` commit, full 64-char verified `rattle` compiler SHA-256, full 64-char `bazel` binary SHA-256, full per-file and combined SHA-256 of required lock files (`MODULE.bazel`, etc. — empty or missing lock files fail closed), and full SHA-256 of the workflow file (including all pinned 40-char action SHAs).
  - **No `restore-keys:` prefix fallback.** Any input change fails closed to a clean cold proof.
- **Trusted writer isolation & PR zero-write enforcement:**
  - `actions/cache/save` runs **only** on `push` to `refs/heads/main`.
  - `pull_request` runs execute **only** `actions/cache/restore`, `chmod -R a-w` on the restored cache dir, and pass `--noremote_upload_local_results` to Bazel.
- **Fail-closed AC-to-CAS protobuf verification, trusted manifest, and `main` signature:**
  - Because our live targeted poison test proved Bazel 9.3.1 `--disk_cache` silently materializes a corrupted CAS binary, **restoring a cache without pre-use verification is unsafe**.
  - On `main` (writer): `bazel_cache_key.py build-manifest` validates layout, parses every REAPI v2 `ActionResult` and `Tree` protobuf, verifies all AC-to-CAS digest & size bindings, hashes every CAS blob, and writes deterministic `cache-manifest.json`.
  - On PR (reader): before invoking Bazel, verify the trusted `main` signature on `cache-manifest.json`, then run `bazel_cache_key.py verify-manifest` (strict depth-2 layout, full `ActionResult`/`Tree` protobuf + AC-to-CAS binding, 1:1 manifest inventory match, full CAS SHA-256). On any violation, wipe the cache directory and fall back to a clean cold proof.
- **Implementation status — what is implemented now vs. what requires owner approval/secret:**
  - **Implemented & unit-tested now:** Full-hash key builder, strict layout checker, REAPI v2 `ActionResult`/`Tree` protobuf parser, AC-to-CAS binding verifier, manifest builder/verifier, and OpenSSL **Ed25519** detached signature verifier (`verify_ed25519_signature`, tested with ephemeral keypairs in `security/test_bazel_cache_key.py`).
  - **Recommended live hosted signing (zero static secret, requires owner approval of workflow permissions on `main` only):** GitHub OIDC Artifact Attestation (`actions/attest-build-provenance` on `main` with `id-token: write` + `attestations: write`, verified on PRs via `gh attestation verify cache-manifest.json --repo LordGnomish/homelab-mcp-rattle --signer-workflow LordGnomish/homelab-mcp-rattle/.github/workflows/research-native-stdio.yml --source-ref refs/heads/main`).
  - **Alternative offline signing (requires owner approval + 1 repo secret):** Store an Ed25519 private signing key in a `main`-only GitHub Actions Environment secret and commit the pinned public key in `security/`, using `bazel_cache_key.py verify-manifest --signature ... --public-key ...`.
- **Independent clean release proof:**
  - Release / tag builds never restore cache and pass `--disk_cache=""` with a fresh `--output_base`.

---

## 3. Proposed Workflow Diff (Post-PR-#2 Integration)

Target file: `.github/workflows/research-native-stdio.yml` (apply only after PR #2 and this design are approved; PR #2 is untouched):

```diff
       - name: Compute exact full-hash Bazel cache key
         id: cache-key
         shell: bash
         run: |
           set -euo pipefail
           abi="glibc-$(ldd --version | head -n1 | awk '{print $NF}')"
           key=$(python3 -I project/security/bazel_cache_key.py compute-key \
             --root project \
             --os-id ubuntu-26.04 \
             --arch "$(uname -m)" \
             --abi "$abi" \
             --rattle-commit 3237c1496bb7566637d2bacf51c67d8c984d4e56 \
             --compiler-sha256 f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0 \
             --bazel-sha256 7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c \
             --lock-file MODULE.bazel \
             --workflow-file .github/workflows/research-native-stdio.yml \
             | python3 -c 'import json,sys; print(json.load(sys.stdin)["key"])')
           printf 'key=%s\n' "$key" >> "$GITHUB_OUTPUT"
       - name: Restore read-only Bazel disk cache + manifest (exact key only)
         if: github.ref_type != 'tag'
         id: cache-restore
         uses: actions/cache/restore@<PINNED_40_CHAR_COMMIT_SHA>
         with:
           path: |
             ${{ runner.temp }}/rattle-disk-cache
             ${{ runner.temp }}/rattle-cache-manifest.json
           key: ${{ steps.cache-key.outputs.key }}
       - name: Verify trusted main attestation and AC-to-CAS manifest (fail-closed to cold)
         if: steps.cache-restore.outputs.cache-hit == 'true'
         shell: bash
         run: |
           set -euo pipefail
           if ! gh attestation verify "$RUNNER_TEMP/rattle-cache-manifest.json" \
                --repo "$GITHUB_REPOSITORY" \
                --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/research-native-stdio.yml" \
                --source-ref refs/heads/main \
              || ! python3 -I project/security/bazel_cache_key.py verify-manifest \
                "$RUNNER_TEMP/rattle-disk-cache" \
                --manifest "$RUNNER_TEMP/rattle-cache-manifest.json" \
                --expected-key "${{ steps.cache-key.outputs.key }}" \
                --signature "$RUNNER_TEMP/rattle-cache-manifest.json.sig" \
                --public-key project/security/cache-manifest-signing.pub > "$RUNNER_TEMP/rattle-evidence/cache-verify.json"; then
             echo "::warning::Restored cache failed attestation or integrity verification; wiping for clean cold proof."
             rm -rf "$RUNNER_TEMP/rattle-disk-cache" "$RUNNER_TEMP/rattle-cache-manifest.json"
           else
             chmod -R a-w "$RUNNER_TEMP/rattle-disk-cache"
           fi
```

---

## 4. QA Matrix by Stage (No Gate Removal, No Proof Bypass)

| Stage | Trigger | Parallel Jobs | Gates Enforced | Cache Policy |
|---|---|---|---|---|
| **Stage 0: Fast Source QA** | PR + `main` | `public-source-quality` | Secret/history/privacy (`gitleaks`, `check_repository.py`), SAST/lint (`semgrep`), SBOM/SCA/license (`syft` + `grype --fail-on high`), coverage (`check_coverage.py`) | None needed |
| **Stage 1: Native Proof & Conformance** | PR (parallel with Stage 0) | `native-proof` + comparator jobs | Verified compiler bytes, full Bazel theorem/contract proof, `//:mcp_stdio` build, 20 stdio tests; DAST explicitly `not_applicable` for stdio-only | **Read-only** restore + trusted `main` signature + full AC/CAS verification + `chmod -R a-w` |
| **Stage 2: Trusted Main Integration** | Push to `main` | Stage 0 + Stage 1 | All Stage 0 & Stage 1 required gates | **Read-write** exact-key save + signed/attested manifest |
| **Stage 3: Clean Release Proof** | Signed tag / release | `clean-release-proof` | Full cold proof (`--disk_cache=`), binary SHA-256, CycloneDX SBOM, SLSA v1.0 provenance, signature | **Disabled** (independent clean proof) |

---

## 5. Test Plan

1. **Unit & negative tests (34/34 passing locally in `security/`):** Full-hash key determinism/sensitivity, missing/empty lockfile rejection, broken directory layout rejection (missing `ac/`, flat depth-1 files, invalid shards), invalid `ActionResult` protobuf rejection, missing/size-mismatched AC-to-CAS rejection, poisoned CAS digest rejection, unmanifested AC injection rejection, and Ed25519 signature positive/negative tests (valid sig, wrong key, tampered manifest). Fail-closed CLI negatives: `verify-manifest` requires `--signature` and `--public-key` (unsigned, partial, missing-signature-file, and tampered manifests rejected), `verify-cache --skip-cas-digests` no longer exists and CAS SHA-256 is always checked, and trailing-newline key inputs, digest filenames, and shard names are rejected (`fullmatch`, so regex `$` cannot accept a final newline).
2. **Completed local empirical proofs (sanitized raw logs on PR #6):** Real Bazel 9.3.1 7.44 GB cache verified (95 AC, 12,508 refs, 9,049 CAS, 0 violations), `zstd -3` archive = 1.487 GiB (local archive 4.86s, local extract 10.97s), PR read-only zero-write proof (`chmod -R a-w`, 9,144 -> 9,144 files, `ZERO_WRITES=True`), and targeted `mcp_stdio` CAS poison test proving Bazel silently outputs poisoned bytes while `verify-manifest` blocks it.
3. **Next step (hosted measurement, gated on review & owner approval):** Measure hosted `ubuntu-26.04` cold vs. warm wall time and `actions/cache` upload/download transfer time on identical hosted runner hardware.
