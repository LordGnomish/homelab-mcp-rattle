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
fn no_controls(v: &[u8]) -> bool {
    for b in v { if *b<32 || *b==127 { return false; } }
    true
}
fn prefix_of(name: &[u8], prefix: &[u8]) -> bool {
    if prefix.len()>name.len() { return false; }
    for i in 0..prefix.len() { if prefix[i]!=name[i] { return false; } }
    true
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
const LIST: &[u8] = b"\"tools\":[{\"name\":\"cave.metric_catalog.list\",\"description\":\"Synthetic canonical metrics label catalog with explicit fetch provenance and freshness\",\"inputSchema\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"prefix\":{\"type\":[\"string\",\"null\"]},\"limit\":{\"type\":[\"integer\",\"null\"],\"minimum\":1,\"maximum\":500,\"default\":100}}},\"outputSchema\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"contract_version\":{\"const\":\"1.0\"},\"kind\":{\"const\":\"metric-catalog\"},\"capability_id\":{\"const\":\"capability:metric-catalog-list\"},\"request_id\":{\"type\":\"string\",\"pattern\":\"^request:[a-z0-9][a-z0-9-]{0,62}$\"},\"as_of\":{\"type\":\"string\",\"format\":\"date-time\",\"pattern\":\"^\\\\d{4}-\\\\d{2}-\\\\d{2}T\\\\d{2}:\\\\d{2}:\\\\d{2}(\\\\.\\\\d{3})?Z$\"},\"filter\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"prefix\":{\"type\":\"string\",\"maxLength\":128},\"limit\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":500}},\"required\":[\"prefix\",\"limit\"]},\"count\":{\"type\":\"integer\",\"minimum\":0,\"maximum\":500},\"names\":{\"type\":\"array\",\"items\":{\"type\":\"string\",\"maxLength\":4096},\"maxItems\":500},\"provenance\":{\"$ref\":\"#/$defs/provenance\"},\"freshness\":{\"$ref\":\"#/$defs/freshness\"}},\"required\":[\"contract_version\",\"kind\",\"capability_id\",\"request_id\",\"as_of\",\"filter\",\"count\",\"names\",\"provenance\",\"freshness\"],\"$schema\":\"https://json-schema.org/draft/2020-12/schema\",\"$id\":\"https://example.invalid/cave/domain/metric-catalog-1.0.schema.json\",\"$defs\":{\"provenance\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"adapter_id\":{\"type\":\"string\",\"pattern\":\"^adapter:[a-z0-9][a-z0-9-]{0,62}$\"},\"source_revision\":{\"type\":\"string\",\"pattern\":\"^(?:[0-9a-f]{40}|[0-9a-f]{64})$\"},\"sample_id\":{\"type\":\"string\",\"pattern\":\"^sample:[a-z0-9][a-z0-9-]{0,62}$\"},\"method\":{\"enum\":[\"observed\",\"derived\",\"estimated\",\"forecast\"]},\"environment\":{\"const\":\"synthetic\"}},\"required\":[\"adapter_id\",\"source_revision\",\"sample_id\",\"method\",\"environment\"]},\"freshness\":{\"type\":\"object\",\"additionalProperties\":false,\"properties\":{\"state\":{\"enum\":[\"fresh\",\"stale\",\"unknown\",\"error\"]},\"observed_at\":{\"oneOf\":[{\"type\":\"string\",\"format\":\"date-time\",\"pattern\":\"^\\\\d{4}-\\\\d{2}-\\\\d{2}T\\\\d{2}:\\\\d{2}:\\\\d{2}(\\\\.\\\\d{3})?Z$\"},{\"type\":\"null\"}]},\"received_at\":{\"oneOf\":[{\"type\":\"string\",\"format\":\"date-time\",\"pattern\":\"^\\\\d{4}-\\\\d{2}-\\\\d{2}T\\\\d{2}:\\\\d{2}:\\\\d{2}(\\\\.\\\\d{3})?Z$\"},{\"type\":\"null\"}]},\"ttl_ms\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":86400000}},\"required\":[\"state\",\"observed_at\",\"received_at\",\"ttl_ms\"]}}},\"annotations\":{\"readOnlyHint\":true,\"destructiveHint\":false,\"idempotentHint\":true,\"openWorldHint\":false}}],\"ttlMs\":0,\"cacheScope\":\"private\"";

