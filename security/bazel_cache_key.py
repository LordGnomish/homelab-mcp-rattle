"""Deterministic full-hash Bazel cache key, ActionResult protobuf verifier, and manifest/signature checks."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

HEX2_RE = re.compile(r"^[0-9a-f]{2}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]+$")
MAX_AC_ENTRY_BYTES = 16 * 1024 * 1024
MAX_TREE_BYTES = 64 * 1024 * 1024
EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def hash_file_set(root: Path, relpaths: list[str], *, label: str) -> tuple[str, dict[str, str]]:
    require(bool(relpaths), f"at least one {label} is required")
    h = hashlib.sha256()
    per_file: dict[str, str] = {}
    for raw in sorted(relpaths):
        rel = normalized_relpath(raw)
        require(rel not in per_file, f"duplicate {label} path: {rel}")
        target = root / rel
        require(target.exists(), f"missing {label}: {rel}")
        digest = sha256_file(target)
        per_file[rel] = digest
        h.update(f"{rel}\0{digest}\n".encode("utf-8"))
    return h.hexdigest(), per_file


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
) -> dict[str, object]:
    """Compute a full-256-bit cache key with zero hash truncation and fail-closed lockfile checks."""
    require(bool(TOKEN_RE.match(schema)), "invalid schema token")
    require(bool(TOKEN_RE.match(os_id)), "invalid os_id token")
    require(bool(TOKEN_RE.match(arch)), "invalid arch token")
    require(bool(TOKEN_RE.match(abi)), "invalid abi token")
    require(bool(HEX40_RE.match(rattle_commit)), "rattle_commit must be 40-char lowercase hex")
    require(bool(HEX64_RE.match(compiler_sha256)), "compiler_sha256 must be 64-char lowercase hex")
    require(bool(HEX64_RE.match(bazel_sha256)), "bazel_sha256 must be 64-char lowercase hex")

    lock_digest, lock_hashes = hash_file_set(root, lock_files, label="lock file")
    workflow_digest, workflow_hashes = hash_file_set(root, workflow_files, label="workflow file")

    canonical_inputs = {
        "schema": schema,
        "os_id": os_id,
        "arch": arch,
        "abi": abi,
        "rattle_commit": rattle_commit,
        "compiler_sha256": compiler_sha256,
        "bazel_sha256": bazel_sha256,
        "lock_sha256": lock_digest,
        "lock_files": lock_hashes,
        "workflow_sha256": workflow_digest,
        "workflow_files": workflow_hashes,
    }
    canonical_bytes = json.dumps(canonical_inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    full_input_sha256 = sha256_bytes(canonical_bytes)
    key = f"rattle-bazel-{schema}-{os_id}-{arch}-{abi}-{full_input_sha256}"
    require("," not in key and len(key) <= 512, "cache key exceeds bounds")
    return {
        "key": key,
        "key_sha256": full_input_sha256,
        "inputs": canonical_inputs,
    }


# --- Strict Protobuf Wire-Format Decoder for Bazel REAPI v2 ActionResult & Tree ---

def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        require(pos < len(buf), "truncated varint in protobuf")
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7
        require(shift < 70, "varint overflow in protobuf")


def _iter_proto_fields(buf: bytes) -> list[tuple[int, int, object]]:
    fields: list[tuple[int, int, object]] = []
    pos = 0
    n = len(buf)
    while pos < n:
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        require(field_num > 0, "invalid protobuf field number 0")
        if wire_type == 0:  # varint
            val, pos = _read_varint(buf, pos)
            fields.append((field_num, wire_type, val))
        elif wire_type == 1:  # 64-bit
            require(pos + 8 <= n, "truncated 64-bit field")
            fields.append((field_num, wire_type, buf[pos:pos + 8]))
            pos += 8
        elif wire_type == 2:  # length-delimited
            length, pos = _read_varint(buf, pos)
            require(length >= 0 and pos + length <= n, "truncated length-delimited field")
            fields.append((field_num, wire_type, buf[pos:pos + length]))
            pos += length
        elif wire_type == 5:  # 32-bit
            require(pos + 4 <= n, "truncated 32-bit field")
            fields.append((field_num, wire_type, buf[pos:pos + 4]))
            pos += 4
        else:
            raise ValueError(f"unsupported/invalid protobuf wire type: {wire_type}")
    return fields


def _parse_digest(buf: bytes) -> tuple[str, int]:
    digest_hash: str | None = None
    size_bytes: int = 0
    for fnum, wtype, val in _iter_proto_fields(buf):
        if fnum == 1:
            require(wtype == 2 and isinstance(val, bytes), "Digest.hash must be string")
            digest_hash = val.decode("utf-8")
        elif fnum == 2:
            require(wtype == 0 and isinstance(val, int), "Digest.size_bytes must be varint")
            size_bytes = val
    require(digest_hash is not None and bool(HEX64_RE.match(digest_hash)), f"invalid Digest.hash: {digest_hash!r}")
    require(size_bytes >= 0, f"negative Digest.size_bytes: {size_bytes}")
    return digest_hash, size_bytes


def _parse_directory(buf: bytes) -> list[tuple[str, int]]:
    digests: list[tuple[str, int]] = []
    for fnum, wtype, val in _iter_proto_fields(buf):
        if fnum == 1:  # repeated FileNode files
            require(wtype == 2 and isinstance(val, bytes), "Directory.files must be message")
            for fn, wt, v in _iter_proto_fields(val):
                if fn == 2:  # Digest digest
                    require(wt == 2 and isinstance(v, bytes), "FileNode.digest must be message")
                    digests.append(_parse_digest(v))
    return digests


def parse_tree_digests(buf: bytes) -> list[tuple[str, int]]:
    """Parse REAPI v2 Tree message and return all referenced FileNode (hash, size_bytes) digests."""
    digests: list[tuple[str, int]] = []
    for fnum, wtype, val in _iter_proto_fields(buf):
        if fnum in (1, 2):  # root (1) and children (2) Directory messages
            require(wtype == 2 and isinstance(val, bytes), "Tree directory field must be message")
            digests.extend(_parse_directory(val))
    return digests


def parse_action_result(buf: bytes) -> dict[str, object]:
    """Parse REAPI v2 ActionResult protobuf and extract all referenced CAS digests."""
    require(len(buf) > 0, "empty ActionResult protobuf")
    fields = _iter_proto_fields(buf)
    require(bool(fields), "ActionResult contains no fields")

    known_action_result_fields = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}
    cas_digests: list[tuple[str, int]] = []
    tree_digests: list[tuple[str, int]] = []
    recognized = 0

    for fnum, wtype, val in fields:
        require(fnum in known_action_result_fields, f"unexpected ActionResult field number: {fnum}")
        recognized += 1
        if fnum == 2:  # repeated OutputFile output_files
            require(wtype == 2 and isinstance(val, bytes), "ActionResult.output_files must be message")
            for fn, wt, v in _iter_proto_fields(val):
                if fn == 1:
                    require(wt == 2 and isinstance(v, bytes), "OutputFile.path must be string")
                    v.decode("utf-8")
                elif fn == 2:
                    require(wt == 2 and isinstance(v, bytes), "OutputFile.digest must be message")
                    cas_digests.append(_parse_digest(v))
        elif fnum == 3:  # repeated OutputDirectory output_directories
            require(wtype == 2 and isinstance(val, bytes), "ActionResult.output_directories must be message")
            for fn, wt, v in _iter_proto_fields(val):
                if fn == 1:
                    require(wt == 2 and isinstance(v, bytes), "OutputDirectory.path must be string")
                    v.decode("utf-8")
                elif fn == 3:  # tree_digest
                    require(wt == 2 and isinstance(v, bytes), "OutputDirectory.tree_digest must be message")
                    d = _parse_digest(v)
                    cas_digests.append(d)
                    tree_digests.append(d)
                elif fn == 5:  # root_directory_digest
                    require(wt == 2 and isinstance(v, bytes), "OutputDirectory.root_directory_digest must be message")
                    cas_digests.append(_parse_digest(v))
        elif fnum in (6, 8):  # stdout_digest (6), stderr_digest (8)
            require(wtype == 2 and isinstance(val, bytes), f"ActionResult field {fnum} must be Digest message")
            cas_digests.append(_parse_digest(val))
        elif fnum == 4:  # exit_code
            require(wtype == 0 and isinstance(val, int), "ActionResult.exit_code must be varint")
        elif fnum in (5, 7, 9, 10, 11, 12):
            require(wtype == 2 and isinstance(val, bytes), f"ActionResult field {fnum} must be length-delimited")

    require(recognized > 0, "ActionResult has no recognized fields")
    return {
        "cas_digests": cas_digests,
        "tree_digests": tree_digests,
    }


def _scan_sharded_dir(cache_dir: Path, subdir: str, violations: list[str]) -> dict[str, Path]:
    """Strictly validate depth-2 Bazel cache layout: <subdir>/<2-hex>/<64-hex>."""
    root = cache_dir / subdir
    entries: dict[str, Path] = {}
    if not root.exists():
        violations.append(f"broken cache layout: missing required '{subdir}/' directory")
        return entries
    if root.is_symlink() or not root.is_dir():
        violations.append(f"broken cache layout: '{subdir}' is not a real directory")
        return entries

    for shard in sorted(root.iterdir()):
        rel_shard = shard.relative_to(cache_dir).as_posix()
        if shard.is_symlink():
            violations.append(f"symlink in {subdir}: {rel_shard}")
            continue
        if not shard.is_dir():
            violations.append(f"broken cache layout: unexpected non-directory at depth 1: {rel_shard}")
            continue
        if not HEX2_RE.match(shard.name):
            violations.append(f"broken cache layout: invalid shard name: {rel_shard}")
            continue
        for item in sorted(shard.iterdir()):
            rel_item = item.relative_to(cache_dir).as_posix()
            if item.is_symlink():
                violations.append(f"symlink in {subdir}: {rel_item}")
                continue
            if item.is_dir():
                violations.append(f"broken cache layout: unexpected nested directory: {rel_item}")
                continue
            if not item.is_file():
                violations.append(f"non-regular file in {subdir}: {rel_item}")
                continue
            if not HEX64_RE.match(item.name):
                violations.append(f"non-sha256 filename in {subdir}: {rel_item}")
                continue
            if item.name[:2] != shard.name:
                violations.append(f"misplaced shard entry: {rel_item}")
                continue
            entries[item.name] = item
    return entries


def verify_disk_cache(
    cache_dir: Path,
    *,
    check_cas_digests: bool = True,
    require_non_empty: bool = True,
) -> dict[str, object]:
    """Fail-closed layout, ActionResult protobuf, AC-to-CAS binding, and CAS digest verifier."""
    if not cache_dir.exists():
        return {
            "status": "miss",
            "cas_checked": 0,
            "ac_checked": 0,
            "ac_cas_refs_checked": 0,
            "violations": [],
        }
    if cache_dir.is_symlink() or not cache_dir.is_dir():
        return {
            "status": "poisoned",
            "cas_checked": 0,
            "ac_checked": 0,
            "ac_cas_refs_checked": 0,
            "violations": ["cache_dir must be a real directory"],
        }

    violations: list[str] = []
    for child in sorted(cache_dir.iterdir()):
        if child.is_symlink():
            violations.append(f"symlink in cache root: {child.name}")
        elif child.name not in {"ac", "cas", "gc", "tmp"}:
            violations.append(f"unexpected top-level cache entry: {child.name}")
        elif child.name in {"gc", "tmp"} and not child.is_dir():
            violations.append(f"broken cache layout: '{child.name}' is not a directory")

    cas_entries = _scan_sharded_dir(cache_dir, "cas", violations)
    ac_entries = _scan_sharded_dir(cache_dir, "ac", violations)

    if require_non_empty and (not ac_entries or not cas_entries):
        violations.append(
            f"broken cache layout: populated cache requires non-empty ac ({len(ac_entries)}) and cas ({len(cas_entries)})"
        )

    # Verify CAS blobs (size map + optional SHA-256 verification)
    cas_sizes: dict[str, int] = {}
    cas_verified_hashes: set[str] = set()
    for digest_hex, cas_path in cas_entries.items():
        cas_sizes[digest_hex] = cas_path.stat().st_size
        if check_cas_digests:
            actual = sha256_file(cas_path)
            if actual != digest_hex:
                violations.append(
                    f"cas digest mismatch: cas/{digest_hex[:2]}/{digest_hex} expected={digest_hex} actual={actual}"
                )
            else:
                cas_verified_hashes.add(digest_hex)

    # Parse every AC entry as REAPI v2 ActionResult protobuf and verify AC-to-CAS bindings
    ac_cas_refs_checked = 0
    for ac_hex, ac_path in ac_entries.items():
        size = ac_path.stat().st_size
        if size == 0 or size > MAX_AC_ENTRY_BYTES:
            violations.append(f"invalid ac entry size ({size}): ac/{ac_hex[:2]}/{ac_hex}")
            continue
        raw = ac_path.read_bytes()
        try:
            parsed = parse_action_result(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            violations.append(f"invalid ActionResult protobuf in ac/{ac_hex[:2]}/{ac_hex}: {exc}")
            continue

        all_refs: list[tuple[str, int]] = list(parsed["cas_digests"])  # type: ignore[arg-type]
        tree_refs: list[tuple[str, int]] = list(parsed["tree_digests"])  # type: ignore[arg-type]

        # Expand Tree protos stored in CAS to verify every OutputDirectory file blob
        for tree_hash, tree_size in tree_refs:
            tree_path = cas_entries.get(tree_hash)
            if tree_path is None:
                violations.append(f"ac/{ac_hex[:2]}/{ac_hex} references missing Tree CAS blob: {tree_hash}")
                continue
            if tree_path.stat().st_size != tree_size or tree_size > MAX_TREE_BYTES:
                violations.append(f"ac/{ac_hex[:2]}/{ac_hex} Tree CAS size mismatch: {tree_hash}")
                continue
            try:
                all_refs.extend(parse_tree_digests(tree_path.read_bytes()))
            except (ValueError, UnicodeDecodeError) as exc:
                violations.append(f"invalid Tree protobuf in cas/{tree_hash[:2]}/{tree_hash}: {exc}")

        for ref_hash, ref_size in all_refs:
            ac_cas_refs_checked += 1
            if ref_size == 0 and ref_hash == EMPTY_SHA256:
                continue
            if ref_hash not in cas_entries:
                violations.append(f"ac/{ac_hex[:2]}/{ac_hex} references missing CAS blob: {ref_hash}")
                continue
            actual_size = cas_sizes[ref_hash]
            if actual_size != ref_size:
                violations.append(
                    f"ac/{ac_hex[:2]}/{ac_hex} CAS size mismatch for {ref_hash}: expected={ref_size} actual={actual_size}"
                )
            elif not check_cas_digests:
                # Always verify SHA-256 of referenced CAS blobs even if full scan skipped
                actual_hash = sha256_file(cas_entries[ref_hash])
                if actual_hash != ref_hash:
                    violations.append(
                        f"ac/{ac_hex[:2]}/{ac_hex} referenced CAS digest mismatch: {ref_hash} actual={actual_hash}"
                    )

    return {
        "status": "ok" if not violations else "poisoned",
        "cas_checked": len(cas_entries),
        "ac_checked": len(ac_entries),
        "ac_cas_refs_checked": ac_cas_refs_checked,
        "violations": violations,
    }


def build_cache_manifest(cache_dir: Path, *, cache_key: str) -> dict[str, object]:
    """Build a deterministic manifest binding cache_key to exact AC and CAS inventories."""
    report = verify_disk_cache(cache_dir, check_cas_digests=True, require_non_empty=True)
    require(report["status"] == "ok", f"cannot build manifest for invalid cache: {report['violations'][:3]}")
    ac_map: dict[str, str] = {}
    for p in sorted((cache_dir / "ac").rglob("*")):
        if p.is_file():
            ac_map[p.name] = sha256_file(p)
    cas_map: dict[str, int] = {}
    for p in sorted((cache_dir / "cas").rglob("*")):
        if p.is_file():
            cas_map[p.name] = p.stat().st_size
    body = {
        "schema": 1,
        "cache_key": cache_key,
        "ac_entries": ac_map,
        "cas_entries": cas_map,
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        **body,
        "manifest_sha256": sha256_bytes(canonical),
    }


def verify_cache_manifest(cache_dir: Path, manifest: dict[str, object], *, expected_key: str) -> dict[str, object]:
    """Verify cache directory matches a trusted manifest 1:1 and passes full protobuf/CAS verification."""
    violations: list[str] = []
    if manifest.get("schema") != 1:
        violations.append("unsupported manifest schema")
    if manifest.get("cache_key") != expected_key:
        violations.append("manifest cache_key does not match expected key")

    body = {
        "schema": manifest.get("schema"),
        "cache_key": manifest.get("cache_key"),
        "ac_entries": manifest.get("ac_entries"),
        "cas_entries": manifest.get("cas_entries"),
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if manifest.get("manifest_sha256") != sha256_bytes(canonical):
        violations.append("manifest_sha256 self-digest mismatch")

    disk_report = verify_disk_cache(cache_dir, check_cas_digests=True, require_non_empty=True)
    if disk_report["status"] != "ok":
        violations.extend(disk_report["violations"])  # type: ignore[arg-type]
    else:
        expected_ac = manifest.get("ac_entries")
        expected_cas = manifest.get("cas_entries")
        if not isinstance(expected_ac, dict) or not isinstance(expected_cas, dict):
            violations.append("manifest ac_entries/cas_entries must be objects")
        else:
            actual_ac = {
                p.name: sha256_file(p)
                for p in sorted((cache_dir / "ac").rglob("*"))
                if p.is_file()
            }
            actual_cas = {
                p.name: p.stat().st_size
                for p in sorted((cache_dir / "cas").rglob("*"))
                if p.is_file()
            }
            if actual_ac != expected_ac:
                violations.append("on-disk AC entries do not match trusted manifest")
            if actual_cas != expected_cas:
                violations.append("on-disk CAS entries do not match trusted manifest")

    return {
        "status": "ok" if not violations else "poisoned",
        "violations": violations,
    }


def verify_ed25519_signature(manifest_path: Path, signature_path: Path, public_key_path: Path) -> bool:
    """Verify a detached Ed25519 signature over manifest_path using OpenSSL (no shell=True)."""
    for p in (manifest_path, signature_path, public_key_path):
        require(p.exists() and not p.is_symlink() and p.is_file(), f"missing required file: {p}")
    proc = subprocess.run(
        [
            "openssl",
            "pkeyutl",
            "-verify",
            "-pubin",
            "-inkey",
            str(public_key_path),
            "-rawin",
            "-in",
            str(manifest_path),
            "-sigfile",
            str(signature_path),
        ],
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0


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

    p_bm = sub.add_parser("build-manifest")
    p_bm.add_argument("cache_dir", type=Path)
    p_bm.add_argument("--cache-key", required=True)
    p_bm.add_argument("--output", type=Path, required=True)

    p_vm = sub.add_parser("verify-manifest")
    p_vm.add_argument("cache_dir", type=Path)
    p_vm.add_argument("--manifest", type=Path, required=True)
    p_vm.add_argument("--expected-key", required=True)
    p_vm.add_argument("--signature", type=Path)
    p_vm.add_argument("--public-key", type=Path)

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

    if args.cmd == "verify-cache":
        report = verify_disk_cache(args.cache_dir, check_cas_digests=not args.skip_cas_digests)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"] in {"ok", "miss"} else 1

    if args.cmd == "build-manifest":
        manifest = build_cache_manifest(args.cache_dir, cache_key=args.cache_key)
        args.output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"manifest_sha256": manifest["manifest_sha256"], "ac": len(manifest["ac_entries"]), "cas": len(manifest["cas_entries"])}))
        return 0

    if args.signature or args.public_key:
        if not (args.signature and args.public_key):
            print(json.dumps({"status": "poisoned", "violations": ["both --signature and --public-key are required"]}))
            return 1
        if not verify_ed25519_signature(args.manifest, args.signature, args.public_key):
            print(json.dumps({"status": "poisoned", "violations": ["invalid Ed25519 manifest signature"]}))
            return 1

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    report = verify_cache_manifest(args.cache_dir, manifest, expected_key=args.expected_key)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
