"""Negative tests for the trusted restore gate (GitHub OIDC artifact attestation trust chain).

The gate shells out to the system `gh` at a fixed location. To exercise attestation outcomes
without network access, each gate run happens in a private user+mount namespace where a fake
`gh` is bind-mounted over every fixed `gh` location. The fake records its argv and accepts only
manifests whose SHA-256 is listed as attested.
"""
from __future__ import annotations

import hashlib
import json
import os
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

FAKE_GH = """#!/bin/bash
# Fake gh: records argv, accepts only attested manifest digests.
printf '%s\n' "$*" >> "{log}"
if [ "$1" != "attestation" ] || [ "$2" != "verify" ]; then exit 3; fi
case " $* " in
  *" --signer-workflow {signer} "*) ;;
  *) echo "unexpected signer" >&2; exit 1 ;;
esac
case " $* " in
  *" --source-ref refs/heads/main "*) ;;
  *) echo "unexpected source ref" >&2; exit 1 ;;
esac
d=$(sha256sum "$3" | cut -d' ' -f1)
if grep -qx "$d" "{attested}"; then echo "Verification succeeded!"; exit 0; fi
echo "no attestations found for subject" >&2
exit 1
"""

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


def _gh_locations() -> list[str]:
    return [p for p in ("/usr/bin/gh", "/usr/local/bin/gh") if os.path.exists(p)]


class TrustedRestoreGateTests(unittest.TestCase):
    def setUp(self) -> None:
        if not shutil.which("unshare") or not _gh_locations():
            self.fail("unshare and a system gh are required to sandbox the fake gh")
        # Prefer an unprivileged user+mount namespace; hosted runners may forbid unprivileged
        # user namespaces (AppArmor), so fall back to a root mount namespace via passwordless sudo.
        probe = subprocess.run(["unshare", "--user", "--map-root-user", "--mount", "true"], capture_output=True)
        if probe.returncode == 0:
            self.ns = ["unshare", "--user", "--map-root-user", "--mount"]
            return
        if shutil.which("sudo"):
            probe2 = subprocess.run(["sudo", "-n", "unshare", "--mount", "true"], capture_output=True)
            if probe2.returncode == 0:
                self.ns = ["sudo", "-n", "unshare", "--mount"]
                return
        self.fail("cannot create a mount namespace for the fake gh: " + probe.stderr.decode())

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
        fake = root / "fake-gh"
        fake.write_text(FAKE_GH.format(log=log, attested=attested, signer=TRUSTED_SIGNER), encoding="utf-8")
        fake.chmod(0o755)
        return dict(trusted=trusted, pr=pr, marker=marker, cache=cache, manifest=manifest_path, fake=fake, log=log)

    def _run_gate(self, f: dict[str, Path], gate: Path, trusted_root: Path, untrusted_root: Path | None) -> subprocess.CompletedProcess[str]:
        binds = " ".join(f'mount --bind "{f["fake"]}" "{loc}";' for loc in _gh_locations())
        args = [
            sys.executable, "-I", str(gate), str(f["cache"]),
            "--manifest", str(f["manifest"]), "--expected-key", KEY,
            "--trusted-root", str(trusted_root),
        ]
        if untrusted_root is not None:
            args += ["--untrusted-root", str(untrusted_root)]
        quoted = " ".join(f"'{a}'" for a in args)
        return subprocess.run(
            [*self.ns, "bash", "-c", f"{binds} exec {quoted}"],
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
