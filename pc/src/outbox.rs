// SPDX-License-Identifier: GPL-3.0-or-later
//! Sending: one file after the other, each until the receiver says "done".
use crate::frame::{Frame, parse_id};
use crate::hub::{Hub, PeerRt, Progress};
use crate::identity::Fp;
use crate::inbox::{WINDOW, hash_from_start};
use crate::now;
use crate::pace::Pace;
use crate::store::{Out, Past};
use bytes::Bytes;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{self, Read};
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;
use tokio::sync::mpsc::{Sender, UnboundedReceiver, UnboundedSender};
use tokio::task::block_in_place;

const TRIES: u32 = 5;

enum End {
    Done(Value),
    Fail(String),
    /// the person took it back
    Gone,
    /// the file here changed while it was read
    Changed,
    /// the file here cannot be read
    Here(&'static str),
    Lost,
}

pub fn look_at(p: &Path) -> io::Result<(u64, i64)> {
    let m = std::fs::metadata(p)?;
    if !m.is_file() {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "not a file"));
    }
    Ok((m.len(), m.mtime() * 1_000_000_000 + m.mtime_nsec()))
}

pub struct Outbox {
    pub hub: Arc<Hub>,
    pub peer: Fp,
    pub rt: Arc<PeerRt>,
    pub tell: UnboundedSender<Value>,
    pub pieces: Sender<Frame>,
    pub replies: UnboundedReceiver<Value>,
}

impl Outbox {
    pub async fn run(mut self) {
        let peer = self.peer.hex();
        loop {
            let next = self.hub.look(|s| s.outs.iter().find(|o| o.peer == peer && o.problem.is_none()).cloned());
            let Some(job) = next else {
                self.rt.files.notified().await;
                continue;
            };
            let hub = self.hub.clone();
            let fits = !job.app || job.tries < 3 && hub.app_fits(self.peer, &job.name);
            let end = if fits { self.one(&job).await } else { End::Fail("cancelled".into()) };
            let ev = |state: &str, more| hub.file_event(&peer, false, &job.id, &job.name, job.size, state, more);
            let edit = |f: &dyn Fn(&mut Out)| {
                hub.change(|s| {
                    if let Some(o) = s.outs.iter_mut().find(|o| o.id == job.id) {
                        f(o)
                    }
                })
            };
            let over = |ok: bool, place: &str| {
                hub.change(|s| {
                    s.outs.retain(|o| o.id != job.id);
                    s.remember(Past {
                        id: job.id.clone(),
                        peer: peer.clone(),
                        incoming: false,
                        name: job.name.clone(),
                        size: job.size,
                        place: place.into(),
                        at: now(),
                        ok,
                    })
                })
            };
            match end {
                End::Lost => {
                    // whoever closes each time it gets this one is not asked for ever
                    if job.app {
                        edit(&|o| o.tries += 1)
                    }
                    return;
                }
                End::Done(v) => {
                    let place = v["where"].as_str().unwrap_or("").chars().take(300).collect::<String>();
                    over(true, &place);
                    ev("done", json!({"where": place, "saved": v["name"]}));
                }
                End::Gone => {
                    let _ = self.tell.send(json!({"t": "cancel", "id": job.id}));
                    ev("cancelled", json!({}));
                }
                End::Fail(w) if w == "cancelled" => {
                    over(false, "");
                    ev("cancelled", json!({"why": "there"}));
                }
                End::Fail(w) if w == "busy" => tokio::time::sleep(Duration::from_secs(3)).await,
                End::Fail(w) if w == "checksum" && job.tries < TRIES => edit(&|o| o.tries += 1),
                End::Changed if job.tries < TRIES => {
                    // the receiver must not glue old and new together: new id
                    let _ = self.tell.send(json!({"t": "cancel", "id": job.id}));
                    if let Ok((size, mtime)) = look_at(&job.path) {
                        let id = hex::encode(crate::pairing::random::<16>());
                        edit(&|o| (o.id, o.size, o.mtime, o.tries) = (id.clone(), size, mtime, o.tries + 1));
                        hub.event(json!({"ev": "file_again", "old": job.id, "id": id}));
                    }
                    tokio::time::sleep(Duration::from_millis(300)).await;
                }
                End::Changed | End::Fail(_) | End::Here(_) if job.app && !matches!(&end, End::Fail(w) if w == "space") => {
                    over(false, "");
                    ev("cancelled", json!({"why": "there"}));
                    hub.app_said(self.peer, &job.name, "failed");
                }
                End::Changed | End::Fail(_) | End::Here(_) => {
                    let w = match &end {
                        End::Fail(w) => w.chars().take(20).collect(),
                        End::Here(w) => w.to_string(),
                        _ => "changing".to_string(),
                    };
                    edit(&|o| o.problem = Some(w.clone()));
                    ev("failed", json!({"why": w}));
                }
            }
        }
    }

