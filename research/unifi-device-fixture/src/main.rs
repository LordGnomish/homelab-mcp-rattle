// Rattle Rust dialect synthetic-only UniFi device projection fixture.
// Parser adapted from audited Rattle stdio fixture e91710219f12047176238ae34b0909d6263d47dc.
use std::io::{self, Read, Write};
const MAX_LINE: usize=65536;
const MAX_DEPTH: usize=16;
const MAX_MEMBERS: usize=128;
const MAX_ARRAY: usize=512;
const MAX_NODES: usize=8192;
const BAD: &[u8]=b"{\"error\":\"validation\"}";
const UPSTREAM: &[u8]=b"{\"error\":\"upstream\"}";
const MALFORMED: &[u8]=b"{\"error\":\"malformed\"}";
enum Value {
    Null,
    Boolean(bool),
    Number(Vec<u8>),
    Text(Vec<u8>),
    Array(Vec<Value>),
    Object(Vec<(Vec<u8>, Value)>),
}
#[derive(Clone, Copy)]
enum JsonError { Parse, Limit, Duplicate, Bound }
struct Parser<'a> {
    text: &'a [u8],
    at: usize,
    nodes: usize,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> Option<u8> {
        if self.at < self.text.len() { Some(self.text[self.at]) } else { None }
    }
    fn take(&mut self) -> Result<u8, JsonError> {
        match self.peek() {
            Some(b) => { self.at += 1; Ok(b) }
            None => Err(JsonError::Parse),
        }
    }
    fn ws(&mut self) {
        while let Some(b) = self.peek() {
            if b == b' ' || b == b'\t' || b == b'\n' || b == b'\r' { self.at += 1; }
            else { break; }
        }
    }
    fn accept(&mut self, want: u8) -> bool {
        if self.peek() == Some(want) { self.at += 1; true } else { false }
    }
    fn expect(&mut self, want: u8) -> Result<(), JsonError> {
        if self.accept(want) { Ok(()) } else { Err(JsonError::Parse) }
    }
    fn word(&mut self, word: &[u8]) -> Result<(), JsonError> {
        for b in word { self.expect(*b)?; }
        Ok(())
    }
    fn hex4(&mut self) -> Result<u32, JsonError> {
        let mut n: u32 = 0;
        for _ in 0..4 {
            let b = self.take()?;
            let d = if b >= b'0' && b <= b'9' { b - b'0' }
                else if b >= b'a' && b <= b'f' { b - b'a' + 10 }
                else if b >= b'A' && b <= b'F' { b - b'A' + 10 }
                else { return Err(JsonError::Parse); };
            n = n * 16 + d as u32;
        }
        Ok(n)
    }
    fn string(&mut self) -> Result<Vec<u8>, JsonError> {
        self.expect(b'"')?;
        let mut out: Vec<u8> = Vec::new();
        loop {
            let b = self.take()?;
            if b == b'"' { return Ok(out); }
            if b < 0x20 { return Err(JsonError::Parse); }
            if b != b'\\' { out.push(b); continue; }
            match self.take()? {
                b'"' => out.push(b'"'),
                b'\\' => out.push(b'\\'),
                b'/' => out.push(b'/'),
                b'b' => out.push(8),
                b'f' => out.push(12),
                b'n' => out.push(10),
                b'r' => out.push(13),
                b't' => out.push(9),
                b'u' => {
                    let mut cp = self.hex4()?;
                    if cp >= 0xd800 && cp <= 0xdbff {
                        self.expect(b'\\')?;
                        self.expect(b'u')?;
                        let low = self.hex4()?;
                        if low < 0xdc00 || low > 0xdfff { return Err(JsonError::Parse); }
                        cp = 0x10000 + (cp - 0xd800) * 1024 + (low - 0xdc00);
                    } else if cp >= 0xdc00 && cp <= 0xdfff {
                        return Err(JsonError::Parse);
                    }
                    append_utf8(&mut out, cp);
                }
                _ => return Err(JsonError::Parse),
            }
        }
    }
    fn digits(&mut self) -> bool {
        let start = self.at;
        while let Some(b) = self.peek() {
            if !digit(b) { break; }
            self.at += 1;
        }
        self.at != start
    }
    fn number(&mut self) -> Result<Value, JsonError> {
        let start = self.at;
        self.accept(b'-');
        if self.accept(b'0') {
            if let Some(b) = self.peek() {
                if digit(b) { return Err(JsonError::Parse); }
            }
        } else if !self.digits() {
            return Err(JsonError::Parse);
        }
        if self.accept(b'.') && !self.digits() { return Err(JsonError::Parse); }
        if self.accept(b'e') || self.accept(b'E') {
            if !self.accept(b'+') { self.accept(b'-'); }
            if !self.digits() { return Err(JsonError::Parse); }
        }
        Ok(Value::Number(self.text[start..self.at].to_vec()))
    }
    fn value(&mut self, depth: usize) -> Result<Value, JsonError> {
        if depth > MAX_DEPTH || self.nodes >= MAX_NODES { return Err(JsonError::Limit); }
        self.nodes += 1;
        self.ws();
        match self.peek() {
            Some(b'n') => { self.word(b"null")?; Ok(Value::Null) }
            Some(b't') => { self.word(b"true")?; Ok(Value::Boolean(true)) }
            Some(b'f') => { self.word(b"false")?; Ok(Value::Boolean(false)) }
            Some(b'"') => Ok(Value::Text(self.string()?)),
            Some(b'[') => {
                self.expect(b'[')?; self.ws();
                let mut items: Vec<Value> = Vec::new();
                if self.accept(b']') { return Ok(Value::Array(items)); }
                loop {
                    if items.len() >= MAX_ARRAY { return Err(JsonError::Bound); }
                    items.push(self.value(depth + 1)?);
                    self.ws();
                    if self.accept(b']') { return Ok(Value::Array(items)); }
                    self.expect(b',')?; self.ws();
                }
            }
            Some(b'{') => {
                self.expect(b'{')?; self.ws();
                let mut fields: Vec<(Vec<u8>, Value)> = Vec::new();
                if self.accept(b'}') { return Ok(Value::Object(fields)); }
                loop {
                    if fields.len() >= MAX_MEMBERS { return Err(JsonError::Bound); }
                    let key = self.string()?;
                    for entry in &fields {
                        if entry.0 == key { return Err(JsonError::Duplicate); }
                    }
                    self.ws(); self.expect(b':')?;
                    let value = self.value(depth + 1)?;
                    fields.push((key,value));
                    self.ws();
                    if self.accept(b'}') { return Ok(Value::Object(fields)); }
                    self.expect(b',')?; self.ws();
                }
            }
            Some(b) if b == b'-' || digit(b) => self.number(),
            _ => Err(JsonError::Parse),
        }
    }
}
fn digit(b: u8) -> bool { b >= b'0' && b <= b'9' }
fn append_utf8(out: &mut Vec<u8>, cp: u32) {
    if cp < 0x80 { out.push(cp as u8); }
    else if cp < 0x800 {
        out.push((0xc0 | (cp >> 6)) as u8);
        out.push((0x80 | (cp & 0x3f)) as u8);
    } else if cp < 0x10000 {
        out.push((0xe0 | (cp >> 12)) as u8);
        out.push((0x80 | ((cp >> 6) & 0x3f)) as u8);
        out.push((0x80 | (cp & 0x3f)) as u8);
    } else {
        out.push((0xf0 | (cp >> 18)) as u8);
        out.push((0x80 | ((cp >> 12) & 0x3f)) as u8);
        out.push((0x80 | ((cp >> 6) & 0x3f)) as u8);
        out.push((0x80 | (cp & 0x3f)) as u8);
    }
}
fn utf8_ok(bytes: &[u8]) -> bool {
    let mut at = 0;
    while at < bytes.len() {
        let lead = bytes[at];
        at += 1;
        if lead < 0x80 { continue; }
        let (remaining, lo, hi) = if lead >= 0xc2 && lead <= 0xdf { (1,0x80,0xbf) }
            else if lead == 0xe0 { (2,0xa0,0xbf) }
            else if lead >= 0xe1 && lead <= 0xec { (2,0x80,0xbf) }
            else if lead == 0xed { (2,0x80,0x9f) }
            else if lead >= 0xee && lead <= 0xef { (2,0x80,0xbf) }
            else if lead == 0xf0 { (3,0x90,0xbf) }
            else if lead >= 0xf1 && lead <= 0xf3 { (3,0x80,0xbf) }
            else if lead == 0xf4 { (3,0x80,0x8f) }
            else { return false; };
        if bytes.len() - at < remaining { return false; }
        let first = bytes[at];
        if first < lo || first > hi { return false; }
        for i in 1..remaining {
            let b = bytes[at+i];
            if b < 0x80 || b > 0xbf { return false; }
        }
        at += remaining;
    }
    true
}
fn decode(bytes: &[u8]) -> Result<Value, JsonError> {
    if bytes.len() > MAX_LINE { return Err(JsonError::Limit); }
    if !utf8_ok(bytes) { return Err(JsonError::Parse); }
    let mut p = Parser { text: bytes, at: 0, nodes: 0 };
    let value = p.value(0)?;
    p.ws();
    if p.at != bytes.len() { return Err(JsonError::Parse); }
    Ok(value)
}
fn get<'a>(v: &'a Value, key: &[u8]) -> Option<&'a Value> {
    if let Value::Object(fields) = v {
        for entry in fields {
            if entry.0.as_slice() == key { return Some(&entry.1); }
        }
    }
    None
}
fn text(v: Option<&Value>, want: &[u8]) -> bool {
    match v { Some(Value::Text(s)) => s.as_slice() == want, _ => false }
}
fn allowed(v: &Value, names: &[&[u8]]) -> bool {
    if let Value::Object(fields) = v {
        for entry in fields {
            let mut found = false;
            for name in names {
                if entry.0.as_slice() == *name { found = true; break; }
            }
            if !found { return false; }
        }
        true
    } else { false }
}
fn push_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    for b in bytes { out.push(*b); }
}
fn encode_string(out: &mut Vec<u8>, value: &[u8]) {
    let hex=b"0123456789abcdef";
    out.push(b'"');
    for b in value {
        if *b==b'"' || *b==b'\\' {
            out.push(b'\\');
            out.push(*b);
        } else if *b<32 {
            push_bytes(out,b"\\u00");
            out.push(hex[(*b >> 4) as usize]);
            out.push(hex[(*b & 15) as usize]);
        } else { out.push(*b); }
    }
    out.push(b'"');
}
const FENCE: &[u8]=b"{\"error\":\"fixture_scope\"}";
fn member(names: &[&[u8]], key: &[u8]) -> bool {
    for name in names { if *name == key { return true; } }
    false
}
fn contains(bytes: &[u8], part: &[u8]) -> bool {
    if part.len()>bytes.len() { return false; }
    for i in 0..(bytes.len()-part.len()+1) {
        if &bytes[i..i+part.len()]==part { return true; }
    }
    false
}
fn safe_name(name: &[u8]) -> bool {
    if name.is_empty() || name.len()>100 { return false; }
    for b in name {
        if !(digit(*b) || (*b>=b'A' && *b<=b'Z') || (*b>=b'a' && *b<=b'z') || *b==b'_' || *b==b'-' || *b==b'.' || *b==b'[' || *b==b']') { return false; }
    }
    true
}
// Conservative fixture-only finite decimal scope; no numerical interpretation.
fn bounded_decimal(raw:&[u8])->bool {
    if raw.is_empty(){return false;}
    let mut at=0usize;if raw[0]==b'-'{at=1;}
    let mut whole=0u64;let mut whole_digits=0usize;
    while at<raw.len()&&digit(raw[at]){
        if whole_digits>=10{return false;}
        whole=whole*10+(raw[at]-b'0')as u64;
        whole_digits+=1;at+=1;
        if whole>1000000000{return false;}
    }
    if whole_digits==0{return false;}
    if at<raw.len()&&raw[at]==b'.'{
        at+=1;let mut digits=0usize;
        while at<raw.len()&&digit(raw[at]){
            if digits>=6||whole==1000000000&&raw[at]!=b'0'{return false;}
            digits+=1;at+=1;
        }
        if digits==0{return false;}
    }
    at==raw.len()
}
fn safe_atom(v: &Value) -> bool {
    match v {
        Value::Array(_) => false,
        Value::Object(_) => false,
        Value::Number(raw)=>bounded_decimal(raw.as_slice()),
        Value::Text(s) => {
            if s.len()>1024 || contains(s.as_slice(),b"[REDACTED]") { return false; }
            for b in s { if *b<32 || *b==127 || *b==b'?' || *b==b'#' || *b==b'@' { return false; } }
            true
        },
        _ => true,
    }
}
fn encode_atom(out: &mut Vec<u8>, v: &Value) {
    match v {
        Value::Null => push_bytes(out,b"null"),
        Value::Boolean(b) => { if *b { push_bytes(out,b"true"); } else { push_bytes(out,b"false"); } },
        Value::Number(s) => push_bytes(out,s.as_slice()),
        Value::Text(s) => encode_string(out,s.as_slice()),
        _ => (),
    }
}
fn whitespace_width(b: &[u8], i: usize) -> usize {
    if i>=b.len() { return 0; }
    let a=b[i];
    if a==32 || (a>=9 && a<=13) { return 1; }
    if i+1<b.len() && a==194 && (b[i+1]==133 || b[i+1]==160) { return 2; }
    if i+2>=b.len() { return 0; }
    let x=b[i+1];
    let y=b[i+2];
    if a==225 && x==154 && y==128 { return 3; }
    if a==226 && x==128 && ((y>=128 && y<=138) || y==168 || y==169 || y==175) { return 3; }
    if a==226 && x==129 && y==159 { return 3; }
    if a==227 && x==128 && y==128 { return 3; }
    0
}
fn trim_rust(v: &[u8]) -> &[u8] {
    let mut lo=0;
    let mut hi=v.len();
    loop {
        let w=whitespace_width(v,lo);
        if w==0 || lo+w>hi { break; }
        lo+=w;
    }
    loop {
        if hi<=lo { break; }
        let mut start=hi-1;
        while start>lo && v[start]>=128 && v[start]<=191 { start-=1; }
        let w=whitespace_width(v,start);
        if w==0 || start+w!=hi { break; }
        hi=start;
    }
    &v[lo..hi]
}
// Exact DEVICE_FIELDS and PAGE_FIELDS represented as a bounded path trie.
const LEAF:u32=0; const DEVICE:u32=1; const FEATURES:u32=2; const INTERFACES:u32=3;
const SWITCHING:u32=4; const LAGS:u32=5; const METADATA:u32=6; const PORTS:u32=7;
const POE:u32=8; const RADIOS:u32=9; const UPLINK:u32=10; const PAGE:u32=11;
fn leaf_allowed(schema:u32)->bool {schema==LEAF||schema==FEATURES||schema==INTERFACES||schema==SWITCHING}
fn child_schema(schema:u32,k:&[u8])->Option<u32> {
    if schema==DEVICE {
        if member(&[b"id",b"name",b"model",b"macAddress",b"ipAddress",b"state",b"firmwareVersion",b"firmwareUpdatable",b"supported",b"adoptedAt",b"provisionedAt",b"configurationId"],k){return Some(LEAF);}
        if k==b"features"{return Some(FEATURES);}if k==b"interfaces"{return Some(INTERFACES);}if k==b"uplink"{return Some(UPLINK);}
    }
    if schema==FEATURES {if k==b"accessPoint"{return Some(LEAF);}if k==b"switching"{return Some(SWITCHING);}}
    if schema==SWITCHING && k==b"lags"{return Some(LAGS);}
    if schema==LAGS {if member(&[b"id",b"portIdxs"],k){return Some(LEAF);}if k==b"metadata"{return Some(METADATA);}}
    if schema==METADATA && member(&[b"origin",b"source"],k){return Some(LEAF);}
    if schema==INTERFACES {if k==b"ports"{return Some(PORTS);}if k==b"radios"{return Some(RADIOS);}}
    if schema==PORTS {if member(&[b"idx",b"state",b"connector",b"speedMbps",b"maxSpeedMbps"],k){return Some(LEAF);}if k==b"poe"{return Some(POE);}}
    if schema==POE && member(&[b"enabled",b"state",b"standard",b"type"],k){return Some(LEAF);}
    if schema==RADIOS && member(&[b"frequencyGHz",b"channel",b"channelWidthMHz",b"wlanStandard",b"txPowerMode"],k){return Some(LEAF);}
    if schema==UPLINK && k==b"deviceId"{return Some(LEAF);}
    if schema==PAGE {if k==b"data"{return Some(DEVICE);}if member(&[b"offset",b"limit",b"count",b"totalCount",b"total",b"page",b"pageSize",b"page_size",b"next",b"previous"],k){return Some(LEAF);}}
    None
}
struct Projection {body:Vec<u8>,missing:Vec<Vec<u8>>,known:bool}
fn empty_projection()->Projection{Projection{body:Vec::new(),missing:Vec::new(),known:false}}
fn remember(p:&mut Projection,path:&[u8]){
    for item in &p.missing{if item.as_slice()==path{return;}}
    p.missing.push(path.to_vec());
}
fn merge_missing(out:&mut Projection,p:&Projection) {for entry in &p.missing{remember(out,entry.as_slice());}}
fn child_path(path:&[u8],k:&[u8])->Vec<u8>{let mut out=path.to_vec();if !path.is_empty(){out.push(b'.');}push_bytes(&mut out,k);out}
fn project(v:&Value,schema:u32,path:&[u8])->Result<Option<Projection>,JsonError> {
    let mut out=empty_projection();
    match v{
        Value::Array(items)=>{
            out.body.push(b'[');let mut i=0usize;let mut next=path.to_vec();push_bytes(&mut next,b"[]");
            for item in items{
                let Some(child)=project(item,schema,next.as_slice())? else{return Ok(None);};
                if i>0{out.body.push(b',');}i+=1;
                push_bytes(&mut out.body,child.body.as_slice());out.known=out.known||child.known;merge_missing(&mut out,&child);
            }
            out.body.push(b']');if items.is_empty(){out.known=true;}Ok(Some(out))
        },
        Value::Object(fields)=>{
            if schema==LEAF&&!fields.is_empty(){return Ok(None);}
            out.body.push(b'{');let mut n=0usize;
            for entry in fields{
                let k=entry.0.as_slice();let value=&entry.1;
                if !safe_name(k){return Err(JsonError::Bound);}
                let next=child_path(path,k);
                if let Some(sub)=child_schema(schema,k){
                    if let Some(child)=project(value,sub,next.as_slice())?{
                        if n>0{out.body.push(b',');}n+=1;encode_string(&mut out.body,k);out.body.push(b':');
                        push_bytes(&mut out.body,child.body.as_slice());out.known=out.known||child.known;merge_missing(&mut out,&child);continue;
                    }
                }
                remember(&mut out,next.as_slice());
            }
            out.body.push(b'}');Ok(Some(out))
        },
        Value::Null=>{push_bytes(&mut out.body,b"null");Ok(Some(out))},
        _=>{
            if !leaf_allowed(schema){return Ok(None);}
            if !safe_atom(v){return Err(JsonError::Bound);}
            encode_atom(&mut out.body,v);out.known=true;Ok(Some(out))
        },
    }
}
fn before(a:&[u8],b:&[u8])->bool{
    for i in 0..a.len(){if i>=b.len(){return false;}if a[i]<b[i]{return true;}if a[i]>b[i]{return false;}}
    a.len()<b.len()
}
fn flattened_omitted(p:&Projection)->Vec<u8>{
    let n=p.missing.len();let mut result=b"[".to_vec();let mut used:Vec<bool>=Vec::new();
    for _i in 0..n{used.push(false);}
    for i in 0..n{
        let mut next=n;
        for j in 0..n{if !used[j]&&(next==n||before(p.missing[j].as_slice(),p.missing[next].as_slice())){next=j;}}
        used[next]=true;if i>0{result.push(b',');}encode_string(&mut result,p.missing[next].as_slice());
    }
    result.push(b']');result
}
fn validate_device_id(raw:&[u8])->bool{
    if raw.is_empty()||raw.len()>128||contains(raw,b".."){return false;}
    for b in raw{if !(digit(*b)||(*b>=b'A'&&*b<=b'Z')||(*b>=b'a'&&*b<=b'z')||*b==b'_'||*b==b'.'||*b==b':'||*b==b'-'){return false;}}
    true
}
fn encode_segment(out:&mut Vec<u8>,raw:&[u8]){
    let hex=b"0123456789ABCDEF";
    for b in raw{
        if digit(*b)||(*b>=b'A'&&*b<=b'Z')||(*b>=b'a'&&*b<=b'z')||*b==b'-'||*b==b'_'||*b==b'.'||*b==b'~'{out.push(*b);}
        else{out.push(b'%');out.push(hex[(*b>>4)as usize]);out.push(hex[(*b&15)as usize]);}
    }
}
fn device_path(site:&[u8],device:&[u8])->Vec<u8>{
    let mut out=b"/proxy/network/integration/v1/sites/".to_vec();encode_segment(&mut out,site);
    push_bytes(&mut out,b"/devices/");encode_segment(&mut out,device);out
}
const NOT_FOUND:&[u8]=b"{\"error\":\"not_found\"}";
fn safe_site(raw:&[u8])->bool{
    if raw.is_empty()||raw.len()>256||raw==b"."||raw==b".."{return false;}
    for b in raw{if *b<32||*b==127{return false;}}
    true
}
fn response(calls:&Vec<Vec<u8>>,answer:&[u8])->Vec<u8>{
    let mut out=b"{\"calls\":[".to_vec();let mut n=0usize;
    for path in calls{if n>0{out.push(b',');}n+=1;push_bytes(&mut out,b"{\"method\":\"GET\",\"path\":");encode_string(&mut out,path.as_slice());out.push(b'}');}
    push_bytes(&mut out,b"],\"answer\":");push_bytes(&mut out,answer);out.push(b'}');out
}
fn gateway_body(receipt:Option<&Value>)->Option<&Value>{
    let Some(r)=receipt else{return None;};
    if !allowed(r,&[b"status",b"body"]){return None;}
    match r{Value::Object(fields) if fields.len()==2=>(),_=>return None,}
    match get(r,b"status"){Some(Value::Number(raw)) if raw.as_slice()==b"200"=>(),_=>return None,}
    let Some(body)=get(r,b"body")else{return None;};
    if let Some(meta)=get(body,b"meta"){if text(get(meta,b"rc"),b"error"){return None;}}
    Some(body)
}
fn optional_string(v:Option<&Value>)->bool{match v{None|Some(Value::Null)|Some(Value::Text(_))=>true,_=>false}}
fn handle(bytes:&[u8])->Vec<u8> {
    let mut calls:Vec<Vec<u8>>=Vec::new();
    let root=match decode(bytes){
        Ok(v)=>v,Err(JsonError::Duplicate)=>return response(&calls,BAD),Err(JsonError::Bound)=>return response(&calls,BAD),Err(_)=>return response(&calls,MALFORMED),
    };
    if !allowed(&root,&[b"tool",b"arguments",b"fixture"])||!text(get(&root,b"tool"),b"get_device_details"){return response(&calls,BAD);}
    match &root {Value::Object(fields) if fields.len()==3=>(),_=>return response(&calls,BAD),}
    let Some(args)=get(&root,b"arguments")else{return response(&calls,BAD);};
    if !allowed(args,&[b"device_id",b"site_id",b"console_id"])||!optional_string(get(args,b"site_id"))||!optional_string(get(args,b"console_id")){return response(&calls,BAD);}
    let Some(Value::Text(device_raw))=get(args,b"device_id")else{return response(&calls,BAD);};
    let device=trim_rust(device_raw.as_slice());
    if !validate_device_id(device){return response(&calls,BAD);}
    let Some(f)=get(&root,b"fixture")else{return response(&calls,BAD);};
    if !allowed(f,&[b"default_site_id",b"sites",b"device"]){return response(&calls,BAD);}
    match f {Value::Object(fields) if fields.len()==3=>(),_=>return response(&calls,BAD),}
    if !optional_string(get(f,b"default_site_id")){return response(&calls,BAD);}
    let mut site:Option<Vec<u8>>=None;
    if let Some(Value::Text(raw))=get(args,b"site_id"){
        let trimmed=trim_rust(raw.as_slice());
        if !trimmed.is_empty(){site=Some(trimmed.to_vec());}
    }
    if site.is_none(){if let Some(Value::Text(raw))=get(f,b"default_site_id"){site=Some(raw.to_vec());}}
    if site.is_none(){
        calls.push(b"/proxy/network/integration/v1/sites".to_vec());
        let Some(body)=gateway_body(get(f,b"sites"))else{return response(&calls,UPSTREAM);};
        let Some(Value::Array(rows))=get(body,b"data")else{return response(&calls,NOT_FOUND);};
        if rows.is_empty(){return response(&calls,NOT_FOUND);}
        let Some(Value::Text(raw))=get(&rows[0],b"id")else{return response(&calls,NOT_FOUND);};
        site=Some(raw.to_vec());
    }
    let Some(s)=site else{return response(&calls,NOT_FOUND);};
    if !safe_site(s.as_slice()){return response(&calls,FENCE);}
    calls.push(device_path(s.as_slice(),device));
    let Some(body)=gateway_body(get(f,b"device"))else{return response(&calls,UPSTREAM);};
    let schema=if get(body,b"data").is_some(){PAGE}else{DEVICE};
    let p=match project(body,schema,b""){
        Ok(Some(p))=>p,Ok(None)=>return response(&calls,UPSTREAM),Err(_)=>return response(&calls,FENCE),
    };
    if !p.known{return response(&calls,UPSTREAM);}
    let mut answer=b"{\"result\":".to_vec();push_bytes(&mut answer,p.body.as_slice());
    push_bytes(&mut answer,b",\"omitted\":");push_bytes(&mut answer,flattened_omitted(&p).as_slice());answer.push(b'}');
    response(&calls,answer.as_slice())
}
fn emit<W: Write>(w: &mut W, line: &[u8]) -> io::Result<()> {
    w.write_all(line)?;
    w.write_all(b"\n")?;
    w.flush()
}
fn serve<R: Read,W: Write>(input: &mut R, output: &mut W) -> io::Result<()> {
    let mut chunk=[0u8;8192];
    let mut line: Vec<u8> = Vec::with_capacity(MAX_LINE);
    let mut overflow=false;
    loop {
        let n=input.read(&mut chunk)?;
        if n==0 {
            if overflow || !line.is_empty() { emit(output,response(&Vec::new(),MALFORMED).as_slice())?; }
            return Ok(());
        }
        for i in 0..n {
            let b=chunk[i];
            if b==b'\n' {
                if overflow { emit(output,response(&Vec::new(),MALFORMED).as_slice())?; }
                else { emit(output,handle(&line).as_slice())?; }
                line.clear();
                overflow=false;
            } else if !overflow {
                if line.len()==MAX_LINE { overflow=true; line.clear(); }
                else { line.push(b); }
            }
        }
    }
}
fn main() {
    let mut input=io::stdin().lock();
    let mut output=io::stdout().lock();
    if serve(&mut input,&mut output).is_err() { panic!("fixture stdio error"); }
}
