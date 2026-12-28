"""Deterministic exact-input Bazel cache key and fail-closed disk-cache verifier."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]+$")
MAX_AC_ENTRY_BYTES = 16 * 1024 * 1024


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha256_file(path: Path) -> str:
    require(not path.is_symlink(), f"refusing symlink: {path}")
    require(path.is_file(), f"expected regular file: {path}")
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def normalized_relpath(raw: str) -> str:
    p = PurePosixPath(raw)
    require(
        bool(raw)
        and raw != "."
        and not p.is_absolute()
        and ".." not in p.parts
        and raw == p.as_posix()
        and "\\" not in raw,
        f"invalid relative path: {raw}",
    )
    return raw


def hash_file_set(root: Path, relpaths: list[str]) -> str:
    h = hashlib.sha256()
    if not relpaths:
        h.update(b"empty\n")
        return h.hexdigest()
    seen: set[str] = set()
    for raw in sorted(relpaths):
        rel = normalized_relpath(raw)
        require(rel not in seen, f"duplicate path: {rel}")
        seen.add(rel)
        target = root / rel
        digest = sha256_file(target)
        h.update(f"{rel}\0{digest}\n".encode("utf-8"))
    return h.hexdigest()


def compute_cache_key(
    *,
    root: Path,
    os_id: str,
    arch: str,
    abi: str,
    rattle_commit: str,
    compiler_sha256: str,
    bazel_sha256: str,
    lock_files: list[str],
    workflow_files: list[str],
    schema: str = "v1",
) -> dict[str, str]:
    require(bool(TOKEN_RE.match(schema)), "invalid schema token")
    require(bool(TOKEN_RE.match(os_id)), "invalid os_id token")
    require(bool(TOKEN_RE.match(arch)), "invalid arch token")
    require(bool(TOKEN_RE.match(abi)), "invalid abi token")
    require(bool(HEX40_RE.match(rattle_commit)), "rattle_commit must be 40-char lowercase hex")
    require(bool(HEX64_RE.match(compiler_sha256)), "compiler_sha256 must be 64-char lowercase hex")
    require(bool(HEX64_RE.match(bazel_sha256)), "bazel_sha256 must be 64-char lowercase hex")
    require(bool(workflow_files), "at least one workflow file is required")

    lock_digest = hash_file_set(root, lock_files)
    workflow_digest = hash_file_set(root, workflow_files)
    key = (
        f"rattle-bazel-{schema}"
        f"-{os_id}-{arch}-{abi}"
        f"-r{rattle_commit[:12]}"
        f"-c{compiler_sha256[:16]}"
        f"-b{bazel_sha256[:16]}"
        f"-l{lock_digest[:16]}"
        f"-w{workflow_digest[:16]}"
    )
    require("," not in key and len(key) <= 256, "cache key exceeds bounds")
    return {
        "key": key,
        "schema": schema,
        "os_id": os_id,
        "arch": arch,
        "abi": abi,
        "rattle_commit": rattle_commit,
        "compiler_sha256": compiler_sha256,
        "bazel_sha256": bazel_sha256,
        "lock_sha256": lock_digest,
        "workflow_sha256": workflow_digest,
    }


def verify_disk_cache(cache_dir: Path, *, check_cas_digests: bool = True) -> dict[str, object]:
    """Fail-closed integrity check for a restored Bazel --disk_cache directory."""
    if not cache_dir.exists():
        return {
            "status": "miss",
            "cas_checked": 0,
            "ac_checked": 0,
            "violations": [],
        }
    require(not cache_dir.is_symlink() and cache_dir.is_dir(), "cache_dir must be a real directory")

    violations: list[str] = []
    cas_checked = 0
    ac_checked = 0

    for child in sorted(cache_dir.iterdir()):
        if child.is_symlink():
            violations.append(f"symlink in cache root: {child.name}")
        elif child.name not in {"ac", "cas", "gc"}:
            violations.append(f"unexpected top-level cache entry: {child.name}")

    cas_root = cache_dir / "cas"
    if cas_root.exists():
        for entry in sorted(cas_root.rglob("*")):
            if entry.is_symlink():
                violations.append(f"symlink in cas: {entry.relative_to(cache_dir)}")
                continue
            if entry.is_dir():
                continue
            if not entry.is_file():
                violations.append(f"non-regular file in cas: {entry.relative_to(cache_dir)}")
                continue
            expected = entry.name
            if not HEX64_RE.match(expected):
                violations.append(f"non-sha256 cas filename: {entry.relative_to(cache_dir)}")
                continue
            if entry.parent.name != expected[:2]:
                violations.append(f"misplaced cas shard: {entry.relative_to(cache_dir)}")
                continue
            cas_checked += 1
            if check_cas_digests:
                actual = sha256_file(entry)
                if actual != expected:
                    violations.append(
                        f"cas digest mismatch: {entry.relative_to(cache_dir)} expected={expected} actual={actual}"
                    )

    ac_root = cache_dir / "ac"
    if ac_root.exists():
        for entry in sorted(ac_root.rglob("*")):
            if entry.is_symlink():
                violations.append(f"symlink in ac: {entry.relative_to(cache_dir)}")
                continue
            if entry.is_dir():
                continue
            if not entry.is_file():
                violations.append(f"non-regular file in ac: {entry.relative_to(cache_dir)}")
                continue
            if not HEX64_RE.match(entry.name):
                violations.append(f"non-sha256 ac filename: {entry.relative_to(cache_dir)}")
                continue
            size = entry.stat().st_size
            if size == 0 or size > MAX_AC_ENTRY_BYTES:
                violations.append(f"invalid ac entry size ({size}): {entry.relative_to(cache_dir)}")
                continue
            ac_checked += 1

    return {
        "status": "ok" if not violations else "poisoned",
        "cas_checked": cas_checked,
        "ac_checked": ac_checked,
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_key = sub.add_parser("compute-key")
    p_key.add_argument("--root", type=Path, default=Path("."))
    p_key.add_argument("--os-id", required=True)
    p_key.add_argument("--arch", required=True)
    p_key.add_argument("--abi", required=True)
    p_key.add_argument("--rattle-commit", required=True)
    p_key.add_argument("--compiler-sha256", required=True)
    p_key.add_argument("--bazel-sha256", required=True)
    p_key.add_argument("--lock-file", action="append", default=[])
    p_key.add_argument("--workflow-file", action="append", default=[])
    p_key.add_argument("--schema", default="v1")

    p_ver = sub.add_parser("verify-cache")
    p_ver.add_argument("cache_dir", type=Path)
    p_ver.add_argument("--skip-cas-digests", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "compute-key":
        result = compute_cache_key(
            root=args.root,
            os_id=args.os_id,
            arch=args.arch,
            abi=args.abi,
            rattle_commit=args.rattle_commit,
            compiler_sha256=args.compiler_sha256,
            bazel_sha256=args.bazel_sha256,
            lock_files=args.lock_file,
            workflow_files=args.workflow_file,
            schema=args.schema,
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    report = verify_disk_cache(args.cache_dir, check_cas_digests=not args.skip_cas_digests)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] in {"ok", "miss"} else 1


if __name__ == "__main__":
    sys.exit(main())
