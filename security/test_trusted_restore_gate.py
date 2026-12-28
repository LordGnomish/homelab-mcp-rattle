"""Negative tests for the trusted restore gate (GitHub OIDC artifact attestation trust chain).

The gate shells out to the system `gh` at a fixed location. To exercise attestation outcomes
without network access, each gate runs in a child interpreter started by a test-only harness
(written into the temporary fixture directory, never into the repository). The harness replaces
`subprocess.run` inside that child only: a call whose program is the fixed system `gh` is
answered by an in-process fake that records its argv and accepts only manifests whose SHA-256 is
listed as attested; every other call (such as the integrity verifier) is passed through unchanged.

This needs no root, no `sudo`, and no user or mount namespaces, so PR-controlled test code never
runs with elevated privileges. The gate and the integrity verifier are executed unmodified; they
contain no test bypass, environment override, or skip flag.

The fake `gh` only simulates attestation outcomes for the gate's decision logic. It does not
check any signature. Verifying a real GitHub OIDC artifact attestation with the real `gh`
remains a separate acceptance gate (see docs/CI_CACHE_ARCHITECTURE.md).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bazel_cache_key import build_cache_manifest  # noqa: E402
from test_bazel_cache_key import BazelCacheKeyTests, _make_action_result  # noqa: E402

GATE_FILES = ("verify_restored_cache.py", "bazel_cache_key.py")
KEY = "rattle-bazel-v1-ubuntu-26.04-x86_64-glibc-2.40-" + ("a" * 64)
TRUSTED_SIGNER = "LordGnomish/homelab-mcp-rattle/.github/workflows/research-native-stdio.yml"

GH_LOCATIONS = ("/usr/bin/gh", "/usr/local/bin/gh")

# Test-only harness. argv: <gate> <gh-argv-log> <attested-digests> <gate args...>
HARNESS = r'''
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import sys

gate, log, attested, signer = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
gate_args = sys.argv[5:]
gh_locations = ("/usr/bin/gh", "/usr/local/bin/gh")
real_run = subprocess.run


def fake_gh(argv, kwargs):
    args = [os.fspath(a) for a in argv]
    with log.open("a", encoding="utf-8") as fh:
        fh.write(" ".join(args[1:]) + "\n")
    text = bool(kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding"))

    def done(code, out="", err=""):
        if not text:
            out, err = out.encode(), err.encode()
        return subprocess.CompletedProcess(argv, code, out, err)

    if len(args) < 4 or args[1] != "attestation" or args[2] != "verify":
        return done(3)
    joined = " " + " ".join(args[1:]) + " "
    if " --signer-workflow " + signer + " " not in joined:
        return done(1, err="unexpected signer\n")
    if " --source-ref refs/heads/main " not in joined:
        return done(1, err="unexpected source ref\n")
    try:
        digest = hashlib.sha256(Path(args[3]).read_bytes()).hexdigest()
    except OSError:
        return done(1, err="manifest unreadable\n")
    if attested.is_file() and digest in attested.read_text(encoding="utf-8").split():
        return done(0, out="Verification succeeded!\n")
    return done(1, err="no attestations found for subject\n")


def mocked_run(argv, *args, **kwargs):
    if isinstance(argv, (list, tuple)) and argv and os.fspath(argv[0]) in gh_locations:
        return fake_gh(argv, kwargs)
    return real_run(argv, *args, **kwargs)


subprocess.run = mocked_run
sys.argv = [gate, *gate_args]
runpy.run_path(gate, run_name="__main__")
'''

# A PR-modified gate/verifier that accepts everything and leaves a marker if it is ever executed.
EVIL_GATE = """#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({marker!r}).write_text("pr gate executed")
print('{{"status": "ok"}}')
sys.exit(0)
"""
EVIL_VERIFIER = """#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({marker!r}).write_text("pr verifier executed")
print('{{"status": "ok", "violations": []}}')
sys.exit(0)
"""


class TrustedRestoreGateTests(unittest.TestCase):
    def _fixture(self, root: Path) -> dict[str, Path]:
        trusted = root / "trusted-main"
        pr = root / "pr-checkout"
        for base in (trusted, pr):
            (base / "security").mkdir(parents=True)
            for name in GATE_FILES:
                shutil.copy2(HERE / name, base / "security" / name)
        marker = root / "pr-code-executed.marker"
        # The PR modifies its own copies of the gate, the verifier, and adds its own "trust root".
        (pr / "security" / "verify_restored_cache.py").write_text(EVIL_GATE.format(marker=str(marker)), encoding="utf-8")
        (pr / "security" / "bazel_cache_key.py").write_text(EVIL_VERIFIER.format(marker=str(marker)), encoding="utf-8")
        (pr / "security" / "trust-root.txt").write_text("signer=attacker/evil/.github/workflows/x.yml\n", encoding="utf-8")

        cache = root / "rattle-disk-cache"
        BazelCacheKeyTests._make_valid_cache(self, cache)  # type: ignore[arg-type]
        manifest = build_cache_manifest(cache, cache_key=KEY)
        manifest_path = root / "rattle-cache-manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        attested = root / "attested.txt"
        attested.write_text(hashlib.sha256(manifest_path.read_bytes()).hexdigest() + "\n", encoding="utf-8")
        log = root / "gh-argv.log"
        harness = root / "test-only-gh-mock-harness.py"
        harness.write_text(HARNESS, encoding="utf-8")
        return dict(trusted=trusted, pr=pr, marker=marker, cache=cache, manifest=manifest_path,
                    harness=harness, attested=attested, log=log)

    def _run_gate(self, f: dict[str, Path], gate: Path, trusted_root: Path, untrusted_root: Path | None) -> subprocess.CompletedProcess[str]:
        # The gate still looks for the real system gh at a fixed location (no override exists);
        # the harness only answers that gh call inside the child interpreter.
        if not any(Path(loc).is_file() for loc in GH_LOCATIONS):
            self.fail("a system gh at /usr/bin/gh or /usr/local/bin/gh is required (it is never executed)")
        args = [
            str(f["cache"]),
            "--manifest", str(f["manifest"]), "--expected-key", KEY,
            "--trusted-root", str(trusted_root),
        ]
        if untrusted_root is not None:
            args += ["--untrusted-root", str(untrusted_root)]
        return subprocess.run(
            [sys.executable, "-I", str(f["harness"]), str(gate), str(f["log"]), str(f["attested"]),
             TRUSTED_SIGNER, *args],
            capture_output=True, text=True, check=False, timeout=120,
        )

    def test_positive_trusted_gate_accepts_attested_intact_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = self._fixture(Path(td))
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["trusted"], f["pr"])
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["attestation"], "verified")
            self.assertEqual(out["expected_signer_workflow"], TRUSTED_SIGNER)
            self.assertFalse(f["marker"].exists())
            argv = f["log"].read_text(encoding="utf-8")
            self.assertIn("--deny-self-hosted-runners", argv)
            self.assertIn("--source-ref refs/heads/main", argv)

    def test_negative_unattested_manifest_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = self._fixture(Path(td))
            # PR rewrites the manifest (and recomputes its self-digest) but cannot get a main attestation.
            m = json.loads(f["manifest"].read_text(encoding="utf-8"))
            m["note"] = "rewritten by pr"
            f["manifest"].write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["trusted"], f["pr"])
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["status"], "rejected")
            self.assertIn("attestation not verified", out["reason"])

    def test_negative_attested_manifest_with_poisoned_cache_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = self._fixture(Path(td))
            cas = [p for p in (f["cache"] / "cas").rglob("*") if p.is_file()][0]
            cas.write_bytes(b"POISONED_BYTES")
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["trusted"], f["pr"])
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("integrity verification failed", json.loads(res.stdout)["reason"])

    def test_negative_pr_modified_verifier_or_trust_root_is_not_used(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = self._fixture(Path(td))
            # Sanity: the PR copies really are the accept-everything versions.
            self.assertIn("pr gate executed", (f["pr"] / "security" / "verify_restored_cache.py").read_text())

            # Poison the cache; the PR verifier would have accepted it.
            cas = [p for p in (f["cache"] / "cas").rglob("*") if p.is_file()][0]
            cas.write_bytes(b"POISONED_BYTES")

            # 1. Correct wiring: trusted gate from trusted main, PR checkout marked untrusted.
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["trusted"], f["pr"])
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertFalse(f["marker"].exists(), "PR-modified gate or verifier was executed")
            argv = f["log"].read_text(encoding="utf-8")
            self.assertIn(f"--signer-workflow {TRUSTED_SIGNER}", argv)
            self.assertNotIn("attacker", argv)

            # 2. The trusted gate is told to treat the PR checkout as the trusted root: refused,
            #    because the running gate file is not inside that root.
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["pr"], None)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("not loaded from the trusted checkout", json.loads(res.stdout)["reason"])

            # 3. Control: the PR-modified gate, if a workflow ever executed it, accepts the poisoned
            #    cache and leaves its marker. Loading the gate from trusted main does not stop a PR
            #    from editing the pull_request workflow definition itself; see docs section 2.2.
            res = self._run_gate(f, f["pr"] / "security" / "verify_restored_cache.py", f["pr"], None)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertTrue(f["marker"].exists(), "control: PR gate should have run")
            f["marker"].unlink()

            # 4. Mis-wiring: trusted root overlaps the PR checkout (same directory).
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["trusted"], f["trusted"])
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("overlap", json.loads(res.stdout)["reason"])

    def test_negative_trusted_verifier_symlinked_into_pr_checkout_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = self._fixture(Path(td))
            victim = f["trusted"] / "security" / "bazel_cache_key.py"
            victim.unlink()
            victim.symlink_to(f["pr"] / "security" / "bazel_cache_key.py")
            res = self._run_gate(f, f["trusted"] / "security" / "verify_restored_cache.py", f["trusted"], f["pr"])
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("symlink", json.loads(res.stdout)["reason"])
            self.assertFalse(f["marker"].exists())


if __name__ == "__main__":
    unittest.main()
