import unittest
from check_coverage import source_sca,source_sast
def inventory(manifests=None,ecosystems=None,targets=None,unsupported=None):
 return {'schema':2,'manifest_sha256':manifests or {},'manifest_ecosystems':ecosystems or {},'python_sast_targets':targets or [],'unsupported_code_paths':unsupported or []}
def sbom(*components):
 return {'bomFormat':'CycloneDX','specVersion':'1.6','components':list(components)}
def scan(*paths):
 return {'version':'1.190.0','errors':[],'results':[],'paths':{'scanned':list(paths)}}
class Coverage(unittest.TestCase):
 def test_docs_only_not_applicable(self):
  self.assertEqual(source_sca(inventory(),sbom())['sca_status'],'not_applicable_no_inventoried_components')
  self.assertEqual(source_sast(inventory(),None)['python_sast'],'not_applicable_no_python_targets')
 def test_unrelated_component_cannot_prove_native_or_supported_manifest_coverage(self):
  i=inventory({'package.blood':'a','Cargo.toml':'b'},{'blood':['package.blood'],'cargo':['Cargo.toml']})
  x=source_sca(i,sbom({'type':'library','name':'unrelated npm'}))
  self.assertEqual(x['sca_status'],'hold_unverified_manifest_coverage')
  self.assertEqual(x['manifest_coverage']['blood']['coverage'],'not_verified')
  self.assertEqual(x['manifest_coverage']['cargo']['coverage'],'not_verified')
  self.assertFalse(x['native_manifest_coverage_proven'])
  self.assertEqual(source_sca(i,sbom())['sca_status'],'hold_unverified_manifest_coverage')
 def test_components_without_manifests_require_scan(self):
  self.assertEqual(source_sca(inventory(),sbom({'type':'library','name':'fixture'}))['sca_status'],'scan_required')
 def test_missing_duplicate_manifest_scope_rejected(self):
  for i in [inventory({'Cargo.toml':'b'},{}),inventory({'Cargo.toml':'b'},{'cargo':['Cargo.toml'],'other':['Cargo.toml']})]:
   with self.assertRaises(ValueError):source_sca(i,sbom())
 def test_python_scope_and_native_not_verified(self):
  i=inventory(targets=['security/check.py'],unsupported=['src/main.blood'])
  x=source_sast(i,scan('/src/security/check.py'))
  self.assertEqual(x['python_sast'],'executed_no_findings_in_two_rules')
  self.assertEqual(x['native_sast'],'not_verified')
  self.assertEqual(x['unsupported_code_paths'],['src/main.blood'])
 def test_skipped_duplicate_out_of_tree_python_paths_hold(self):
  i=inventory(targets=['security/check.py'])
  for paths in [(),('security/other.py',),('security/check.py','security/check.py'),('/etc/security/check.py',),('../security/check.py',)]:
   with self.assertRaises(ValueError):source_sast(i,scan(*paths))
 def test_scanner_errors_findings_unknown_version_hold(self):
  i=inventory(targets=['security/check.py'])
  for key,val in [('errors',[{}]),('results',[{}]),('version','1.190.1')]:
   s=scan('security/check.py');s[key]=val
   with self.assertRaises(ValueError):source_sast(i,s)
  with self.assertRaises(ValueError):source_sast(i,None)
