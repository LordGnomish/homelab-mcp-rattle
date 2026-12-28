"""Fail-closed source inventory, not native compiler, SCA or SAST execution."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys

# This gate requires separate review before the README-only main gains native code
# or a new dependency manifest. It is intentionally not an automatic allow-list.
MANIFEST_NAMES = frozenset({
    'package.blood', 'package.lock', 'workspace.blood', 'MODULE.bazel', 'MODULE.bazel.lock',
    'WORKSPACE', 'WORKSPACE.bazel', 'BUILD', 'BUILD.bazel', '.bazelversion',
    'Cargo.toml', 'Cargo.lock', 'go.mod', 'go.sum', 'package.json', 'package-lock.json',
    'yarn.lock', 'pnpm-lock.yaml', 'pyproject.toml', 'Pipfile', 'Pipfile.lock',
    'uv.lock', 'poetry.lock', 'setup.py', 'setup.cfg', 'Dockerfile', 'Containerfile',
    'requirements.txt', 'requirements-dev.txt',
})
# Explicitly recognized paths are inventory candidates, not proof of scanner coverage.
ECOSYSTEM_MANIFESTS = {
    'blood': {'package.blood', 'package.lock', 'workspace.blood'},
    'bazel': {'MODULE.bazel', 'MODULE.bazel.lock', 'WORKSPACE', 'WORKSPACE.bazel', 'BUILD', 'BUILD.bazel', '.bazelversion', '.bazelrc'},
    'cargo': {'Cargo.toml', 'Cargo.lock'},
    'go': {'go.mod', 'go.sum', 'go.work', 'go.work.sum'},
    'npm': {'package.json', 'package-lock.json', 'npm-shrinkwrap.json', 'yarn.lock', 'pnpm-lock.yaml', 'bun.lock', 'bun.lockb'},
    'python': {'pyproject.toml', 'Pipfile', 'Pipfile.lock', 'uv.lock', 'poetry.lock', 'setup.py', 'setup.cfg', 'requirements.txt', 'requirements-dev.txt', 'requirements.lock', 'constraints.txt'},
    'container': {'Dockerfile', 'Containerfile', 'docker-compose.yml', 'compose.yaml', 'compose.yml'},
    'jvm': {'pom.xml', 'build.gradle', 'build.gradle.kts', 'settings.gradle', 'settings.gradle.kts', 'gradle.lockfile', 'libs.versions.toml'},
    'dotnet': {'packages.config', 'packages.lock.json', 'Directory.Packages.props', 'NuGet.Config'},
    'ruby': {'Gemfile', 'Gemfile.lock', 'gems.rb', 'gems.locked'},
    'php': {'composer.json', 'composer.lock'},
    'swift': {'Package.swift', 'Package.resolved'},
    'other': {'CPANfile', 'cpanfile', 'mix.exs', 'mix.lock', 'pubspec.yaml', 'pubspec.lock', 'flake.nix', 'flake.lock', 'conanfile.txt', 'conanfile.py', 'vcpkg.json', 'CMakeLists.txt', 'Makefile'},
}
SCANNER_CONFIG_FILES = {'.gitleaks.toml', '.gitleaksignore', '.semgrepignore', '.grype.yaml', '.grype.yml', '.syft.yaml', '.syft.yml'}
def manifest_ecosystem(p: PurePosixPath) -> str | None:
    for ecosystem, names in ECOSYSTEM_MANIFESTS.items():
        if p.name in names:
            return ecosystem
    if p.suffix == '.bzl':
        return 'bazel'
    if (p.name.startswith(('requirements-', 'constraints-')) and p.suffix == '.txt'):
        return 'python'
    if p.suffix in {'.csproj', '.fsproj', '.vbproj'}:
        return 'dotnet'
    if p.name.startswith(('Dockerfile.', 'Containerfile.')):
        return 'container'
    if p.name in MANIFEST_NAMES or p.name.endswith('.lock'):
        return 'unknown'
    return None

NATIVE_SUFFIXES = frozenset({'.rs', '.blood', '.rattle', '.rt'})
FORBIDDEN_SUFFIXES = frozenset({'.key', '.pem', '.p12', '.pfx', '.jks', '.keystore', '.gguf', '.safetensors', '.db', '.sqlite', '.sqlite3', '.glb', '.zip', '.gz', '.exe', '.dll', '.so', '.dylib'})


def digest(s: bytes) -> str:
    return hashlib.sha256(s).hexdigest()


def inventory(root: Path, tracked: list[tuple[str, str]], policy: dict) -> dict:
    """Inventory only names/hashes, not file contents, and never follow a symlink."""
    manifest_hashes: dict[str, str] = {}
    native_sources: list[str] = []
    ecosystem_paths: dict[str, list[str]] = {}
    python_sources: list[str] = []
    unsupported_code: list[str] = []
    identified: dict[str, str] = {}
    executable_hashes: dict[str, str] = {}
    violations: list[str] = []
    for mode, name in sorted(tracked):
        p = PurePosixPath(name)
        if p.is_absolute() or '..' in p.parts or not name or any(ord(c) < 32 for c in name):
            violations.append('unsafe tracked path')
            continue
        if mode not in {'100644', '100755'}:
            violations.append(f'non-regular tracked path: {name}')
            continue
        f = root / p
        if f.is_symlink() or not f.is_file() or not f.resolve().is_relative_to(root.resolve()):
            violations.append(f'not a regular in-tree file: {name}')
            continue
        if p.suffix.lower() in FORBIDDEN_SUFFIXES or p.name.lower() in {'.env', 'id_rsa', 'id_ed25519', 'credentials.json'}:
            violations.append(f'forbidden binary/credential-like path: {name}')
            continue
        if p.name in SCANNER_CONFIG_FILES or any(x in ('.grype','.syft') for x in p.parts):
            violations.append(f'unreviewed scanner config path: {name}')
        content = f.read_bytes()
        if b'\x00' in content or len(content) > 2_000_000:
            violations.append(f'non-text or oversized tracked file: {name}')
            continue
        try:
            content.decode('utf-8', errors='strict')
        except UnicodeDecodeError:
            violations.append(f'non-UTF8 tracked file: {name}')
            continue
        identified[name] = digest(content)
        if mode == '100755':
            executable_hashes[name] = identified[name]
        ecosystem = manifest_ecosystem(p)
        if ecosystem is not None:
            manifest_hashes[name] = identified[name]
            ecosystem_paths.setdefault(ecosystem, []).append(name)
        if p.suffix.lower() == '.py':
            python_sources.append(name)
        elif p.suffix.lower() in {'.rs','.rattle','.rt','.blood','.c','.h','.cpp','.hpp','.cc','.sh','.bash','.js','.ts','.tsx','.jsx','.go','.java','.kt','.swift','.rb','.php','.cs','.ps1','.lua','.pl','.bzl'} and name not in manifest_hashes:
            unsupported_code.append(name)
        if p.suffix.lower() in NATIVE_SUFFIXES and name not in manifest_hashes:
            native_sources.append(name)
    if manifest_hashes != policy['reviewed_manifests']:
        violations.append('dependency/build manifest inventory changed: review hashes and native dependency/toolchain scope before updating policy')
    # Keep the old blanket flag permanently disabled; exact path+content maps
    # are supplied only after independent scope review, not inferred from this run.
    if policy.get('native_sources_reviewed') is not False:
        violations.append('blanket native source admission forbidden')
    native_hashes = {name: identified[name] for name in native_sources}
    if native_hashes != policy.get('reviewed_native_source_sha256', {}):
        violations.append('native source hash inventory changed: exact independent review required')
    if executable_hashes != policy.get('reviewed_executable_sha256', {}):
        violations.append('executable file hash inventory changed: exact independent review required')
    return {
        'schema': 2,
        'tracked_files': identified,
        'manifest_sha256': manifest_hashes,
        'manifest_ecosystems': ecosystem_paths,
        'python_sast_targets': python_sources,
        'unsupported_code_paths': unsupported_code,
        'native_sources': native_sources,
        'native_source_sha256': native_hashes,
        'executable_sha256': executable_hashes,
        'compiler_declared_reference_only': policy['compiler_reference'],
        'compiler_executed': False,
        'native_proof_executed': False,
        'native_lint_executed': False,
        'runtime_sbom': False,
        'live_dast': False,
        'dependency_inventory_status': 'no recognized tracked manifest' if not manifest_hashes else 'reviewed manifest hashes only; vulnerability coverage not implied',
        'violations': violations,
    }


def tracked_paths(root: Path) -> list[tuple[str, str]]:
    result = subprocess.run(['git', 'ls-files', '--stage', '-z'], cwd=root, check=True, stdout=subprocess.PIPE)
    tracked=[]
    for record in result.stdout.split(b'\x00'):
        if not record:
            continue
        meta, name=record.split(b'\t', 1)
        mode, _, stage=meta.decode('ascii').split(' ')
        if stage != '0':
            raise ValueError('unmerged tracked path')
        tracked.append((mode, name.decode('utf-8', errors='strict')))
    return tracked


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    policy=json.loads((root/'security/policy.json').read_text(encoding='utf-8'))
    report=inventory(root, tracked_paths(root), policy)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    for violation in report['violations']:
        print(violation, file=sys.stderr)
    print(f"Tracked text files={len(report['tracked_files'])}; manifests={len(report['manifest_sha256'])}; native sources={len(report['native_sources'])}; violations={len(report['violations'])}")
    return 1 if report['violations'] else 0

if __name__ == '__main__':
    raise SystemExit(main())
