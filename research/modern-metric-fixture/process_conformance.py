"""Independent actual subprocess mock, checked against pinned official MCP schema."""
import hashlib,json,subprocess,sys
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parent
SCHEMA=ROOT/'upstream-schema/official-schema.json'
raw=SCHEMA.read_bytes();assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()=='8a01abf6dc71251bc156a35a57050dc90e296cd7'
S=json.loads(raw);V='2026-07-28';PV='io.modelcontextprotocol/protocolVersion';CC='io.modelcontextprotocol/clientCapabilities';CI='io.modelcontextprotocol/clientInfo';SI='io.modelcontextprotocol/serverInfo';NAME='cave.metric_catalog.list'

def validate_def(name,obj):
    spec={'$schema':S['$schema'],'$defs':S['$defs'],'$ref':'#/$defs/'+name}
    Draft202012Validator(spec).validate(obj)

def meta(version=V,cap=None,identity=None):
    x={PV:version,CC:{} if cap is None else cap}
    if identity:x[CI]={'name':identity,'version':'1.0'}
    return x

def req(i,method,params=None,m=None):return {'jsonrpc':'2.0','id':i,'method':method,'params':{**(params or {}),'_meta':meta() if m is None else m}}
def call(i,args=None,m=None,name=NAME,missing=False):
    payload={'name':name}
    if not missing:payload['arguments']=args
    return req(i,'tools/call',payload,m)

def run(cases,expected_calls,stale=False):
    args=[str(ROOT/'modern-rattle'),'--protocol',V,'--fixture-receipt']
    if stale:args.append('--synthetic-stale')
    wire=b''.join((x if type(x) is bytes else json.dumps(x).encode())+b'\n' for x,_,_ in cases)
    p=subprocess.run(args,input=wire,capture_output=True,timeout=10,env={'LANG':'C.UTF-8'})
    assert p.returncode==0,(p.returncode,p.stderr)
    assert json.loads(p.stderr)=={'protocol':V,'synthetic_provider_calls':expected_calls,'network':False}
    responses=[json.loads(line) for line in p.stdout.splitlines()]
    expected=[(x,k,v) for x,k,v in cases if k!='silent'];assert len(responses)==len(expected),(len(responses),len(expected))
    for (q,k,want),r in zip(expected,responses):
        if type(q) is dict:
            if q.get('id') is not None and type(q.get('id')) in (str,int):assert r.get('id')==q['id'],(q,r)
            else:assert 'id' not in r,r
        else:assert 'id' not in r,r
        if k=='error':
            validate_def('JSONRPCErrorResponse',r);assert r['error']['code']==want and 'result' not in r,(q,r,want)
        elif k=='version':
            validate_def('UnsupportedProtocolVersionError',r);assert r['error']['data']=={'supported':[V],'requested':want},r
        else:
            r0=r['result'];assert r0['resultType']=='complete' and r0['_meta'][SI]['name']=='cave-metric-fixture-2026',r
            if k=='discover':
                validate_def('DiscoverRequest',q);validate_def('DiscoverResultResponse',r)
                assert r0['supportedVersions']==[V] and r0['capabilities']=={'tools':{'listChanged':False}} and r0['ttlMs']==0 and r0['cacheScope']=='private' and 'serverInfo' not in r0,r
            elif k=='list':
                validate_def('ListToolsRequest',q);validate_def('ListToolsResultResponse',r)
                assert r0['ttlMs']==0 and r0['cacheScope']=='private' and 'nextCursor' not in r0 and len(r0['tools'])==1 and r0['tools'][0]['name']==NAME,r
                assert set(r0['tools'][0]['annotations'])=={'readOnlyHint','destructiveHint','idempotentHint','openWorldHint'},r
            elif k=='tool-error':
                validate_def('CallToolRequest',q);validate_def('CallToolResultResponse',r);assert r0['isError'] is True and 'structuredContent' not in r0,r
            elif k=='tool-ok':
                validate_def('CallToolRequest',q);validate_def('CallToolResultResponse',r);c=r0['structuredContent'];assert not r0['isError'] and json.loads(r0['content'][0]['text'])==c
                assert c['contract_version']=='1.0' and c['kind']=='metric-catalog' and c['names']==want and c['count']==len(want) and c['freshness']['state']==('stale' if stale else 'fresh'),r
                Draft202012Validator(json.loads((ROOT/'schemas/metric-catalog-1.0.schema.json').read_text())).validate(c)
            else:raise AssertionError(k)
    return responses

