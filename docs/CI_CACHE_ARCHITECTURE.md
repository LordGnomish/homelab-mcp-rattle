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
  - `actions/cache/save` and manifest attestation run **only** on `push` to `refs/heads/main`.
  - `pull_request` runs never save a cache and never attest.

### 2.1 One trust chain: GitHub OIDC Artifact Attestation

The live design uses exactly one authenticity mechanism: **GitHub OIDC Artifact Attestations**. This fits a public repository: attestations are available for public repositories on GitHub.com, and verification needs no secret and no key stored in the repository.

- **Writer (`main` only):** after the proof passes, `build-manifest` writes `rattle-cache-manifest.json`; `actions/attest-build-provenance` attests that manifest file (`id-token: write`, `attestations: write`, granted only to the `main` writer job). GitHub stores the signed attestation and indexes it by the manifest's SHA-256. `actions/cache/save` then stores the disk cache **and the manifest**.
- **What travels with the cache:** only `rattle-disk-cache/` and `rattle-cache-manifest.json`. There is **no sidecar signature file**. The earlier draft restored no `.sig` file while `verify-manifest` required one; that mixed Ed25519 flow is removed. The attestation is fetched by `gh attestation verify` from GitHub by the manifest digest, so it cannot be separated from the manifest it signs: a changed manifest has a different digest and no attestation.
- **Reader:** `security/verify_restored_cache.py` is the only restore gate. It runs `gh attestation verify <manifest> --repo LordGnomish/homelab-mcp-rattle --signer-workflow LordGnomish/homelab-mcp-rattle/.github/workflows/research-native-stdio.yml --source-ref refs/heads/main --cert-oidc-issuer https://token.actions.githubusercontent.com --predicate-type https://slsa.dev/provenance/v1 --deny-self-hosted-runners`, then runs the sibling `bazel_cache_key.py verify-manifest` for integrity (manifest self-digest, exact key, REAPI v2 `ActionResult`/`Tree` bindings, 1:1 inventory, every CAS SHA-256). Any failure means: wipe the restored cache and run a clean cold proof.
- **Ed25519 is removed**, not kept as an alternative. `verify-manifest` no longer accepts `--signature` / `--public-key` (argparse rejects them), and it reports `"authenticity": "not checked by verify-manifest; use the trusted restore gate"`. Integrity alone never authorizes a cache.

### 2.2 Verifier and trust root come from trusted `main`, build stays on `pull_request`

`pull_request_target` is **not** used. A restored cache is only useful inside the job that builds the PR code, and running PR code under `pull_request_target` is unsafe because that event runs with the base repository's token context. The design keeps the native build on the normal `pull_request` event and loads the verifier and trust root from the trusted base commit:

1. The job runs on `pull_request` (or `push` to `main`). It checks out the PR merge ref into `project/` as usual; this is the code Bazel builds.
2. A second checkout puts the PR's base commit into `trusted-main/` (`ref: ${{ github.event.pull_request.base.sha }}`, `persist-credentials: false`). On `push` to `main`, `trusted-main/` is `github.sha`.
3. The cache key helper and the restore gate run only from `trusted-main/security/`: `python3 -I trusted-main/security/verify_restored_cache.py ... --trusted-root trusted-main --untrusted-root project`. Nothing under `project/security/` is executed for verification. The expected repository, signer workflow, source ref, and OIDC issuer are constants inside the trusted copy of the gate.
4. The gate refuses to run if its own file is not `<trusted-root>/security/verify_restored_cache.py`, if the trusted verifier is a symlink, or if the trusted checkout overlaps the PR checkout. It calls `gh` only from `/usr/bin/gh` or `/usr/local/bin/gh`.
5. Verification and build happen in the same job on the same runner, so the verified cache directory is handed straight to Bazel (`--disk_cache`) after `chmod -R a-w`. No cross-job transfer of the verified cache is needed.

**What this protects against:** a PR that edits `security/bazel_cache_key.py`, `security/verify_restored_cache.py`, or any trust-root file in its own tree cannot make those edits take effect, because the executed copies come from the base commit on `main`. A PR also cannot get a manifest accepted without an attestation from the `main` signer workflow, and cannot reuse an attested manifest with altered cache contents.

