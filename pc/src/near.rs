// SPDX-License-Identifier: GPL-3.0-or-later
//! Linking two PCs without a camera. While the page for it is open on both, they see each other by
//! mDNS; one click starts the pairing in pairing.rs. What the network says about names and
//! fingerprints is only a hint: that nobody sits in between shows the number on both screens.
use crate::hub::Hub;
use crate::identity::Fp;
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tokio::sync::Notify;

/// The window asks again while its page is open.
const OPEN_FOR: Duration = Duration::from_secs(600);
const MOST: usize = 20;
/// The usual port and the nine behind it, see `listen` in hub.rs.
const PORT: u16 = 47110;
/// No I, L, O, U: nobody has to guess what was meant.
const SIGNS: &[u8; 32] = b"0123456789ABCDEFGHJKMNPQRSTVWXYZ";

#[derive(Clone, Debug, PartialEq)]
pub struct Found {
    pub fp: Fp,
    pub name: String,
    pub kind: String,
    pub at: Vec<SocketAddr>,
}

#[derive(Default)]
pub struct Near {
    until: Mutex<Option<Instant>>,
    /// by the tag in the announcement
    found: Mutex<BTreeMap<String, Found>>,
    /// wakes the finder
    pub change: Notify,
}

impl Hub {
    pub fn near_open(&self) -> bool {
        self.near.until.lock().unwrap().is_some_and(|u| u > Instant::now())
    }
    /// The page is open, or closed again.
    pub fn open_near(&self, on: bool) {
        *self.near.until.lock().unwrap() = (on && !self.off()).then(|| Instant::now() + OPEN_FOR);
        self.near.change.notify_one();
    }
    pub fn near_left(&self) -> Option<Duration> {
        self.near.until.lock().unwrap().map(|u| u.saturating_duration_since(Instant::now()))
    }
    /// Somebody else with that page open; None: closed there.
    pub fn near_seen(&self, tag: &str, f: Option<Found>) {
        let mut l = self.near.found.lock().unwrap();
        let change = match f {
            Some(f) if f.fp == self.me.fp || f.fp.tag() != tag || !(l.contains_key(tag) || l.len() < MOST) => false,
            Some(f) => l.insert(tag.into(), f.clone()) != Some(f),
            None => l.remove(tag).is_some(),
        };
        drop(l);
        if change {
            self.event(json!({"ev": "near"}))
        }
    }
    pub fn near_forget(&self) {
        self.near.found.lock().unwrap().clear()
    }
    pub fn near_at(&self, p: Fp) -> Vec<SocketAddr> {
        self.near.found.lock().unwrap().values().find(|f| f.fp == p).map(|f| f.at.clone()).unwrap_or_default()
    }
    pub fn near_status(&self) -> Value {
        if !self.near_open() {
            return Value::Null;
        }
        let list: Vec<Value> = self.near.found.lock().unwrap().values()
            .map(|f| json!({"fp": f.fp.hex(), "name": f.name, "kind": f.kind, "known": self.look(|s| s.peer(&f.fp.hex()).is_some())})).collect();
        json!({"list": list, "code": short(&crate::hub::addresses(), self.port())})
    }
}

/// Where this PC is, to be typed on the other one: eight signs for address and port, or the plain
/// address if they do not fit. No secret, and it proves nothing: the number does.
pub fn short(addrs: &[IpAddr], port: u16) -> String {
    let Some(a) = addrs.iter().find_map(|a| if let IpAddr::V4(a) = a { Some(*a) } else { None }) else {
        return addrs.first().map(|a| SocketAddr::new(*a, port).to_string()).unwrap_or_default();
    };
    match port.checked_sub(PORT).filter(|n| *n < 10) {
        None => SocketAddr::new(a.into(), port).to_string(),
        Some(n) => {
            let v = (u64::from(u32::from(a)) << 8) | (u64::from(n) << 4) | sum(a, n);
            let c: String = (0..8).rev().map(|i| SIGNS[(v >> (5 * i)) as usize & 31] as char).collect();
            format!("{} {}", &c[..4], &c[4..])
        }
    }
}
/// So that a slip of the finger is noticed.
fn sum(a: Ipv4Addr, n: u16) -> u64 {
    let d = a.octets();
    let all = d.iter().enumerate().map(|(i, b)| u64::from(b & 15) * (2 * i as u64 + 1) + u64::from(b >> 4) * (2 * i as u64 + 3)).sum::<u64>();
    (all + u64::from(n) * 7) & 15
}
pub fn parse_short(s: &str) -> Option<SocketAddr> {
    if s.len() > 100 {
        return None;
    }
    if let Ok(a) = s.trim().parse::<SocketAddr>() {
        return (a.port() > 0).then_some(a);
    }
    if let Ok(a) = s.trim().parse::<IpAddr>() {
        return Some(SocketAddr::new(a, PORT));
    }
    let mut v = 0u64;
    let mut n = 0;
    for c in s.chars().filter(|c| !c.is_whitespace() && *c != '-') {
        let c = match c.to_ascii_uppercase() { 'O' => '0', 'I' | 'L' => '1', c => c };
        v = v << 5 | SIGNS.iter().position(|s| *s as char == c)? as u64;
        n += 1;
        if n > 8 {
            return None;
        }
    }
    let (a, p) = (Ipv4Addr::from((v >> 8) as u32), (v >> 4 & 15) as u16);
    (n == 8 && p < 10 && v & 15 == sum(a, p)).then(|| SocketAddr::new(a.into(), PORT + p))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn short_codes() {
        for a in ["10.9.0.1", "192.0.2.254", "198.51.100.9", "203.0.113.77", "10.9.0.255"] {
            for p in 47110..47120 {
                let (ip, c) = (a.parse().unwrap(), short(&["fd00::1".parse().unwrap(), a.parse().unwrap()], p));
                assert_eq!(c.len(), 9, "{c}");
                assert_eq!(parse_short(&c), Some(SocketAddr::new(ip, p)));
                assert_eq!(parse_short(&c.to_lowercase().replace(' ', "-").replace('1', "l").replace('0', "o")), Some(SocketAddr::new(ip, p)));
            }
        }
        assert_eq!(short(&["10.9.0.1".parse().unwrap()], 47110), "184G 008C"); // stands in docs/protocol.md
        assert_eq!(short(&["10.9.0.1".parse().unwrap()], 50000), "10.9.0.1:50000");
        assert_eq!(parse_short("10.9.0.1:50000"), "10.9.0.1:50000".parse().ok());
        assert_eq!(parse_short(" 10.9.0.1 "), "10.9.0.1:47110".parse().ok());
        assert_eq!(short(&[], 47110), "");
        for bad in ["", "AAAA", "AAAA AAAA A", "!!!! !!!!", "pcinterlink://pair?v=1", "10.9.0.1:0", "UUUU UUUU", "\u{e9}"] {
            assert_eq!(parse_short(bad), None, "{bad}");
        }
    }
    #[test]
    fn most_slips_are_noticed() {
        let c: Vec<char> = short(&["192.0.2.20".parse().unwrap()], 47110).chars().collect();
        let (mut all, mut through) = (0, 0);
        for i in (0..9).filter(|i| *i != 4) {
            for s in SIGNS.iter().map(|s| *s as char).filter(|s| *s != c[i]) {
                let mut d = c.clone();
                d[i] = s;
                (all, through) = (all + 1, through + parse_short(&d.iter().collect::<String>()).is_some() as u32);
            }
        }
        assert!(through * 10 < all, "{through} of {all}");
    }
}
