// SPDX-License-Identifier: GPL-3.0-or-later
//! What the QR code says.
use crate::identity::Fp;
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD as B64};
use std::net::{IpAddr, SocketAddr};

#[derive(Debug, Clone, PartialEq)]
pub struct Code {
    pub fp: Fp,
    pub secret: [u8; 16],
    pub addrs: Vec<IpAddr>,
    pub port: u16,
    pub name: String,
}

const START: &str = "pcinterlink://pair?";

impl Code {
    pub fn text(&self) -> String {
        let a: Vec<_> = self.addrs.iter().map(|a| a.to_string()).collect();
        let n: String = self
            .name
            .bytes()
            .map(|b| if b.is_ascii_alphanumeric() { (b as char).to_string() } else { format!("%{b:02X}") })
            .collect();
        format!("{START}v=1&f={}&s={}&a={}&p={}&n={n}", B64.encode(self.fp.0), B64.encode(self.secret), a.join(","), self.port)
    }

    pub fn parse(s: &str) -> Option<Code> {
        if s.len() > 2000 {
            return None;
        }
        let q = s.trim().strip_prefix(START)?;
        let get = |k: &str| q.split('&').filter_map(|p| p.split_once('=')).find(|(a, _)| *a == k).map(|(_, v)| v);
        if get("v")? != "1" {
            return None;
        }
        let name = get("n").and_then(unescape).unwrap_or_default();
        Some(Code {
            fp: Fp(B64.decode(get("f")?).ok()?.try_into().ok()?),
            secret: B64.decode(get("s")?).ok()?.try_into().ok()?,
            addrs: get("a")?.split(',').filter_map(|a| a.parse().ok()).take(8).collect(),
            port: get("p")?.parse().ok().filter(|p| *p > 0)?,
            name: crate::names::device(&name, "PC"),
        })
    }

    pub fn sockets(&self) -> Vec<SocketAddr> {
        self.addrs.iter().map(|a| SocketAddr::new(*a, self.port)).collect()
    }
}

fn unescape(s: &str) -> Option<String> {
    let (b, mut out, mut i) = (s.as_bytes(), vec![], 0);
    while i < b.len() {
        if b[i] == b'%' {
            out.push(u8::from_str_radix(std::str::from_utf8(b.get(i + 1..i + 3)?).ok()?, 16).ok()?);
            i += 3
        } else {
            out.push(b[i]);
            i += 1
        }
    }
    String::from_utf8(out).ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn there_and_back() {
        let c = Code {
            fp: Fp([0xfb; 32]),
            secret: [0xff; 16],
            addrs: vec!["10.0.0.7".parse().unwrap(), "fd00::1".parse().unwrap()],
            port: 47110,
            name: "Küche & 漢 %=".into(),
        };
        assert_eq!(Code::parse(&c.text()), Some(c));
    }
    #[test]
    fn nonsense() {
        for s in ["", "http://x", START, "pcinterlink://pair?v=1&f=AA&s=AA&a=1.2.3.4&p=1", "pcinterlink://pair?v=2"] {
            assert_eq!(Code::parse(s), None);
        }
    }
}