**What this does not protect against:** on `pull_request`, GitHub runs the workflow definition from the PR merge ref. A PR can edit `.github/workflows/research-native-stdio.yml` to skip the gate, point it at `project/security/`, ignore its exit status, drop `--noremote_upload_local_results`, or save a cache. A reusable workflow pinned to a `main` commit does not close this either, because the PR controls the caller and can change or remove the pin. Cache poisoning by a PR is partly contained by GitHub cache scoping (a PR run cannot write caches in the default-branch scope), but a PR can still make its own run skip verification and build with an unverified cache, and its reported result cannot be trusted.

**Closing that gap** cannot be done with required workflows: the "Require workflows to pass before merging" ruleset rule is configured only at organization or enterprise level, and `LordGnomish` is a personal GitHub Pro account with no organization. A `main` ruleset that requires code-owner review of `.github/workflows/` would not tie workflow changes to the repository owner's approval today either, because every PR here is opened by the `LordGnomish` account that agents also use, a PR author cannot approve their own PR, and GitHub cannot tell the repository owner apart from an agent using the same account. Such a rule would block those PRs unless an admin bypass were used. Merge-time review can enforce the repository owner's approval only after agents push and open PRs under a separate, non-admin identity. Even then it controls only what lands on `main`. No merge-time rule stops a PR from running its own modified workflow on `pull_request`. The trust boundary therefore stays where it is: only a manifest attested by the trusted signer workflow on `refs/heads/main` is trusted, `pull_request` runs cannot write caches in the default-branch scope, and PR check results from a workflow the PR could modify are untrusted. Only the `main` push run, whose workflow definition is `main`, gives trusted results. Any ruleset or branch protection on `main` is an owner decision.

- **Independent clean release proof:** Release / tag builds never restore cache and pass `--disk_cache=""` with a fresh `--output_base`.

---

## 3. Proposed Workflow Diff (Post-PR-#2 Integration)

