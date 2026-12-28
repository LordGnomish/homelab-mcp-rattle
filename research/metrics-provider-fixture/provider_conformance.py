#!/usr/bin/env python3
"""Synthetic-only shared MCP -> actual IPv4 loopback provider subprocess conformance."""
import json, random, socket, subprocess, sys, threading, time
from pathlib import Path
ROOT=Path(__file__).parent
if len(sys.argv)!=2: raise SystemExit('usage: provider_conformance.py /path/to/fixture')
EXE=Path(sys.argv[1]).resolve(strict=True)
PORT=39073
REQUEST=b'GET /api/v1/label/__name__/values HTTP/1.1\r\nHost: 127.0.0.1:39073\r\nAccept: application/json\r\nConnection: close\r\n\r\n'
SPACE="\u0009\u000a\u000b\u000c\u000d\u0020\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
BAD={"error":"validation"}
UP={"error":"upstream","status":502}
def expected(args,fixture):
    # Source-derived oracle, not the original Rust service binary.
    if not isinstance(args,dict) or args.keys()-{"prefix","limit"}: return BAD
    prefix=args.get("prefix")
    if prefix is None: prefix=""
    if type(prefix) is not str: return BAD
    prefix=prefix.strip(SPACE)
    if len(prefix.encode())>128 or any(c<32 or c==127 for c in prefix.encode()): return BAD
    limit=args.get("limit")
    if limit is None: limit=100
    if type(limit) is not int or not 1<=limit<=500: return BAD
    if not isinstance(fixture,dict) or fixture.get("status")!="success" or not isinstance(fixture.get("data"),list): return UP
    if len(fixture["data"])>2048: return UP
    names=[x for x in fixture["data"] if type(x) is str and x.startswith(prefix)][:limit]
    return {"count":len(names),"metrics":names}
def row(args,fixture): return {"arguments":args,"fixture":fixture}
data=["fixture_z",False,"fixture_a","other",None,{},42,["fixture_nested"],"fixture_z","Fixture_case","λmetric","☃", "", "fixture_escaped\"name"]
fixture={"status":"success","data":data}
cases=[row({},fixture),row({"prefix":None,"limit":None},fixture)]
for prefix in ["","fixture_","fixture_z","  fixture_\t","\u00a0fixture_\u3000","λ","☃","F","unknown","a"*128,"a"*129,"λ"*64,"λ"*65,"x\0y","x\ny","x\x7fy","\t",True,0,[],{}]:
    cases.append(row({"prefix":prefix},fixture))
for limit in [None,False,True,0,1,2,100,500,501,-1,1.0,1.5,"1",2**63-1,2**64-1,[],{}]:
    cases.append(row({"limit":limit},fixture))
for args in [None,[],True,{"host":"fixture.invalid"},{"prefix":"x","extra":None}]:
    cases.append(row(args,fixture))
for upstream in [None,{},{"status":"error","data":[]},{"status":"success","data":{}},{"status":"success","data":None},{"status":"success","data":[]},{"status":"success","data":["fixture"]*2049}]:
    cases.append(row({},upstream))
for count in [99,100,101,499,500,501]:
    data2=[f"fixture_{i}" for i in range(count)]
    cases.append(row({},{"status":"success","data":data2}))
    cases.append(row({"limit":500},{"status":"success","data":data2}))
rng=random.Random(741)
for i in range(50):
    d=[rng.choice(data) for _ in range(rng.randrange(0,40))]
    cases.append(row({"prefix":rng.choice(["fixture_","λ","",None]),"limit":rng.choice([1,2,3,100,500])},{"status":"success","data":d}))
# Existing projection cases traverse real synthetic local HTTP for every admitted call.
def http(body, *, length=None, status=b'HTTP/1.1 200 OK', extra=b'', ctype=b'application/json', conn=b'close'):
    return status+b'\r\nContent-Type: '+ctype+b'\r\nContent-Length: '+str(len(body) if length is None else length).encode()+b'\r\nConnection: '+conn+b'\r\n'+extra+b'\r\n'+body

def body(v):return json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()
GOOD=body({'status':'success','data':['fixture_a']})
PROVIDER_ERROR={'content':[{'type':'text','text':'Synthetic provider failure'}],'isError':True}
wire=[]; exp=[]; replies=[]; seq=1

def add(method, params=None, *, has_params=True, notification=False, check=None, reply=None):
    global seq
    msg={'jsonrpc':'2.0','method':method}
    if has_params:msg['params']=params
    if not notification:
        msg['id']=seq;seq+=1;exp.append((msg['id'],check))
    wire.append(body(msg)+b'\n')
    if reply is not None:replies.append(reply)
    return msg

def call(args, result, reply=None, name='list_metric_names'):
    return add('tools/call',{'name':name,'arguments':args},check=result,reply=reply)

# No traffic for all of these transport operations. Exact tool registry and initialization.
call({},('error',-32000))
add('initialize',{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'synthetic-test','version':'1'}},check=('init',None))
add('notifications/initialized',has_params=False,notification=True)
add('tools/list',has_params=False,check=('list',None))
call({},('error',-32602),name='unknown_write')
call({'uri':'http://fixture.invalid'},('error',-32602))
call({'fixture':{'status':'success','data':['fake']}},('error',-32602))
add('ping',has_params=False,check=('plain',{}))
for c in cases:
    args,fixture=c['arguments'],c['fixture'];e=expected(args,fixture)
    if e==BAD:call(args,('error',-32602));continue
    call(args,('provider_error',None) if e==UP else ('success',e),reply=http(body(fixture)))
