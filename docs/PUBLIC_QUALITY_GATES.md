# Public source quality baseline

This baseline is deliberately separate from existing research branches. The default branch initially contains only README.md: no native source, package graph, compiled binary or server. This quality workflow therefore does not run a real native build or DAST and cannot assert production readiness. It never uses a private or household runner, production data, provider connection or credentials; the workflow is GitHub-hosted and has only `contents: read`.

| Control | What this workflow actually does |
| --- | --- |
| Tracked-source boundary | Rejects nonregular files, symlinks/submodules, credential-like and binary files, invalid/non-UTF-8 text, oversize files. SHA-256 inventory without printing contents. The dependency manifest policy deliberately blocks unreviewed additions/changes; future native source requires separate gate review. |
| Secret scan | Gitleaks 8.30.1 digest-pinned official GHCR image; redacted history and directory scans fail on findings. No unredacted scanner artifacts, no network in scanner processes. |
| SAST | Semgrep 1.190.0 digest-pinned image with local Python rules only (unsafe dynamic code/process and deserialization patterns). Rules are narrow, not general assurance; neither Blood nor Rattle language is claimed as supported. C, shell and workflow-specific rules and wider coverage are separate reviews when those languages land on main. |
| Source dependency inventory / SBOM | Syft v1.58.0 from pinned official action creates CycloneDX source SBOM of tracked archived source. Manifest hash inventory and compiler reference are separate from scanner coverage. A source SBOM is not the installed compiler/running runtime SBOM. |
| SCA | If source SBOM components exist, Grype v0.124.0 official release archive verified against the release metadata SHA-256, fresh vulnerability DB update and fail on HIGH/CRITICAL. If no components exist the result says **not applicable**, not a clean vulnerability scan. Recognized manifests with zero inventoried components cause failure for review. The scanner's ecosystem support, native lockfile coverage, compiler dependencies and installed runtime must be validated independently. |
| Native lint / compilation / tests / proof | Not executed by this baseline. Before native source promotion, require reviewed compiler provenance, dependency and stdlib inventory, isolated native discovery/execution/pass/fail/skip/refusal receipts, exact artifact hashes, and compiler lint/proof where available. Proof-disabled executions must be labelled. Never pretend generic Semgrep Rust syntax support covers the Rattle dialect or Blood semantics. |
| DAST | Not applicable on current main: no actual localhost HTTP server. A later gate needs a synthetic isolated actual listening service, real admission/request negative tests and no external target. |

Evidence is source-only and uploaded for PR inspection. No release asset uploads, deployment, merge or attestation in PR scope. Existing research draft workflows and tests are unchanged. The new native/manifest review policy is deliberately fail-closed; integrating those drafts will require a separately reviewed explicit policy update with compiler/stdlib/dependency gates, not silently loosening it.

## Local baseline validation

Only the stdlib source policy tests and workflow syntax were run locally when this candidate was staged. The actual container scanner jobs, Syft job, online Grype database and branch-specific CI have not yet been executed. A hosted run is required; scanner errors must not be interpreted as clean results.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s security -p 'test_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 security/check_repository.py --output /tmp/source-inventory.json
```

Pinned metadata: [Gitleaks releases](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1), [Semgrep releases](https://github.com/semgrep/semgrep/releases), [Syft action source](https://github.com/anchore/sbom-action/tree/dfcb83b97731532d72be422cbc51ee64adb6fd56), [Grype v0.124.0 release REST metadata](https://api.github.com/repos/anchore/grype/releases/tags/v0.124.0). Scanner images run with read-only mounts, no credentials and no network; Grype uses public vulnerability database updates only, and is not invoked without inventoried components.
