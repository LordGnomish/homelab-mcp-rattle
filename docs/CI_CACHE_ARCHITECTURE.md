# Public CI Performance, Cache, and QA Architecture (Design Proposal)

Status: **Draft design & source-only proposal** (does not modify PR #2, repository settings, or live runners).

---

## 1. Measured Bottleneck (Real Numbers & Sources)

### 1.1 Hosted GitHub Actions Baseline
- **Source 1:** GitHub Actions run `52266802383` (job `161633701575`, `ubuntu-26.04`, 16 GB RAM, commit `9fc27e8e6f5c378e98f6586f5c7c487298dfd34a`, workflow `.github/workflows/research-native-stdio.yml` on draft PR #2).
- **Total job wall time:** 11m 39s (`09:31:49Z` to `09:43:28Z`; 11m 36s reported from run start).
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
- **Source 2 (Cross-check):** Newer run `52269279930` (job `161641940173`, commit `8baf92e3`) completed Bazel test in **513.093s** (Critical Path **248.25s**, 99 processes) and `mcp_stdio` build in **17.255s** (55 action cache hits).
- **Two secondary overheads in the current workflow:**
  1. `--jobs=1` serializes independent actions, pushing cold wall time to ~2x the Critical Path (653s vs 315s).
  2. `--batch` tears down the Bazel JVM between `test` and `build`, forcing a second cold JVM startup + 174-package load (~12s wasted per run).

### 1.2 Isolated Disposable Cold/Warm/Incremental Benchmark
Measured in a disposable `/tmp` directory on Linux x86_64 AVX2 (8 vCPU, 16 GB RAM) using the exact baseline commits (`9fc27e8e` + `anthropics/rattle@3237c149`), verified `rattle-0.2.0` (`f33002fb...`), and `bazel-9.3.1` (`7f775b54...`), with `--jobs=2` and a persistent Bazel server within the step (shut down at step end):

| Scenario | `bazel test` Elapsed | `bazel build //:mcp_stdio` | Action Cache Hits | `mcp_stdio` SHA-256 |
|---|---:|---:|---|---|
| **Cold** (populate `--disk_cache`) | **367.83s** (CP 186.87s) | **5.59s** (CP 4.96s) | 0 (90 sandbox + 5 sandbox) | `7ef98982...5963eb0ab` |
| **Warm identical** (fresh `output_base`, RO `--disk_cache`) | **5.76s** | **0.50s** (CP 0.03s) | All test + 5 build disk cache hits | `7ef98982...5963eb0ab` (**exact match**) |
| **Warm PR incremental** (fresh `output_base`, edit `src/admission.rt`, RO `--disk_cache`) | **11.28s** (CP 5.02s) | **0.51s** (CP 0.03s) | **80 disk cache hits**, 10 sandbox | Passed 32+65+20 tests |

**Critical sizing finding from real measurement:**
- Raw uncompressed `--disk_cache` after a full cold run is **7.0 GB** (`7,435,515,746` bytes across `9,144` files: `ac/` = 95 files / 748 KB; `cas/` = 9,049 files / 7.0 GB).
- Top 4 proof-artifact CAS blobs alone total **2.69 GB** (881 MB, 864 MB, 518 MB, 424 MB); the `rattle` compiler binary is 112 MB.
- Because GitHub Actions enforces a **10 GB per-repository total cache cap**, caching a 7.0 GB raw directory without scoping/compression budgeting risks immediate LRU eviction.

**What was NOT measured (explicitly noted, zero invented numbers):**
1. GitHub-hosted `ubuntu-26.04` network upload/download time for `actions/cache` and exact `zstd`-compressed archive size of the 7.0 GB `--disk_cache` (must be measured on the first trusted `main` warm run before enabling PR restore broadly).
2. Targeted CAS corruption of an actively materialized output blob under Bazel 9.3.1 (in our disposable probe, the corrupted CAS/AC files were unmaterialized/unreferenced by the probed target, demonstrating that Bazel does **not** proactively scan unused cache blobs — which is why `security/bazel_cache_key.py verify-cache` performs explicit pre-use CAS SHA-256 verification).

---

## 2. Public Read-Only Cache Restore Design

- **No public home runner, no private LAN exposure:** All public repo CI stays strictly on ephemeral GitHub-hosted runners.
- **Trusted writer isolation:**
  - `actions/cache/save` runs **only** on `push` to `refs/heads/main` (or a maintainer-triggered `workflow_dispatch` on `main`).
  - `pull_request` runs execute **only** `actions/cache/restore` and pass `--noremote_upload_local_results` to Bazel so PR jobs cannot mutate the local cache directory or save back to GitHub cache.
- **Exact-input cache key (zero fuzzy `restore-keys`):**
  - Computed fail-closed by `python3 -I security/bazel_cache_key.py compute-key`:
    `rattle-bazel-v1-<os>-<arch>-<abi>-r<rattle12>-c<compiler16>-b<bazel16>-l<lock16>-w<workflow16>`
  - Key inputs: OS ID, CPU arch, glibc/ABI version, 40-char `anthropics/rattle` commit, 64-char verified `rattle` compiler SHA-256, 64-char `bazel` binary SHA-256, SHA-256 of `MODULE.bazel` / lockfiles, and SHA-256 of the workflow file (including all pinned action commit SHAs).
  - **No `restore-keys:` prefix fallback.** Any change to compiler, Bazel, lockfile, or workflow pin fails closed to a clean cold proof.
- **10 GB quota hygiene:**
  - On `main`, warm **only** the immutable upstream stdlib (`bazel build @rattle//library/std:std`) into `--disk_cache` before `actions/cache/save` (or bound with `--experimental_disk_cache_max_size`), preventing per-PR project churn from bloating the cache.
  - Record compressed cache size on the first `main` run; if compressed size exceeds 3.5 GB, split or disable hosted cache and keep `--jobs=2` + persistent in-step Bazel server (~370s cold, ~45% faster than 653s with zero cache storage).
- **Pre-use integrity check & poisoned-cache defense:**
  - After `actions/cache/restore`, run `python3 -I security/bazel_cache_key.py verify-cache "$RUNNER_TEMP/rattle-disk-cache"`.
  - If verification returns `poisoned` (any CAS SHA-256 mismatch, symlink, or invalid AC entry), wipe `$RUNNER_TEMP/rattle-disk-cache`, emit a loud warning in the evidence bundle, and fall back to a clean cold build.
- **Independent clean release proof:**
  - Release / tag builds and promotion gates **never** call `actions/cache/restore` and pass `--disk_cache=""` with a fresh `--output_base`, producing an independently verified binary + `SHA256SUMS` + CycloneDX SBOM + SLSA provenance attestation.

---

## 3. Proposed Workflow Diff (Post-PR-#2 Integration)

Target file: `.github/workflows/research-native-stdio.yml` (apply only after PR #2 is reviewed/merged; PR #2 is untouched):

```diff
       - name: Verify compiler bytes against independent source bootstrap
         ...
           chmod 500 "$RUNNER_TEMP/bazel"
+      - name: Compute exact Bazel cache key
+        id: cache-key
+        shell: bash
+        run: |
+          set -euo pipefail
+          abi="glibc-$(ldd --version | head -n1 | awk '{print $NF}')"
+          key=$(python3 -I project/security/bazel_cache_key.py compute-key \
+            --root project \
+            --os-id ubuntu-26.04 \
+            --arch "$(uname -m)" \
+            --abi "$abi" \
+            --rattle-commit 3237c1496bb7566637d2bacf51c67d8c984d4e56 \
+            --compiler-sha256 f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0 \
+            --bazel-sha256 7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c \
+            --lock-file MODULE.bazel \
+            --workflow-file .github/workflows/research-native-stdio.yml \
+            | python3 -c 'import json,sys; print(json.load(sys.stdin)["key"])')
+          printf 'key=%s\n' "$key" >> "$GITHUB_OUTPUT"
+      - name: Restore read-only Bazel stdlib disk cache (exact key only)
+        if: github.ref_type != 'tag'
+        id: cache-restore
+        uses: actions/cache/restore@<PINNED_40_CHAR_COMMIT_SHA>
+        with:
+          path: ${{ runner.temp }}/rattle-disk-cache
+          key: ${{ steps.cache-key.outputs.key }}
+      - name: Verify restored disk cache integrity (fail-closed to cold)
+        if: steps.cache-restore.outputs.cache-hit == 'true'
+        shell: bash
+        run: |
+          set -euo pipefail
+          if ! python3 -I project/security/bazel_cache_key.py verify-cache "$RUNNER_TEMP/rattle-disk-cache" > "$RUNNER_TEMP/rattle-evidence/cache-verify.json"; then
+            echo "::warning::Restored Bazel disk cache failed integrity verification; wiping and running cold proof."
+            rm -rf "$RUNNER_TEMP/rattle-disk-cache"
+          fi
       - name: Compile admission tests and proof-enabled native stdio
         shell: bash
         working-directory: project
         run: |
           set -euo pipefail
           evidence="$RUNNER_TEMP/rattle-evidence"
           export PATH="$RUNNER_TEMP:/usr/bin:/bin"
           ulimit -c 0
-          "$RUNNER_TEMP/bazel" --batch --output_base="$RUNNER_TEMP/rattle-bazel" test --jobs=1 --test_output=errors //:admission_test //:pqc_admission_test 2>&1 | tee "$evidence/admission-build.log"
+          cache_flags=()
+          if [ "${GITHUB_REF_TYPE:-}" != "tag" ]; then
+            mkdir -p "$RUNNER_TEMP/rattle-disk-cache"
+            cache_flags+=(--disk_cache="$RUNNER_TEMP/rattle-disk-cache")
+            if [ "${GITHUB_EVENT_NAME:-}" != "push" ] || [ "${GITHUB_REF:-}" != "refs/heads/main" ]; then
+              cache_flags+=(--noremote_upload_local_results)
+            fi
+          else
+            cache_flags+=(--disk_cache=)
+          fi
+          "$RUNNER_TEMP/bazel" --output_base="$RUNNER_TEMP/rattle-bazel" test --jobs=2 "${cache_flags[@]}" --test_output=errors //:admission_test //:pqc_admission_test 2>&1 | tee "$evidence/admission-build.log"
           ...
-          "$RUNNER_TEMP/bazel" --batch --output_base="$RUNNER_TEMP/rattle-bazel" build --jobs=1 //:mcp_stdio 2>&1 | tee "$evidence/stdio-build.log"
+          "$RUNNER_TEMP/bazel" --output_base="$RUNNER_TEMP/rattle-bazel" build --jobs=2 "${cache_flags[@]}" //:mcp_stdio 2>&1 | tee "$evidence/stdio-build.log"
+          "$RUNNER_TEMP/bazel" --output_base="$RUNNER_TEMP/rattle-bazel" shutdown || true
+      - name: Save Bazel disk cache (trusted main writer only)
+        if: github.event_name == 'push' && github.ref == 'refs/heads/main' && steps.cache-restore.outputs.cache-hit != 'true'
+        uses: actions/cache/save@<PINNED_40_CHAR_COMMIT_SHA>
+        with:
+          path: ${{ runner.temp }}/rattle-disk-cache
+          key: ${{ steps.cache-key.outputs.key }}
```

*(Note: `<PINNED_40_CHAR_COMMIT_SHA>` must be resolved to the exact reviewed commit SHA of `actions/cache` before merging into a live workflow.)*

---

## 4. QA Matrix by Stage (No Gate Removal, No Proof Bypass)

Independent jobs run **in parallel** rather than sequentially or duplicated:

| Stage | Trigger | Parallel Jobs | Gates Enforced | Cache Policy |
|---|---|---|---|---|
| **Stage 0: Fast Source QA** | PR + `main` | `public-source-quality` | Secret/history/privacy (`gitleaks`, `check_repository.py`), SAST/lint (`semgrep`), SBOM/SCA/license (`syft` CycloneDX + `grype --fail-on high`), evidence coverage (`check_coverage.py`) | None needed (~15s) |
| **Stage 1: Native Proof & Conformance** | PR (parallel with Stage 0) | `native-proof` + independent comparator jobs | Verified compiler bytes, full Bazel theorem/contract proof (`//:admission_test`, `//:pqc_admission_test`), `//:mcp_stdio` build, 20 process stdio tests; DAST explicitly marked `not_applicable` for stdio-only (loopback-only synthetic DAST when HTTP server exists) | **Read-only** restore from `main` + pre-use CAS verification |
| **Stage 2: Trusted Main Integration** | Push to `main` | Stage 0 + Stage 1 | All Stage 0 & Stage 1 required gates | **Read-write** exact-key save on miss |
| **Stage 3: Clean Release Proof** | Signed tag / release | `clean-release-proof` | Full cold proof (`--disk_cache=`), binary SHA-256, CycloneDX SBOM, SLSA v1.0 provenance attestation, detached signature | **Disabled** (independent clean proof) |

---

## 5. Test Plan (Before Enabling Live Cache)

1. **Unit tests (included in this PR):** `python3 -m unittest discover -s security -p 'test_bazel_cache_key.py' -v` — verifies exact-key sensitivity across all 7 dimensions, fail-closed validation, cache-miss handling, and CAS/AC poison detection.
2. **Hosted cold & archive-size measurement (on first `main` run):** Measure cold `--jobs=2` wall time, peak RSS on 16 GB `ubuntu-26.04`, and compressed `actions/cache` size vs 10 GB repo cap.
3. **Hosted warm PR restore test:** Open a synthetic PR editing a comment in `src/admission.rt`; verify `cache-hit == true`, `verify-cache` passes, `--noremote_upload_local_results` prevents writes, `@rattle//*` hits disk cache, and all 32 + 65 + 20 tests pass.
4. **Cache-miss test:** Bump `--schema v2` in a synthetic test; verify exact-key miss falls back cleanly to cold proof and passes.
5. **Targeted poison test:** Corrupt a materialized CAS blob and an AC entry in a test step; verify `verify-cache` returns `poisoned`, wipes the directory, and cold proof succeeds with bit-for-bit identical `mcp_stdio` SHA-256.
6. **Clean release proof test:** Run a tag-simulated `workflow_dispatch` with `--disk_cache=`; verify zero cache restore and identical `mcp_stdio` SHA-256.
