// SPDX-License-Identifier: GPL-3.0-or-later
//! One line to one known device, from "hello" to its end.
use crate::frame::{Frame, MAX_JSON, Reader, bye, parse_id};
use crate::hub::{Hub, Kick, Lost, write_msg};
use crate::identity::Fp;
use crate::inbox::{self, Cmd, Offer};
use crate::outbox::Outbox;
use bytes::BytesMut;
use serde_json::{Value, json};
use std::collections::HashMap;
use std::io;
use std::net::SocketAddr;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::mpsc::{SyncSender, TrySendError, sync_channel};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};
use tokio::io::{AsyncRead, AsyncWrite, AsyncWriteExt};
use tokio::sync::{Notify, mpsc};
use tokio::time::timeout;

const START: Duration = Duration::from_secs(8);
const MAX_INCOMING: usize = 4;
const PIECES_WAITING: usize = 256;

/// What others can do with a running line.
#[derive(Clone)]
pub struct Live {
    pub serial: u64,
    pub tell: mpsc::UnboundedSender<Value>,
    pub kick: mpsc::UnboundedSender<Kick>,
    pub probe: Arc<Notify>,
    /// when something was heard last, in ms since `born`
    pub heard: Arc<AtomicU64>,
    pub born: Instant,
}

/// `first`: the other side's hello, if it was read already. Our own hello is out.
pub async fn run<R, W>(hub: Arc<Hub>, peer: Fp, at: SocketAddr, i_called: bool, first: Option<Value>, mut r: Reader<R>, mut w: W) -> Lost
where
    R: AsyncRead + Unpin + Send + 'static,
    W: AsyncWrite + Unpin + Send + 'static,
{
    let hello = match first {
        Some(v) => v,
        None => match timeout(START, r.next(|| ())).await {
            Ok(Ok(Frame::Msg(v))) if v["t"] == "hello" => v,
            Ok(Ok(Frame::Msg(v))) if v["t"] == "bye" => return Lost::from_bye(&v),
            Ok(Ok(_)) => return Lost::Bad,
            Ok(Err(e)) => return Lost::from(&e),
            Err(_) => return Lost::Silent,
        },
    };
    r.max_json = MAX_JSON;
    r.pieces = true;
    let (tell, mut told) = mpsc::unbounded_channel::<Value>();
    let (kick, mut kicked) = mpsc::unbounded_channel();
    let probe = Arc::new(Notify::new());
    let (born, heard) = (Instant::now(), Arc::new(AtomicU64::new(0)));
    let live = Live { serial: hub.serial(), tell: tell.clone(), kick, probe: probe.clone(), heard: heard.clone(), born };

    // the smaller fingerprint decides which line counts
    if hub.me.fp < peer {
        if !hub.install(peer, live.clone()) {
            return Lost::NotPaired;
        }
        if write_msg(&mut w, &json!({"t": "welcome"})).await.is_err() {
            hub.remove(peer, live.serial, Lost::Closed);
            return Lost::Closed;
        }
    } else {
        match timeout(START, r.next(|| ())).await {
            Ok(Ok(Frame::Msg(v))) if v["t"] == "welcome" => {}
            Ok(Ok(Frame::Msg(v))) if v["t"] == "bye" => return Lost::from_bye(&v),
            Ok(Ok(_)) => return Lost::Bad,
            Ok(Err(e)) => return Lost::from(&e),
            Err(_) => return Lost::Silent,
        }
        if !hub.install(peer, live.clone()) {
            return Lost::NotPaired;
        }
    }
    heard.store(born.elapsed().as_millis() as u64, Relaxed);
    hub.greeted(peer, &hello, at, i_called);

    // writing: short messages always go before pieces of files
    let (pieces, mut piece) = mpsc::channel::<Frame>(4);
    let mut writer = tokio::spawn(async move {
        let mut buf = BytesMut::with_capacity(128 * 1024);
        loop {
            let mut last = false;
            tokio::select! {
                biased;
                m = told.recv() => match m {
                    Some(m) => { last = m["t"] == "bye"; Frame::Msg(m).encode(&mut buf)? }
                    None => return io::Result::Ok(()),
                },
                p = piece.recv() => match p { Some(p) => p.encode(&mut buf)?, None => return Ok(()) },
            }
            while !last && let Ok(m) = told.try_recv() {
                last = m["t"] == "bye";
                Frame::Msg(m).encode(&mut buf)?;
            }
            w.write_all(&buf).await?;
            w.flush().await?;
            if last {
                return w.shutdown().await;
            }
            buf.clear();
        }
    });

    // reading
    let (frames, mut frame) = mpsc::channel(32);
    let h = heard.clone();
    let reader = tokio::spawn(async move {
        loop {
            let f = r.next(|| h.store(born.elapsed().as_millis() as u64, Relaxed)).await;
            let end = f.is_err();
            if frames.send(f).await.is_err() || end {
                return;
            }
        }
    });

    let (replies, rx) = mpsc::unbounded_channel();
    let rt = hub.rt(peer);
    let sender = tokio::spawn(
        Outbox { hub: hub.clone(), peer, rt: rt.clone(), tell: tell.clone(), pieces, replies: rx }.run(),
    );

    let mut incoming: HashMap<String, (SyncSender<Cmd>, JoinHandle<()>)> = HashMap::new();
    let t = hub.cfg.timing.clone();
    let mut tick = tokio::time::interval((t.idle / 4).clamp(Duration::from_millis(20), Duration::from_secs(5)));
    tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    let ms = |d: Duration| d.as_millis() as u64;
    // (asked at, must hear until)
    let mut asked: Option<(u64, u64)> = None;
    let mut count = 0u64;

    let lost = loop {
        tokio::select! {
            f = frame.recv() => {
                let v = match f {
                    Some(Ok(Frame::Msg(v))) => v,
                    Some(Ok(Frame::Piece { id, at, data })) => {
                        let id = hex::encode(id);
                        // no such file: it was cancelled a moment ago
                        if let Some((c, _)) = incoming.get(&id) {
                            match c.try_send(Cmd::Piece(at, data)) {
                                Ok(()) => {}
                                Err(TrySendError::Full(_)) => break Lost::Bad, // ignores the window
                                Err(TrySendError::Disconnected(_)) => { incoming.remove(&id); }
                            }
                        }
                        continue;
                    }
                    Some(Err(e)) => break Lost::from(&e),
                    None => break Lost::Closed,
                };
                let id = v["id"].as_str().unwrap_or("").to_string();
                let has_id = parse_id(&id).is_some();
                match v["t"].as_str().unwrap_or("") {
                    "ping" => { let _ = tell.send(json!({"t": "pong", "n": v["n"]})); }
                    "pong" | "welcome" => {}
                    "bye" => break Lost::from_bye(&v),
                    "offer" => {
incoming.retain(|_, (_, run)| !run.is_finished());
                        let (Some(name), Some(size), true) = (v["name"].as_str(), v["size"].as_u64(), has_id) else { break Lost::Bad };
                        if incoming.len() >= MAX_INCOMING {
                            let _ = tell.send(json!({"t": "fail", "id": id, "why": "busy"}));
                            continue;
                        }
                        let (c, rx) = sync_channel(PIECES_WAITING);
                        let (hub, tell) = (hub.clone(), tell.clone());
                        let o = Offer { peer, id: id.clone(), name: name.into(), size };
                        incoming.insert(id, (c, std::thread::spawn(move || inbox::receive(hub, o, rx, tell))));
                    }
                    "end" => if let Some((c, _)) = incoming.remove(&id) {
                        let _ = c.try_send(Cmd::End(v["sha"].as_str().unwrap_or("").into()));
                    },
                    "cancel" if has_id => match incoming.remove(&id) {
                        Some((c, _)) => { let _ = c.try_send(Cmd::Gone); }
                        None => hub.forget_part(peer, &id),
                    },
                    "accept" | "ack" | "done" | "fail" => { let _ = replies.send(v); }
                    _ => hub.heard(peer, v),
                }
            }
            _ = tick.tick() => {
                let (now, last) = (ms(born.elapsed()), heard.load(Relaxed));
                match asked {
                    Some((at, _)) if last >= at => asked = None,
                    Some((_, until)) if now > until => break Lost::Silent,
                    Some(_) => {}
                    None if now > last + ms(hub.idle()) => {
                        count += 1;
                        asked = Some((now, now + ms(t.answer)));
                        let _ = tell.send(json!({"t": "ping", "n": count}));
                    }
                    None => {}
                }
            }
            // somebody suspects that the line is dead: ask now
            _ = probe.notified() => {
                let now = ms(born.elapsed());
                count += 1;
                let until = now + ms(t.probe);
                asked = Some((now, asked.map_or(until, |(_, u)| u.min(until))));
                let _ = tell.send(json!({"t": "ping", "n": count}));
                tick.reset_after(t.probe.min(Duration::from_millis(50)));
            }
            k = kicked.recv() => {
                let k = k.unwrap_or(Kick::Off);
                if let Kick::Stop(id) = &k {
                    if let Some((c, _)) = incoming.remove(id) { let _ = c.try_send(Cmd::Stop); }
                    continue;
                }
                let _ = tell.send(bye(k.why()));
                let _ = timeout(Duration::from_secs(1), &mut writer).await;
                break k.lost();
            }
            e = &mut writer => break match e { Ok(Err(e)) => Lost::from(&e), _ => Lost::Closed },
        }
    };
    // the last word of the other side may still be waiting behind a write error
    let lost = if matches!(lost, Lost::Closed) { last_word(&mut frame).await.unwrap_or(lost) } else { lost };
    reader.abort();
    sender.abort();
    writer.abort();
    let _ = (reader.await, sender.await);
    hub.remove(peer, live.serial, lost.clone());
    lost
}

async fn last_word(frame: &mut mpsc::Receiver<io::Result<Frame>>) -> Option<Lost> {
    let until = tokio::time::Instant::now() + Duration::from_millis(200);
    while let Ok(Some(Ok(f))) = tokio::time::timeout_at(until, frame.recv()).await {
        if let Frame::Msg(v) = f
            && v["t"] == "bye"
        {
            return Some(Lost::from_bye(&v));
        }
    }
    None
}
