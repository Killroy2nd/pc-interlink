// SPDX-License-Identifier: GPL-3.0-or-later
//! Getting to know each other: secret from the QR code, then three words on both screens.
//! Between two PCs (near.rs) there is no secret, and a number instead of the words.
use crate::frame::{Frame, Reader, bye};
use crate::hub::{Hub, MAX_WAIT_PERSON, write_msg};
use crate::identity::Fp;
use crate::store::Peer;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::io;
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::{Duration, Instant};
use subtle::ConstantTimeEq;
use tokio::io::{AsyncRead, AsyncWrite};
use tokio::sync::mpsc;
use tokio::time::timeout;

pub const GOOD_FOR: Duration = Duration::from_secs(600);
const WRONG_MAX: u32 = 5;
const STEP: Duration = Duration::from_secs(10);

/// An open invitation: a QR code is on the screen.
pub struct Invite {
    pub secret: [u8; 16],
    pub until: Instant,
    pub wrong: u32,
}

pub fn random<const N: usize>() -> [u8; N] {
    let mut b = [0; N];
    getrandom::fill(&mut b).expect("the system gives no random numbers");
    b
}

pub fn commit(b: &[u8]) -> String {
    hex::encode(Sha256::new().chain_update(b"pcinterlink commit").chain_update(b).finalize())
}

/// The 24 bits that people compare, as words or as a number.
fn compare(host: Fp, guest: Fp, b: &[u8], a: &[u8]) -> [u8; 3] {
    let h = Sha256::new()
        .chain_update(b"pcinterlink words")
        .chain_update(host.0)
        .chain_update(guest.0)
        .chain_update(b)
        .chain_update(a)
        .finalize();
    [h[0], h[1], h[2]]
}
pub fn words(host: Fp, guest: Fp, b: &[u8], a: &[u8]) -> [&'static str; 3] {
    let list: Vec<&str> = include_str!("../../protocol/words.txt").lines().collect();
    debug_assert_eq!(list.len(), 256);
    compare(host, guest, b, a).map(|i| list[i as usize])
}
/// The same 24 bits as eight digits, nothing is lost: as strong as the words.
pub fn number(host: Fp, guest: Fp, b: &[u8], a: &[u8]) -> String {
    let [x, y, z] = compare(host, guest, b, a);
    let n = format!("{:08}", u32::from_be_bytes([0, x, y, z]));
    format!("{} {}", &n[..4], &n[4..])
}

fn no(why: &str) -> io::Error {
    io::Error::other(why.to_string())
}

fn nonce(v: &Value) -> io::Result<[u8; 32]> {
    let mut n = [0; 32];
    hex::decode_to_slice(v["n"].as_str().unwrap_or(""), &mut n).map_err(|_| no("bad"))?;
    Ok(n)
}

pub fn peer_from(v: &Value, fp: Fp, addr: Option<SocketAddr>) -> Peer {
    let word = |k: &str| {
        let s = v[k].as_str().unwrap_or("");
        if s.len() <= 16 && s.bytes().all(|b| b.is_ascii_lowercase()) { s.to_string() } else { String::new() }
    };
    let port = v["port"].as_u64().and_then(|p| u16::try_from(p).ok()).filter(|p| *p > 0);
    Peer {
        fp: fp.hex(),
        name: crate::names::device(v["name"].as_str().unwrap_or(""), "New device"),
        kind: word("kind"),
        pic: word("pic"),
        addrs: match (addr, port) {
            (Some(a), Some(p)) => vec![SocketAddr::new(a.ip(), p).to_string()],
            _ => vec![],
        },
        line: true,
        keep: "home".into(),
        ..Peer::default()
    }
}

async fn expect<R: AsyncRead + Unpin>(r: &mut Reader<R>, t: &str) -> io::Result<Value> {
    let read = async {
        loop {
            match r.next(|| ()).await? {
                Frame::Msg(v) if v["t"] == t => return Ok(v),
                Frame::Msg(v) if v["t"] == "hello" => continue, // the host still knew us
                Frame::Msg(v) if v["t"] == "pair_no" || v["t"] == "bye" => {
                    return Err(no(v["why"].as_str().unwrap_or("no")));
                }
                _ => return Err(no("bad")),
            }
        }
    };
    timeout(STEP, read).await.map_err(|_| no("silent"))?
}

/// Both screens show the words. Waits for the person here and for the other side;
/// the guest also waits until the host has stored it.
async fn both_yes<R, W>(r: &mut Reader<R>, w: &mut W, answers: &mut mpsc::Receiver<bool>, guest: bool) -> io::Result<()>
where
    R: AsyncRead + Unpin,
    W: AsyncWrite + Unpin,
{
    let (mut here, mut there, mut stored) = (false, false, !guest);
    let run = async {
        while !(here && there && stored) {
            tokio::select! {
                a = answers.recv(), if !here => match a {
                    Some(true) => { here = true; write_msg(w, &json!({"t": "pair_ok"})).await? }
                    _ => return Err(no("refused_here")),
                },
                f = r.next(|| ()) => match f? {
                    Frame::Msg(v) if v["t"] == "pair_ok" => there = true,
                    Frame::Msg(v) if v["t"] == "pair_done" && guest && here && there => stored = true,
                    Frame::Msg(v) if v["t"] == "pair_no" => return Err(no(v["why"].as_str().unwrap_or("no"))),
                    _ => return Err(no("bad")),
                },
            }
        }
        Ok(())
    };
    timeout(MAX_WAIT_PERSON, run).await.map_err(|_| no("too_late"))?
}

