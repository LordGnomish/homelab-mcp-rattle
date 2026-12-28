#!/usr/bin/env python3
"""Additional state/framing tests against the actual synthetic Blood ELF."""
import json, os, select, subprocess, sys
from pathlib import Path
C=0
def check(cond,msg):
    global C
    if not cond: raise AssertionError(msg)
    C+=1
def req(i,m,p=None):
    v={"jsonrpc":"2.0","id":i,"method":m}
    if p is not None:v["params"]=p
    return json.dumps(v,separators=(",",":")).encode()
def call(i,name,args): return req(i,"tools/call",{"name":name,"arguments":args})
def send(p,data):
    p.stdin.write(data);p.stdin.flush()
def recv(p):
    ready,_,_=select.select([p.stdout],[],[],3)
    if not ready: raise AssertionError("timeout waiting for response")
    return json.loads(p.stdout.readline())
def silent(p):
    ready,_,_=select.select([p.stdout],[],[],0.1)
    check(not ready,"unexpected notification or partial frame response")
def e(p,i,code):
    obj=recv(p);check(obj["id"]==i and obj["error"]["code"]==code,(i,code,obj))
def r(p,i,expected):
    obj=recv(p);check(obj["id"]==i and obj["result"]==expected,(i,obj))
def spawn():
    return subprocess.Popen([sys.argv[1]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
def close(p):
    p.stdin.close()
    check(p.wait(timeout=3)==0,"child exit not 0")
    check(p.stdout.read()==b"","unexpected extra stdout")
def main():
    p=spawn()
    send(p,b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    silent(p)
    send(p,call(1,"fixture.status",{})+b"\n");e(p,1,-32000)
    first=req(2,"initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"fixture","version":"1"}})
    send(p,first[:12]);silent(p)
    send(p,first[12:]+b"\n")
    v=recv(p);check(v["id"]==2 and v["result"]["protocolVersion"]=="2025-11-25","fragmented initialize")
    send(p,b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n');silent(p)
    send(p,b'{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"fixture.status","arguments":{"x":1,"\\u0078":2}}}\n');e(p,None,-32600)
    send(p,req("a","ping")+b"\n");r(p,"a",{})
    send(p,b'{"jsonrpc":"2.0","id":"\\u0061","method":"ping"}\n');e(p,"a",-32600)
    send(p,req("4","ping")+b"\n");r(p,"4",{})
    send(p,req(4,"ping")+b"\n");r(p,4,{})
    # 65,536 bytes including whitespace body is accepted; next byte triggers rejection.
    ping=req(5,"ping")
    send(p,ping+b" "*(65536-len(ping))+b"\n");r(p,5,{})
    send(p,ping+b" "*(65537-len(ping))+b"\n");e(p,None,-32600)
    send(p,req(6,"ping")+b"\n");r(p,6,{})
    # EOF partial record must not dispatch.
    send(p,req(7,"ping"));silent(p)
    p.stdin.close();e(p,None,-32700)
    check(p.wait(timeout=3)==0,"partial EOF close")
    check(p.stdout.read()==b"","partial EOF duplicate response")
    # Cap on seen IDs never evicts older IDs to admit replays.
    p=spawn()
    for i in range(256):
        send(p,req(i,"ping")+b"\n");r(p,i,{})
    send(p,req(0,"ping")+b"\n");e(p,0,-32600)
    send(p,req(256,"ping")+b"\n");e(p,256,-32000)
    close(p)
    print(f"{C} additional wire assertions passed (includes 256 bounded ID responses)")
if __name__=="__main__":
    assert Path(sys.argv[1]).is_absolute()
    main()
