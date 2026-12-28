"""Unit & negative tests for full-hash Bazel cache key, ActionResult protobuf, and manifest/signature checks."""
from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import bazel_cache_key
from bazel_cache_key import (
    build_cache_manifest,
    compute_cache_key,
    verify_cache_manifest,
    verify_disk_cache,
    verify_ed25519_signature,
)

RATTLE_COMMIT = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
COMPILER_SHA = "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"
BAZEL_SHA = "7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c"


def _encode_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _encode_ld(field_num: int, payload: bytes) -> bytes:
    return _encode_varint((field_num << 3) | 2) + _encode_varint(len(payload)) + payload


def _make_action_result(output_path: str, digest_hex: str, size_bytes: int) -> bytes:
    digest_msg = _encode_ld(1, digest_hex.encode("utf-8")) + _encode_varint((2 << 3) | 0) + _encode_varint(size_bytes)
    output_file = _encode_ld(1, output_path.encode("utf-8")) + _encode_ld(2, digest_msg)
    return _encode_ld(2, output_file)


class BazelCacheKeyTests(unittest.TestCase):
    def _make_repo(self, tmp: Path) -> Path:
        (tmp / ".github/workflows").mkdir(parents=True)
        (tmp / ".github/workflows/native.yml").write_text(
            "uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n", encoding="utf-8"
        )
        (tmp / "MODULE.bazel").write_text("module(name='test')\n", encoding="utf-8")
        return tmp

    def _make_valid_cache(self, cache_dir: Path, payload: bytes = b"verified rattle proof output") -> tuple[Path, Path, str]:
        digest = hashlib.sha256(payload).hexdigest()
        cas_file = cache_dir / "cas" / digest[:2] / digest
        cas_file.parent.mkdir(parents=True, exist_ok=True)
        cas_file.write_bytes(payload)

        ac_bytes = _make_action_result("bazel-bin/mcp_stdio", digest, len(payload))
        ac_key = hashlib.sha256(b"action-key").hexdigest()
        ac_file = cache_dir / "ac" / ac_key[:2] / ac_key
        ac_file.parent.mkdir(parents=True, exist_ok=True)
        ac_file.write_bytes(ac_bytes)
        return ac_file, cas_file, digest

    def test_full_hash_key_no_truncation_and_dimension_sensitivity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = self._make_repo(Path(td))
            base = compute_cache_key(
                root=root,
                os_id="ubuntu-26.04",
                arch="x86_64",
                abi="glibc-2.40",
                rattle_commit=RATTLE_COMMIT,
                compiler_sha256=COMPILER_SHA,
                bazel_sha256=BAZEL_SHA,
                lock_files=["MODULE.bazel"],
                workflow_files=[".github/workflows/native.yml"],
            )
            # Full 64-char SHA-256 present in key (no truncation)
            self.assertTrue(str(base["key"]).endswith("-" + str(base["key_sha256"])))
            self.assertEqual(len(str(base["key_sha256"])), 64)

            # Mutate compiler SHA -> key changes
            diff_compiler = compute_cache_key(
                root=root,
                os_id="ubuntu-26.04",
                arch="x86_64",
                abi="glibc-2.40",
                rattle_commit=RATTLE_COMMIT,
                compiler_sha256="0" * 64,
                bazel_sha256=BAZEL_SHA,
                lock_files=["MODULE.bazel"],
                workflow_files=[".github/workflows/native.yml"],
            )
            self.assertNotEqual(base["key"], diff_compiler["key"])

            # Mutate lockfile content -> key changes
            (root / "MODULE.bazel").write_text("module(name='test2')\n", encoding="utf-8")
            diff_lock = compute_cache_key(
                root=root,
                os_id="ubuntu-26.04",
                arch="x86_64",
                abi="glibc-2.40",
                rattle_commit=RATTLE_COMMIT,
                compiler_sha256=COMPILER_SHA,
                bazel_sha256=BAZEL_SHA,
                lock_files=["MODULE.bazel"],
                workflow_files=[".github/workflows/native.yml"],
            )
            self.assertNotEqual(base["key"], diff_lock["key"])

    def test_negative_missing_or_empty_lock_files_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = self._make_repo(Path(td))
            with self.assertRaises(ValueError):
                compute_cache_key(
                    root=root,
                    os_id="ubuntu-26.04",
                    arch="x86_64",
                    abi="glibc-2.40",
                    rattle_commit=RATTLE_COMMIT,
                    compiler_sha256=COMPILER_SHA,
                    bazel_sha256=BAZEL_SHA,
                    lock_files=[],
                    workflow_files=[".github/workflows/native.yml"],
                )
            with self.assertRaises(ValueError):
                compute_cache_key(
                    root=root,
                    os_id="ubuntu-26.04",
                    arch="x86_64",
                    abi="glibc-2.40",
                    rattle_commit=RATTLE_COMMIT,
                    compiler_sha256=COMPILER_SHA,
                    bazel_sha256=BAZEL_SHA,
                    lock_files=["MODULE.bazel.lock"],  # does not exist
                    workflow_files=[".github/workflows/native.yml"],
                )

    def test_negative_broken_cache_directory_layouts_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Missing ac/ directory
            c1 = Path(td) / "missing-ac"
            (c1 / "cas/aa").mkdir(parents=True)
            r1 = verify_disk_cache(c1)
            self.assertEqual(r1["status"], "poisoned")
            self.assertTrue(any("missing required 'ac/'" in v for v in r1["violations"]))

            # Flat file directly under cas/ (depth 1 instead of depth 2)
            c2 = Path(td) / "flat-file"
            self._make_valid_cache(c2)
            (c2 / "cas" / ("a" * 64)).write_bytes(b"stray")
            r2 = verify_disk_cache(c2)
            self.assertEqual(r2["status"], "poisoned")
            self.assertTrue(any("depth 1" in v for v in r2["violations"]))

            # Invalid shard name + nested depth-3 directory
            c3 = Path(td) / "bad-shard"
            self._make_valid_cache(c3)
            (c3 / "ac/zz").mkdir(parents=True)
            r3 = verify_disk_cache(c3)
            self.assertEqual(r3["status"], "poisoned")
            self.assertTrue(any("invalid shard name" in v for v in r3["violations"]))

    def test_negative_invalid_ac_protobuf_and_broken_ac_to_cas_binding_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "disk-cache"
            ac_file, cas_file, digest = self._make_valid_cache(cache_dir)
            self.assertEqual(verify_disk_cache(cache_dir)["status"], "ok")

            # 1. Invalid / garbage AC protobuf bytes
            ac_file.write_bytes(b"NOT_A_VALID_PROTOBUF_POISON")
            r_bad_pb = verify_disk_cache(cache_dir)
            self.assertEqual(r_bad_pb["status"], "poisoned")
            self.assertTrue(any("invalid ActionResult protobuf" in v for v in r_bad_pb["violations"]))

            # 2. Valid AC protobuf pointing to a MISSING CAS blob
            missing_digest = "f" * 64
            ac_file.write_bytes(_make_action_result("bazel-bin/mcp_stdio", missing_digest, 10))
            r_missing = verify_disk_cache(cache_dir)
            self.assertEqual(r_missing["status"], "poisoned")
            self.assertTrue(any("missing CAS blob" in v for v in r_missing["violations"]))

            # 3. Valid AC protobuf with wrong size_bytes for existing CAS blob
            ac_file.write_bytes(_make_action_result("bazel-bin/mcp_stdio", digest, 999999))
            r_size = verify_disk_cache(cache_dir)
            self.assertEqual(r_size["status"], "poisoned")
            self.assertTrue(any("CAS size mismatch" in v for v in r_size["violations"]))

            # 4. Restored AC, poisoned CAS bytes
            ac_file.write_bytes(_make_action_result("bazel-bin/mcp_stdio", digest, len(b"verified rattle proof output")))
            cas_file.write_bytes(b"POISONED_BYTES")
            r_cas = verify_disk_cache(cache_dir)
            self.assertEqual(r_cas["status"], "poisoned")
            self.assertTrue(any("cas digest mismatch" in v for v in r_cas["violations"]))

    def test_trusted_manifest_and_ed25519_signature_verification(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cache_dir = root / "disk-cache"
            self._make_valid_cache(cache_dir)
            key = "rattle-bazel-v1-ubuntu-26.04-x86_64-glibc-2.40-" + ("a" * 64)

            manifest = build_cache_manifest(cache_dir, cache_key=key)
            manifest_path = root / "cache-manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")

            # Generate ephemeral Ed25519 keypair + wrong keypair for negative test
            priv = root / "main.key"
            pub = root / "main.pub"
            wrong_pub = root / "wrong.pub"
            wrong_priv = root / "wrong.key"
            sig = root / "cache-manifest.json.sig"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True, capture_output=True)
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(wrong_priv)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(wrong_priv), "-pubout", "-out", str(wrong_pub)], check=True, capture_output=True)
            subprocess.run(
                ["openssl", "pkeyutl", "-sign", "-inkey", str(priv), "-rawin", "-in", str(manifest_path), "-out", str(sig)],
                check=True,
                capture_output=True,
            )

            # Valid signature + valid manifest
            self.assertTrue(verify_ed25519_signature(manifest_path, sig, pub))
            self.assertEqual(verify_cache_manifest(cache_dir, manifest, expected_key=key)["status"], "ok")

            # Negative: wrong public key rejected
            self.assertFalse(verify_ed25519_signature(manifest_path, sig, wrong_pub))

            # Negative: injected unmanifested AC entry rejected
            extra_ac_key = hashlib.sha256(b"injected").hexdigest()
            extra_ac = cache_dir / "ac" / extra_ac_key[:2] / extra_ac_key
            extra_ac.parent.mkdir(parents=True, exist_ok=True)
            extra_ac.write_bytes(next((cache_dir / "ac").rglob("*")).read_bytes() if False else b"")
            # Copy valid AC bytes so disk_cache passes protobuf check, proving manifest catches injection!
            valid_ac = [p for p in (cache_dir / "ac").rglob("*") if p.is_file() and p != extra_ac][0]
            extra_ac.write_bytes(valid_ac.read_bytes())
            r_inj = verify_cache_manifest(cache_dir, manifest, expected_key=key)
            self.assertEqual(r_inj["status"], "poisoned")
            self.assertTrue(any("do not match trusted manifest" in v for v in r_inj["violations"]))

            # Negative: tampered manifest fails signature
            manifest_path.write_text(manifest_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
            self.assertFalse(verify_ed25519_signature(manifest_path, sig, pub))

    def _cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        script = Path(inspect.getfile(bazel_cache_key))
        return subprocess.run(
            ["python3", "-I", str(script), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def _sign(self, root: Path, manifest_path: Path) -> tuple[Path, Path]:
        priv = root / "main.key"
        pub = root / "main.pub"
        sig = root / "cache-manifest.json.sig"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True, capture_output=True)
        subprocess.run(
            ["openssl", "pkeyutl", "-sign", "-inkey", str(priv), "-rawin", "-in", str(manifest_path), "-out", str(sig)],
            check=True,
            capture_output=True,
        )
        return sig, pub

    def test_negative_cli_verify_manifest_requires_valid_signature(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cache_dir = root / "disk-cache"
            self._make_valid_cache(cache_dir)
            key = "rattle-bazel-v1-ubuntu-26.04-x86_64-glibc-2.40-" + ("a" * 64)
            manifest = build_cache_manifest(cache_dir, cache_key=key)
            manifest_path = root / "cache-manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
            sig, pub = self._sign(root, manifest_path)
            base = ["verify-manifest", str(cache_dir), "--manifest", str(manifest_path), "--expected-key", key]

            # Positive: signed manifest accepted
            ok = self._cli(*base, "--signature", str(sig), "--public-key", str(pub))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertEqual(json.loads(ok.stdout)["status"], "ok")

            # Negative: unsigned manifest (no --signature/--public-key) rejected
            unsigned = self._cli(*base)
            self.assertNotEqual(unsigned.returncode, 0)
            self.assertNotIn('"status": "ok"', unsigned.stdout)

            # Negative: only one of signature / public key rejected
            self.assertNotEqual(self._cli(*base, "--signature", str(sig)).returncode, 0)
            self.assertNotEqual(self._cli(*base, "--public-key", str(pub)).returncode, 0)

            # Negative: missing signature file rejected
            missing = self._cli(*base, "--signature", str(root / "absent.sig"), "--public-key", str(pub))
            self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
            self.assertEqual(json.loads(missing.stdout)["status"], "poisoned")

            # Negative: tampered manifest rejected even with the original signature
            manifest_path.write_text(manifest_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
            tampered = self._cli(*base, "--signature", str(sig), "--public-key", str(pub))
            self.assertEqual(tampered.returncode, 1, tampered.stdout + tampered.stderr)
            self.assertIn("invalid Ed25519 manifest signature", tampered.stdout)

    def test_negative_cli_cannot_skip_cas_digest_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "disk-cache"
            _, cas_file, _ = self._make_valid_cache(cache_dir)
            cas_file.write_bytes(b"POISONED_BYTES")
            self.assertNotIn("check_cas_digests", inspect.signature(verify_disk_cache).parameters)

            plain = self._cli("verify-cache", str(cache_dir))
            self.assertEqual(plain.returncode, 1, plain.stdout + plain.stderr)
            self.assertIn("cas digest mismatch", plain.stdout)

            skipped = self._cli("verify-cache", str(cache_dir), "--skip-cas-digests")
            self.assertEqual(skipped.returncode, 2, skipped.stdout + skipped.stderr)
            self.assertIn("unrecognized arguments: --skip-cas-digests", skipped.stderr)

    def test_negative_trailing_newline_rejected_in_key_inputs_and_names(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = self._make_repo(Path(td))
            base = dict(
                root=root,
                os_id="ubuntu-26.04",
                arch="x86_64",
                abi="glibc-2.40",
                rattle_commit=RATTLE_COMMIT,
                compiler_sha256=COMPILER_SHA,
                bazel_sha256=BAZEL_SHA,
                lock_files=["MODULE.bazel"],
                workflow_files=[".github/workflows/native.yml"],
            )
            compute_cache_key(**base)
            for field, value in (
                ("os_id", "ubuntu-26.04\n"),
                ("arch", "x86_64\n"),
                ("abi", "glibc-2.40\n"),
                ("schema", "v1\n"),
                ("rattle_commit", RATTLE_COMMIT + "\n"),
                ("compiler_sha256", COMPILER_SHA + "\n"),
                ("bazel_sha256", BAZEL_SHA + "\n"),
            ):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    compute_cache_key(**{**base, field: value})

            # Trailing newline in CAS filename / shard name must be rejected by the layout scan
            cache_dir = Path(td) / "disk-cache"
            _, cas_file, digest = self._make_valid_cache(cache_dir)
            self.assertEqual(verify_disk_cache(cache_dir)["status"], "ok")
            cas_file.rename(cas_file.with_name(digest + "\n"))
            r = verify_disk_cache(cache_dir)
            self.assertEqual(r["status"], "poisoned")
            self.assertTrue(any("non-sha256 filename" in v for v in r["violations"]), r["violations"])


if __name__ == "__main__":
    unittest.main()