/// The side that shows the QR code. `start` is the stranger's first message.
pub async fn host<R, W>(hub: &Arc<Hub>, guest: Fp, from: SocketAddr, start: Value, mut r: Reader<R>, mut w: W)
where
    R: AsyncRead + Unpin,
    W: AsyncWrite + Unpin,
{
    let near = start["near"] == true;
    let given = start["secret"].as_str().and_then(|s| hex::decode(s).ok()).unwrap_or_default();
    let refusal = if near {
        (!hub.near_open()).then_some("not_open")
    } else {
        let mut p = hub.invite.lock().unwrap();
        match p.as_mut() {
            Some(i) if i.until > Instant::now() => {
                if bool::from(i.secret[..].ct_eq(&given)) {
                    *p = None; // good once
                    None
                } else {
                    i.wrong += 1;
                    if i.wrong >= WRONG_MAX {
                        *p = None;
                    }
                    Some("wrong_code")
                }
            }
            _ => Some("no_code"),
        }
    };
    if let Some(why) = refusal {
        let _ = write_msg(&mut w, &json!({"t": "pair_no", "why": why})).await;
        return;
    }
    let peer = peer_from(&start, guest, Some(from));
    let res = async {
        let mut answers = hub.ask_person()?;
        let b: [u8; 32] = random();
        // the guest may have typed an address and does not know who this is
        let c = if near { hub.look(|s| json!({"t": "pair_commit", "c": commit(&b), "name": s.name, "kind": s.kind})) } else { json!({"t": "pair_commit", "c": commit(&b)}) };
        write_msg(&mut w, &c).await?;
        let a = nonce(&expect(&mut r, "pair_nonce").await?)?;
        write_msg(&mut w, &json!({"t": "pair_reveal", "n": hex::encode(b)})).await?;
        let n = near.then(|| number(hub.me.fp, guest, &b, &a));
        hub.event(json!({"ev": "pair", "step": "words", "name": peer.name, "words": words(hub.me.fp, guest, &b, &a), "number": n}));
        both_yes(&mut r, &mut w, &mut answers, false).await?;
        hub.add_peer(peer.clone());
        write_msg(&mut w, &json!({"t": "pair_done"})).await
    }
    .await;
    finish(hub, res, guest, &mut w).await;
}

/// The side that scanned the code, or picked a PC (no secret).
pub async fn guest<R, W>(hub: &Arc<Hub>, host: Fp, at: SocketAddr, secret: Option<[u8; 16]>, mut r: Reader<R>, mut w: W) -> bool
where
    R: AsyncRead + Unpin,
    W: AsyncWrite + Unpin,
{
    let res = async {
        let mut answers = hub.ask_person()?;
        let mut hello = hub.hello();
        hello["t"] = "pair_start".into();
        match secret {
            Some(s) => hello["secret"] = hex::encode(s).into(),
            None => hello["near"] = true.into(),
        }
        write_msg(&mut w, &hello).await?;
        let c = expect(&mut r, "pair_commit").await?;
        let a: [u8; 32] = random();
        write_msg(&mut w, &json!({"t": "pair_nonce", "n": hex::encode(a)})).await?;
        let b = nonce(&expect(&mut r, "pair_reveal").await?)?;
        if c["c"] != commit(&b) {
            return Err(no("bad"));
        }
        let n = secret.is_none().then(|| number(host, hub.me.fp, &b, &a));
        let mut p = peer_from(&c, host, None); // named again by the first hello
        hub.event(json!({"ev": "pair", "step": "words", "name": p.name, "words": words(host, hub.me.fp, &b, &a), "number": n}));
        both_yes(&mut r, &mut w, &mut answers, true).await?;
        p.addrs = vec![at.to_string()];
        hub.add_peer(p);
        Ok(())
    }
    .await;
    finish(hub, res, host, &mut w).await
}

async fn finish<W: AsyncWrite + Unpin>(hub: &Hub, res: io::Result<()>, other: Fp, w: &mut W) -> bool {
    *hub.answer.lock().unwrap() = None;
    match &res {
        Ok(()) => hub.event(json!({"ev": "pair", "step": "done", "peer": other.hex()})),
        Err(e) => {
            let why = if e.get_ref().is_some() { e.to_string() } else { "lost".into() };
            let tell = if why == "refused_here" { "refused" } else { &why };
            let _ = write_msg(w, &json!({"t": "pair_no", "why": tell})).await;
            let _ = write_msg(w, &bye("bad")).await;
            hub.event(json!({"ev": "pair", "step": "failed", "why": why}));
        }
    }
    res.is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn words_hang_on_every_part() {
        let l: std::collections::HashSet<_> = include_str!("../../protocol/words.txt").lines().collect();
        assert_eq!(l.len(), 256);
        let (a, b) = (Fp([1; 32]), Fp([2; 32]));
        let w = words(a, b, &[3; 32], &[4; 32]);
        // the same values stand in the phone's test: both must agree
        assert_eq!(w.join(" "), include_str!("../../protocol/words.check").trim());
        let n = number(a, b, &[3; 32], &[4; 32]);
        assert_eq!(n, include_str!("../../protocol/number.check").trim());
        let bits: Vec<usize> = w.iter().map(|w| include_str!("../../protocol/words.txt").lines().position(|l| l == *w).unwrap()).collect();
        assert_eq!(n.replace(' ', "").parse::<usize>().unwrap(), bits[0] << 16 | bits[1] << 8 | bits[2]);
        for other in [
            words(b, a, &[3; 32], &[4; 32]),
            words(a, b, &[4; 32], &[3; 32]),
            words(a, Fp([9; 32]), &[3; 32], &[4; 32]),
        ] {
            assert_ne!(w, other);
        }
    }
}
