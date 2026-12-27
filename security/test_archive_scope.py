import hashlib,pathlib,subprocess,tempfile,unittest,tarfile,io
from check_coverage import source_archive
class ArchiveScope(unittest.TestCase):
 def fixture(self,attrs):
  with tempfile.TemporaryDirectory() as tmp:
   root=pathlib.Path(tmp);repo=root/'repo';repo.mkdir();out=root/'archive';out.mkdir()
   def git(*args):return subprocess.run(['git','-C',str(repo),*args],check=True,capture_output=True).stdout
   git('init','-q');git('config','user.name','Synthetic QA');git('config','user.email','fixture@example.invalid')
   (repo/'.gitattributes').write_text(attrs);(repo/'fixture.md').write_text('Synthetic SHA $Format:%H$\n');git('add','--all');git('commit','-qm','fixture')
   files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (repo/'.gitattributes',repo/'fixture.md')}; i={'schema':2,'tracked_files':files}
   # Actual git archive, synthetic trusted fixture; no code execution or network.
   with tarfile.open(fileobj=io.BytesIO(git('archive','--format=tar','HEAD'))) as archive:
    for member in archive.getmembers():
     self.assertTrue(member.isfile());self.assertIn(member.name,files);(out/member.name).write_bytes(archive.extractfile(member).read())
   return i,{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir()},source_archive(i,out)
 def test_export_ignore_rejected(self):
  with self.assertRaises(ValueError):self.fixture('fixture.md export-ignore\n')
 def test_export_subst_rejected(self):
  with self.assertRaises(ValueError):self.fixture('fixture.md export-subst\n')
 def test_exact_archive(self):
  i,m,v=self.fixture('');self.assertEqual(i['tracked_files'],m);self.assertEqual(v['tracked_files'],2)
 def test_unexpected_and_symlink_archive(self):
  with tempfile.TemporaryDirectory() as p:
   root=pathlib.Path(p);f=root/'fixture';f.write_bytes(b'fictional');i={'schema':2,'tracked_files':{'fixture':hashlib.sha256(b'fictional').hexdigest()}}
   (root/'extra').write_bytes(b'fictional')
   with self.assertRaises(ValueError):source_archive(i,root)
   (root/'extra').unlink();f.unlink();f.symlink_to('/nonexistent')
   with self.assertRaises(ValueError):source_archive(i,root)
if __name__=='__main__':unittest.main()
