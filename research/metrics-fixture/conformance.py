import json, random, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).parent
if len(sys.argv)!=2: raise SystemExit("usage: conformance.py /absolute/path/native-fixture")
EXE=Path(sys.argv[1]).resolve(strict=True)
if not EXE.is_file(): raise SystemExit("invalid fixture executable")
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
wire=b"".join(json.dumps(c,ensure_ascii=False,separators=(",",":")).encode()+b"\n" for c in cases)
extra=[b'{"arguments":{"limit":1,"limit":2},"fixture":{"status":"success","data":[]}}\n',b'{broken\n',b'\xff\n',b'x'*65537+b'\n']
exp=[expected(c["arguments"],c["fixture"]) for c in cases]+[BAD,{"error":"malformed"},{"error":"malformed"},{"error":"malformed"}]
proc=subprocess.run([str(EXE)],input=wire+b"".join(extra),capture_output=True,timeout=10,env={"LANG":"C.UTF-8"})
actual=[json.loads(line) for line in proc.stdout.splitlines()]
if proc.returncode or proc.stderr or len(actual)!=len(exp): raise RuntimeError(f"framing failure: rc={proc.returncode}, answers={len(actual)}, expected={len(exp)}, stderr={proc.stderr!r}")
fail=[(i,exp[i],actual[i],cases[i] if i<len(cases) else "wire error") for i in range(len(exp)) if actual[i]!=exp[i]]
print(json.dumps({"total":len(exp),"pass":len(exp)-len(fail),"failures":fail},ensure_ascii=False,indent=2))
sys.exit(bool(fail))

