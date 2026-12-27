// Rattle Rust-dialect research fixture; only stdin/stdout and literal synthetic tools.
// No foreign provider, device adapter, authentication assertion, or network transport.
use std::io::{self, Read, Write};

const MAX_LINE: usize = 65536;
const MAX_IDS: usize = 256;
const MAX_DEPTH: usize = 16;
const MAX_MEMBERS: usize = 32;
const MAX_NODES: usize = 4096; // Additional conservative bound for research profile.
const VERSION: &[u8] = b"2025-11-25";
const LIST: &str = r#"{"tools":[{"name":"fixture.status","description":"Synthetic status only","inputSchema":{"type":"object","properties":{},"additionalProperties":false},"annotations":{"readOnlyHint":true}},{"name":"fixture.health","description":"Synthetic health only","inputSchema":{"type":"object","properties":{},"additionalProperties":false},"annotations":{"readOnlyHint":true}}]}"#;
const INIT: &str = r#"{"protocolVersion":"2025-11-25","capabilities":{"tools":{"listChanged":false}},"serverInfo":{"name":"rattle-mcp-fixture","version":"0.1.0"}}"#;
const STATUS: &str = r#"{"content":[{"type":"text","text":"synthetic-status"}],"isError":false}"#;
const HEALTH: &str = r#"{"content":[{"type":"text","text":"synthetic-health"}],"isError":false}"#;

enum Value {
    Null,
    Boolean,
    Number(Vec<u8>),
    Text(Vec<u8>),
    Array,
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
                let mut count = 0;
                if self.accept(b']') { return Ok(Value::Array); }
                loop {
                    if count >= MAX_MEMBERS { return Err(JsonError::Limit); }
                    let _ = self.value(depth + 1)?;
                    count += 1;
                    self.ws();
                    if self.accept(b']') { return Ok(Value::Array); }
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
fn is_text(v: Option<&Value>) -> bool { matches!(v, Some(Value::Text(_))) }
fn is_object(v: Option<&Value>) -> bool { matches!(v,Some(Value::Object(_))) }
fn empty(v: Option<&Value>) -> bool {
    match v { None => true, Some(Value::Object(fields)) => fields.is_empty(), _ => false }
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
fn id_wire(v: &Value) -> Option<String> {
    match v {
        Value::Text(bytes) => {
            if bytes.is_empty() || bytes.len() > 64 { return None; }
            let mut result = String::new();
            result.push('"');
            for b in bytes {
                if *b < 32 || *b > 126 { return None; }
                if *b == b'"' || *b == b'\\' { result.push('\\'); }
                result.push(*b as char);
            }
            result.push('"');
            Some(result)
        }
        Value::Number(bytes) => Some(format!("{}", integer(bytes)?)),
        _ => None,
    }
}
fn response(id: &str, member: &str, value: &str) -> String {
    format!(r#"{{"jsonrpc":"2.0","id":{},"{}":{}}}"#, id, member, value)
}
fn err(id: &str, code: i32, msg: &str) -> String {
    // All message arguments are fixed ASCII literals defined in this crate.
    let v = format!(r#"{{"code":{},"message":"{}"}}"#,code,msg);
    response(id,"error",&v)
}
fn invalid() -> String { err("null",-32600,"Invalid request") }
fn parse_err() -> String { err("null",-32700,"Parse error") }
fn bad_params(id: &str) -> String { err(id,-32602,"Invalid params") }
struct Session {
    phase: u8,
    seen: Vec<String>,
    exhausted: bool,
}
impl Session {
    fn new() -> Session { Session{phase:0, seen:Vec::new(), exhausted:false} }
}
fn handle(s: &mut Session, bytes: &[u8]) -> Option<String> {
    let root = match decode(bytes) {
        Ok(v) => v,
        Err(JsonError::Parse) => return Some(parse_err()),
        Err(_) => return Some(invalid()),
    };
    if !allowed(&root,&[b"jsonrpc",b"id",b"method",b"params"]) ||
       !text(get(&root,b"jsonrpc"),b"2.0") || !is_text(get(&root,b"method")) {
        return Some(invalid());
    }
    let method = get(&root,b"method");
    let params = get(&root,b"params");
    let id = match get(&root,b"id") {
        None => {
            if text(method,b"notifications/initialized") && s.phase == 1 && empty(params) { s.phase = 2; }
            return None;
        }
        Some(v) => match id_wire(v) {
            Some(wire) => wire,
            None => return Some(invalid()),
        },
    };
    for old in &s.seen {
        if old.as_str() == id.as_str() { return Some(err(&id,-32600,"Invalid request")); }
    }
    if s.seen.len() >= MAX_IDS {
        s.exhausted = true;
        return Some(err(&id,-32000,"Session limit reached"));
    }
    s.seen.push(id.clone());
    if text(method,b"initialize") {
        if s.phase != 0 { return Some(err(&id,-32600,"Invalid request")); }
        if let Some(p) = params {
            if allowed(p,&[b"protocolVersion",b"capabilities",b"clientInfo"]) &&
                text(get(p,b"protocolVersion"),VERSION) && is_object(get(p,b"capabilities")) {
                if let Some(info) = get(p,b"clientInfo") {
                    if allowed(info,&[b"name",b"version"]) && is_text(get(info,b"name")) && is_text(get(info,b"version")) {
                        s.phase = 1;
                        return Some(response(&id,"result",INIT));
                    }
                }
            }
        }
        return Some(bad_params(&id));
    }
    if text(method,b"ping") {
        if !empty(params) { return Some(bad_params(&id)); }
        return Some(response(&id,"result","{}"));
    }
    if s.phase != 2 { return Some(err(&id,-32000,"Not initialized")); }
    if text(method,b"tools/list") {
        if !empty(params) { return Some(bad_params(&id)); }
        return Some(response(&id,"result",LIST));
    }
    if text(method,b"tools/call") {
        if let Some(p) = params {
            let args = get(p,b"arguments");
            if allowed(p,&[b"name",b"arguments"]) && is_object(args) && empty(args) {
                let name = get(p,b"name");
                if text(name,b"fixture.status") { return Some(response(&id,"result",STATUS)); }
                if text(name,b"fixture.health") { return Some(response(&id,"result",HEALTH)); }
            }
        }
        return Some(bad_params(&id));
    }
    Some(err(&id,-32601,"Method not found"))
}
fn emit<W: Write>(w: &mut W, line: &str) -> io::Result<()> {
    w.write_all(line.as_bytes())?;
    w.write_all(b"\n")?;
    w.flush()
}
fn serve<R: Read,W: Write>(input: &mut R, output: &mut W) -> io::Result<()> {
    let mut session = Session::new();
    let mut chunk = [0u8;8192];
    let mut line: Vec<u8> = Vec::with_capacity(MAX_LINE);
    let mut overflow = false;
    loop {
        let n = input.read(&mut chunk)?;
        if n == 0 {
            if overflow || !line.is_empty() { emit(output,&parse_err())?; }
            return Ok(());
        }
        for i in 0..n {
            let b = chunk[i];
            if b == b'\n' {
                if overflow { emit(output,&invalid())?; }
                else if let Some(reply) = handle(&mut session,&line) { emit(output,&reply)?; }
                line.clear();
                overflow = false;
                if session.exhausted { return Ok(()); }
            } else if !overflow {
                if line.len() == MAX_LINE { overflow = true; line.clear(); }
                else { line.push(b); }
            }
        }
    }
}
fn main() {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    if serve(&mut input,&mut output).is_err() { panic!("fixture stdio error"); }
}
