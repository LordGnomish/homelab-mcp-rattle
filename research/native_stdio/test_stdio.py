import json,pathlib,subprocess,unittest,sys,hashlib
if len(sys.argv) != 2:
 raise SystemExit('usage: test_stdio.py EXACT_BINARY')
BIN=pathlib.Path(sys.argv.pop(1)).resolve(strict=True)
def obj(pairs):
 d={}
 for k,v in pairs:
  if k in d:raise ValueError("duplicate key")
  d[k]=v
 return d
def frame(method,id=None,params=None):
 a={'jsonrpc':'2.0','method':method}
 if id is not None:a['id']=id
 if params is not None:a['params']=params
 return json.dumps(a,separators=(',',':')).encode()
def init(id=1):return frame('initialize',id,{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'synthetic','version':'1'}})
def ready():return [init(),frame('notifications/initialized')]
def call(id,name,args=None):return frame('tools/call',id,{'name':name,'arguments':{} if args is None else args})
def run(lines,receipt=True,tail=b''):
 payload=b'\n'.join(lines)+b'\n'+tail
 assert len(payload)<250000
 p=subprocess.run([str(BIN)]+(['--fixture-receipt'] if receipt else []),input=payload,capture_output=True,timeout=8,check=True)
 assert len(p.stdout)<100000 and len(p.stderr)<1000
 responses=[json.loads(x,object_pairs_hook=obj) for x in p.stdout.splitlines()]
 for x in responses:
  assert x['jsonrpc']=='2.0' and 'id' in x and ('result' in x)!=('error' in x)
  assert set(x)=={'jsonrpc','id','result' if 'result' in x else 'error'}
 if receipt:
  r=json.loads(p.stderr,object_pairs_hook=obj);assert set(r)=={'synthetic_calls','network'} and r['network'] is False
 else:assert not p.stderr;r=None
 return responses,r
class Test(unittest.TestCase):
 def check(self,lines,ids,calls):
  a,r=run(lines);self.assertEqual([x['id'] for x in a],ids);self.assertEqual(r['synthetic_calls'],calls);return a
 def err(self,x):self.assertIn('error',x)
 def test_initialize_list_calls(self):
  a=self.check(ready()+[frame('ping',2),frame('tools/list',3),call(4,'fixture.status'),call(5,'fixture.metrics')],[1,2,3,4,5],2)
  self.assertEqual(a[0]['result']['protocolVersion'],'2025-11-25');self.assertEqual(a[1]['result'],{})
  self.assertEqual([x['name'] for x in a[2]['result']['tools']],['fixture.status','fixture.metrics'])
  self.assertEqual(a[3]['result']['content'][0]['text'],'synthetic status');self.assertEqual(a[4]['result']['content'][0]['text'],'synthetic metrics')
 def test_before_initialize(self):
  a=self.check([call(2,'fixture.status'),frame('tools/list',3),frame('notifications/initialized'),call(4,'fixture.metrics')],[2,3,4],0)
  for x in a:self.err(x)
 def test_before_notification(self):
  a=self.check([init(),call(2,'fixture.status'),frame('tools/list',3),frame('notifications/initialized'),call(4,'fixture.metrics')],[1,2,3,4],1)
  self.err(a[1]);self.err(a[2]);self.assertIn('result',a[3])
 def test_notification_with_id(self):
  a=self.check([init(),frame('notifications/initialized',2),call(3,'fixture.status')],[1,None,3],0)
  self.err(a[1]);self.err(a[2])
 def test_duplicate_init(self):
  a=self.check([init(),init(2),frame('notifications/initialized'),call(3,'fixture.status')],[1,2,3],1);self.err(a[1])
 def test_replay(self):
  a=self.check(ready()+[call(2,'fixture.status'),call(2,'fixture.metrics')],[1,2,2],1);self.err(a[-1])
 def test_canonical_replay(self):
  a=self.check(ready()+[b'{"jsonrpc":"2.0","id":"a","method":"ping"}',b'{"jsonrpc":"2.0","id":"\\u0061","method":"ping"}'],[1,'a','a'],0);self.err(a[-1])
 def test_write_and_bad_args(self):
  a=self.check(ready()+[call(2,'fixture.write'),call(3,'fixture.status',{'write':True}),call(4,'fixture.status',{'authenticated':True}),call(5,'fixture.status',[])],[1,2,3,4,5],0)
  for x in a[1:]:self.err(x)
 def test_smuggled_auth(self):
  a=self.check(ready()+[b'{"jsonrpc":"2.0","id":9,"method":"tools/call","authenticated":true,"params":{"name":"fixture.status"}}'],[1,None],0);self.err(a[-1])
 def test_malformed_and_duplicate(self):
  a=self.check(ready()+[b'{',b'{"jsonrpc":"2.0","id":2,"id":2,"method":"ping"}'],[1,None,None],0)
  self.assertEqual(a[1]['error']['code'],-32700);self.err(a[2])
 def test_bad_ids(self):
  a=self.check(ready()+[b'{"jsonrpc":"2.0","id":null,"method":"ping"}',b'{"jsonrpc":"2.0","id":true,"method":"ping"}',b'{"jsonrpc":"2.0","id":1.5,"method":"ping"}'],[1,None,None,None],0)
  for x in a[1:]:self.err(x)
 def test_oversize_and_recovery(self):
  a=self.check(ready()+[b'x'*65537,call(2,'fixture.status')],[1,None,2],1);self.err(a[1]);self.assertIn('result',a[2])
 def test_unknown_and_notification(self):
  a=self.check(ready()+[frame('unknown',2),frame('unknown'),frame('tools/call',params={'name':'fixture.status'})],[1,2],0);self.assertEqual(a[-1]['error']['code'],-32601)
 def test_bound(self):
  a=self.check(ready()+[frame('ping',i) for i in range(2,67)],list(range(1,67)),0)
  self.assertIn('result',a[63]);self.err(a[64]);self.err(a[65])
 def test_trailing_partial(self):
  a,r=run(ready(),tail=b'{');self.assertEqual([x['id'] for x in a],[1,None]);self.err(a[-1]);self.assertEqual(r['synthetic_calls'],0)
 def test_version_negotiation(self):
  a=self.check([frame('initialize',1,{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'synthetic','version':'1'}})],[1],0)
  self.assertEqual(a[0]['result']['protocolVersion'],'2025-11-25')
 def test_valid_client_metadata(self):
  a=self.check([frame('initialize',1,{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'synthetic','version':'1','title':'Example','description':'fixture','icons':[],'websiteUrl':'https://example.invalid'},'_meta':{}}),frame('notifications/initialized',params={'_meta':{}}),frame('tools/list',2,{'_meta':{}})],[1,2],0)
  self.assertEqual(a[0]['result']['protocolVersion'],'2025-11-25');self.assertEqual(len(a[1]['result']['tools']),2)
 def test_call_meta_is_not_arguments(self):
  a=self.check(ready()+[frame('tools/call',2,{'name':'fixture.status','arguments':{},'_meta':{'progressToken':1}}),frame('tools/call',3,{'name':'fixture.status','arguments':{'_meta':{}}})],[1,2,3],1);self.assertIn('result',a[1]);self.err(a[2])
 def test_malformed_meta(self):
  a=self.check(ready()+[frame('tools/call',2,{'name':'fixture.status','arguments':{},'_meta':True})],[1,2],0);self.err(a[1])
 def test_clean_stderr(self):a,r=run(ready(),receipt=False);self.assertEqual(len(a),1)
if __name__=='__main__':unittest.main(verbosity=2)
