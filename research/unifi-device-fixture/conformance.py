#!/usr/bin/env python3
"""Independent explicit fictional source vectors, no network or private device data."""
import json,sys,subprocess,re,math,urllib.parse
from pathlib import Path
R=Path(__file__).resolve().parent
BASE='/proxy/network/integration/v1'
def call(path):return {'method':'GET','path':BASE+path}
def enc(s):return urllib.parse.quote(s,safe='-_.~')
def devpath(site,did):return call('/sites/'+enc(site)+'/devices/'+enc(did))
seed=json.loads((R/'public-source-seed.json').read_text())
def req(did='dev-001',site=None,default='site-default-001',sites=None,device=None,args=None):
 return {'tool':'get_device_details','arguments':args if args is not None else ({'device_id':did}|({'site_id':site} if site is not None else {})),'fixture':{'default_site_id':default,'sites':sites,'device':device if device is not None else {'status':200,'body':seed}}}
def response(calls,answer):return {'calls':calls,'answer':answer}
def err(code,calls=[]):return response(calls,{'error':code})
def ok(calls,result,omitted=[]):return response(calls,{'result':result,'omitted':sorted(set(omitted))})
E=[]
def v(name,request,expected):E.append({'name':name,'request':request,'expected':expected})
v('exact_public_default_site_seed',req(),ok([devpath('site-default-001','dev-001')],seed))
v('explicit_site_overrides_default',req(site=' site:demo '),ok([devpath('site:demo','dev-001')],seed))
v('explicit_percent_encoding',req(did='dev:01',site='Site / #?%'),ok([devpath('Site / #?%','dev:01')],seed))
v('explicit_utf8_percent_encoding',req(site='\u00dc site'),ok([devpath('\u00dc site','dev-001')],seed))
v('whitespace_trim_device_and_site',req(did='\u3000dev-001\u00a0',site='\u3000site-2\u00a0'),ok([devpath('site-2','dev-001')],seed))
v('blank_explicit_uses_default',req(site='  '),ok([devpath('site-default-001','dev-001')],seed))
v('null_site_console_ignored',req(args={'device_id':'dev-001','site_id':None,'console_id':'ignored-console'}),ok([devpath('site-default-001','dev-001')],seed))
v('default_site_not_trimmed_source',req(default=' site-default '),ok([devpath(' site-default ','dev-001')],seed))
v('discovery_first_site_only',req(default=None,sites={'status':200,'body':{'data':[{'id':'first-site','name':'Fictional A'},{'id':'second-site'}]}}),ok([call('/sites'),devpath('first-site','dev-001')],seed))
v('explicit_site_skips_discovery',req(site='override',default=None,sites={'status':503,'body':{}}),ok([devpath('override','dev-001')],seed))
for name,body in [('empty_sites',{'data':[]}),('missing_sites_data',{}),('wrong_sites_data',{'data':{}}),('first_missing_id_not_second',{'data':[{}, {'id':'later'}]}),('first_nontext_id',{'data':[{'id':1}]})]:v(name,req(default=None,sites={'status':200,'body':body}),err('not_found',[call('/sites')]))
v('site_gateway_200_meta_error',req(default=None,sites={'status':200,'body':{'meta':{'rc':'error','msg':'fictional-ignored'},'data':[{'id':'site'}]}}),err('upstream',[call('/sites')]))
v('site_http_error',req(default=None,sites={'status':503,'body':{}}),err('upstream',[call('/sites')]))
v('device_gateway_200_meta_error',req(device={'status':200,'body':{'meta':{'rc':'error','msg':'fictional-ignored'},'id':'dev-001'}}),err('upstream',[devpath('site-default-001','dev-001')]))
v('device_http_404',req(device={'status':404,'body':{'message':'fixture ignored'}}),err('upstream',[devpath('site-default-001','dev-001')]))
# Exact DEVICE_FIELDS nested shape and omission behavior for safe lexical fixture profile.
full={'id':'dev-001','name':'example-switch','model':'fictional-model','macAddress':'02:00:00:00:00:01','ipAddress':'192.0.2.10','state':'ONLINE','firmwareVersion':'fixture-1','firmwareUpdatable':False,'supported':True,'adoptedAt':'2026-01-01T00:00:00Z','provisionedAt':None,'configurationId':'configuration-1','features':{'accessPoint':True,'switching':{'lags':[{'id':'lag-1','portIdxs':[1,2],'metadata':{'origin':'USER_DEFINED','source':'fixture','token':'fictional-hidden'},'password':'fictional-hidden'}],'unlisted':'fictional-hidden'},'unknownFeature':'fictional-hidden'},'interfaces':{'ports':[{'idx':0,'state':'UP','connector':'RJ45','speedMbps':0,'maxSpeedMbps':1000,'poe':{'enabled':False,'state':'OFF','standard':'fixture','type':'fixture','secret':'fictional-hidden'},'secret':'fictional-hidden'}],'radios':[{'frequencyGHz':5,'channel':0,'channelWidthMHz':80,'wlanStandard':'fixture','txPowerMode':'fixture','token':'fictional-hidden'}],'unknownInterface':'fictional-hidden'},'uplink':{'deviceId':'uplink-fictional','other':'fictional-hidden'},'privateKey':'fictional-hidden','unknown':'fictional-hidden'}
clean=json.loads(json.dumps(full));omitted=['features.switching.lags[].metadata.token','features.switching.lags[].password','features.switching.unlisted','features.unknownFeature','interfaces.ports[].poe.secret','interfaces.ports[].secret','interfaces.radios[].token','interfaces.unknownInterface','uplink.other','privateKey','unknown']
del clean['features']['switching']['lags'][0]['metadata']['token'];del clean['features']['switching']['lags'][0]['password'];del clean['features']['switching']['unlisted'];del clean['features']['unknownFeature'];del clean['interfaces']['ports'][0]['poe']['secret'];del clean['interfaces']['ports'][0]['secret'];del clean['interfaces']['radios'][0]['token'];del clean['interfaces']['unknownInterface'];del clean['uplink']['other'];del clean['privateKey'];del clean['unknown']
D=[devpath('site-default-001','dev-001')]
v('nested_source_allowlist_and_omissions',req(device={'status':200,'body':full}),ok(D,clean,omitted))
v('paged_projection_and_omissions',req(device={'status':200,'body':{'data':[full,{'id':'other-fixture','extra':0}],'count':2,'offset':0,'limit':20,'totalCount':2,'extra':'fictional-hidden'}}),ok(D,{'data':[clean,{'id':'other-fixture'}],'count':2,'offset':0,'limit':20,'totalCount':2},['extra','data[].extra']+['data[].'+x for x in omitted]))
v('bare_list_projection',req(device={'status':200,'body':[{'id':'a','extra':0},{'id':'b','extra':1}]}),ok(D,[{'id':'a'},{'id':'b'}],['[].extra']))
v('valid_empty_list',req(device={'status':200,'body':[]}),ok(D,[]))
v('valid_empty_page',req(device={'status':200,'body':{'data':[],'count':0}}),ok(D,{'data':[],'count':0}))
v('all_unknown_is_error',req(device={'status':200,'body':{'unknown':'fictional-hidden'}}),err('upstream',D))
v('known_zero_false_null_and_empty',req(device={'status':200,'body':{'name':'','firmwareUpdatable':False,'supported':None,'interfaces':{'ports':[]},'model':None}}),ok(D,{'name':'','firmwareUpdatable':False,'supported':None,'interfaces':{'ports':[]},'model':None}))
v('nested_nonempty_leaf_omission',req(device={'status':200,'body':{'id':'dev-001','name':{'unexpected':'fictional-hidden'},'uplink':{'deviceId':{'nested':'fictional-hidden'}},'features':{'accessPoint':{'secret':'fictional-hidden'}}}}),ok(D,{'id':'dev-001','uplink':{},'features':{}},['name','uplink.deviceId','features.accessPoint']))
v('url_value_fence',req(device={'status':200,'body':{'id':'dev-001','name':'https://example.invalid/?password=fixture'}}),err('fixture_scope',D))
for name,bad in [('raw_traversal','../evil'),('slash','x/y'),('backslash','x\\y'),('double_dot','a..b'),('percent_escape','dev%2F0'),('empty_id',''),('long_id','x'*129),('control_id','x\x00'),('unicode_id','ü'),('question_id','a?b')]:v(name,req(did=bad),err('validation'))
v('max_device_id',req(did='x'*128),ok([devpath('site-default-001','x'*128)],seed))
v('wrong_type_id',req(args={'device_id':0}),err('validation'))
v('missing_id',req(args={}),err('validation'))
v('unknown_arg',req(args={'device_id':'dev-001','write':True}),err('validation'))
v('wrong_type_site',req(args={'device_id':'dev-001','site_id':1}),err('validation'))
v('wrong_type_console',req(args={'device_id':'dev-001','console_id':False}),err('validation'))
v('wrong_tool',req()|{'tool':'update_switch_port'},err('validation'))
v('site_dot_segment_fixture_fence',req(site='..'),err('fixture_scope'))
v('site_control_fixture_fence',req(site='a\x01b'),err('fixture_scope'))
v('site_length_fixture_fence',req(site='x'*257),err('fixture_scope'))
v('discovered_empty_id_fixture_fence',req(default=None,sites={'status':200,'body':{'data':[{'id':''}]}}),err('fixture_scope',[call('/sites')]))
def eq(a,b):
 if type(a) in (int,float) and type(b) in (int,float):return math.isfinite(a) and math.isfinite(b) and a==b
 if type(a)is not type(b):return False
 if type(a)is dict:return set(a)==set(b) and all(eq(a[k],b[k]) for k in a)
 if type(a)is list:return len(a)==len(b) and all(eq(x,y) for x,y in zip(a,b))
 return a==b
if __name__=='__main__':
 if sys.argv[1]=='generate':(R/'shared-vectors.json').write_text(json.dumps(E,indent=2,ensure_ascii=False)+'\n');print(len(E),'independent explicit vectors')
 else:
  rows=json.loads((R/'shared-vectors.json').read_text());assert eq(rows,E);exe=Path(sys.argv[1]).resolve();wire=b''.join(json.dumps(x['request'],ensure_ascii=False,separators=(',',':')).encode()+b'\n' for x in rows)
  p=subprocess.run([str(exe)],input=wire,capture_output=True,timeout=30,check=True,env={'LANG':'C.UTF-8'});assert not p.stderr
  outs=[json.loads(line) for line in p.stdout.splitlines()];assert len(outs)==len(rows)
  failures=[{'name':x['name'],'expected':x['expected'],'got':y} for x,y in zip(rows,outs) if not eq(x['expected'],y)]
  print(json.dumps({'total':len(rows),'pass':len(rows)-len(failures),'full_projections':sum('result' in y.get('answer',{}) for y in outs),'denials':sum('error' in y.get('answer',{}) for y in outs),'synthetic_GET_receipts':sum(len(y.get('calls',[])) for y in outs),'failures':failures}));sys.exit(bool(failures))