    /// Next word of the receiver about this file; None if the person took it back.
    async fn reply(&mut self, id: &str) -> Result<Option<Value>, End> {
        loop {
            tokio::select! {
                v = self.replies.recv() => match v {
                    None => return Err(End::Lost),
                    Some(v) if v["id"] == id => return Ok(Some(v)),
                    Some(_) => {}
                },
                _ = self.rt.files.notified() => if self.gone(id) { return Ok(None) },
            }
        }
    }

    fn gone(&self, id: &str) -> bool {
        self.hub.look(|s| !s.outs.iter().any(|o| o.id == id))
    }

    async fn one(&mut self, job: &Out) -> End {
        match self.try_one(job).await {
            Ok(e) | Err(e) => e,
        }
    }

    async fn try_one(&mut self, job: &Out) -> Result<End, End> {
        let here = |e: io::Error| {
            End::Here(if e.kind() == io::ErrorKind::PermissionDenied { "unreadable" } else { "missing" })
        };
        if look_at(&job.path).map_err(here)? != (job.size, job.mtime) {
            return Err(End::Changed);
        }
        let mut f = File::open(&job.path).map_err(here)?;
        let id = parse_id(&job.id).ok_or(End::Here("missing"))?;
        // through the same queue as the pieces: an offer that overtakes the last pieces of a broken attempt would mix the two
        let offer = Frame::Msg(json!({"t": "offer", "id": job.id, "name": job.name, "size": job.size, "app": job.app}));
        self.pieces.send(offer).await.map_err(|_| End::Lost)?;
        let from = loop {
            let Some(v) = self.reply(&job.id).await? else { return Ok(End::Gone) };
            match v["t"].as_str() {
                Some("accept") => break v["from"].as_u64().filter(|n| *n <= job.size).ok_or(End::Fail("bad".into()))?,
                Some("done") => return Ok(End::Done(v)),
                Some("fail") => return Ok(End::Fail(v["why"].as_str().unwrap_or("bad").into())),
                _ => {}
            }
        };
        let hub = self.hub.clone();
        let mut prog = Progress::new(&hub, &job.peer, false, &job.id, &job.name, job.size);
        let mut sum = Sha256::new();
        block_in_place(|| hash_from_start(&mut f, from, &mut sum)).map_err(|_| End::Changed)?;
        let (mut at, mut acked, mut pace) = (from, from, Pace::new(WINDOW));
        let look = |v: Value, acked: &mut u64, pace: &mut Pace| match v["t"].as_str() {
            Some("ack") => {
                *acked = (*acked).max(v["at"].as_u64().unwrap_or(0));
                pace.confirmed(*acked);
                None
            }
            Some("done") => Some(End::Done(v)),
            Some("fail") => Some(End::Fail(v["why"].as_str().unwrap_or("bad").into())),
            _ => None,
        };
        while at < job.size {
            while let Ok(v) = self.replies.try_recv() {
                if v["id"] == job.id
                    && let Some(e) = look(v, &mut acked, &mut pace)
                {
                    return Ok(e);
                }
            }
            if self.gone(&job.id) {
                return Ok(End::Gone);
            }
            let want = (job.size - at).min(pace.piece());
            if at + want > acked + pace.window() {
                let Some(v) = self.reply(&job.id).await? else { return Ok(End::Gone) };
                if let Some(e) = look(v, &mut acked, &mut pace) {
                    return Ok(e);
                }
                continue;
            }
            let mut b = vec![0; want as usize];
            block_in_place(|| f.read_exact(&mut b)).map_err(|_| End::Changed)?;
            sum.update(&b);
            self.pieces.send(Frame::Piece { id, at, data: Bytes::from(b) }).await.map_err(|_| End::Lost)?;
            at += want;
            pace.sent(at);
            prog.at(at);
        }
        if look_at(&job.path).map_err(here)? != (job.size, job.mtime) {
            return Err(End::Changed);
        }
        // through the same queue as the pieces, so that it cannot overtake them
        let end = json!({"t": "end", "id": job.id, "sha": hex::encode(sum.finalize())});
        self.pieces.send(Frame::Msg(end)).await.map_err(|_| End::Lost)?;
        loop {
            let Some(v) = self.reply(&job.id).await? else { return Ok(End::Gone) };
            if let Some(e) = look(v, &mut acked, &mut pace) {
                return Ok(e);
            }
        }
    }
}
