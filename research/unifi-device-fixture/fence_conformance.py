"""Candidate-only malformed/strict finite decimal parser fence discriminators."""
import json,subprocess,sys
def req(body):return {"tool":"get_device_details","arguments":{"device_id":"dev-001"},"fixture":{"default_site_id":"site-default-001","sites":None,"device":{"status":200,"body":body}}}
D=[{"method":"GET","path":"/proxy/network/integration/v1/sites/site-default-001/devices/dev-001"}]
def error(code,calls=[]):return {"calls":calls,"answer":{"error":code}}
cases=[
("projected_exponent_scope",json.dumps(req({"id":"dev-001","name":1e-9})),error("fixture_scope",D)),
("projected_precision_scope",json.dumps(req({"id":"dev-001","name":0.1234567})),error("fixture_scope",D)),
("projected_magnitude_scope",json.dumps(req({"id":"dev-001","name":1000000001})),error("fixture_scope",D)),
("unknown_number_not_emitted",json.dumps(req({"id":"dev-001","unknown":1e99})),{"calls":D,"answer":{"result":{"id":"dev-001"},"omitted":["unknown"]}}),
("duplicate_argument",json.dumps(req({"id":"dev-001"})).replace('"device_id": "dev-001"','"device_id":"dev-001","device_id":"dev-001"'),error("validation")),
("bad_json","{",error("malformed")),
("oversize"," "*65537,error("malformed")),
]
p=subprocess.run([sys.argv[1]],input="".join(row[1]+"\n" for row in cases),text=True,capture_output=True,timeout=10,check=True)
lines=p.stdout.splitlines();assert len(lines)==len(cases)
for (name,_,expect),line in zip(cases,lines):
 assert json.loads(line)==expect,(name,line,expect)
 print("PASS",name)
print(f"{len(cases)}/{len(cases)} candidate-only parser/decimal process fences")
