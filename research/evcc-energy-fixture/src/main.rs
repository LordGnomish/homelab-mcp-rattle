// Rattle Rust dialect synthetic-only EVCC energy projection slice.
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
fn contains(bytes: &[u8], part: &[u8]) -> bool {
    if part.len()>bytes.len() { return false; }
    for i in 0..(bytes.len()-part.len()+1) {
        if &bytes[i..i+part.len()]==part { return true; }
    }
    false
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
// Exact bounded fixed-point micro-units for the fictional parity fixture.
// Other numeric shapes are refused as fixture_scope, not interpreted as zero.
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
fn number(v:Option<&Value>)->Option<i64> {match v {Some(x)=>decimal(x),None=>None}}
fn decimal_scope(v:&Value)->bool {
    match v {
        Value::Number(_)=>decimal(v).is_some(),
        Value::Array(xs)=>{for x in xs {if !decimal_scope(x) {return false;}} true},
        Value::Object(xs)=>{for x in xs {if !decimal_scope(&x.1) {return false;}} true},
        _=>true,
    }
}
fn append_unsigned(out:&mut Vec<u8>,mut x:u64) {
    let mut digits:Vec<u8>=Vec::new();
    loop {digits.push(b'0'+(x%10) as u8);x/=10;if x==0 {break;}}
    let mut i=digits.len();while i>0 {i-=1;out.push(digits[i]);}
}
fn num_wire(x:i64)->Vec<u8> {
    let mut out:Vec<u8>=Vec::new();
    let abs=if x<0 {out.push(b'-'); match x.checked_neg(){Some(y)=>y,None=>return b"null".to_vec()}}else{x};
    append_unsigned(&mut out,(abs/SCALE) as u64);
    let mut frac=abs%SCALE;
    if frac!=0 {
        out.push(b'.');
        let mut place=100000;
        while place>0 {
            out.push(b'0'+(frac/place) as u8);
            frac%=place;
            if frac==0 {break;}
            place/=10;
        }
    }
    out
}
fn bool_wire(b:bool)->Vec<u8> {if b {b"true".to_vec()} else {b"false".to_vec()}}
fn safe_raw(v:Option<&Value>)->Vec<u8> {
    match v {
        Some(x) if safe_atom(x)=>{let mut out=Vec::new();encode_atom(&mut out,x);out},
        _=>b"null".to_vec(),
    }
}
fn numeric(v:Option<&Value>)->Vec<u8> {if number(v).is_some() {safe_raw(v)}else{b"null".to_vec()}}
fn percentage(v:Option<&Value>,max:i64)->Vec<u8> {
    if let Some(n)=number(v) {if n>=0 && n<=max*SCALE {return safe_raw(v);}}
    b"null".to_vec()
}
fn bool_value(v:Option<&Value>,legacy:bool)->Vec<u8> {
    if let Some(Value::Boolean(x))=v {return bool_wire(*x);}
    if legacy {b"false".to_vec()}else{b"null".to_vec()}
}
fn raw(v:&Value,key:&[u8],legacy:bool,kind:u32,default_zero:bool)->Vec<u8> {
    let val=get(v,key);
    if legacy {
        if default_zero && val.is_none(){return b"0".to_vec();}
        return safe_raw(val);
    }
    match kind {
        1=>numeric(val),
        2=>percentage(val,100),
        3=>{if let Some(Value::Text(_))=val {safe_raw(val)}else{b"null".to_vec()}},
        4=>bool_value(val,false),
        _=>b"null".to_vec()
    }
}
fn pair(out:&mut Vec<u8>,key:&[u8],value:&[u8]) {
    if out.len()>1 {out.push(b',');}
    encode_string(out,key);out.push(b':');push_bytes(out,value);
}
fn pv(v:&Value,legacy:bool)->Vec<u8> {
    if let Some(n)=number(get(v,b"pvPower")) {return num_wire(n);}
    match get(v,b"pv"){
        Some(Value::Object(_))=>{if let Some(p)=get(v,b"pv"){if let Some(n)=number(get(p,b"power")){return num_wire(n);}}},
        Some(Value::Array(items))=>{
            let mut sum=0i64;let mut valid=!items.is_empty();
            for item in items {
                if let Some(n)=number(get(item,b"power")) {
                    let Some(next)=sum.checked_add(n) else {return b"null".to_vec();};sum=next;
                }else{valid=false;}
            }
            if legacy || valid {return num_wire(sum);}
        },
        _=>(),
    }
    if legacy{b"0".to_vec()}else{b"null".to_vec()}
}
fn grid(v:&Value,legacy:bool)->Vec<u8> {
    if let Some(n)=number(get(v,b"gridPower")) {return num_wire(n);}
    if let Some(g)=get(v,b"grid"){if let Some(n)=number(get(g,b"power")){return num_wire(n);}}
    if legacy{b"0".to_vec()}else{b"null".to_vec()}
}
fn null_or_absent(v:Option<&Value>)->bool{match v{None=>true,Some(Value::Null)=>true,_=>false}}
fn battery(v:&Value,legacy:bool)->Vec<u8> {
    let mut out=b"{".to_vec();
    let soc=get(v,b"batterySoc");let power=get(v,b"batteryPower");let capacity=get(v,b"batteryCapacity");
    let mut conf=if legacy{b"false".to_vec()}else{b"null".to_vec()};
    let mut ss=if legacy{safe_raw(soc)}else{percentage(soc,100)};
    let mut pp=if legacy{safe_raw(power)}else{numeric(power)};
    let mut cc=if legacy{safe_raw(capacity)}else{numeric(capacity)};
    match get(v,b"battery") {
        Some(Value::Object(_))=>{
            let Some(b)=get(v,b"battery") else {return b"null".to_vec();};
            conf=b"true".to_vec();
            if null_or_absent(soc){ss=if legacy{safe_raw(get(b,b"soc"))}else{percentage(get(b,b"soc"),100)};}
            if null_or_absent(power){pp=if legacy{safe_raw(get(b,b"power"))}else{numeric(get(b,b"power"))};}
            if null_or_absent(capacity){cc=if legacy{safe_raw(get(b,b"capacity"))}else{numeric(get(b,b"capacity"))};}
        },
        Some(Value::Array(items))=>{
            conf=bool_wire(!items.is_empty());
            if !items.is_empty(){
                let mut ps=0i64;let mut sc=0i64;let mut count=0i64;
                let mut all_p=true;let mut all_s=true;
                for row in items {
                    if let Some(n)=number(get(row,b"power")){
                        let Some(next)=ps.checked_add(n) else {return b"null".to_vec();};ps=next;
                    }else{all_p=false;}
                    if let Some(n)=number(get(row,b"soc")){
                        let Some(next)=sc.checked_add(n) else {return b"null".to_vec();};sc=next;count+=1;
                        if n<0 || n>100*SCALE {all_s=false;}
                    }else{all_s=false;}
                }
                pp=if legacy||all_p{num_wire(ps)}else{b"null".to_vec()};
                if count>0 && (legacy||all_s) {
                    // round(sum/count to tenths), exact half-away-from-zero.
                    let denom=count*100000;
                    let abs=if sc<0{-sc}else{sc};
                    let rounded=(abs+denom/2)/denom*100000;
                    ss=num_wire(if sc<0{-rounded}else{rounded});
                }else if !legacy{ss=b"null".to_vec();}
            }
        },
        _=>(),
    }
    pair(&mut out,b"configured",&conf);pair(&mut out,b"soc_pct",&ss);pair(&mut out,b"power_w",&pp);pair(&mut out,b"capacity_kwh",&cc);
    pair(&mut out,b"mode",&raw(v,b"batteryMode",legacy,3,false));
    pair(&mut out,b"priority_soc_pct",&raw(v,b"prioritySoc",legacy,2,false));
    pair(&mut out,b"buffer_soc_pct",&raw(v,b"bufferSoc",legacy,2,false));
    pair(&mut out,b"buffer_start_soc_pct",&raw(v,b"bufferStartSoc",legacy,2,false));
    pair(&mut out,b"discharge_control",&raw(v,b"batteryDischargeControl",legacy,4,false));
    pair(&mut out,b"grid_charge_active",&raw(v,b"batteryGridChargeActive",legacy,4,false));
    pair(&mut out,b"grid_charge_limit",&raw(v,b"batteryGridChargeLimit",legacy,1,false));
    out.push(b'}');out
}
fn vehicle_name(v:&Value)->Vec<u8>{let x=get(v,b"vehicleName");if let Some(Value::Text(s))=x{if !s.is_empty(){return safe_raw(x);}}b"null".to_vec()}
fn loadpoint(v:&Value,id:u64,legacy:bool)->Vec<u8>{
    let mut out=b"{".to_vec();let mut id_wire=Vec::new();append_unsigned(&mut id_wire,id);pair(&mut out,b"id",&id_wire);
    pair(&mut out,b"title",&raw(v,b"title",legacy,3,false));
    pair(&mut out,b"mode",&raw(v,b"mode",legacy,3,false));
    pair(&mut out,b"charge_power_w",&raw(v,b"chargePower",legacy,1,true));
    pair(&mut out,b"connected",&bool_value(get(v,b"connected"),legacy));
    pair(&mut out,b"charging",&bool_value(get(v,b"charging"),legacy));
    pair(&mut out,b"enabled",&bool_value(get(v,b"enabled"),legacy));
    pair(&mut out,b"vehicle_name",&vehicle_name(v));
    pair(&mut out,b"vehicle_soc_pct",&raw(v,b"vehicleSoc",legacy,2,false));
    pair(&mut out,b"vehicle_range_km",&raw(v,b"vehicleRange",legacy,1,false));
    pair(&mut out,b"limit_soc_pct",&raw(v,b"limitSoc",legacy,2,false));
    pair(&mut out,b"effective_limit_soc_pct",&raw(v,b"effectiveLimitSoc",legacy,2,false));
    pair(&mut out,b"effective_plan_soc_pct",&percentage(get(v,b"effectivePlanSoc"),100));
    pair(&mut out,b"limit_energy_kwh",&raw(v,b"limitEnergy",legacy,1,false));
    pair(&mut out,b"charged_energy_wh",&raw(v,b"chargedEnergy",legacy,1,false));
    pair(&mut out,b"min_current_a",&raw(v,b"minCurrent",legacy,1,false));
    pair(&mut out,b"max_current_a",&raw(v,b"maxCurrent",legacy,1,false));
    pair(&mut out,b"phases_configured",&raw(v,b"phasesConfigured",legacy,1,false));
    pair(&mut out,b"phases_active",&raw(v,b"phasesActive",legacy,1,false));
    pair(&mut out,b"plan_active",&bool_value(get(v,b"planActive"),legacy));
    pair(&mut out,b"plan_time",&raw(v,b"planTime",legacy,3,false));
    pair(&mut out,b"plan_soc_pct",&raw(v,b"planSoc",legacy,2,false));
    pair(&mut out,b"smart_cost_active",&bool_value(get(v,b"smartCostActive"),legacy));
    pair(&mut out,b"smart_cost_limit",&raw(v,b"smartCostLimit",legacy,1,false));
    out.push(b'}');out
}
fn loadpoints(v:&Value,legacy:bool)->Vec<u8>{let mut out=b"[".to_vec();if let Some(Value::Array(items))=get(v,b"loadpoints"){let mut id=0u64;for x in items {if id>0 {out.push(b',');}id+=1;push_bytes(&mut out,&loadpoint(x,id,legacy));}}out.push(b']');out}
fn summary(v:&Value,legacy:bool)->Vec<u8>{
    let mut out=b"{".to_vec();
    pair(&mut out,b"site_title",&raw(v,b"siteTitle",legacy,3,false));
    pair(&mut out,b"evcc_version",&raw(v,b"version",legacy,3,false));
    pair(&mut out,b"currency",&raw(v,b"currency",legacy,3,false));
    pair(&mut out,b"pv_power_w",&pv(v,legacy));
    pair(&mut out,b"grid_power_w",&grid(v,legacy));
    pair(&mut out,b"home_power_w",&raw(v,b"homePower",legacy,1,true));
    pair(&mut out,b"autarky_home_ratio",&percentage(get(v,b"autarkyHome"),1));
    pair(&mut out,b"autarky_loadpoints_ratio",&percentage(get(v,b"autarkyLoadpoints"),1));
    pair(&mut out,b"green_share_home_pct",&raw(v,b"greenShareHome",legacy,2,false));
    pair(&mut out,b"green_share_loadpoints_pct",&raw(v,b"greenShareLoadpoints",legacy,2,false));
    pair(&mut out,b"battery",&battery(v,legacy));
    pair(&mut out,b"smart_cost_type",&raw(v,b"smartCostType",legacy,3,false));
    pair(&mut out,b"smart_cost_available",&bool_value(get(v,b"smartCostAvailable"),legacy));
    pair(&mut out,b"tariff_grid",&raw(v,b"tariffGrid",legacy,1,false));
    pair(&mut out,b"tariff_feedin",&raw(v,b"tariffFeedIn",legacy,1,false));
    pair(&mut out,b"tariff_co2",&raw(v,b"tariffCo2",legacy,1,false));
    pair(&mut out,b"loadpoints",&loadpoints(v,legacy));
    out.push(b'}');out
}
fn handle(bytes:&[u8])->Vec<u8> {
    let root=match decode(bytes){
        Ok(v)=>v,Err(JsonError::Duplicate)=>return BAD.to_vec(),Err(JsonError::Bound)=>return BAD.to_vec(),Err(_)=>return MALFORMED.to_vec(),
    };
    if !allowed(&root,&[b"tool",b"arguments",b"fixture"])||!text(get(&root,b"tool"),b"get_energy_summary"){return BAD.to_vec();}
    match get(&root,b"arguments"){Some(Value::Object(fields)) if fields.is_empty()=>(),_=>return BAD.to_vec(),}
    let Some(f)=get(&root,b"fixture")else{return BAD.to_vec();};
    if !allowed(f,&[b"method",b"path",b"status",b"response_body"]){return BAD.to_vec();}
    match f{Value::Object(fields) if fields.len()==4=>(),_=>return BAD.to_vec(),}
    if !text(get(f,b"method"),b"GET")||!text(get(f,b"path"),b"/api/state"){return BAD.to_vec();}
    match get(f,b"status"){Some(Value::Number(raw)) if raw.as_slice()==b"200"=>(),_=>return UPSTREAM.to_vec(),}
    let Some(body)=get(f,b"response_body")else{return UPSTREAM.to_vec();};
    if let Value::Object(_)=body{}else{return UPSTREAM.to_vec();}
    let Some(Value::Array(items))=get(body,b"loadpoints")else{return UPSTREAM.to_vec();};
    for row in items {match row{Value::Object(_)=>(),_=>return UPSTREAM.to_vec(),}}
    if !decimal_scope(body){return FENCE.to_vec();}
    let mut out=b"{\"legacy\":".to_vec();
    push_bytes(&mut out,&summary(body,true));push_bytes(&mut out,b",\"canonical\":");push_bytes(&mut out,&summary(body,false));
    push_bytes(&mut out,b",\"read_only\":true,\"synthetic\":true,\"write_calls\":0,\"trusted\":false}");out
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
