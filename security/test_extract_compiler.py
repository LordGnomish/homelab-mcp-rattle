import hashlib,io,pathlib,tarfile,tempfile,unittest
from extract_compiler import extract
MEMBER="fixture/compiler"
DATA=b"synthetic executable bytes"
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.root=pathlib.Path(self.tmp.name)
  self.archive=self.root/"archive.tgz"
  self.out=self.root/"compiler"
 def tearDown(self): self.tmp.cleanup()
 def create(self, names, data=DATA, symlink=False):
  with tarfile.open(self.archive,"w:gz") as tar:
   for name in names:
    m=tarfile.TarInfo(name)
    if symlink:
     m.type=tarfile.SYMTYPE;m.linkname="elsewhere";tar.addfile(m)
    else:
     m.size=len(data);tar.addfile(m,io.BytesIO(data))
 def call(self,sha=None,expected=None,size=None):
  b=self.archive.read_bytes()
  extract(self.archive,self.out,len(b) if size is None else size,
          hashlib.sha256(b).hexdigest() if sha is None else sha,
          MEMBER,len(DATA),hashlib.sha256(DATA).hexdigest() if expected is None else expected)
 def denied(self,**kwargs):
  with self.assertRaises((ValueError,FileExistsError)): self.call(**kwargs)
  self.assertFalse(self.out.exists());self.assertEqual({x.name for x in self.root.iterdir()},{"archive.tgz"})
 def test_valid(self):
  self.create([MEMBER]);self.call();self.assertEqual(self.out.read_bytes(),DATA);self.assertEqual(self.out.stat().st_mode&0o777,0o500)
 def test_archive_sha(self):self.create([MEMBER]);self.denied(sha="0"*64)
 def test_archive_size(self):self.create([MEMBER]);self.denied(size=1)
 def test_missing(self):self.create(["other"]);self.denied()
 def test_duplicate(self):self.create([MEMBER,MEMBER]);self.denied()
 def test_member_symlink(self):self.create([MEMBER],symlink=True);self.denied()
 def test_wrong_compiler_digest(self):self.create([MEMBER]);self.denied(expected="0"*64)
 def test_existing(self):
  self.create([MEMBER]);self.out.write_bytes(b"keep")
  with self.assertRaises(ValueError):self.call()
  self.assertEqual(self.out.read_bytes(),b"keep")
 def test_unrelated_traversal_not_extracted(self):
  self.create(["../../bad",MEMBER]);self.call();self.assertEqual({x.name for x in self.root.iterdir()},{"archive.tgz","compiler"})
if __name__=="__main__":unittest.main()
