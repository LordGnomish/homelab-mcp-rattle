"""Independent fixture CLI admission and exact registry output schema checks."""
import json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
exe=str(ROOT/'modern-rattle')
for args in ([],['--protocol','2025-11-25'],['--protocol','2026-07-28','--unknown']):
    p=subprocess.run([exe]+args,input=b'',capture_output=True,timeout=5,env={'LANG':'C.UTF-8'})
    assert p.returncode==2 and not p.stdout and not p.stderr,(args,p)
m={'io.modelcontextprotocol/protocolVersion':'2026-07-28','io.modelcontextprotocol/clientCapabilities':{}}
q={'jsonrpc':'2.0','id':1,'method':'tools/list','params':{'_meta':m}}
r=subprocess.run([exe,'--protocol','2026-07-28','--fixture-receipt'],input=json.dumps(q).encode()+b'\n',capture_output=True,timeout=5,env={'LANG':'C.UTF-8'},check=True)
t=json.loads(r.stdout)['result']['tools'][0]
assert t['outputSchema']==json.loads((ROOT/'schemas/metric-catalog-1.0.schema.json').read_text())
assert json.loads(r.stderr)=={'protocol':'2026-07-28','synthetic_provider_calls':0,'network':False}
print(json.dumps({'cli_denials':3,'registry_schema_exact':True,'synthetic_provider_calls':0,'failures':[]}))
