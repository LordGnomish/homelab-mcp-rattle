"""Unit tests for deterministic Bazel cache key and fail-closed cache verification."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from bazel_cache_key import compute_cache_key, verify_disk_cache

RATTLE_COMMIT = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
COMPILER_SHA = "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"
BAZEL_SHA = "7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c"


class BazelCacheKeyTests(unittest.TestCase):
    def _make_repo(self, tmp: Path) -> Path:
        (tmp / ".github/workflows").mkdir(parents=True)
        (tmp / ".github/workflows/native.yml").write_text("uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n", encoding="utf-8")
        (tmp / "MODULE.bazel").write_text("module(name='test')\n", encoding="utf-8")
        return tmp

    def test_exact_key_determinism_and_dimension_sensitivity(self) -> None:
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
            again = compute_cache_key(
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
            self.assertEqual(base["key"], again["key"])

            # Mutate compiler SHA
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

            # Mutate lockfile content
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

            # Mutate workflow/action pin
            (root / ".github/workflows/native.yml").write_text("uses: actions/checkout@" + "a" * 40 + "\n", encoding="utf-8")
            diff_wf = compute_cache_key(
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
            self.assertNotEqual(diff_lock["key"], diff_wf["key"])

    def test_fail_closed_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = self._make_repo(Path(td))
            with self.assertRaises(ValueError):
                compute_cache_key(
                    root=root,
                    os_id="ubuntu-26.04",
                    arch="x86_64",
                    abi="glibc-2.40",
                    rattle_commit="not-a-sha",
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
                    lock_files=["../escape"],
                    workflow_files=[".github/workflows/native.yml"],
                )

    def test_verify_disk_cache_miss_ok_and_poisoned(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td) / "disk-cache"
            # Cache miss
            miss = verify_disk_cache(cache_dir)
            self.assertEqual(miss["status"], "miss")

            # Valid CAS + AC
            payload = b"verified rattle proof output"
            digest = hashlib.sha256(payload).hexdigest()
            cas_file = cache_dir / "cas" / digest[:2] / digest
            cas_file.parent.mkdir(parents=True)
            cas_file.write_bytes(payload)

            ac_key = hashlib.sha256(b"action-key").hexdigest()
            ac_file = cache_dir / "ac" / ac_key[:2] / ac_key
            ac_file.parent.mkdir(parents=True)
            ac_file.write_bytes(b"\x0a\x04fake")

            ok = verify_disk_cache(cache_dir)
            self.assertEqual(ok["status"], "ok")
            self.assertEqual(ok["cas_checked"], 1)
            self.assertEqual(ok["ac_checked"], 1)

            # Poisoned CAS blob (digest mismatch)
            cas_file.write_bytes(b"POISONED_PAYLOAD")
            poisoned_cas = verify_disk_cache(cache_dir)
            self.assertEqual(poisoned_cas["status"], "poisoned")
            self.assertTrue(any("cas digest mismatch" in v for v in poisoned_cas["violations"]))

            # Restore CAS, poison AC (empty file)
            cas_file.write_bytes(payload)
            ac_file.write_bytes(b"")
            poisoned_ac = verify_disk_cache(cache_dir)
            self.assertEqual(poisoned_ac["status"], "poisoned")
            self.assertTrue(any("invalid ac entry size" in v for v in poisoned_ac["violations"]))


if __name__ == "__main__":
    unittest.main()
