"""Rattle candidate-only decimal scope and parser fences; same 21 shared cases separate."""
import json,subprocess,sys
def req(body): return {"tool":"get_energy_summary","arguments":{},"fixture":{"method":"GET","path":"/api/state","status":200,"response_body":{"loadpoints":[]}|body}}
cases=[
("exponent_escape",json.dumps(req({"pvPower":1e-7})),{"error":"fixture_scope"}),
("precision_escape",json.dumps(req({"pvPower":0.1234567})),{"error":"fixture_scope"}),
("magnitude_escape",json.dumps(req({"gridPower":1000000001})),{"error":"fixture_scope"}),
("unseen_extra_number_fenced",json.dumps(req({"pvPower":5,"unknown":1000000001})),{"error":"fixture_scope"}),
("duplicate",json.dumps(req({})).replace('"loadpoints": []','"loadpoints":[],"loadpoints":[]'),{"error":"validation"}),
("bad_json","{",{"error":"malformed"}),
("oversize"," "*65537,{"error":"malformed"}),
]
p=subprocess.run([sys.argv[1]],input="".join(row[1]+"\n" for row in cases),text=True,capture_output=True,timeout=10,check=True)
lines=p.stdout.splitlines();assert len(lines)==len(cases)
for (name,_,expect),line in zip(cases,lines):
 assert json.loads(line)==expect,(name,line,expect)
 print("PASS",name)
print(f"{len(cases)}/{len(cases)} candidate-only process fences")
