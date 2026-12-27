#!/usr/bin/env python3
"""Wire-level test for a native stdio fixture executable; never connect to devices."""
import json, os, subprocess, sys
from pathlib import Path

MAX_LINE = 65536
VERSION = "2025-11-25"
FIXTURE_TOOLS = {
    "fixture.status": "synthetic-status",
    "fixture.health": "synthetic-health",
}
def req(i, m, p=None):
    v = {"jsonrpc":"2.0","id":i,"method":m}
    if p is not None: v["params"]=p
    return json.dumps(v, separators=(",",":")).encode()
def note(m):
    return json.dumps({"jsonrpc":"2.0","method":m},separators=(",",":")).encode()
def call(i,name,args):
    return req(i,"tools/call",{"name":name,"arguments":args})
def valid_response(obj,i):
    assert isinstance(obj,dict)
    assert obj.get("jsonrpc")=="2.0"
    assert obj.get("id")==i and type(obj.get("id")) is type(i)
    assert ("result" in obj) != ("error" in obj)
def error(obj,i,code):
    valid_response(obj,i)
    assert obj["error"]["code"]==code
    assert isinstance(obj["error"]["message"],str)
def result(obj,i):
    valid_response(obj,i)
    return obj["result"]
def main(cmd):
    # All requests are passed over stdin to one child process; server stdout
    # must not contain logs, duplicated messages, or notification replies.
    case = [
      (call(1,"fixture.status",{}), lambda x:error(x,1,-32000)),
      (req(2,"initialize",{"protocolVersion":VERSION,"capabilities":{},"clientInfo":{"name":"fixture","version":"1"}}), lambda x: (result(x,2)["protocolVersion"]==VERSION and "tools" in result(x,2)["capabilities"]) or fail("initialization")),
      (req(3,"tools/list",{}), lambda x:error(x,3,-32000)),
      (note("notifications/initialized"),None),
      (req("list","tools/list",{}), check_list),
      (call(4,"fixture.status",{}), lambda x:check_call(x,4,"fixture.status")),
      (call(5,"fixture.health",{}), lambda x:check_call(x,5,"fixture.health")),
      (call(4,"fixture.status",{}), lambda x:error(x,4,-32600)),
      (call(6,"device.write",{}), lambda x:error(x,6,-32602)),
      (call(7,"fixture.status",{"write":True}),lambda x:error(x,7,-32602)),
      (call(8,"fixture.status",[]),lambda x:error(x,8,-32602)),
      (req(13,"tools/call",{"name":"fixture.status","arguments":{},"authenticated":True}),lambda x:error(x,13,-32602)),
      (req(14,"ping",{"pad":"x"*65536}),lambda x:error(x,None,-32600)),
      (req(9,"unknown/request"),lambda x:error(x,9,-32601)),
      (req(10,"ping"),lambda x: result(x,10)=={} or fail("ping")),
      (b'{"jsonrpc":"2.0","id":11,"method":"ping","method":"tools/call"}',lambda x:error(x,None,-32600)),
      (b'{',lambda x:error(x,None,-32700)),
      (b'\xff',lambda x:error(x,None,-32700)),
      (note("unknown/notification"),None),
      (req(12,"ping"),lambda x: result(x,12)=={} or fail("recovery")),
    ]
    payload=b"\n".join(raw for raw,_ in case)+b"\n"
    child=subprocess.run(cmd,input=payload,capture_output=True,timeout=10,
                         env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"LANG":"C.UTF-8"},
                         check=False)
    assert child.returncode==0, f"child exit {child.returncode}"
    assert len(child.stdout) <= MAX_LINE*len(case), "unbounded response"
    lines=child.stdout.splitlines()
    checks=[check for _,check in case if check]
    assert len(lines)==len(checks),f"expected {len(checks)} responses, got {len(lines)}"
    for line, check in zip(lines,checks):
        assert len(line)<=MAX_LINE
        check(json.loads(line.decode("utf-8"), object_pairs_hook=no_duplicate))
    print(f"{len(checks)} wire responses; {len(case)-len(checks)} silent notifications")
def no_duplicate(pairs):
    out={}
    for k,v in pairs:
        assert k not in out, "duplicate key in response"
        out[k]=v
    return out
def fail(msg):
    raise AssertionError(msg)
def check_list(obj):
    listed = result(obj,"list")["tools"]
    assert {t["name"] for t in listed} == set(FIXTURE_TOOLS)
    assert len(listed)==2
    for t in listed:
        assert t["inputSchema"] == {"type":"object","properties":{},"additionalProperties":False}
        assert t["annotations"]["readOnlyHint"] is True
def check_call(obj,i,name):
    answer=result(obj,i)
    assert answer.get("isError",False) is False
    assert answer["content"]==[{"type":"text","text":FIXTURE_TOOLS[name]}]

if __name__=="__main__":
    if len(sys.argv)<2:
        raise SystemExit("usage: stdio_conformance.py /absolute/path/native-fixture [args]")
    assert Path(sys.argv[1]).is_absolute(), "specify absolute native executable path"
    main(sys.argv[1:])
