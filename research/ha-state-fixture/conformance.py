#!/usr/bin/env python3
"""Independent exact-source ASCII fixture oracle, intentionally limited to safe names and non-URL strings."""
import json,re,subprocess,sys,itertools
from pathlib import Path
R=Path(__file__).resolve().parent
EXE=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else R/'ha-state-fixture'
SW=r'passwords?|passwd|passphrases?|psk|secrets?|token|credentials?|cookies?|passwort|kennwort|geheimzahl|(api|netzwerk|wlan)_?schl(ü|ue?)ssel|[sş]ifre(si)?|parola(s[iı])?|kodu'
SK='access|api|app|auth|encryption|host|license|master|private|public|secret|session|shared|ssh|wg'
SS=r'pwd|passcode|pin_?code|([^_]*[^s_])?pin|t?otp|session_?id|webhook_?(id|url)|(access|alarm|door|lock|security|unlock|user)_?code'
EC=r'status|state|error|err|fault|warning|exit|ret|return|response|result|reason|event|type|country|currency|language|region|area|postal|post|zip|bar|qr|source|colou?r|weather|condition|icon|product|trans|uni|en|de'
FIELD=re.compile(rf'({SW}|({SK})_?key|(^|_)({SS}))\d*(_|$)|(^|_)(pass|authorization)$|codes?_?\d*$|_key\d*(_|$)')
EVERYDAY=re.compile(rf'^_*code_*$|(^|_)(({EC})_?codes?_?\d*|(low|high|by)_pass)$')
def words(s):
 out='';last='_'
 for i,c in enumerate(s):
  if c.isupper() and (last.islower() or last.isupper() and i+1<len(s) and s[i+1].islower()):out+='_'
  out+=(c if c.isalnum() else '_').lower().replace('\u0307','');last=c
 return out.replace('_no_password','')
def secret(s,call=False):
 w=words(s)
 if call and w.strip('_')=='code':return True
 return bool(FIELD.search(w) and not EVERYDAY.search(w))
def has(v):return v is not None and not (type(v) is str and v in ('','unknown','unavailable'))
def hidden(k,v):return v is not None and type(v)is not bool and v!='' and (k.startswith(('x_','X_'))or secret(k))
def plain(v):return not (type(v)is dict and v) and (type(v)is not list or all(plain(x) for x in v))
def known(v):return (any(map(known,v.values())) if type(v)is dict else (not v or any(map(known,v))) if type(v)is list else v is not None)
def source_projection(q):
 a=q.get('arguments');
 if set(q)!={'tool','arguments','fixture'} or q['tool']!='get_state' or type(a)is not dict or set(a)!={'entity_id'} or type(a['entity_id'])is not str or not re.fullmatch(r'[a-z0-9_]{1,64}\.[a-z0-9_]{1,128}',a['entity_id'].strip()):return {'error':'validation'}
 id=a['entity_id'].strip();call={'method':'GET','path':'/api/states/'+id};raw=q['fixture'];fail=lambda e:{'call':call,'answer':{'error':e,**({'status':502} if e=='upstream' else {})}}
 if type(raw)is not dict:return fail('upstream')
 if 'entity_id' in raw and raw['entity_id']!=id:return fail('fixture_scope')
 d,n=id.split('.');attr=raw.get('attributes');title=attr.get('friendly_name','') if type(attr)is dict else ''
 helper=d in {'input_text','text','input_number','input_select','number','select'}
 if helper and type(title)is str and any(ord(c)<32 or ord(c)>126 for c in title):return fail('fixture_scope')
 doubt=(not isinstance(attr,dict) or attr.get('mode')!='text') if d in ('input_text','text') else not isinstance(attr,dict)
 code=helper and (doubt or secret(n,True) or secret(title if type(title)is str else '',True))
 notes={};redacted=False;out={}
 def omit(at,k):notes.setdefault(at,set()).add(k)
 def atom(dst,at,k,v,h=False):
  nonlocal redacted
  if h and has(v):dst[k]='[REDACTED]';redacted=True;return
  if hidden(k,v) or not plain(v):omit(at,k);return
  if type(v)is str and any(c in v for c in ('?','#','@')):raise ValueError
  dst[k]=v
 try:
  for k,v in raw.items():
   if not re.fullmatch(r'[A-Za-z0-9_.\[\]-]{1,100}',k):return fail('fixture_scope')
   if k in ('entity_id','state','last_changed','last_updated','last_reported'):atom(out,'',k,v,k=='state' and code)
   elif k in ('attributes','context'):
    if v is None:out[k]=None
    elif type(v)is dict:
     dst={}
     for sk,sv in v.items():
      if not re.fullmatch(r'[A-Za-z0-9_.\[\]-]{1,100}',sk):return fail('fixture_scope')
      if k=='context' and sk not in ('id','parent_id','user_id'):omit(k,sk);continue
      atom(dst,k,sk,sv,code and k=='attributes' and sk in ('initial','options'))
     out[k]=dst
    else:omit('',k)
   else:omit('',k)
 except ValueError:return fail('fixture_scope')
 if not known(out):return fail('upstream')
 ans={'result':out};groups=[]
 for at,keys in sorted(notes.items()):
  keys=sorted(keys);groups.append(', '.join(keys) if not at else at+'.'+(keys[0] if len(keys)==1 else '{'+','.join(keys)+'}'))
 if groups:ans['note']='Not shown, because secret or not on the list of this tool: '+', '.join(groups)
 if redacted:ans['redaction_note']='[REDACTED] stands where a secret was taken out.'
 return {'call':call,'answer':ans}
