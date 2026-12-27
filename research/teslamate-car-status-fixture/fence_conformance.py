"""Candidate-only bounded numeric and parser fences; shared 29 cases remain unchanged."""
import json,subprocess,sys
def req(row):return {"tool":"get_car_status","arguments":{"car_id":1},"fixture":{"query":"get_car_status_v1","bind_car_id":1,"row":{"id":1}|row}}
blank=dict.fromkeys(["car_id","name","model","state","battery_level_pct","usable_battery_level_pct","rated_range_km","est_range_km","odometer_km","outside_temp_c","inside_temp_c","latitude","longitude","recorded_at_utc"])|{"car_id":1}
base={"result":blank,"synthetic":True,"trusted":False,"read_only":True,"write_calls":0}
cases=[
("f64_exponent_scope",json.dumps(req({"latitude":1e-7})),{"error":"fixture_scope"}),
("f64_precision_scope",json.dumps(req({"outside_temp_c":0.1234567})),{"error":"fixture_scope"}),
("f64_magnitude_scope",json.dumps(req({"odometer_km":1000000001})),{"error":"fixture_scope"}),
("unknown_numeric_not_emitted",json.dumps(req({"unknown":1e-99})),base),
("duplicate_argument",json.dumps(req({})).replace('"car_id": 1','"car_id":1,"car_id":1'),{"error":"validation"}),
("bad_json","{",{"error":"malformed"}),
("oversize"," "*65537,{"error":"malformed"}),
]
p=subprocess.run([sys.argv[1]],input="".join(row[1]+"\n" for row in cases),text=True,capture_output=True,timeout=10,check=True)
lines=p.stdout.splitlines();assert len(lines)==len(cases)
for (name,_,expect),line in zip(cases,lines):
 assert json.loads(line)==expect,(name,line,expect)
 print("PASS",name)
print(f"{len(cases)}/{len(cases)} candidate-only parser/decimal process fences")
