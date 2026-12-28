"""Extract only the independently byte-matched public Rattle compiler."""
import hashlib
import os
import pathlib
import sys
import tarfile
import tempfile

ARCHIVE_SIZE = 105440186
ARCHIVE_SHA = "a6bd5c569f2d0d807fcdf1638fa00a08abf07a3fa051013fc587f759c2a55da7"
MEMBER = "rattle-0.2.0-linux-x86_64/rattle/build/rattle"
COMPILER_SIZE = 111869920
COMPILER_SHA = "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0"

def digest(file):
    h = hashlib.sha256()
    for block in iter(lambda: file.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()

def extract(archive, output, archive_size, archive_sha, member, compiler_size, compiler_sha):
    archive = pathlib.Path(archive)
    output = pathlib.Path(output)
    if output.exists() or output.is_symlink() or not output.parent.is_dir():
        raise ValueError("destination unavailable")
    if output.parent.is_symlink():
        raise ValueError("destination parent is symlink")
    fd = os.open(archive, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as source:
        if os.fstat(source.fileno()).st_size != archive_size or digest(source) != archive_sha:
            raise ValueError("archive identity")
        source.seek(0)
        found = False
        count = total = 0
        # The file descriptor is checked once and used for parsing; no symlink extraction.
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as dest:
            tmp = pathlib.Path(dest.name)
            try:
                with tarfile.open(fileobj=source, mode="r|gz") as tar:
                    for m in tar:
                        count += 1
                        total += m.size
                        if count > 45000 or not 0 <= m.size or total > 450_000_000:
                            raise ValueError("archive bound")
                        if m.name != member:
                            continue
                        if found or not m.isfile() or m.size != compiler_size:
                            raise ValueError("compiler member identity")
                        found = True
                        file = tar.extractfile(m)
                        if file is None:
                            raise ValueError("compiler content absent")
                        h = hashlib.sha256()
                        size = 0
                        for block in iter(lambda: file.read(1024 * 1024), b""):
                            size += len(block)
                            if size > compiler_size:
                                raise ValueError("compiler size")
                            h.update(block)
                            dest.write(block)
                        if size != compiler_size or h.hexdigest() != compiler_sha:
                            raise ValueError("compiler digest")
                if not found:
                    raise ValueError("compiler member missing")
                dest.flush()
                os.fsync(dest.fileno())
                os.fchmod(dest.fileno(), 0o500)
                # Atomic publish without replacing an existing entry.
                os.link(tmp, output, follow_symlinks=False)
            finally:
                tmp.unlink()

if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: extract_compiler.py ARCHIVE OUTPUT")
    extract(sys.argv[1], sys.argv[2], ARCHIVE_SIZE, ARCHIVE_SHA, MEMBER,
            COMPILER_SIZE, COMPILER_SHA)
    print("verified independent compiler SHA-256:", COMPILER_SHA)
