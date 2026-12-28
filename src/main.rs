use std::io::{self, Read, Write};
const MAX_LINE: usize=65536;
const MAX_DEPTH: usize=16;
const MAX_MEMBERS: usize=32;
const MAX_ARRAY: usize=32;
const MAX_NODES: usize=4096;
enum Value {
    Null,
    Boolean,
    Number(Vec<u8>),
    Text(Vec<u8>),
    Array(Vec<Value>),
    Object(Vec<(Vec<u8>, Value)>),
}
#[derive(Clone, Copy)]
enum JsonError { Parse, Limit, Duplicate }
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
            Some(b't') => { self.word(b"true")?; Ok(Value::Boolean) }
            Some(b'f') => { self.word(b"false")?; Ok(Value::Boolean) }
            Some(b'"') => Ok(Value::Text(self.string()?)),
            Some(b'[') => {
                self.expect(b'[')?; self.ws();
                let mut items: Vec<Value> = Vec::new();
                if self.accept(b']') { return Ok(Value::Array(items)); }
                loop {
                    if items.len() >= MAX_ARRAY { return Err(JsonError::Limit); }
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
                    if fields.len() >= MAX_MEMBERS { return Err(JsonError::Limit); }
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
fn integer(bytes: &[u8]) -> Option<i64> {
    if bytes.is_empty() { return None; }
    let negative = bytes[0] == b'-';
    let mut at = if negative { 1 } else { 0 };
    if at == bytes.len() { return None; }
    let mut n: i64 = 0;
    // Negative accumulation allows the signed minimum without overflowing.
    while at < bytes.len() {
        let b = bytes[at];
        if !digit(b) { return None; }
        n = n.checked_mul(10)?.checked_sub((b-b'0') as i64)?;
        at += 1;
    }
    if negative { Some(n) } else { n.checked_neg() }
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
fn is_object(v:Option<&Value>)->bool{matches!(v,Some(Value::Object(_)))}
fn is_text(v:Option<&Value>)->bool{matches!(v,Some(Value::Text(_)))}
fn id_wire(v:&Value)->Option<Vec<u8>>{
    match v{
        Value::Text(b)=>{if b.is_empty() || b.len()>64{return None;}for c in b{if *c<32 || *c>126{return None;}}let mut out=Vec::new();encode_string(&mut out,b.as_slice());Some(out)},
        Value::Number(b)=>{let n=integer(b.as_slice())?;if n< -9007199254740991 || n>9007199254740991{return None;}Some(format!("{}",n).as_bytes().to_vec())},
        _=>None,
    }
}
fn envelope(id:&[u8],member:&[u8],body:&[u8])->Vec<u8>{
    let mut out=b"{\"jsonrpc\":\"2.0\"".to_vec();
    if !id.is_empty(){push_bytes(&mut out,b", \"id\":");push_bytes(&mut out,id);}
    out.push(b',');encode_string(&mut out,member);out.push(b':');push_bytes(&mut out,body);out.push(b'}');out
}

use admission::{AdmissionFacts,admission_reason};
const INIT: &[u8]=br#"{"protocolVersion":"2025-11-25","capabilities":{"tools":{"listChanged":false}},"serverInfo":{"name":"rattle-mcp-synthetic","version":"0.1.0"}}"#;
const LIST: &[u8]=br#"{"tools":[{"name":"fixture.status","description":"Synthetic status","inputSchema":{"type":"object","properties":{},"additionalProperties":false},"annotations":{"readOnlyHint":true}},{"name":"fixture.metrics","description":"Synthetic metrics","inputSchema":{"type":"object","properties":{},"additionalProperties":false},"annotations":{"readOnlyHint":true}}]}"#;
const STATUS: &[u8]=br#"{"content":[{"type":"text","text":"synthetic status"}],"isError":false}"#;
const METRICS: &[u8]=br#"{"content":[{"type":"text","text":"synthetic metrics"}],"isError":false}"#;
fn ok(id:&[u8],body:&[u8])->Vec<u8>{envelope(id,b"result",body)}
fn err(id:&[u8],code:i64,msg:&[u8])->Vec<u8>{let mut o=format!(r#"{{"code":{},"message":"#,code).as_bytes().to_vec();encode_string(&mut o,msg);o.push(b'}');envelope(id,b"error",o.as_slice())}
fn invalid()->Vec<u8>{err(b"null",-32600,b"Invalid request")}
fn bad(id:&[u8])->Vec<u8>{err(id,-32602,b"Invalid params")}
struct State{phase:u8,seen:Vec<Vec<u8>>,calls:u64}
fn optional_text(v:&Value,k:&[u8])->bool{match get(v,k){None=>true,Some(x)=>is_text(Some(x))}}
fn optional_icons(v:&Value)->bool{match get(v,b"icons"){None=>true,Some(Value::Array(_))=>true,_=>false}}
fn empty_params(p:Option<&Value>)->bool{match p{None=>true,Some(x)=>allowed(x,&[])}}
fn meta_valid(v:&Value)->bool{match get(v,b"_meta"){None=>true,Some(x)=>is_object(Some(x))}}
fn protocol_params(p:Option<&Value>)->bool{match p{None=>true,Some(x)=>allowed(x,&[b"_meta"])&&meta_valid(x)}}
fn handle(r:&mut State,bytes:&[u8])->Option<Vec<u8>>{
 let v=match decode(bytes){Ok(v)=>v,Err(JsonError::Parse)=>return Some(err(b"null",-32700,b"Parse error")),Err(_)=>return Some(invalid())};
 if !allowed(&v,&[b"jsonrpc",b"id",b"method",b"params"])||!text(get(&v,b"jsonrpc"),b"2.0")||!is_text(get(&v,b"method")){return Some(invalid());}
 let method=get(&v,b"method");let p=get(&v,b"params");
 let id=match get(&v,b"id"){
   None=>{if text(method,b"notifications/initialized")&&r.phase==1&&protocol_params(p){r.phase=2;}return None;},
   Some(x)=>match id_wire(x){Some(x)=>x,None=>return Some(invalid())}
 };
 let id=id.as_slice();
 let mut replayed=false;for old in &r.seen{if old.as_slice()==id{replayed=true;break;}}
 if replayed{return Some(err(id,-32000,b"Request ID already used"));}
 if r.seen.len()>=64{return Some(err(id,-32000,b"Request limit reached"));}
 r.seen.push(id.to_vec());
 if text(method,b"initialize"){
   if r.phase!=0{return Some(err(id,-32600,b"Already initialized"));}
   let x=match p{Some(x)=>x,None=>return Some(bad(id))};
   if !allowed(x,&[b"protocolVersion",b"capabilities",b"clientInfo",b"_meta"])||!meta_valid(x)||!is_text(get(x,b"protocolVersion"))||!is_object(get(x,b"capabilities")){return Some(bad(id));}
   let ci=match get(x,b"clientInfo"){Some(ci)=>ci,None=>return Some(bad(id))};
   if !allowed(ci,&[b"name",b"version",b"title",b"description",b"icons",b"websiteUrl"])||!is_text(get(ci,b"name"))||!is_text(get(ci,b"version"))||!optional_text(ci,b"title")||!optional_text(ci,b"description")||!optional_text(ci,b"websiteUrl")||!optional_icons(ci){return Some(bad(id));}
   r.phase=1;return Some(ok(id,INIT));
 }
 if text(method,b"notifications/initialized"){return Some(invalid());}
 if text(method,b"ping"){return Some(if protocol_params(p){ok(id,b"{}")}else{bad(id)});}
 if text(method,b"tools/list"){
   if r.phase!=2{return Some(err(id,-32000,b"Handshake incomplete"));}
   return Some(if protocol_params(p){ok(id,LIST)}else{bad(id)});
 }
 if !text(method,b"tools/call"){return Some(err(id,-32601,b"Method not found"));}
 let x=match p{Some(x)=>x,None=>return Some(bad(id))};
 if !allowed(x,&[b"name",b"arguments",b"_meta"])||!meta_valid(x){return Some(bad(id));}
 let name=get(x,b"name");
 let tid:u32=if text(name,b"fixture.status"){1}else if text(name,b"fixture.metrics"){2}else{0};
 let args_valid=empty_params(get(x,b"arguments"));
 // These facts are locally derived only. OS-owned synthetic stdio channel,
 // not authenticated network peer; no real providers or write path exist.
 let f=AdmissionFacts{authenticated:true,read_only:tid!=0,schema_valid:args_valid&&is_text(name),session_initialized:r.phase==2,request_replayed:replayed,request_bytes:bytes.len() as u32,tool_id:tid};
 let reason=admission_reason(f);
 if reason!=0{return Some(err(id,-32000,b"Admission denied"));}
 r.calls=match r.calls.checked_add(1){Some(x)=>x,None=>return Some(err(id,-32603,b"Fixture receipt overflow"))};
 Some(ok(id,if tid==1{STATUS}else{METRICS}))
}
fn emit<W:Write>(w:&mut W,line:&[u8])->io::Result<()>{w.write_all(line)?;w.write_all(b"\n")?;w.flush()}
fn serve<R:Read,W:Write>(input:&mut R,output:&mut W,r:&mut State)->io::Result<()>{
 let mut chunk=[0u8;8192];let mut line:Vec<u8>=Vec::with_capacity(MAX_LINE);let mut overflow=false;
 loop{let n=input.read(&mut chunk)?;if n==0{if overflow||!line.is_empty(){emit(output,invalid().as_slice())?;}return Ok(());}
  for i in 0..n{let b=chunk[i];if b==b'\n'{if overflow{emit(output,invalid().as_slice())?;}else if let Some(reply)=handle(r,line.as_slice()){emit(output,reply.as_slice())?;}line.clear();overflow=false;}
   else if !overflow{if line.len()==MAX_LINE{overflow=true;line.clear();}else{line.push(b);}}}
 }
}
fn main(){
 let mut args=std::env::args();let _=args.next();
 let receipt=match args.next(){None=>false,Some(a)=>{if a.as_str()!="--fixture-receipt"||args.next().is_some(){std::process::exit(2);}true}};
 let mut r=State{phase:0,seen:Vec::new(),calls:0};let mut input=io::stdin().lock();let mut output=io::stdout().lock();
 if serve(&mut input,&mut output,&mut r).is_err(){std::process::exit(1);}
 if receipt{let mut stderr=io::stderr().lock();let msg=format!(r#"{{"synthetic_calls":{},"network":false}}"#,r.calls);if emit(&mut stderr,msg.as_bytes()).is_err(){std::process::exit(1);}}
}
