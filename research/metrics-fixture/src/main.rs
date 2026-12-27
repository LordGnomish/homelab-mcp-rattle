// Rattle Rust dialect synthetic-only list_metric_names slice.
// Parser adapted from audited Rattle stdio fixture e91710219f12047176238ae34b0909d6263d47dc.
use std::io::{self, Read, Write};
const MAX_LINE: usize=65536;
const MAX_DEPTH: usize=16;
const MAX_MEMBERS: usize=32;
const MAX_ARRAY: usize=4096;
const MAX_NODES: usize=8192;
const BAD: &[u8]=b"{\"error\":\"validation\"}";
const UPSTREAM: &[u8]=b"{\"error\":\"upstream\",\"status\":502}";
const MALFORMED: &[u8]=b"{\"error\":\"malformed\"}";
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
fn names(args: &Value, upstream: &Value) -> Vec<u8> {
    if !allowed(args,&[b"prefix",b"limit"]) { return BAD.to_vec(); }
    let prefix: &[u8] = match get(args,b"prefix") {
        None => b"",
        Some(Value::Null) => b"",
        Some(Value::Text(s)) => trim_rust(s.as_slice()),
        _ => return BAD.to_vec(),
    };
    if prefix.len()>128 || !no_controls(prefix) { return BAD.to_vec(); }
    let limit = match get(args,b"limit") {
        None => 100,
        Some(Value::Null) => 100,
        Some(Value::Number(s)) => match integer(s.as_slice()) {
            Some(n) => n,
            None => return BAD.to_vec(),
        },
        _ => return BAD.to_vec(),
    };
    if limit<1 || limit>500 { return BAD.to_vec(); }
    if !allowed(upstream,&[b"status",b"data"]) || !text(get(upstream,b"status"),b"success") { return UPSTREAM.to_vec(); }
    let items = match get(upstream,b"data") {
        Some(Value::Array(items)) => items,
        _ => return UPSTREAM.to_vec(),
    };
    if items.len()>2048 { return UPSTREAM.to_vec(); }
    let mut body: Vec<u8> = Vec::new();
    let mut count: i64 = 0;
    for item in items {
        if count==limit { break; }
        if let Value::Text(value)=item {
            if prefix_of(value.as_slice(),prefix) {
                if count>0 { body.push(b','); }
                encode_string(&mut body,value.as_slice());
                count+=1;
            }
        }
    }
    let mut out: Vec<u8> = Vec::new();
    let lead=format!(r#"{{"count":{},"metrics":["#,count);
    push_bytes(&mut out,lead.as_bytes());
    push_bytes(&mut out,body.as_slice());
    push_bytes(&mut out,b"]}");
    out
}
fn handle(bytes: &[u8]) -> Vec<u8> {
    let root=match decode(bytes) {
        Ok(v) => v,
        Err(JsonError::Duplicate) => return BAD.to_vec(),
        Err(_) => return MALFORMED.to_vec(),
    };
    if !allowed(&root,&[b"arguments",b"fixture"]) { return BAD.to_vec(); }
    let args=match get(&root,b"arguments") {
        Some(v) => v,
        None => return BAD.to_vec(),
    };
    let fixture=match get(&root,b"fixture") {
        Some(v) => v,
        None => return BAD.to_vec(),
    };
    names(args,fixture)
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
