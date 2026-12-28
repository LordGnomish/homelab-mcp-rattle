#!/usr/bin/env python3
"""Independent source-derived explicit row projection cases; no SQL execution or provider."""
import json,sys,subprocess,math,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
exact=json.loads((ROOT/'public-source-answer.json').read_text())
# The raw row is derived from public test's latest POSITION_ROWS, latest STATE_ROWS and TABLES.
seed={'id':1,'name':'Example','model':'3','current_state':'asleep','battery_level':49,'usable_battery_level':48,'rated_range_km':300.0,'est_range_km':290.0,'odometer_km':12345.6,'outside_temp_c':12.5,'inside_temp_c':21.0,'latitude':1.5,'longitude':2.5,'recorded_at_utc':'2026-01-31T11:59:59Z'}
keys=['car_id','name','model','state','battery_level_pct','usable_battery_level_pct','rated_range_km','est_range_km','odometer_km','outside_temp_c','inside_temp_c','latitude','longitude','recorded_at_utc']
def blank(id):return dict.fromkeys(keys)|{'car_id':id}
def req(id,row,**changes):return {'tool':'get_car_status','arguments':{'car_id':id},'fixture':{'query':'get_car_status_v1','bind_car_id':id,'row':row}|changes}
def v(name,request,answer=None,error=None):return {'name':name,'request':request,'expected':{'result':answer,'synthetic':True,'trusted':False,'read_only':True,'write_calls':0} if error is None else {'error':error}}
# Expected full source payload, no invented freshness/SoC validity; old timestamps retained exactly.
assert exact=={'car_id':1,'name':'Example','model':'3','state':'asleep','battery_level_pct':49,'usable_battery_level_pct':48,'rated_range_km':300.0,'est_range_km':290.0,'odometer_km':12345.6,'outside_temp_c':12.5,'inside_temp_c':21.0,'latitude':1.5,'longitude':2.5,'recorded_at_utc':'2026-01-31T11:59:59Z'}
E=[v('exact_public_seed',req(1,seed),exact),v('public_car_without_positions_or_states',req(2,{'id':2}),blank(2)),v('not_found',req(999,None),error='not_found')]
E += [v('zero_values',req(1,{'id':1,'name':'Fixture zero','model':'3','current_state':'online','battery_level':0,'usable_battery_level':0,'rated_range_km':0,'est_range_km':0,'odometer_km':0,'outside_temp_c':0,'inside_temp_c':0,'latitude':0,'longitude':0,'recorded_at_utc':'2026-01-01T15:00:00Z'}),blank(1)|{'name':'Fixture zero','model':'3','state':'online','battery_level_pct':0,'usable_battery_level_pct':0,'rated_range_km':0,'est_range_km':0,'odometer_km':0,'outside_temp_c':0,'inside_temp_c':0,'latitude':0,'longitude':0,'recorded_at_utc':'2026-01-01T15:00:00Z'}),v('old_public_position_unchanged_no_freshness_inference',req(1,seed|{'battery_level':1,'usable_battery_level':0,'rated_range_km':300,'est_range_km':290,'odometer_km':11100,'latitude':1,'longitude':2,'recorded_at_utc':'2026-01-01T15:00:00Z'}),exact|{'battery_level_pct':1,'usable_battery_level_pct':0,'odometer_km':11100,'latitude':1,'longitude':2,'recorded_at_utc':'2026-01-01T15:00:00Z'}),v('signed_temperature_and_coordinates',req(4,{'id':4,'outside_temp_c':-15.5,'latitude':-1.25,'longitude':-2.5,'current_state':'offline'}),blank(4)|{'outside_temp_c':-15.5,'latitude':-1.25,'longitude':-2.5,'state':'offline'}),v('null_and_missing_same_nullable_columns',req(1,{'id':1,'name':None,'battery_level':None,'usable_battery_level':0,'recorded_at_utc':None}),blank(1)|{'usable_battery_level_pct':0}),v('typed_decoder_fallback_wrong_columns',req(1,{'id':1,'name':5,'model':False,'current_state':{},'battery_level':True,'usable_battery_level':32768,'rated_range_km':'0','est_range_km':False,'odometer_km':{},'outside_temp_c':None,'inside_temp_c':[],'latitude':True,'longitude':0.0,'recorded_at_utc':9}),blank(1)|{'longitude':0}),v('legacy_unvalidated_smallint_range_retained_not_trusted',req(1,{'id':1,'battery_level':101,'usable_battery_level':-1}),blank(1)|{'battery_level_pct':101,'usable_battery_level_pct':-1}),v('legacy_id_fallback_when_absent_or_null',req(1,{'id':None,'battery_level':1}),blank(1)|{'battery_level_pct':1}),v('legacy_id_fallback_when_decode_fails',req(1,{'id':'1','battery_level':1}),blank(1)|{'battery_level_pct':1}),v('fixture_mismatch_id_denied',req(1,{'id':2,'battery_level':40}),error='fixture_scope'),v('extra_row_fields_not_disclosed',req(1,seed|{'token':'fictional-ignored','secret':'fictional-ignored','charge_state':'fictional-ignored'}),exact),v('unsafe_fixture_string_fenced_no_url_echo',req(1,{'id':1,'name':'https://example.invalid/?password=fixture'}),error='fixture_scope'),v('malformed_row',req(1,[]),error='upstream')]
for name,id in [('zero_id',0),('negative_id',-1),('i32_overflow',2147483648),('bool_id',True),('float_id',1.0),('null_id',None),('string_id','1')]:E.append(v(name,req(id,None),error='validation'))
E += [v('i32_max_id',req(2147483647,{'id':2147483647}),blank(2147483647)),v('missing_id',{'tool':'get_car_status','arguments':{},'fixture':{'query':'get_car_status_v1','bind_car_id':1,'row':seed}},error='validation'),v('unknown_arg',req(1,seed)|{'arguments':{'car_id':1,'include_secret':True}},error='validation'),v('unknown_write',req(1,seed)|{'tool':'wake_car'},error='validation'),v('wrong_query',req(1,seed,query='SELECT *'),error='validation'),v('wrong_bind',req(1,seed,bind_car_id=2),error='validation'),v('missing_receipt_row',{'tool':'get_car_status','arguments':{'car_id':1},'fixture':{'query':'get_car_status_v1','bind_car_id':1}},error='validation')]
def eq(a,b):
 if type(a) in (int,float) and type(b) in (int,float):return math.isfinite(a) and math.isfinite(b) and a==b
 if type(a)is not type(b):return False
 if type(a)is list:return len(a)==len(b) and all(eq(x,y) for x,y in zip(a,b))
 if type(a)is dict:return set(a)==set(b) and all(eq(a[k],b[k]) for k in a)
 return a==b
if __name__=='__main__':
 if sys.argv[1]=='generate':
  (ROOT/'shared-vectors.json').write_text(json.dumps(E,indent=2)+'\n')
  print(len(E),'independent explicit vectors')
 else:
  exe=Path(sys.argv[1]).resolve();rows=json.loads((ROOT/'shared-vectors.json').read_text());assert eq(rows,E)
  wire=b''.join(json.dumps(x['request'],separators=(',',':')).encode()+b'\n' for x in rows)
  p=subprocess.run([str(exe)],input=wire,capture_output=True,timeout=20,check=True,env={'LANG':'C.UTF-8'});assert not p.stderr
  outs=[json.loads(line) for line in p.stdout.splitlines()];assert len(outs)==len(rows)
  failures=[]
  for x,y in zip(rows,outs):
   if not eq(x['expected'],y):failures.append({'name':x['name'],'expected':x['expected'],'got':y})
  print(json.dumps({'total':len(rows),'pass':len(rows)-len(failures),'full_projections':sum('result' in y for y in outs),'denials':sum('error' in y for y in outs),'failures':failures}));sys.exit(bool(failures))
