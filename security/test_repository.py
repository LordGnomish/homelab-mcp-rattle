import tempfile
import unittest
from pathlib import Path
from check_repository import inventory, digest

class RepositoryBoundary(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.policy={'reviewed_manifests': {}, 'native_sources_reviewed': False, 'compiler_reference': {'status':'reference only'}}
    def tearDown(self): self.tmp.cleanup()
    def put(self, name, data=b'example'):
        p=self.root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
        return ('100644',name)
    def report(self, *rows): return inventory(self.root,list(rows),self.policy)
    def test_requirements_lock_is_python_candidate_not_coverage(self):
        r=self.report(self.put('research/modern-metric-fixture/requirements.lock'))
        self.assertEqual(r['manifest_ecosystems'],{'python':['research/modern-metric-fixture/requirements.lock']})
        self.assertTrue(r['violations'])
        self.assertFalse(r['runtime_sbom'])
    def test_docs_only(self):
        r=self.report(self.put('README.md'))
        self.assertEqual(r['violations'],[]); self.assertFalse(r['compiler_executed'])
    def test_manifest_review(self):
        row=self.put('package.blood')
        self.assertTrue(self.report(row)['violations'])
        self.policy['reviewed_manifests']={'package.blood':digest(b'example')}
        self.assertFalse(self.report(row)['violations'])
        (self.root/'package.blood').write_bytes(b'changed')
        self.assertTrue(self.report(row)['violations'])
    def test_native_source_fails_review(self):
        self.assertTrue(self.report(self.put('src/main.rs'))['violations'])
        self.assertTrue(self.report(self.put('src/main.blood'))['violations'])
    def test_build_configuration_is_manifest(self):
        self.assertTrue(self.report(self.put('research/BUILD.bazel'))['violations'])
    def test_binary_or_secret_path_rejected(self):
        self.assertTrue(self.report(self.put('test.pem'))['violations'])
        self.assertTrue(self.report(self.put('data.txt',b'\0'))['violations'])
        self.assertTrue(self.report(self.put('bad.txt',b'\xff'))['violations'])
    def test_symlink_and_submodule_rejected(self):
        self.put('README.md'); (self.root/'alias').symlink_to(self.root/'README.md')
        self.assertTrue(self.report(('100644','alias'))['violations'])
        self.assertTrue(self.report(('160000','submodule'))['violations'])
    def test_untrusted_path_rejected(self):
        self.assertTrue(self.report(('100644','../outside'))['violations'])
        self.assertTrue(self.report(('100644','bad\nname'))['violations'])
    def test_expanded_manifest_inventory_and_scanner_config_guard(self):
        rows=[self.put('go.work'),self.put('pom.xml'),self.put('nested/requirements-prod.txt'),self.put('package.blood'),self.put('WORKSPACE'),self.put('demo.csproj')]
        r=self.report(*rows)
        self.assertEqual(set(r['manifest_ecosystems']),{'go','jvm','python','blood','bazel','dotnet'})
        self.assertTrue(r['violations'])
        for name in ['.grype.yaml','nested/.grype/config.yaml','.syft.yml','.semgrepignore','.gitleaks.toml']:
            self.assertTrue(self.report(self.put(name))['violations'])
    def test_explicit_python_and_unsupported_source_scope(self):
        r=self.report(self.put('security/check.py'),self.put('native/adapter.c'),self.put('src/main.blood'))
        self.assertEqual(r['python_sast_targets'],['security/check.py'])
        self.assertEqual(r['unsupported_code_paths'],['native/adapter.c','src/main.blood'])
    def test_missing_tracked_file_rejected(self):
        self.assertTrue(self.report(('100644','missing'))['violations'])

    def test_rattle_rt_in_both_source_scopes(self):
        r=self.report(self.put('src/main.rt'))
        self.assertIn('src/main.rt',r['native_sources'])
        self.assertIn('src/main.rt',r['unsupported_code_paths'])
        self.assertTrue(r['violations'])
    def test_exact_native_source_digest(self):
        row=self.put('src/main.rt')
        self.policy['reviewed_native_source_sha256']={'src/main.rt':digest(b'example')}
        self.assertFalse(self.report(row)['violations'])
        (self.root/'src/main.rt').write_bytes(b'changed')
        self.assertTrue(self.report(row)['violations'])
    def test_native_scope_rename_and_remove(self):
        self.policy['reviewed_native_source_sha256']={'src/main.rt':digest(b'example')}
        self.assertTrue(self.report(self.put('src/renamed.rt'))['violations'])
        self.assertTrue(self.report(self.put('README.md'))['violations'])
    def test_blanket_flag_rejected(self):
        self.policy['native_sources_reviewed']=True
        self.assertTrue(self.report(self.put('src/main.rt'))['violations'])
    def test_exact_executable_content_and_mode(self):
        self.put('scripts/run.sh')
        row=('100755','scripts/run.sh')
        self.assertTrue(self.report(row)['violations'])
        self.policy['reviewed_executable_sha256']={'scripts/run.sh':digest(b'example')}
        self.assertFalse(self.report(row)['violations'])
        self.assertTrue(self.report(('100644','scripts/run.sh'))['violations'])
        (self.root/'scripts/run.sh').write_bytes(b'changed')
        self.assertTrue(self.report(row)['violations'])
    def test_admission_cannot_override_hard_ban(self):
        self.policy['reviewed_executable_sha256']={'bad.pem':digest(b'example')}
        self.put('bad.pem')
        self.assertTrue(self.report(('100755','bad.pem'))['violations'])

if __name__=='__main__': unittest.main()