const VERSION:&[u8]=b"2026-07-28";
const PV:&[u8]=b"io.modelcontextprotocol/protocolVersion";
const CC:&[u8]=b"io.modelcontextprotocol/clientCapabilities";
const CI:&[u8]=b"io.modelcontextprotocol/clientInfo";
const META:&[u8]=b"{\"resultType\":\"complete\",\"_meta\":{\"io.modelcontextprotocol/serverInfo\":{\"name\":\"cave-metric-fixture-2026\",\"version\":\"1.0\"}},";
const DISCOVER:&[u8]=b"\"supportedVersions\":[\"2026-07-28\"],\"capabilities\":{\"tools\":{\"listChanged\":false}},\"ttlMs\":0,\"cacheScope\":\"private\"";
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
fn ok(id:&[u8],body:&[u8])->Vec<u8>{let mut o=META.to_vec();push_bytes(&mut o,body);o.push(b'}');envelope(id,b"result",o.as_slice())}
fn err(id:&[u8],code:i64,msg:&[u8])->Vec<u8>{
    let mut o=format!(r#"{{"code":{},"message":"#,code).as_bytes().to_vec();encode_string(&mut o,msg);o.push(b'}');envelope(id,b"error",o.as_slice())
}
fn invalid()->Vec<u8>{err(b"",-32600,b"Invalid request")}
fn bad(id:&[u8])->Vec<u8>{err(id,-32602,b"Invalid params")}
fn version_err(id:&[u8],requested:&[u8])->Vec<u8>{
    let mut o=b"{\"code\":-32022,\"message\":\"Unsupported protocol version\",\"data\":{\"supported\":[\"2026-07-28\"],\"requested\":".to_vec();encode_string(&mut o,requested);push_bytes(&mut o,b"}}");envelope(id,b"error",o.as_slice())
}
fn tool_error(id:&[u8])->Vec<u8>{ok(id,b"\"content\":[{\"type\":\"text\",\"text\":\"Invalid metric catalog arguments; supply a bounded prefix and integer limit 1\\u2013500\"}],\"isError\":true")}
fn catalog(args:&Value,stale:bool,receipt:u64)->Option<Vec<u8>>{
    if !allowed(args,&[b"prefix",b"limit"]){return None;}
    let prefix:&[u8]=match get(args,b"prefix"){None=>b"",Some(Value::Null)=>b"",Some(Value::Text(v))=>trim_rust(v.as_slice()),_=>return None};
    if prefix.len()>128 || !no_controls(prefix){return None;}
    let limit=match get(args,b"limit"){None=>100,Some(Value::Null)=>100,Some(Value::Number(v))=>integer(v.as_slice())?,_=>return None};
    if limit<1 || limit>500{return None;}
    let fixture=match decode(b"[null,\"fixture_z\",\"other\",\"fixture_a\",\"Fixture_a\",false,\"fixture_z\",123]"){Ok(v)=>v,Err(_)=>return None};
    let items=match &fixture{Value::Array(v)=>v,_=>return None};
    let mut count:i64=0;
    let mut names=Vec::new();names.push(b'[');
    for item in items{
        if count==limit{break;}
        if let Value::Text(v)=item{if prefix_of(v.as_slice(),prefix){if count>0{names.push(b',');}encode_string(&mut names,v.as_slice());count+=1;}}
    }
    names.push(b']');
    let mut o=b"{\"contract_version\":\"1.0\",\"kind\":\"metric-catalog\",\"capability_id\":\"capability:metric-catalog-list\",\"request_id\":\"request:fixture-".to_vec();
    push_bytes(&mut o,format!("{}",receipt).as_bytes());push_bytes(&mut o,b"\",\"as_of\":");
    if stale{push_bytes(&mut o,b"\"2026-01-01T00:00:20Z\"");}else{push_bytes(&mut o,b"\"2026-01-01T00:00:10Z\"");}
    push_bytes(&mut o,b", \"filter\":{\"prefix\":");encode_string(&mut o,prefix);push_bytes(&mut o,b", \"limit\":");push_bytes(&mut o,format!("{}",limit).as_bytes());push_bytes(&mut o,b"},\"count\":");push_bytes(&mut o,format!("{}",count).as_bytes());push_bytes(&mut o,b", \"names\":");push_bytes(&mut o,names.as_slice());
    push_bytes(&mut o,b", \"provenance\":{\"adapter_id\":\"adapter:fixture-metrics\",\"source_revision\":\"975519c139b3dd1c315767230f5d208bd7bd2100\",\"sample_id\":\"sample:fixture-");
    push_bytes(&mut o,format!("{}",receipt).as_bytes());push_bytes(&mut o,b"\",\"method\":\"observed\",\"environment\":\"synthetic\"},\"freshness\":{\"state\":");
    if stale{push_bytes(&mut o,b"\"stale\"");}else{push_bytes(&mut o,b"\"fresh\"");}
    push_bytes(&mut o,b", \"observed_at\":\"2026-01-01T00:00:08Z\",\"received_at\":\"2026-01-01T00:00:09Z\",\"ttl_ms\":5000}}");Some(o)
}
struct Receipt{calls:u64,stale:bool}
fn handle(r:&mut Receipt,bytes:&[u8])->Option<Vec<u8>>{
    let v=match decode(bytes){Ok(v)=>v,Err(JsonError::Parse)=>return Some(err(b"",-32700,b"Parse error")),Err(_)=>return Some(invalid())};
    if !allowed(&v,&[b"jsonrpc",b"id",b"method",b"params"]) || !text(get(&v,b"jsonrpc"),b"2.0") || !is_text(get(&v,b"method")){return Some(invalid());}
    let id=match get(&v,b"id"){None=>return None,Some(x)=>match id_wire(x){Some(x)=>x,None=>return Some(invalid())}};
    let id=id.as_slice();let method=get(&v,b"method");
    if text(method,b"initialize"){return Some(err(id,-32601,b"Method not found; supported protocol 2026-07-28 uses server/discover"));}
    let p=match get(&v,b"params"){Some(p)=>p,None=>return Some(bad(id))};
    let m=match get(p,b"_meta"){Some(m)=>m,None=>return Some(bad(id))};
    if !is_object(Some(p)) || !is_object(Some(m)) || !is_object(get(m,CC)){return Some(bad(id));}
    let requested=match get(m,PV){Some(Value::Text(x))=>x.as_slice(),_=>return Some(bad(id))};
    if requested!=VERSION{return Some(version_err(id,requested));}
    if let Some(ci)=get(m,CI){if !is_object(Some(ci)) || !is_text(get(ci,b"name")) || !is_text(get(ci,b"version")){return Some(bad(id));}}
    if text(method,b"server/discover") || text(method,b"tools/list"){
        if !allowed(p,&[b"_meta"]){return Some(bad(id));}
        if text(method,b"server/discover"){return Some(ok(id,DISCOVER));}return Some(ok(id,LIST));
    }
    if !text(method,b"tools/call"){return Some(err(id,-32601,b"Method not found"));}
    if !allowed(p,&[b"_meta",b"name",b"arguments"]){return Some(bad(id));}
    let name=match get(p,b"name"){Some(Value::Text(x))=>x.as_slice(),_=>return Some(bad(id))};
    if name.is_empty(){return Some(bad(id));}
    let empty=Value::Object(Vec::new());
    let args=match get(p,b"arguments"){None=>&empty,Some(x)=>{if !is_object(Some(x)){return Some(bad(id));}x}};
    if name!=b"cave.metric_catalog.list"{return Some(err(id,-32602,b"Unknown tool"));}
    let next=match r.calls.checked_add(1){Some(x)=>x,None=>return Some(err(id,-32603,b"Fixture receipt overflow"))};
    let c=match catalog(args,r.stale,next){Some(x)=>x,None=>return Some(tool_error(id))};r.calls=next;
    let mut o=b"\"content\":[{\"type\":\"text\",\"text\":".to_vec();encode_string(&mut o,c.as_slice());push_bytes(&mut o,b"}],\"structuredContent\":");push_bytes(&mut o,c.as_slice());push_bytes(&mut o,b", \"isError\":false");Some(ok(id,o.as_slice()))
}
fn emit<W:Write>(w:&mut W,line:&[u8])->io::Result<()>{w.write_all(line)?;w.write_all(b"\n")?;w.flush()}
fn serve<R:Read,W:Write>(input:&mut R,output:&mut W,r:&mut Receipt)->io::Result<()>{
    let mut chunk=[0u8;8192];let mut line:Vec<u8>=Vec::with_capacity(MAX_LINE);let mut overflow=false;
    loop{let n=input.read(&mut chunk)?;if n==0{if overflow || !line.is_empty(){emit(output,invalid().as_slice())?;}return Ok(());}
        for i in 0..n{let b=chunk[i];if b==b'\n'{if overflow{emit(output,invalid().as_slice())?;}else if let Some(reply)=handle(r,line.as_slice()){emit(output,reply.as_slice())?;}line.clear();overflow=false;}
            else if !overflow{if line.len()==MAX_LINE{overflow=true;line.clear();}else{line.push(b);}}}
    }
}
fn main(){
    let mut args=std::env::args();let _=args.next();
    let arg=match args.next(){Some(a)=>a,None=>std::process::exit(2)};if arg.as_str()!="--protocol"{std::process::exit(2);}
    let version=match args.next(){Some(a)=>a,None=>std::process::exit(2)};if version.as_bytes()!=VERSION{std::process::exit(2);}
    let mut stale=false;let mut receipt=false;
    while let Some(a)=args.next(){if a.as_str()=="--fixture-receipt" && !receipt{receipt=true;}else if a.as_str()=="--synthetic-stale" && !stale{stale=true;}else{std::process::exit(2);}}
    let mut r=Receipt{calls:0,stale:stale};let mut input=io::stdin().lock();let mut output=io::stdout().lock();
    if serve(&mut input,&mut output,&mut r).is_err(){std::process::exit(1);}
    if receipt{let mut stderr=io::stderr().lock();let msg=format!(r#"{{"protocol":"2026-07-28","synthetic_provider_calls":{},"network":false}}"#,r.calls);if emit(&mut stderr,msg.as_bytes()).is_err(){std::process::exit(1);}}
}
