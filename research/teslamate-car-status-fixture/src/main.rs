// Rattle Rust dialect synthetic-only TeslaMate typed fictional SQL row fixture.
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
fn contains(bytes: &[u8], part: &[u8]) -> bool {
    if part.len()>bytes.len() { return false; }
    for i in 0..(bytes.len()-part.len()+1) {
        if &bytes[i..i+part.len()]==part { return true; }
    }
    false
}
fn safe_atom(v: &Value) -> bool {
    match v {
        Value::Array(items) => {let _=items.len();false},
        Value::Object(_) => false,
        Value::Boolean(b) => {let _=*b;true},
        Value::Text(s) => {
            if s.len()>1024 || contains(s.as_slice(),b"[REDACTED]") { return false; }
            for b in s { if *b<32 || *b==127 || *b==b'?' || *b==b'#' || *b==b'@' { return false; } }
            true
        },
        _ => true,
    }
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

const SCALE:i64=1000000;
const MAX_INTEGRAL:i64=1000000000;
fn decimal(v:&Value)->Option<i64> {
    let Value::Number(raw)=v else {return None;};
    let mut at=0usize;
    let neg=!raw.is_empty() && raw[0]==b'-';
    if neg {at=1;}
    let mut whole=0i64;
    let mut seen=false;
    while at<raw.len() && digit(raw[at]) {
        seen=true;
        whole=whole.checked_mul(10)?.checked_add((raw[at]-b'0') as i64)?;
        if whole>MAX_INTEGRAL {return None;}
        at+=1;
    }
    if !seen {return None;}
    let mut frac=0i64;
    let mut n=0u32;
    if at<raw.len() && raw[at]==b'.' {
        at+=1;
        while at<raw.len() && digit(raw[at]) {
            if n==6 {return None;}
            frac=frac.checked_mul(10)?.checked_add((raw[at]-b'0') as i64)?;
            n+=1;at+=1;
        }
        if n==0 {return None;}
    }
    if at!=raw.len() {return None;}
    while n<6 {frac=frac.checked_mul(10)?;n+=1;}
    let x=whole.checked_mul(SCALE)?.checked_add(frac)?;
    if x>MAX_INTEGRAL*SCALE {return None;}
    if neg {x.checked_neg()} else {Some(x)}
}
fn append_unsigned(out:&mut Vec<u8>,mut x:u64) {
    let mut digits:Vec<u8>=Vec::new();
    loop {digits.push(b'0'+(x%10) as u8);x/=10;if x==0 {break;}}
    let mut i=digits.len();while i>0 {i-=1;out.push(digits[i]);}
}
const NOT_FOUND:&[u8]=b"{\"error\":\"not_found\"}";
fn int32(v:Option<&Value>)->Option<i64> {
    let Some(Value::Number(raw))=v else{return None;};
    let n=integer(raw.as_slice())?;
    if n< -2147483648 || n>2147483647 {None}else{Some(n)}
}
fn smallint(v:Option<&Value>)->Vec<u8> {
    let Some(Value::Number(raw))=v else{return b"null".to_vec();};
    let Some(n)=integer(raw.as_slice()) else{return b"null".to_vec();};
    if n< -32768 || n>32767{return b"null".to_vec();}
    raw.to_vec()
}
fn text_value(v:Option<&Value>)->Vec<u8> {
    if let Some(Value::Text(s))=v {
        let mut out=Vec::new();encode_string(&mut out,s.as_slice());return out;
    }
    b"null".to_vec()
}
fn numeric(v:Option<&Value>)->Vec<u8> {
    if let Some(Value::Number(raw))=v {return raw.to_vec();}
    b"null".to_vec()
}
fn pair(out:&mut Vec<u8>,name:&[u8],value:&[u8]) {
    if out.len()>1 {out.push(b',');}
    encode_string(out,name);out.push(b':');push_bytes(out,value);
}
fn projection(row:&Value,id:i64)->Vec<u8>{
    match row {Value::Null=>return NOT_FOUND.to_vec(),Value::Object(_)=>(),_=>return UPSTREAM.to_vec()}
    if let Some(n)=int32(get(row,b"id")){if n!=id{return FENCE.to_vec();}}
    let string_keys:&[&[u8]]=&[b"name",b"model",b"current_state",b"recorded_at_utc"];
    for key in string_keys {
        if let Some(v)=get(row,key){if let Value::Text(_)=v{if !safe_atom(v){return FENCE.to_vec();}}}
    }
    // Only the seven projected f64-like fields. The bounded decimal fixture
    // refuses unsupported numeric shapes, never fabricates null or zero.
    let numeric_keys:&[&[u8]]=&[b"rated_range_km",b"est_range_km",b"odometer_km",b"outside_temp_c",b"inside_temp_c",b"latitude",b"longitude"];
    for key in numeric_keys {
        if let Some(v)=get(row,key){if let Value::Number(_)=v{if decimal(v).is_none(){return FENCE.to_vec();}}}
    }
    let mut out=b"{".to_vec();let mut idwire=Vec::new();append_unsigned(&mut idwire,id as u64);
    pair(&mut out,b"car_id",&idwire);
    pair(&mut out,b"name",&text_value(get(row,b"name")));
    pair(&mut out,b"model",&text_value(get(row,b"model")));
    pair(&mut out,b"state",&text_value(get(row,b"current_state")));
    pair(&mut out,b"battery_level_pct",&smallint(get(row,b"battery_level")));
    pair(&mut out,b"usable_battery_level_pct",&smallint(get(row,b"usable_battery_level")));
    for key in numeric_keys {pair(&mut out,key,&numeric(get(row,key)));}
    pair(&mut out,b"recorded_at_utc",&text_value(get(row,b"recorded_at_utc")));
    out.push(b'}');
    let mut result=b"{\"result\":".to_vec();
    push_bytes(&mut result,&out);push_bytes(&mut result,b",\"synthetic\":true,\"trusted\":false,\"read_only\":true,\"write_calls\":0}");result
}
fn handle(bytes:&[u8])->Vec<u8> {
    let root=match decode(bytes){
        Ok(v)=>v,Err(JsonError::Duplicate)=>return BAD.to_vec(),Err(JsonError::Bound)=>return BAD.to_vec(),Err(_)=>return MALFORMED.to_vec(),
    };
    if !allowed(&root,&[b"tool",b"arguments",b"fixture"])||!text(get(&root,b"tool"),b"get_car_status"){return BAD.to_vec();}
    match &root {Value::Object(fields) if fields.len()==3=>(),_=>return BAD.to_vec(),}
    let Some(args)=get(&root,b"arguments")else{return BAD.to_vec();};
    if !allowed(args,&[b"car_id"]){return BAD.to_vec();}
    match args {Value::Object(fields) if fields.len()==1=>(),_=>return BAD.to_vec(),}
    let Some(id)=int32(get(args,b"car_id")) else{return BAD.to_vec();};
    if id<=0{return BAD.to_vec();}
    let Some(f)=get(&root,b"fixture")else{return BAD.to_vec();};
    if !allowed(f,&[b"query",b"bind_car_id",b"row"]){return BAD.to_vec();}
    match f {Value::Object(fields) if fields.len()==3=>(),_=>return BAD.to_vec(),}
    if !text(get(f,b"query"),b"get_car_status_v1")||int32(get(f,b"bind_car_id"))!=Some(id){return BAD.to_vec();}
    let Some(row)=get(f,b"row")else{return BAD.to_vec();};
    projection(row,id)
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
