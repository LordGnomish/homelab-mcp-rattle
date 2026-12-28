// Rattle Rust dialect synthetic-only HA get_state projection slice.
// Bounded parser and framing from reviewed synthetic AdGuard fixture; no real provider.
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
fn member(names: &[&[u8]], key: &[u8]) -> bool {
    for name in names { if *name == key { return true; } }
    false
}
fn safe_name(name: &[u8]) -> bool {
    if name.is_empty() || name.len()>100 { return false; }
    for b in name {
        if !(digit(*b) || (*b>=b'A' && *b<=b'Z') || (*b>=b'a' && *b<=b'z') || *b==b'_' || *b==b'-' || *b==b'.' || *b==b'[' || *b==b']') { return false; }
    }
    true
}
fn before(a: &[u8], b: &[u8]) -> bool {
    for i in 0..a.len() {
        if i>=b.len() { return false; }
        if a[i] < b[i] { return true; }
        if a[i] > b[i] { return false; }
    }
    a.len()<b.len()
}
// Keep borrowed keys immutable: repeatedly select the next sorted index.
fn note(p: &Part, at: &[u8]) -> Vec<u8> {
    let mut out: Vec<u8>=Vec::new();
    let n=p.omitted.len();
    if n==0 { return out; }
    push_bytes(&mut out,at);
    if !at.is_empty() { if n>1 { push_bytes(&mut out,b".{"); } else { out.push(b'.'); } }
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
        if i>0 { out.push(b','); if at.is_empty() { out.push(b' '); } }
        push_bytes(&mut out,p.omitted[next].as_slice());
    }
    if n>1 && !at.is_empty() { out.push(b'}'); }
    out
}
fn whitespace_width(b: &[u8], i: usize) -> usize {
    if i>=b.len() { return 0; }
    let a=b[i];
    if a==32 || (a>=9 && a<=13) { return 1; }
    if i+1<b.len() && a==194 && (b[i+1]==133 || b[i+1]==160) { return 2; }
    if i+2>=b.len() { return 0; }
    let x=b[i+1];let y=b[i+2];
    if a==225 && x==154 && y==128 { return 3; }
    if a==226 && x==128 && ((y>=128 && y<=138)||y==168||y==169||y==175) { return 3; }
    if a==226 && x==129 && y==159 { return 3; }
    if a==227 && x==128 && y==128 { return 3; }
    0
}
fn trim_rust(b: &[u8]) -> &[u8] {
    let mut lo=0;let mut hi=b.len();
    loop {
        let w=whitespace_width(b,lo);
        if w==0 || lo+w>hi {break;}
        lo+=w;
    }
    loop {
        if hi<=lo {break;}
        let mut start=hi-1;
        while start>lo && b[start]>=128 && b[start]<=191 {start-=1;}
        let w=whitespace_width(b,start);
        if w==0 || start+w!=hi {break;}
        hi=start;
    }
    &b[lo..hi]
}
fn lower(c:u8)->bool {c>=b'a'&&c<=b'z'}
fn upper(c:u8)->bool {c>=b'A'&&c<=b'Z'}
fn entity_id(b:&[u8])->bool {
    let mut dot=0;let mut count=0;
    for i in 0..b.len(){
        let c=b[i];
        if c==b'.'{dot=i;count+=1;}
        else if !(lower(c)||digit(c)||c==b'_'){return false;}
    }
    count==1&&dot>=1&&dot<=64&&b.len()>dot+1&&b.len()-dot-1<=128
}
fn normalized(b:&[u8])->Vec<u8>{
    let mut out:Vec<u8>=Vec::new();let mut prev=b'_';
    for i in 0..b.len(){
        let c=b[i];
        if upper(c)&&(lower(prev)||(upper(prev)&&i+1<b.len()&&lower(b[i+1]))){out.push(b'_');}
        if upper(c){out.push(c+32);}
        else if lower(c)||digit(c){out.push(c);}
        else{out.push(b'_');}
        prev=c;
    }
    out
}
fn suffix(a:&[u8],b:&[u8])->bool {
    if b.len()>a.len(){return false;}
    let off=a.len()-b.len();
    for i in 0..b.len(){if a[off+i]!=b[i]{return false;}}
    true
}
fn trim_digits(a:&[u8])->&[u8]{
    let mut n=a.len();while n>0&&digit(a[n-1]){n-=1;}&a[..n]
}
fn strip_underscore(b:&[u8])->&[u8]{
    let mut lo=0;let mut hi=b.len();
    while lo<hi&&b[lo]==b'_'{lo+=1;}
    while hi>lo&&b[hi-1]==b'_'{hi-=1;}
    &b[lo..hi]
}
fn safe_lexical(b:&[u8])->bool {
    if b.len()>1024{return false;}
    for c in b{if *c<32||*c>126{return false;}}
    true
}
fn concat(a:&[u8],b:&[u8])->Vec<u8>{let mut o=a.to_vec();push_bytes(&mut o,b);o}
const ORDINARY: &[&[u8]]=&[b"status",b"state",b"error",b"err",b"fault",b"warning",b"exit",b"ret",b"return",b"response",b"result",b"reason",b"event",b"type",b"country",b"currency",b"language",b"region",b"area",b"postal",b"post",b"zip",b"bar",b"qr",b"source",b"color",b"colour",b"weather",b"condition",b"icon",b"product",b"trans",b"uni",b"en",b"de"];
const SECRET_WORDS: &[&[u8]]=&[b"password",b"passwords",b"passwd",b"passphrase",b"passphrases",b"psk",b"secret",b"secrets",b"token",b"credential",b"credentials",b"cookie",b"cookies",b"passwort",b"kennwort",b"geheimzahl",b"sifre",b"sifresi",b"parola",b"parolasi",b"kodu"];
const KEY_WORDS: &[&[u8]]=&[b"access",b"api",b"app",b"auth",b"encryption",b"host",b"license",b"master",b"private",b"public",b"secret",b"session",b"shared",b"ssh",b"wg"];
const CODE_WORDS: &[&[u8]]=&[b"pwd",b"passcode",b"pincode",b"otp",b"totp",b"sessionid",b"webhookid",b"webhookurl",b"accesscode",b"alarmcode",b"doorcode",b"lockcode",b"securitycode",b"unlockcode",b"usercode"];
fn ordinary_code(joined:&[u8])->bool {
    for o in ORDINARY {
        let c=concat(o,b"code");let cs=concat(c.as_slice(),b"s");
        if joined==c.as_slice()||joined==cs.as_slice(){return true;}
    }
    false
}
// Independent direct lexical ASCII subset of public Rust regex, preserving
// the reviewed Blood fixture boundary; not a general Unicode secret sanitizer.
fn secret_name(raw:&[u8],in_call:bool)->bool{
    let w=normalized(raw);let simple=strip_underscore(w.as_slice());
    if in_call&&simple==b"code"{return true;}
    if simple==b"code"{return false;}
    let mut tokens:Vec<Vec<u8>>=Vec::new();let mut start=0;
    for i in 0..w.len(){if w[i]==b'_'{tokens.push(w[start..i].to_vec());start=i+1;}}
    tokens.push(w[start..w.len()].to_vec());
    let last=trim_digits(tokens[tokens.len()-1].as_slice());
    let before: &[u8]=if tokens.len()>1{tokens[tokens.len()-2].as_slice()}else{b""};
    if (last==b"code"||last==b"codes")&&member(ORDINARY,before){return false;}
    if ordinary_code(last){return false;}
    if last.is_empty()&&!tokens[tokens.len()-1].is_empty()&&(suffix(before,b"code")||suffix(before,b"codes")){
        let prior: &[u8]=if tokens.len()>2{tokens[tokens.len()-3].as_slice()}else{b""};
        if (before==b"code"||before==b"codes")&&member(ORDINARY,prior){return false;}
        if ordinary_code(before){return false;}
        return true;
    }
    if last==b"pass"&&member(&[b"low",b"high",b"by"],before){return false;}
    if last==b"pass"||last==b"authorization"||suffix(last,b"code")||suffix(last,b"codes"){return true;}
    for i in 0..tokens.len(){
        let t=trim_digits(tokens[i].as_slice());
        let prev: &[u8]=if i>0{tokens[i-1].as_slice()}else{b""};
        if t==b"password"&&prev==b"no"&&i>1{continue;}
        for sw in SECRET_WORDS {if suffix(t,sw){return true;}}
        if member(&[b"schluessel",b"schlussel"],t)&&member(&[b"api",b"netzwerk",b"wlan"],prev){return true;}
        let words: &[&[u8]]=&[b"api",b"netzwerk",b"wlan"];
        for q in words{
            let z=concat(q,b"schluessel");let zz=concat(q,b"schlussel");
            if suffix(t,z.as_slice())||suffix(t,zz.as_slice()){return true;}
        }
        for kw in KEY_WORDS {
            let z=concat(kw,b"key");
            if suffix(t,z.as_slice()){return true;}
            if t==b"key"&&(suffix(prev,kw)||i>0){return true;}
        }
        if member(CODE_WORDS,t){return true;}
        if suffix(t,b"pin")&&!suffix(t,b"spin"){return true;}
        if (t==b"code"&&member(&[b"access",b"alarm",b"door",b"lock",b"security",b"unlock",b"user",b"pin"],prev))||(t==b"id"&&member(&[b"session",b"webhook"],prev))||(t==b"url"&&prev==b"webhook"){return true;}
    }
    false
}
fn value_text<'a>(v:Option<&'a Value>)->&'a [u8]{
    match v{Some(Value::Text(s))=>s.as_slice(),_=>b""}
}
fn has_text(v:&Value)->bool{
    match v{Value::Null=>false,Value::Text(s)=>!member(&[b"",b"unknown",b"unavailable"],s.as_slice()),_=>true}
}
fn secret_field(k:&[u8],v:&Value)->bool{
    match v{Value::Null=>return false,Value::Boolean(_)=>return false,Value::Text(s) if s.is_empty()=>return false,_=>()}
    (k.len()>=2&&(k[0]==b'x'||k[0]==b'X')&&k[1]==b'_')||secret_name(k,false)
}
// 0 omitted nested object; 1 representable scalar/list; 2 fixture fence.
fn shape(v:&Value)->u8{
    match v{
        Value::Object(rows)=>if rows.is_empty(){1}else{0},
        Value::Array(items)=>{
            let mut status=1;
            for item in items{let r=shape(item);if r==0{return 0;}if r==2{status=2;}}
            status
        },
        Value::Text(s)=>{
            if s.len()>1024{return 2;}
            for c in s{if *c<32||*c==127||*c==b'?'||*c==b'#'||*c==b'@'{return 2;}}
            1
        },
        _=>1,
    }
}
fn known(v:&Value)->bool{
    match v{
        Value::Null=>false,
        Value::Object(rows)=>{for row in rows{if known(&row.1){return true;}}false},
        Value::Array(items)=>{if items.is_empty(){return true;}for item in items{if known(item){return true;}}false},
        _=>true,
    }
}
fn encode_value(out:&mut Vec<u8>,v:&Value){
    match v{
        Value::Null=>push_bytes(out,b"null"),
        Value::Boolean(b)=>{if *b{push_bytes(out,b"true");}else{push_bytes(out,b"false");}},
        Value::Number(s)=>push_bytes(out,s.as_slice()),
        Value::Text(s)=>encode_string(out,s.as_slice()),
        Value::Array(items)=>{
            out.push(b'[');
            for i in 0..items.len(){if i>0{out.push(b',');}encode_value(out,&items[i]);}
            out.push(b']');
        },
        Value::Object(rows)=>{
            // Only empty objects survive shape; never serialize a nonempty object.
            if rows.is_empty(){push_bytes(out,b"{}");}
        },
    }
}
struct Part{payload:Vec<u8>,omitted:Vec<Vec<u8>>,known:bool,accepted:bool,redacted:bool}
fn part()->Part{Part{payload:Vec::new(),omitted:Vec::new(),known:false,accepted:true,redacted:false}}
fn remember(p:&mut Part,k:&[u8]){for n in &p.omitted{if n.as_slice()==k{return;}}p.omitted.push(k.to_vec());}
fn put(p:&mut Part,k:&[u8],v:&[u8],has_value:bool){
    if !p.payload.is_empty(){p.payload.push(b',');}
    encode_string(&mut p.payload,k);p.payload.push(b':');push_bytes(&mut p.payload,v);
    if has_value{p.known=true;}
}
fn atom(p:&mut Part,k:&[u8],v:&Value,code:bool){
    if code&&has_text(v){put(p,k,b"\"[REDACTED]\"",true);p.redacted=true;return;}
    if secret_field(k,v){remember(p,k);return;}
    let n=shape(v);
    if n==0{remember(p,k);return;}
    if n==2{p.accepted=false;return;}
    let mut encoded:Vec<u8>=Vec::new();encode_value(&mut encoded,v);
    put(p,k,encoded.as_slice(),known(v));
}
fn section(v:&Value,attrs:bool,code:bool)->Part{
    let mut p=part();
    let rows=match v{Value::Object(rows)=>rows,_=>{p.accepted=false;return p;}};
    for row in rows{
        let k=row.0.as_slice();let x=&row.1;
        if !safe_name(k){p.accepted=false;return p;}
        if !attrs&&!member(&[b"id",b"parent_id",b"user_id"],k){remember(&mut p,k);continue;}
        atom(&mut p,k,x,attrs&&code&&member(&[b"initial",b"options"],k));
        if !p.accepted{return p;}
    }
    p
}
fn helper_code(id:&[u8],attrs:Option<&Value>)->Option<bool>{
    let mut pos=0;while pos<id.len()&&id[pos]!=b'.'{pos+=1;}
    if pos==id.len(){return Some(false);}
    let d=&id[..pos];let name=&id[pos+1..];
    if !member(&[b"input_text",b"text",b"input_number",b"input_select",b"number",b"select"],d){return Some(false);}
    let title: &[u8]=match attrs{Some(v)=>value_text(get(v,b"friendly_name")),_=>b""};
    if !safe_lexical(title){return None;}
    let doubt=if member(&[b"input_text",b"text"],d){
        match attrs{Some(v)=>!text(get(v,b"mode"),b"text"),_=>true}
    }else{match attrs{Some(Value::Object(_))=>false,_=>true}};
    Some(doubt||secret_name(name,true)||secret_name(title,true))
}
fn project(v:&Value,id:&[u8])->Vec<u8>{
    let rows=match v{Value::Object(rows)=>rows,_=>return UPSTREAM.to_vec()};
    if let Some(raw)=get(v,b"entity_id"){if !text(Some(raw),id){return FENCE.to_vec();}}
    let code=match helper_code(id,get(v,b"attributes")){Some(c)=>c,None=>return FENCE.to_vec()};
    let mut p=part();let mut ap=part();let mut cp=part();
    for row in rows{
        let k=row.0.as_slice();let x=&row.1;
        if !safe_name(k){return FENCE.to_vec();}
        if member(&[b"entity_id",b"state",b"last_changed",b"last_updated",b"last_reported"],k){
            atom(&mut p,k,x,code&&k==b"state");
        }else if k==b"attributes"||k==b"context"{
            match x{
                Value::Null=>put(&mut p,k,b"null",false),
                Value::Object(_)=>{
                    let sub=section(x,k==b"attributes",code);
                    if !sub.accepted{return FENCE.to_vec();}
                    let mut data=b"{".to_vec();push_bytes(&mut data,sub.payload.as_slice());data.push(b'}');
                    put(&mut p,k,data.as_slice(),sub.known);
                    if sub.redacted{p.redacted=true;}
                    if k==b"attributes"{ap=sub;}else{cp=sub;}
                },
                _=>remember(&mut p,k)
            }
        }else{remember(&mut p,k);}
        if !p.accepted{return FENCE.to_vec();}
    }
    if !p.known{return UPSTREAM.to_vec();}
    let mut notes=note(&p,b"");
    let an=note(&ap,b"attributes");let cn=note(&cp,b"context");
    if !an.is_empty(){if !notes.is_empty(){push_bytes(&mut notes,b", ");}push_bytes(&mut notes,an.as_slice());}
    if !cn.is_empty(){if !notes.is_empty(){push_bytes(&mut notes,b", ");}push_bytes(&mut notes,cn.as_slice());}
    if notes.len()>2000{return FENCE.to_vec();}
    let mut out=b"{\"result\":{".to_vec();push_bytes(&mut out,p.payload.as_slice());out.push(b'}');
    if !notes.is_empty(){
        let mut message=b"Not shown, because secret or not on the list of this tool: ".to_vec();
        push_bytes(&mut message,notes.as_slice());push_bytes(&mut out,b",\"note\":");encode_string(&mut out,message.as_slice());
    }
    if p.redacted{push_bytes(&mut out,b",\"redaction_note\":\"[REDACTED] stands where a secret was taken out.\"");}
    out.push(b'}');out
}
fn receipt(v:&[u8],id:&[u8])->Vec<u8>{
    let mut r=b"{\"call\":{\"method\":\"GET\",\"path\":".to_vec();
    let mut path=b"/api/states/".to_vec();push_bytes(&mut path,id);encode_string(&mut r,path.as_slice());
    push_bytes(&mut r,b"},\"answer\":");push_bytes(&mut r,v);r.push(b'}');r
}
fn handle(bytes:&[u8])->Vec<u8>{
    let root=match decode(bytes){
        Ok(v)=>v,Err(JsonError::Duplicate)=>return BAD.to_vec(),Err(JsonError::Bound)=>return BAD.to_vec(),Err(_)=>return MALFORMED.to_vec()
    };
    if !allowed(&root,&[b"tool",b"arguments",b"fixture"])||!text(get(&root,b"tool"),b"get_state"){return BAD.to_vec();}
    let args=match get(&root,b"arguments"){Some(v)=>v,None=>return BAD.to_vec()};
    if !allowed(args,&[b"entity_id"]){return BAD.to_vec();}
    let name=match get(args,b"entity_id"){Some(Value::Text(s))=>s.as_slice(),_=>return BAD.to_vec()};
    let id=trim_rust(name);
    if !entity_id(id){return BAD.to_vec();}
    let fixture=match get(&root,b"fixture"){Some(v)=>v,None=>return BAD.to_vec()};
    receipt(project(fixture,id).as_slice(),id)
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
