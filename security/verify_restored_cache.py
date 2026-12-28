#!/usr/bin/env python3
"""Trusted restore gate for the public Bazel disk cache (single trust chain: GitHub OIDC Artifact Attestation).

Run this file ONLY from a checkout of trusted `main` (see docs/CI_CACHE_ARCHITECTURE.md).
It decides whether a restored cache may be used:

1. Trust-root self-check: this gate and the integrity verifier next to it must live in the
   trusted checkout (`--trusted-root`) and must NOT live inside the untrusted PR checkout
   (`--untrusted-root`). The expected attestation identity is compiled into this file; it is
   never read from the PR checkout, the cache, or the command line.
2. Authenticity: `gh attestation verify` must confirm that the restored manifest carries a
   GitHub OIDC artifact attestation (SLSA provenance v1) signed by the trusted workflow on
   `refs/heads/main` of this repository, on a GitHub-hosted runner. The attestation is stored
   by GitHub and looked up by the manifest's SHA-256 digest, so no sidecar signature file has
   to travel with the cache. Any failure (no attestation, wrong signer, wrong ref, API error)
   rejects the cache.
3. Integrity: the sibling `bazel_cache_key.py verify-manifest` checks the manifest, the exact
   cache key, the REAPI v2 ActionResult/Tree bindings, and every CAS SHA-256.

Exit status 0 means the cache may be used read-only. Any other exit status means: wipe the
restored cache and run a clean cold proof.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

# Trust root. These values are part of the trusted-main copy of this file.
TRUSTED_REPOSITORY = "LordGnomish/homelab-mcp-rattle"
TRUSTED_SIGNER_WORKFLOW = "LordGnomish/homelab-mcp-rattle/.github/workflows/research-native-stdio.yml"
TRUSTED_SOURCE_REF = "refs/heads/main"
TRUSTED_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
PREDICATE_TYPE = "https://slsa.dev/provenance/v1"
GH_CANDIDATES = ("/usr/bin/gh", "/usr/local/bin/gh")
GATE_FILES = ("verify_restored_cache.py", "bazel_cache_key.py")


class Rejected(Exception):
    pass


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def check_trust_root(trusted_root: Path, untrusted_root: Path | None) -> Path:
    """Return the trusted security dir, or raise Rejected if this gate is not the trusted copy."""
    trusted_root = trusted_root.resolve(strict=True)
    trusted_security = (trusted_root / "security").resolve(strict=True)
    here = Path(__file__).resolve(strict=True)
    if here.parent != trusted_security or here.name != GATE_FILES[0]:
        raise Rejected(f"gate is not loaded from the trusted checkout: {here}")
    verifier = trusted_security / GATE_FILES[1]
    if verifier.is_symlink() or not verifier.is_file():
        raise Rejected("trusted integrity verifier missing or a symlink")
    if untrusted_root is not None:
        untrusted = untrusted_root.resolve(strict=True)
        if untrusted == trusted_root or _is_within(trusted_root, untrusted) or _is_within(untrusted, trusted_root):
            raise Rejected("trusted checkout and untrusted PR checkout overlap")
        for name in GATE_FILES:
            if _is_within((trusted_security / name).resolve(), untrusted):
                raise Rejected(f"{name} resolves into the untrusted PR checkout")
    return trusted_security


def _find_gh() -> str:
    for cand in GH_CANDIDATES:
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    raise Rejected("gh CLI not found in a fixed system location")


def verify_attestation(manifest: Path, gh_bin: str) -> None:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": os.environ.get("HOME", "/tmp"),
        "GH_PROMPT_DISABLED": "1",
    }
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(var):
            env[var] = os.environ[var]
    proc = subprocess.run(
        [
            gh_bin,
            "attestation",
            "verify",
            str(manifest),
            "--repo",
            TRUSTED_REPOSITORY,
            "--signer-workflow",
            TRUSTED_SIGNER_WORKFLOW,
            "--source-ref",
            TRUSTED_SOURCE_REF,
            "--cert-oidc-issuer",
            TRUSTED_OIDC_ISSUER,
            "--predicate-type",
            PREDICATE_TYPE,
            "--deny-self-hosted-runners",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=120,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise Rejected("manifest attestation not verified: " + (detail[-1] if detail else f"gh exit {proc.returncode}"))


def verify_integrity(trusted_security: Path, cache_dir: Path, manifest: Path, expected_key: str) -> dict[str, object]:
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            str(trusted_security / "bazel_cache_key.py"),
            "verify-manifest",
            str(cache_dir),
            "--manifest",
            str(manifest),
            "--expected-key",
            expected_key,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=1800,
    )
    try:
        report = json.loads(proc.stdout)
    except ValueError:
        raise Rejected(f"integrity verifier produced no report (exit {proc.returncode})")
    if proc.returncode != 0 or report.get("status") != "ok":
        raise Rejected("cache integrity verification failed: " + json.dumps(report.get("violations", []))[:500])
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache_dir", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--expected-key", required=True)
    parser.add_argument("--trusted-root", type=Path, required=True, help="checkout of trusted main")
    parser.add_argument("--untrusted-root", type=Path, default=None, help="PR checkout (data only)")
    args = parser.parse_args(argv)

    result: dict[str, object] = {
        "trust_chain": "github-oidc-artifact-attestation",
        "expected_signer_workflow": TRUSTED_SIGNER_WORKFLOW,
        "expected_source_ref": TRUSTED_SOURCE_REF,
    }
    try:
        trusted_security = check_trust_root(args.trusted_root, args.untrusted_root)
        result["gate_loaded_from"] = str(trusted_security)
        if args.manifest.is_symlink() or not args.manifest.is_file():
            raise Rejected("restored manifest missing or a symlink")
        if not args.cache_dir.is_dir() or args.cache_dir.is_symlink():
            raise Rejected("restored cache directory missing or a symlink")
        verify_attestation(args.manifest, _find_gh())
        result["attestation"] = "verified"
        integrity = verify_integrity(trusted_security, args.cache_dir, args.manifest, args.expected_key)
        result["integrity"] = integrity["status"]
        result["status"] = "ok"
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (Rejected, OSError, subprocess.TimeoutExpired) as exc:
        result["status"] = "rejected"
        result["reason"] = str(exc)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