all_names=['fixture_z','other','fixture_a','Fixture_a','fixture_z']
cases=[
    (call(1,{},meta(identity='client-A')),'tool-ok',all_names), # direct call, no handshake/discovery
    (req(2,'server/discover',m=meta(identity='client-B')),'discover',None),
    (req(3,'tools/list',m=meta(cap={'extensions':{'com.example/fictional':{}}},identity='client-B')),'list',None),
    (req(4,'tools/list',m=meta(identity='client-A')),'list',None),
    (call(1,{'prefix':'fixture_','limit':2},meta(identity='client-C')),'tool-ok',['fixture_z','fixture_a']), # ID reuse after completed response permitted, no session replay table
    (call(5,missing=True),'tool-ok',all_names),
    (call(6,{'prefix':None,'limit':None}),'tool-ok',all_names),
    (call(7,{'prefix':'missing'}),'tool-ok',[]),
    (req(8,'server/discover',m=meta('2025-11-25')),'version','2025-11-25'),
    (req(8,'server/discover'),'discover',None), # independent retry, no prior capability/session
    (req(9,'tools/list',m=meta('1900-01-01')),'version','1900-01-01'),
    (req(10,'tools/list',m={CC:{}}),'error',-32602),
    (req(11,'tools/list',m={PV:V}),'error',-32602),
    (req(12,'tools/list',m={PV:V,CC:[]}),'error',-32602),
    (req(13,'tools/list',m={PV:V,CC:{},CI:{'name':'missing-version'}}),'error',-32602),
    ({'jsonrpc':'2.0','id':14,'method':'tools/list'},'error',-32602),
    (req(15,'tools/list',{'cursor':'unissued'}),'error',-32602),
    (req(16,'server/discover',{'unexpected':1}),'error',-32602),
    (req(17,'ping'),'error',-32601),
    ({'jsonrpc':'2.0','id':18,'method':'initialize','params':{'protocolVersion':'2025-11-25'}},'error',-32601),
    (req(19,'logging/setLevel'),'error',-32601),
    (call(20,{},name='list_metric_names'),'error',-32602),
    (call(21,{},name='write_tool'),'error',-32602),
    (call(22,None),'error',-32602),
    (req(23,'tools/call',{'name':NAME,'arguments':{},'requestState':'never-issued'}),'error',-32602),
    (call(24,{'limit':501}),'tool-error',None),
    (call(25,{'limit':True}),'tool-error',None),
    (call(26,{'uri':'fixture.invalid'}),'tool-error',None),
    (call(27,{'prefix':'a\nb'}),'tool-error',None),
    (call(28,{'limit':1.0}),'tool-error',None),
    ({'jsonrpc':'2.0','method':'notifications/initialized'},'silent',None),
    ({'jsonrpc':'2.0','method':'tools/call','params':{'name':NAME,'arguments':{},'_meta':meta()}},'silent',None),
    (b'{broken','error',-32700),(b'{"jsonrpc":"2.0","id":1,"method":"tools/list","method":"tools/call"}','error',-32600),(b'x'*65537,'error',-32600),
    (req(29,'tools/list',m=meta()),'list',None),
]
a=run(cases,5)
# Registry invariant across unrelated client metadata and intervening calls.
assert a[2]['result']==a[3]['result']==a[-1]['result']
# Fresh process, no prior server/discover, stale domain value explicitly labelled.
b=run([(call(1,{},meta(identity='client-D')),'tool-ok',all_names)],1,True)
print(json.dumps({'protocol':V,'processes':2,'responses':len(a)+len(b),'official_response_schema_validations':len(a)+len(b),'synthetic_provider_calls':6,'actual_network_calls':0,'failures':[]}))
