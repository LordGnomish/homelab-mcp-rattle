"""Additional Rattle-dialect fixture framing/admission discriminator."""
import json,subprocess,sys
exe=sys.argv[1]
good=b'{"tool":"get_state","arguments":{"entity_id":"light.fixture"},"fixture":{"state":"on"}}'
expected={"call":{"method":"GET","path":"/api/states/light.fixture"},"answer":{"result":{"state":"on"}}}
bad={"error":"validation"};mal={"error":"malformed"}
def run(data,want):
 p=subprocess.run([exe],input=data,capture_output=True,timeout=10,env={'LANG':'C.UTF-8'})
 assert p.returncode==0 and not p.stderr
 actual=[json.loads(i) for i in p.stdout.splitlines()]
 assert actual==want,(actual,want)
cases=[
 ("duplicate_decoded_root_key",b'{"tool":"get_state","t\\u006fol":"get_state","arguments":{"entity_id":"light.fixture"},"fixture":{}}\n',[bad]),
 ("duplicate_nested_field",b'{"tool":"get_state","arguments":{"entity_id":"light.fixture"},"fixture":{"state":"on","state":"off"}}\n',[bad]),
 ("malformed_utf8",good.replace(b'on',b'\xff')+b'\n',[mal]),
 ("malformed_surrogate",good.replace(b'on',b'\\uD800')+b'\n',[mal]),
 ("unfinished_frame",good,[mal]),
 ("maximum_frame",good+b' '*(65536-len(good))+b'\n',[expected]),
 ("oversized_frame_then_valid",good+b' '*(65537-len(good))+b'\n'+good+b'\n',[mal,expected]),
 ("malformed_then_valid",b'{\n'+good+b'\n',[mal,expected]),
 ("nested_url_fence",good.replace(b'"on"',b'["a?b"]')+b'\n',[{"call":expected["call"],"answer":{"error":"fixture_scope"}}]),
 ("unicode_dynamic_name_fence",good.replace(b'"state":"on"',b'"attributes":{"\\u00e4":"fictional"}')+b'\n',[{"call":expected["call"],"answer":{"error":"fixture_scope"}}]),
]
for name,data,want in cases:
 run(data,want);print("PASS",name)
print(f"{len(cases)} Rattle-dialect framing/fence vectors passed; synthetic only")
