// Rattle Rust dialect synthetic-only Proxmox projection slice.
// Parser adapted from audited Rattle stdio fixture e91710219f12047176238ae34b0909d6263d47dc.
use std::io::{self, Read, Write};
const MAX_LINE: usize=65536;
const MAX_DEPTH: usize=16;
const MAX_MEMBERS: usize=128;
const MAX_ARRAY: usize=512;
const MAX_NODES: usize=8192;
const BAD: &[u8]=b"{\"error\":\"validation\"}";
const UPSTREAM: &[u8]=b"{\"error\":\"upstream\",\"status\":502}";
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
const NODE_FIELDS: &[&[u8]]=&[b"node",b"status",b"cpu",b"maxcpu",b"mem",b"maxmem",b"disk",b"maxdisk",b"uptime",b"level",b"id",b"type"];
const CLUSTER_FIELDS: &[&[u8]]=&[b"id",b"name",b"type",b"nodes",b"quorate",b"version",b"nodeid",b"online",b"ip",b"level",b"local"];
const VERSION_FIELDS: &[&[u8]]=&[b"version",b"release",b"repoid"];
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
fn safe_atom(v: &Value) -> bool {
    match v {
        Value::Array(_) => false,
        Value::Object(_) => false,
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
struct Projection { payload: Vec<u8>, omitted: Vec<Vec<u8>>, known: bool }
fn projection() -> Projection { Projection { payload:Vec::new(), omitted:Vec::new(), known:false } }
fn remember(p: &mut Projection, key: &[u8]) {
    for name in &p.omitted { if name.as_slice()==key { return; } }
    p.omitted.push(key.to_vec());
}
fn row(v: &Value, fields: &[&[u8]], p: &mut Projection) -> bool {
    let rows = match v { Value::Object(rows) => rows, _ => return false };
    p.payload.push(b'{');
    let mut count=0;
    for entry in rows {
        let key=entry.0.as_slice();
        let value=&entry.1;
        if member(fields,key) {
            if !safe_atom(value) { return false; }
            if count>0 { p.payload.push(b','); }
            encode_string(&mut p.payload,key);
            p.payload.push(b':');
            encode_atom(&mut p.payload,value);
            count+=1;
            if let Value::Null=value {} else { p.known=true; }
        } else {
            if !safe_name(key) { return false; }
            remember(p,key);
        }
    }
    p.payload.push(b'}');
    true
}
fn rows(v: &Value, fields: &[&[u8]], p: &mut Projection) -> bool {
    let items=match v { Value::Array(items) => items, _ => return false };
    p.payload.push(b'[');
    for i in 0..items.len() {
        if i>0 { p.payload.push(b','); }
        if !row(&items[i],fields,p) { return false; }
    }
    p.payload.push(b']');
    if items.is_empty() { p.known=true; }
    true
}
fn unpack(v: &Value) -> &Value { match get(v,b"data") { Some(d) => d, None => v } }
fn before(a: &[u8], b: &[u8]) -> bool {
    for i in 0..a.len() {
        if i>=b.len() { return false; }
        if a[i] < b[i] { return true; }
        if a[i] > b[i] { return false; }
    }
    a.len()<b.len()
}
// Keep borrowed keys immutable: repeatedly select the next sorted index.
fn note(p: &Projection, at: &[u8]) -> Vec<u8> {
    let mut out: Vec<u8>=Vec::new();
    let n=p.omitted.len();
    if n==0 { return out; }
    push_bytes(&mut out,at);
    if n>1 { push_bytes(&mut out,b".{"); } else { out.push(b'.'); }
    let mut selected: Vec<bool>=Vec::new();
    for _i in 0..n { selected.push(false); }
    for i in 0..n {
        let mut next=n;
        for j in 0..n {
            if !selected[j] {
                if next==n || before(p.omitted[j].as_slice(),p.omitted[next].as_slice()) { next=j; }
            }
        }
        selected[next]=true;
        if i>0 { out.push(b','); }
        push_bytes(&mut out,p.omitted[next].as_slice());
    }
    if n>1 { out.push(b'}'); }
    out
}
fn success(data: &[u8], names: &[u8]) -> Vec<u8> {
    if names.len()>2000 { return FENCE.to_vec(); }
    let mut out=b"{\"result\":".to_vec();
    push_bytes(&mut out,data);
    if !names.is_empty() {
        let mut s=b"Not shown, because secret or not on the list of this tool: ".to_vec();
        push_bytes(&mut s,names);
        push_bytes(&mut out,b",\"note\":");
        encode_string(&mut out,s.as_slice());
    }
    out.push(b'}');
    out
}
fn nodes(fixture: &Value) -> Vec<u8> {
    let mut p=projection();
    if !rows(unpack(fixture),NODE_FIELDS,&mut p) { return FENCE.to_vec(); }
    if !p.known { return UPSTREAM.to_vec(); }
    success(p.payload.as_slice(),note(&p,b"[]").as_slice())
}
fn cluster(fixture: &Value) -> Vec<u8> {
    if !allowed(fixture,&[b"status",b"version"]) { return BAD.to_vec(); }
    let status=match get(fixture,b"status") { Some(v) => v, None => return BAD.to_vec() };
    let version=match get(fixture,b"version") { Some(v) => v, None => return BAD.to_vec() };
    let mut s=projection();
    let mut v=projection();
    if !rows(unpack(status),CLUSTER_FIELDS,&mut s) || !row(unpack(version),VERSION_FIELDS,&mut v) { return FENCE.to_vec(); }
    if !s.known || !v.known { return UPSTREAM.to_vec(); }
    let mut data=b"{\"status\":".to_vec();
    push_bytes(&mut data,s.payload.as_slice());
    push_bytes(&mut data,b",\"version\":");
    push_bytes(&mut data,v.payload.as_slice());
    data.push(b'}');
    let mut notes=note(&s,b"status[]");
    let n=note(&v,b"version");
    if !n.is_empty() {
        if !notes.is_empty() { push_bytes(&mut notes,b", "); }
        push_bytes(&mut notes,n.as_slice());
    }
    success(data.as_slice(),notes.as_slice())
}
fn handle(bytes: &[u8]) -> Vec<u8> {
    let root=match decode(bytes) {
        Ok(v) => v,
        Err(JsonError::Duplicate) => return BAD.to_vec(),
        Err(JsonError::Bound) => return BAD.to_vec(),
        Err(_) => return MALFORMED.to_vec(),
    };
    if !allowed(&root,&[b"tool",b"arguments",b"fixture"]) { return BAD.to_vec(); }
    match get(&root,b"arguments") {
        Some(Value::Object(fields)) if fields.is_empty() => (),
        _ => return BAD.to_vec(),
    }
    let fixture=match get(&root,b"fixture") { Some(v) => v, None => return BAD.to_vec() };
    let tool=get(&root,b"tool");
    if text(tool,b"proxmox_list_nodes") { return nodes(fixture); }
    if text(tool,b"proxmox_get_cluster_status") { return cluster(fixture); }
    BAD.to_vec()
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
            if overflow || !line.is_empty() { emit(output,MALFORMED)?; }
            return Ok(());
        }
        for i in 0..n {
            let b=chunk[i];
            if b==b'\n' {
                if overflow { emit(output,MALFORMED)?; }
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