# Every negative still routes an actual GET, then must fail without surfacing body or redirect target.
neg=[
    http(GOOD,status=b'HTTP/1.1 302 Found',extra=b'Location: http://fixture.invalid/\r\n'),
    http(GOOD,status=b'HTTP/1.1 500 Error'),
    http(GOOD,status=b'HTTP/1.0 200 OK'),
    http(GOOD,length=len(GOOD)+1),http(GOOD,length=len(GOOD)-1),
    http(GOOD,length=65537),http(GOOD,length=-1),
    http(GOOD,extra=b'Content-Length: 40\r\n'),
    http(GOOD,extra=b'Transfer-Encoding: chunked\r\n'),
    http(GOOD,extra=b'Content-Encoding: gzip\r\n'),
    http(GOOD,extra=b'Location: http://fixture.invalid/\r\n'),
    http(GOOD,ctype=b'text/plain'),http(GOOD,conn=b'keep-alive'),
    http(b'{malformed'),http(b'\xff'),http(b'{"status":"success","data":["a"],"data":["b"]}'),
    http(b'{"status":"success","data":[]} trailing'),http(GOOD+b'\n',length=len(GOOD)),
    b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n'+GOOD,
    b'HTTP/1.1 200 OK\r\n'+b'X'*8200+b'\r\n\r\n'+GOOD,
    http(b'x'*65537),
    b'',  # close without response
]
for payload in neg:call({},('provider_error',None),reply=payload)
# Header/body split across reads; no reliance on a single recv.
call({},('success',{'count':1,'metrics':['fixture_a']}),reply=('fragment',http(GOOD)))
# Deadline: fake waits 2.3s then closes. Client must fail; no indefinite hang.
call({},('provider_error',None),reply=('stall',b''))
# Replay of already-used ID must not touch provider.
wire.append(body({'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'list_metric_names','arguments':{}}})+b'\n');exp.append((1,('error',-32600)))
wire.append(b'{broken\n');exp.append((None,('error',-32700)))
wire.append(b'{"jsonrpc":"2.0","id":1,"method":"ping","method":"tools/call"}\n');exp.append((None,('error',-32600)))

actual_gets=[];server_errors=[];done=threading.Event()
listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
listener.bind(('127.0.0.1',PORT));listener.listen(2);listener.settimeout(.2)

def provider():
    try:
        while not done.is_set():
            try:c,addr=listener.accept()
            except TimeoutError:continue
            with c:
                c.settimeout(1)
                data=b''
                while b'\r\n\r\n' not in data and len(data)<4096:
                    chunk=c.recv(4096)
                    if not chunk:break
                    data+=chunk
                idx=len(actual_gets);actual_gets.append(data)
                if addr[0]!='127.0.0.1' or data!=REQUEST or idx>=len(replies):server_errors.append('unexpected provider connection or GET');continue
                payload=replies[idx]
                try:
                    if isinstance(payload,tuple):
                        mode,payload=payload
                        if mode=='stall':time.sleep(2.3)
                        else:
                            for i in range(0,len(payload),7):c.sendall(payload[i:i+7]);time.sleep(.001)
                    elif payload:c.sendall(payload)
                except (BrokenPipeError,ConnectionResetError):pass
    except Exception as e:server_errors.append(type(e).__name__)
    finally:listener.close()

t=threading.Thread(target=provider,daemon=True);t.start()
try:
    proc=subprocess.run([str(EXE)],input=b''.join(wire),capture_output=True,timeout=20,env={'LANG':'C.UTF-8'})
    time.sleep(.25)
finally:
    done.set();t.join(timeout=3)
assert not t.is_alive(), 'fixture server thread did not terminate'
assert not server_errors, server_errors
assert len(actual_gets)==len(replies),(len(actual_gets),len(replies))
assert proc.returncode==0 and not proc.stderr,(proc.returncode,proc.stderr)
actual=[json.loads(line) for line in proc.stdout.splitlines()]
assert len(actual)==len(exp),(len(actual),len(exp))
contract=json.loads((ROOT/'public-tool-contract.json').read_text())
for i,(a,(ident,(kind,want))) in enumerate(zip(actual,exp)):
    assert a.get('jsonrpc')=='2.0' and a.get('id')==ident,(i,a,ident)
    if kind=='error':assert a.get('error',{}).get('code')==want and 'result' not in a,(i,a,want)
    else:
        assert 'error' not in a,(i,a)
        r=a['result']
        if kind=='init':assert r['protocolVersion']=='2025-11-25' and r['capabilities']=={'tools':{'listChanged':False}} and r.get('serverInfo'),r
        elif kind=='list':assert r=={'tools':[contract]},r
        elif kind=='plain':assert r==want,(i,r,want)
        elif kind=='provider_error':assert r==PROVIDER_ERROR,(i,r,want)
        elif kind=='success':assert r['isError'] is False and len(r['content'])==1 and r['content'][0]['type']=='text' and json.loads(r['content'][0]['text'])==want,(i,r,want)
        else:raise AssertionError(kind)
print(json.dumps({'total':len(exp),'pass':len(exp),'provider_get_requests':len(actual_gets),'expected_provider_get_requests':len(replies),'failures':[]}))
