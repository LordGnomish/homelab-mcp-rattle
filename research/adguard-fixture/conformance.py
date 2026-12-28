import json, random, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).parent
FIELDS='domain answer enabled'.split()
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
    return (at+'.'+(n[0] if len(n)==1 else '{'+','.join(n)+'}')) if at else ', '.join(n)

def answer(data,notes):
    n=', '.join(filter(None,notes))
    if len(n.encode())>2000:return FENCE
    return {'result':data,**({'note':'Not shown, because secret or not on the list of this tool: '+n} if n else {})}

def bounds(v):
    if isinstance(v,dict):return len(v)<=128 and all(map(bounds,v.values()))
    if isinstance(v,list):return len(v)<=512 and all(map(bounds,v))
    return True

def expected(r):
    if not bounds(r) or type(r) is not dict or set(r)!={'tool','arguments','fixture'} or r['arguments']!={} or r['tool']!='list_rewrites':return BAD
    f=r['fixture']
    try:
        if isinstance(f,dict):
            v,n=row(f,FIELDS); at=''
        else:
            v,n=rows(f,FIELDS); at='[]'
        if not known(v):return UP
        return answer(v,[note(at,n)])
    except ValueError:return FENCE

def make(fixture,args=None,tool='list_rewrites'):return {'tool':tool,'arguments':{} if args is None else args,'fixture':fixture}
rows0=[{'domain':'fixture.example','answer':'192.0.2.1','enabled':False,'password':'not-a-real-password','extra':{'token':'synthetic'}},{'domain':'*.fixture.example','answer':'fixture.example','enabled':True,'extra':True,'token':'synthetic'}]
cases=[make(rows0),make(rows0[0]),make([])]
for f in [[{}],{},[{'domain':None}],[{'enabled':False}],[{'answer':0}],[{'domain':''}],[{'unexpected':True}],[{'domain':'fixture.example'},{'unexpected':'synthetic'}],None,True,5,{'data':None},{'data':[{'domain':'fixture.example'}]},[{'domain':['nested']}],[{'answer':{'nested':'unsupported'}}],[{'domain':'https://fixture?query'}],[{'domain':'unsafe@host'}],[{'domain':'[REDACTED]'}],[{'domain':'fixture.example','unsafe\nname':1}],[{'domain':'fixture.example','a'*101:1}],[{'domain':'fixture.example',**{f'field{i:03d}'+('a'*70):1 for i in range(50)}}], [{}]*513, {'domain':'fixture.example','x':1,'y':2}]:cases.append(make(f))
for args in [[],True,{'domain':'ignored'},{'endpoint':'fixture.invalid'}]:cases.append(make(rows0,args))
cases.append(make([],tool='add_rewrite'))
random.seed(913)
values=[None,True,False,0,1,-1,0.125,12345,'fixture.example','λ','',9223372036854775807,18446744073709551615]
for i in range(200):
    data=[{k:random.choice(values) for k in random.sample(FIELDS+['extra','password','token'],random.randint(0,len(FIELDS)+3))} for _ in range(random.randint(0,5))]
    cases.append(make(data if i%2 or not data else data[0]))
raw=[json.dumps(x,ensure_ascii=False).encode() for x in cases]
extras=[(b'{',MAL),(b'\xff',MAL),(b'x'*65537,MAL),(b'{"tool":"list_rewrites","arguments":{},"fixture":[{"domain":"a","domain":"b"}]}',BAD),(b'{"tool":"list_rewrites","arguments":{},"fixture":[]} trailing',MAL)]
raw += [x[0] for x in extras]
expect=[expected(x) for x in cases]+[x[1] for x in extras]
p=subprocess.run([str(Path(sys.argv[1]).resolve()) if len(sys.argv)>1 else str(ROOT/'adguard-fixture')],input=b'\n'.join(raw)+b'\n',capture_output=True,check=True,timeout=30)
actual=[json.loads(line) for line in p.stdout.splitlines()]
assert len(actual)==len(expect),(len(actual),len(expect))
for i,(a,e) in enumerate(zip(actual,expect)):
    assert a==e,(i,raw[i],a,e)
    assert 'not-a-real-password' not in json.dumps(a)
print(json.dumps({'total':len(expect),'pass':len(expect),'failures':[]}))