C=[]
def add(id,fixture,**kw):C.append({'tool':'get_state','arguments':{'entity_id':id},'fixture':fixture,**kw})
for id,state in [('light.fixture','on'),('light.fixture','off'),('sensor.fixture',0),('sensor.fixture',False),('sensor.fixture',None),('sensor.fixture','unknown'),('sensor.fixture','unavailable')]:
 add(id,{'entity_id':id,'state':state,'last_changed':'2026-01-01T00:00:00Z','last_updated':None,'last_reported':'2026-01-01T00:00:01Z','attributes':{'brightness':0,'mode_enabled':False,'supported_modes':['rgb','ct'],'nested':{'password':'marker-hidden'},'empty':{},'nil':None,'password':'marker-hidden','api_key':'marker-hidden','status_code':'200'},'context':{'id':'fictional-id','parent_id':None,'user_id':'fictional-user','secret':'marker-hidden'},'ignored':'marker-hidden'})
for d,n,mode,title,state in itertools.product(['input_text','text','input_number','input_select','number','select'],['fixture','door_pin','guest_wifi_password','code','status_code'],['text','password'],['Fixture','Door PIN'],['unknown','unavailable','',0,'marker-secret']):
 id=d+'.'+n;add(id,{'entity_id':id,'state':state,'attributes':{'mode':mode,'friendly_name':title,'initial':'marker-secret','options':['marker-secret']}})
for k in ['password','api_key','wifiPassword','token','credential','cookies','passwort','kennwort','pin','doorPIN','webhook_url','session_id','secret','x_private','X_hidden','status_code','code','keyboard','spin','mapping','cpu','no_password','wifi_no_password','low_pass','apiKey','guest_pin2','code2']:
 for v in ['fictional-marker',0,False,None,'']:
  add('sensor.fixture',{'entity_id':'sensor.fixture','attributes':{k:v}})
for k in ['door_code_12','status_code_12','doorcode12','statuscode12','secret_key','x_access','X_access','apikey2','api_key2','monkey','key','wifi_key','pin_code','pin_code2','pin_123','totp2','alarm_code','door_lock_code','no_password2','wifi_no_password2','api_schluessel','netzwerk_schlussel','wlan_schluessel','schluessel','schlussel','superpassword','superpasswd','password_reset','api_signature','passwords','token_type','authorization','host_key','hostkey','publicKey','door_code_','door_code_field','allow_code','accesscode2','session_id2','webhook_id2','source_code','lowpass','by_pass','high_pass','access_code_0','status_code_0','code_0','pin_field','login_key','apikey_type','host_key_12','secret_code','status_code_','clock_pin','notspin','spin2','spinning','security_code']:
 add('sensor.fixture',{'entity_id':'sensor.fixture','attributes':{k:'fictional-marker'}})
for x in ['','LIGHT.fixture','light/fake','light.fixture/other','light.foo.bar','x'*65+'.fixture','light.'+'a'*129,'light.fixture?x=y','light.','a.\x00','-a.b']:
 add(x,{'entity_id':'light.fixture','state':'fixture'})
add('  light.fixture\u3000',{'entity_id':'light.fixture','state':'on'})
for x in [{}, {'wrong_field':'marker-secret'}, {'state':None},{'state':[]},{'entity_id':'another.fixture','state':'marker-secret'},{'state':'https://example.invalid/?password=marker-secret'},[],None,42]:add('light.fixture',x)
C += [{'tool':'call_service','arguments':{},'fixture':{}},{'tool':'get_state','arguments':{},'fixture':{}},{'tool':'get_state','arguments':{'entity_id':'light.fixture','extra':0},'fixture':{}},{'tool':'get_state','arguments':{'entity_id':0},'fixture':{}}]
p=subprocess.run([str(EXE)],input=b''.join(json.dumps(q,ensure_ascii=False).encode()+b'\n' for q in C),capture_output=True,timeout=30,env={'LANG':'C.UTF-8'});assert p.returncode==0,p.stderr
outs=[json.loads(line) for line in p.stdout.splitlines()];assert len(outs)==len(C)
failures=[]
for i,(q,actual) in enumerate(zip(C,outs)):
 want=source_projection(q)
 if actual!=want:failures.append({'case':i,'input':q,'expected':want,'actual':actual})
report={'total':len(C),'pass':len(C)-len(failures),'validation_no_call':sum('call' not in a for a in outs),'synthetic_get_receipts':sum('call' in a for a in outs),'failures':failures};print(json.dumps(report,ensure_ascii=False));sys.exit(bool(failures))