Target file: `.github/workflows/research-native-stdio.yml` (apply only after PR #2 and this design are approved; PR #2 is untouched). The build job stays on `pull_request`; the verifier comes from a separate checkout of the base commit. The `main` writer stays on `push`.

```diff
+      # Event stays pull_request (or push to main). project/: code under test (untrusted on PRs).
+      # trusted-main/: base commit, source of the verifier and trust root.
+      - name: Checkout trusted base commit (verifier and trust root)
+        uses: actions/checkout@<PINNED_40_CHAR_COMMIT_SHA>
+        with:
+          ref: ${{ github.event.pull_request.base.sha || github.sha }}
+          path: trusted-main
+          persist-credentials: false
       # existing checkout of the code under test stays as is (path: project)
       - name: Compute exact full-hash Bazel cache key
         id: cache-key
         shell: bash
         run: |
           set -euo pipefail
+          src=project
           abi="glibc-$(ldd --version | head -n1 | awk '{print $NF}')"
-          key=$(python3 -I project/security/bazel_cache_key.py compute-key \
-            --root project \
+          key=$(python3 -I trusted-main/security/bazel_cache_key.py compute-key \
+            --root "$src" \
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
-      - name: Restore read-only Bazel disk cache + manifest (exact key only)
+      - name: Restore read-only Bazel disk cache + manifest (exact key only, no signature sidecar)
         if: github.ref_type != 'tag'
         id: cache-restore
         uses: actions/cache/restore@<PINNED_40_CHAR_COMMIT_SHA>
         with:
           path: |
             ${{ runner.temp }}/rattle-disk-cache
             ${{ runner.temp }}/rattle-cache-manifest.json
           key: ${{ steps.cache-key.outputs.key }}
-      - name: Verify trusted main attestation and AC-to-CAS manifest (fail-closed to cold)
+      - name: Trusted restore gate (main OIDC attestation + AC-to-CAS manifest; fail-closed to cold)
         if: steps.cache-restore.outputs.cache-hit == 'true'
         shell: bash
         run: |
           set -euo pipefail
-          if ! gh attestation verify "$RUNNER_TEMP/rattle-cache-manifest.json" \
-               --repo "$GITHUB_REPOSITORY" \
-               --signer-workflow "$GITHUB_REPOSITORY/.github/workflows/research-native-stdio.yml" \
-               --source-ref refs/heads/main \
-             || ! python3 -I project/security/bazel_cache_key.py verify-manifest \
-               "$RUNNER_TEMP/rattle-disk-cache" \
-               --manifest "$RUNNER_TEMP/rattle-cache-manifest.json" \
-               --expected-key "${{ steps.cache-key.outputs.key }}" \
-               --signature "$RUNNER_TEMP/rattle-cache-manifest.json.sig" \
-               --public-key project/security/cache-manifest-signing.pub > "$RUNNER_TEMP/rattle-evidence/cache-verify.json"; then
+          if ! GH_TOKEN="${{ github.token }}" python3 -I trusted-main/security/verify_restored_cache.py \
+               "$RUNNER_TEMP/rattle-disk-cache" \
+               --manifest "$RUNNER_TEMP/rattle-cache-manifest.json" \
+               --expected-key "${{ steps.cache-key.outputs.key }}" \
+               --trusted-root "$GITHUB_WORKSPACE/trusted-main" \
+               --untrusted-root "$GITHUB_WORKSPACE/project" > "$RUNNER_TEMP/rattle-evidence/cache-verify.json"; then
             echo "::warning::Restored cache failed attestation or integrity verification; wiping for clean cold proof."
-            rm -rf "$RUNNER_TEMP/rattle-disk-cache" "$RUNNER_TEMP/rattle-cache-manifest.json"
+            rm -rf "$RUNNER_TEMP/rattle-disk-cache" "$RUNNER_TEMP/rattle-cache-manifest.json"
           else
             chmod -R a-w "$RUNNER_TEMP/rattle-disk-cache"
           fi
+      # main writer only (push to refs/heads/main), after the proof passed:
+      - name: Build manifest, attest it with GitHub OIDC, save cache + manifest
+        if: github.event_name == 'push' && github.ref == 'refs/heads/main'
+        ...
+        # python3 -I trusted-main/security/bazel_cache_key.py build-manifest "$RUNNER_TEMP/rattle-disk-cache" --cache-key ... --output "$RUNNER_TEMP/rattle-cache-manifest.json"
+        # uses: actions/attest-build-provenance@<PINNED_40_CHAR_COMMIT_SHA>
+        #   with: { subject-path: ${{ runner.temp }}/rattle-cache-manifest.json }
+        # uses: actions/cache/save@<PINNED_40_CHAR_COMMIT_SHA>
+        #   with: { key: <exact key>, path: rattle-disk-cache + rattle-cache-manifest.json }
```

The `main` writer block is abbreviated on purpose; it is specified, not implemented, and needs owner approval of the `main`-only `id-token: write` and `attestations: write` permissions.

---

## 4. QA Matrix by Stage (No Gate Removal, No Proof Bypass)

| Stage | Trigger | Parallel Jobs | Gates Enforced | Cache Policy |
|---|---|---|---|---|
| **Stage 0: Fast Source QA** | PR + `main` | `public-source-quality` + `cache-security-tests` | Secret/history/privacy (`gitleaks`, `check_repository.py`), SAST/lint (`semgrep`), SBOM/SCA/license (`syft` + `grype --fail-on high`), coverage (`check_coverage.py`); cache key, manifest integrity, and trusted restore gate unit/negative tests | None needed |
| **Stage 1: Native Proof & Conformance** | PR (parallel with Stage 0) | `native-proof` + comparator jobs | Verified compiler bytes, full Bazel theorem/contract proof, `//:mcp_stdio` build, 20 stdio tests; DAST explicitly `not_applicable` for stdio-only | **Read-only** restore + trusted restore gate from `main` (OIDC attestation by `main` signer workflow + full AC/CAS verification) + `chmod -R a-w` |
| **Stage 2: Trusted Main Integration** | Push to `main` | Stage 0 + Stage 1 | All Stage 0 & Stage 1 required gates | **Read-write** exact-key save + OIDC-attested manifest |
| **Stage 3: Clean Release Proof** | Signed tag / release | `clean-release-proof` | Full cold proof (`--disk_cache=`), binary SHA-256, CycloneDX SBOM, SLSA v1.0 provenance, signature | **Disabled** (independent clean proof) |

---

## 5. Test Plan

1. **Unit & negative tests (`security/`):** Full-hash key determinism/sensitivity, missing/empty lockfile rejection, broken directory layout rejection, invalid `ActionResult` protobuf rejection, missing/size-mismatched AC-to-CAS rejection, poisoned CAS digest rejection, unmanifested AC injection rejection, trailing-newline rejection, and `verify-manifest` rejecting the removed `--signature` / `--public-key` options. `security/test_trusted_restore_gate.py` runs the gate unmodified in a child interpreter started by a test-only harness that replaces `subprocess.run` in that child, so the gate's call to the fixed system `gh` is answered by an in-process fake (no root, no `sudo`, no user or mount namespaces, and no bypass, environment override, or skip flag in `verify_restored_cache.py` or `bazel_cache_key.py`) and covers: attested intact cache accepted; unattested (PR-rewritten) manifest rejected; attested manifest with poisoned CAS rejected; **PR-modified gate/verifier/trust root not used** (PR copies that accept everything and write a marker are never executed, the attestation call carries the trusted signer and `refs/heads/main`, the trusted gate refuses a PR checkout as `--trusted-root`, overlapping roots are refused, and a trusted verifier symlinked into the PR checkout is refused); control showing the PR-modified gate would accept the poisoned cache if a PR-controlled workflow executed it. The fake `gh` only simulates attestation outcomes for the gate's decision logic and checks no signature; **verifying a real GitHub OIDC artifact attestation with the real `gh` remains a separate acceptance gate** and is not established by these tests.
2. **CI:** the `cache-security-tests` job in `.github/workflows/public-source-quality.yml` runs these tests on `ubuntu-26.04` for pull requests to `main`, including a `python3 -O` run.
3. **Completed local empirical proofs (sanitized raw logs on PR #6):** Real Bazel 9.3.1 7.44 GB cache verified (95 AC, 12,508 refs, 9,049 CAS, 0 violations), `zstd -3` archive = 1.487 GiB (local archive 4.86s, local extract 10.97s), PR read-only zero-write proof (`chmod -R a-w`, 9,144 -> 9,144 files, `ZERO_WRITES=True`), and targeted `mcp_stdio` CAS poison test proving Bazel silently outputs poisoned bytes while `verify-manifest` blocks it.
4. **Next step (hosted measurement, gated on review & owner approval):** see section 6.

---

## 6. Hosted Cold/Warm Transfer Measurement Plan (One-Off, Not Yet Run)

Goal: measure, on identical GitHub-hosted `ubuntu-26.04` 4-vCPU runners, cold wall time vs. warm wall time and the real `actions/cache` upload and download time for the ~1.49 GiB compressed cache.

- **Where:** a temporary workflow `.github/workflows/cache-transfer-measurement.yml` added only on this branch (`ci/bazel-cache-architecture-design`), triggered by `pull_request` (a `workflow_dispatch` workflow only runs from the default branch, so it cannot be used for a branch-only workflow). It does not touch PR #2's workflow. Remove the temporary workflow in a follow-up commit on this branch after the measurement.
- **Inputs:** the same baseline commits as section 1 (`9fc27e8e` project + `anthropics/rattle@3237c149`), compiler and Bazel 9.3.1 verified by SHA-256, `--jobs=4`, persistent server within the step.
- **Jobs (3 hosted jobs, sequential via `needs`):**
  1. `cold-and-save`: fresh runner, no restore; `bazel test` + `bazel build //:mcp_stdio`; `build-manifest`; `tar` + `zstd -3`; `actions/cache/save` of the archive under a measurement-only key prefix `measure-<run_id>-`; record step seconds, archive bytes, and cache entry size.
  2. `warm-restore`: `actions/cache/restore` of that exact key; record restore seconds; extract; run the trusted restore gate in integrity mode plus manifest attestation check if the writer attested; `bazel test` + `bazel build //:mcp_stdio`; record hits and output SHA-256 (`7ef98982...`).
  3. `cold-control`: repeat job 1 without saving, to separate runner variance from cache effects.
- **Expected duration:** cold proof ~9–11 min each (hosted baseline 513–653 s for the test step), warm proof ~1–2 min, save/restore of ~1.49 GiB estimated 1–4 min each but **unmeasured**. Total about **25–35 hosted runner minutes**, well inside public-repo free hosted minutes.
- **Cache size:** ~1.49 GiB compressed (1,596,715,208 bytes measured locally), under the 10 GB per-repository cache limit.
- **Settings changes:** none. `actions/cache` works with default `contents: read`; no attestation permission is needed for the timing measurement. No runner, firewall, or repository setting changes.
- **Output:** step timings and byte counts posted on PR #6, with runner image version.
