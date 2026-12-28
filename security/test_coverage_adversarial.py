import pathlib,tempfile,unittest,hashlib
from check_coverage import source_sca,source_sast
from test_coverage import inventory,sbom,scan
class Evidence(unittest.TestCase):
 def test_contradictory_skipped_target(self):
  i=inventory(targets=['security/check.py']);s=scan('security/check.py');s['paths']['skipped']=[{'path':'/src/security/check.py','reason':'ignored'}]
  with self.assertRaises(ValueError):source_sast(i,s)
 def test_unsupported_duplicates_and_overlap(self):
  for paths in (['src/a.blood','src/a.blood'],['security/check.py']):
   with self.subTest(paths=paths),self.assertRaises(ValueError):source_sast(inventory(targets=['security/check.py'],unsupported=paths),scan('security/check.py'))
 def test_invalid_cyclonedx_version(self):
  b=sbom();b['specVersion']='invalid'
  with self.assertRaises(ValueError):source_sca(inventory(),b)
 def test_missing_sca_evidence_is_fail_closed(self):
  with self.assertRaises((ValueError,AttributeError)):source_sca(inventory(),None)
 def test_skip_non_target_allowed(self):
  i=inventory(targets=['security/check.py']);s=scan('security/check.py');s['paths']['skipped']=[{'path':'README.md','reason':'not-python'}]
  self.assertEqual(source_sast(i,s)['python_targets'],1)
if __name__=='__main__':unittest.main()
