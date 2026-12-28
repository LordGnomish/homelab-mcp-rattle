import json, random, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).parent
NODE='node status cpu maxcpu mem maxmem disk maxdisk uptime level id type'.split()
CLUSTER='id name type nodes quorate version nodeid online ip level local'.split()
VERSION='version release repoid'.split()
UP={'error':'upstream','status':502}; BAD={'error':'validation'}; FENCE={'error':'fixture_scope'}; MAL={'error':'malformed'}
# Independent source-derived oracle for explicitly fenced flat JSON shapes only.
def row(v, fields):
    if type(v) is not dict: raise ValueError()
    known={}; omitted=set()
    for k,x in v.items():
        if k not in fields:
            if not k or len(k.encode())>100 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.[]' for c in k): raise ValueError()
            omitted.add(k); continue
        if isinstance(x,(dict,list)) or isinstance(x,str) and (len(x.encode())>1024 or '[REDACTED]' in x or any(ord(c)<32 or ord(c)==127 or c in '?#@' for c in x)): raise ValueError()
        known[k]=x
    return known,omitted

def unpack(v):return v.get('data',v) if isinstance(v,dict) else v

def rows(v,fields):
    if type(v) is not list: raise ValueError()
    out=[]; omitted=set()
    for x in v:
        y,n=row(x,fields);out.append(y);omitted |= n
    return out,omitted

def known(x):
    if x is None:return False
    if isinstance(x,list):return not x or any(map(known,x))
    if isinstance(x,dict):return any(map(known,x.values()))
    return True

def note(at,names):
    n=sorted(names)
    if not n:return ''
    return at+'.'+(n[0] if len(n)==1 else '{'+','.join(n)+'}')

def answer(data,notes):
    n=', '.join(filter(None,notes))
    if len(n.encode())>2000:return FENCE
    return {'result':data,**({'note':'Not shown, because secret or not on the list of this tool: '+n} if n else {})}

def bounds(v):
    if isinstance(v,dict):return len(v)<=128 and all(map(bounds,v.values()))
    if isinstance(v,list):return len(v)<=512 and all(map(bounds,v))
    return True

def expected(r):
    if not bounds(r) or type(r) is not dict or set(r)!={'tool','arguments','fixture'} or r['arguments']!={}:return BAD
    f=r['fixture']
    try:
        if r['tool']=='proxmox_list_nodes':
            v,n=rows(unpack(f),NODE)
            if not known(v):return UP
            return answer(v,[note('[]',n)])
        if r['tool']=='proxmox_get_cluster_status':
            if not isinstance(f,dict) or set(f)!={'status','version'}:return BAD
            s,n=rows(unpack(f['status']),CLUSTER);v,m=row(unpack(f['version']),VERSION)
            if not known(s) or not known(v):return UP
            return answer({'status':s,'version':v},[note('status[]',n),note('version',m)])
        return BAD
    except ValueError:return FENCE

def make(tool,fixture,args=None):return {'tool':tool,'arguments':{} if args is None else args,'fixture':fixture}
N='proxmox_list_nodes';C='proxmox_get_cluster_status'
rows0=[{'node':'fixture-a','status':'online','cpu':0.125,'maxcpu':8,'mem':9223372036854775807,'maxmem':18446744073709551615,'password':'not-a-real-password','extra':{'token':'synthetic'}},{'node':'fixture-b','status':'offline','extra':True,'level':None,'token':'synthetic'}]
cluster={'status':{'data':[{'id':'cluster','name':'fixture-cluster','type':'cluster','quorate':1,'nodes':2,'other':True},{'id':'node/fixture-a','name':'fixture-a','type':'node','ip':'192.0.2.2','online':1,'local':1}]},'version':{'data':{'version':'9.0.1','release':'9','repoid':'fixture','secret':'synthetic'}}}
cases=[make(N,rows0),make(N,{'data':rows0,'ignored':'synthetic'}),make(C,cluster)]
for f in [[],[{}],[{'node':None}],[{'status':False}],[{'cpu':0}], [{'node':''}], [{'unexpected':True}], [{'node':'fixture'},{'unexpected':'synthetic'}], {}, None, True, 5, {'data':None},{'data':[{'node':['nested']}]},[{'node':{'nested':'unsupported'}}],[{'node':'unsafe?query'}],[{'node':'unsafe@host'}],[{'node':'[REDACTED]'}],[{'node':'x','unsafe\nname':1}],[{'node':'x','a'*101:1}],[{'node':'x',**{f'field{i:03d}'+('a'*70):1 for i in range(50)}}], [{}]*513]:cases.append(make(N,f))
for args in [[],True,{'node':'ignored'},{'endpoint':'fixture.invalid'}]:cases.append(make(N,rows0,args))
for f in [{'status':[],'version':{'release':'9'}},{'status':[], 'version':{}},{'status':[{'id':None}],'version':{'version':'9'}},{'status':[]},{'status':[],'version':{'release':'9'},'extra':1},{'status':None,'version':{'release':'9'}},{'status':[],'version':{'data':{'release':'9'}}}]:cases.append(make(C,f))
cases.append(make('proxmox_delete_vm',[]))
random.seed(842)
values=[None,True,False,0,1,-1,0.125,12345,'fixture','λ','',9223372036854775807,18446744073709551615]
for i in range(150):
    data=[{k:random.choice(values) for k in random.sample(NODE+['extra','password','token'],random.randint(0,len(NODE)+3))} for _ in range(random.randint(0,5))]
    cases.append(make(N,data if i%2 else {'data':data}))
for i in range(150):
    s=[{k:random.choice(values) for k in random.sample(CLUSTER+['ignored','secret'],random.randint(0,len(CLUSTER)+2))} for _ in range(random.randint(0,4))]
    v={k:random.choice(values) for k in random.sample(VERSION+['extra','token'],random.randint(0,len(VERSION)+2))}
    cases.append(make(C,{'status':s,'version':v}))
raw=[json.dumps(x,ensure_ascii=False).encode() for x in cases]
extras=[(b'{',MAL),(b'\xff',MAL),(b'x'*65537,MAL),(b'{"tool":"proxmox_list_nodes","arguments":{},"fixture":[{"node":"a","node":"b"}]}',BAD),(b'{"tool":"proxmox_list_nodes","arguments":{},"fixture":[]} trailing',MAL)]
raw += [x[0] for x in extras]
expect=[expected(x) for x in cases]+[x[1] for x in extras]
p=subprocess.run([str(Path(sys.argv[1]).resolve()) if len(sys.argv)>1 else str(ROOT/'proxmox-fixture')],input=b'\n'.join(raw)+b'\n',capture_output=True,check=True,timeout=30)
actual=[json.loads(line) for line in p.stdout.splitlines()]
assert len(actual)==len(expect),(len(actual),len(expect))
for i,(a,e) in enumerate(zip(actual,expect)):
    assert a==e,(i,raw[i],a,e)
    assert 'not-a-real-password' not in json.dumps(a)
print(json.dumps({'total':len(expect),'pass':len(expect),'failures':[]}))
