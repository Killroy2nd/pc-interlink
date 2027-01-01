// SPDX-License-Identifier: GPL-3.0-or-later
//! Receiving a file. Runs in its own thread, so a slow disk never stops the line.
use crate::hub::{Hub, Progress};
use crate::identity::Fp;
use crate::store::{In, Past};
use crate::{names, now};
use bytes::Bytes;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::mpsc::{Receiver, TryRecvError};
use tokio::sync::mpsc::UnboundedSender;

pub const WINDOW: u64 = 2 * 1024 * 1024;
const ACK: u64 = WINDOW / 4;
const MAX_FILE: u64 = 1 << 42; // 4 TB
const MAX_OPEN: usize = 200;
const SPARE: u64 = 64 * 1024 * 1024; // never fill a disk to the last byte
pub const OLD: u64 = 14 * 24 * 3600;

pub enum Cmd {
    Piece(u64, Bytes),
    End(String),
    /// the sender gave up
    Gone,
    /// the person here gave up
    Stop,
}

pub struct Offer {
    pub peer: Fp,
    pub id: String,
    pub name: String,
    pub size: u64,
}

/// Why a file cannot be taken, as sent to the other side.
type Why = &'static str;

fn why(e: io::Error) -> Why {
    match e.kind() {
        io::ErrorKind::StorageFull | io::ErrorKind::QuotaExceeded | io::ErrorKind::FileTooLarge => "space",
        io::ErrorKind::PermissionDenied | io::ErrorKind::ReadOnlyFilesystem => "denied",
        _ => "folder",
    }
}

pub fn receive(hub: Arc<Hub>, o: Offer, rx: Receiver<Cmd>, tell: UnboundedSender<Value>) {
    // an earlier line may still be writing the last pieces of this very file
    let key = hub.file_lock(&o.peer, &o.id);
    let _one = key.lock().unwrap_or_else(|e| e.into_inner());
    let peer = o.peer.hex();
    let fail = |w: Why| {
        let _ = tell.send(json!({"t": "fail", "id": o.id, "why": w}));
    };
    match take(&hub, &o, &peer, &rx, &tell) {
        Ok(Some(p)) => {
            let folder = Path::new(&p.place).parent().unwrap_or(Path::new("")).to_string_lossy().into_owned();
            let _ = tell.send(json!({"t": "done", "id": o.id, "name": p.name, "where": hub.folder_words(&folder)}));
        }
        Ok(None) => {} // line lost: the part stays and is continued later
        Err(w) => {
            fail(w);
            if w != "busy" && w != "cancelled" {
                hub.file_event(&peer, true, &o.id, &o.name, o.size, "failed", json!({"why": w}));
            }
        }
    }
}

fn take(
    hub: &Arc<Hub>,
    o: &Offer,
    peer: &str,
    rx: &Receiver<Cmd>,
    tell: &UnboundedSender<Value>,
) -> Result<Option<Past>, Why> {
    let (known, past, open) = hub.look(|s| {
        (s.incoming(peer, &o.id).cloned(), s.past_in(peer, &o.id).cloned(), s.ins.iter().filter(|i| i.peer == peer).count())
    });
    if let Some(p) = past {
        return if p.ok { Ok(Some(p)) } else { Err("cancelled") };
    }
    if o.size > MAX_FILE {
        return Err("bad");
    }
    // finish what a crash interrupted
    if let Some(i) = &known
        && let Some(p) = finish_placing(hub, i)
    {
        return Ok(Some(p));
    }
    let known = known.filter(|i| i.size == o.size && i.part.parent().is_some_and(|d| d.is_dir()));
    let rec = match known {
        Some(i) => i,
        None => {
            if open >= MAX_OPEN {
                return Err("busy");
            }
            let dir = hub.folder_for(peer).map_err(why)?;
            let i = In {
                id: o.id.clone(),
                peer: peer.into(),
                name: names::clean(&o.name),
                size: o.size,
                part: dir.join(format!(".pcinterlink-{}-{}.part", &peer[..8], o.id)),
                placing: None,
                at: now(),
            };
            hub.change(|s| {
                s.ins.retain(|x| !(x.peer == i.peer && x.id == i.id));
                s.ins.push(i.clone())
            });
            i
        }
    };
    let drop_part = || {
        let _ = fs::remove_file(&rec.part);
        hub.change(|s| s.ins.retain(|i| !(i.peer == rec.peer && i.id == rec.id)));
    };

    let (mut f, mut at) = open_part(&rec.part, o.size).map_err(|e| {
        drop_part();
        why(e)
    })?;
    if let Ok(v) = rustix::fs::statvfs(rec.part.parent().unwrap())
        && v.f_bavail.saturating_mul(v.f_frsize) < (o.size - at).saturating_add(SPARE.min((o.size - at) / 20))
    {
        drop_part();
        return Err("space");
    }
    let mut sum = Sha256::new();
    hash_from_start(&mut f, at, &mut sum).map_err(why)?;
    let _ = tell.send(json!({"t": "accept", "id": o.id, "from": at}));
    let mut prog = Progress::new(hub, peer, true, &o.id, &rec.name, o.size);
    prog.at(at);
    let mut acked = at;
    loop {
        // confirm as soon as nothing more is waiting: the sender measures its pace by this
        let next = match rx.try_recv() {
            Err(TryRecvError::Empty) => {
                if at > acked {
                    acked = at;
                    let _ = tell.send(json!({"t": "ack", "id": o.id, "at": at}));
                }
                rx.recv().ok()
            }
            r => r.ok(),
        };
        let Some(next) = next else { return Ok(None) };
        match next {
            Cmd::Gone => {
                drop_part();
                hub.file_event(peer, true, &o.id, &rec.name, o.size, "cancelled", json!({}));
                return Err("cancelled");
            }
            Cmd::Stop => {
                drop_part();
                return Err("cancelled");
            }
            Cmd::Piece(pos, data) => {
                let n = data.len() as u64;
                if pos != at || at + n > o.size || at + n > acked + WINDOW {
                    drop_part();
                    return Err("bad");
                }
                if let Err(e) = f.write_all(&data) {
                    // do not leave a full disk behind
                    drop_part();
                    return Err(why(e));
                }
                sum.update(&data);
                at += n;
                if at - acked >= ACK {
                    acked = at;
                    let _ = tell.send(json!({"t": "ack", "id": o.id, "at": at}));
                }
                prog.at(at);
            }
            Cmd::End(sha) => {
                if at != o.size || hex::encode(sum.finalize()) != sha {
                    drop_part();
                    return Err("checksum");
                }
                if let Err(e) = f.sync_all() {
                    drop_part();
                    return Err(why(e));
                }
                return place(hub, &rec).map(Some).map_err(why);
            }
        }
    }
}

fn open_part(p: &Path, size: u64) -> io::Result<(File, u64)> {
    let nofollow = rustix::fs::OFlags::NOFOLLOW.bits() as i32;
    let old = OpenOptions::new().read(true).append(true).custom_flags(nofollow).open(p);
    if let Ok(f) = old {
        let m = f.metadata()?;
        if m.is_file() && m.nlink() == 1 && m.len() <= size {
            return Ok((f, m.len()));
        }
    }
    match fs::remove_file(p) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(e),
        _ => {}
    }
    Ok((OpenOptions::new().read(true).append(true).create_new(true).open(p)?, 0))
}

pub fn hash_from_start(f: &mut File, len: u64, sum: &mut Sha256) -> io::Result<()> {
    f.seek(SeekFrom::Start(0))?;
    let (mut left, mut buf) = (len, vec![0; 256 * 1024]);
    while left > 0 {
        let n = (left as usize).min(buf.len());
        f.read_exact(&mut buf[..n])?;
        sum.update(&buf[..n]);
        left -= n as u64;
    }
    Ok(())
}

/// Gives the finished part its name. Never overwrites: the new name is made with
/// a hard link, which fails if something is there; where the file system knows no
/// links, an empty file reserves the name first.
fn place(hub: &Hub, rec: &In) -> io::Result<Past> {
    let dir = rec.part.parent().unwrap();
    loop {
        let to = names::first_free(dir, &rec.name);
        hub.change(|s| {
            if let Some(i) = s.ins.iter_mut().find(|i| i.peer == rec.peer && i.id == rec.id) {
                i.placing = Some(to.clone())
            }
        });
        match fs::hard_link(&rec.part, &to) {
            Ok(()) => fs::remove_file(&rec.part)?,
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(_) => {
                match OpenOptions::new().write(true).create_new(true).open(&to) {
                    Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                    r => drop(r?),
                }
                fs::rename(&rec.part, &to)?
            }
        }
        if let Ok(d) = File::open(dir) {
            let _ = d.sync_all();
        }
        return Ok(hub.placed(rec, to));
    }
}

/// After a crash between "about to place" and "placed".
pub fn finish_placing(hub: &Hub, i: &In) -> Option<Past> {
    let to: &PathBuf = i.placing.as_ref()?;
    let there = to.symlink_metadata().ok()?;
    match i.part.symlink_metadata() {
        Ok(p) if p.ino() == there.ino() && p.dev() == there.dev() => {
            let _ = fs::remove_file(&i.part); // linked, only the old name was left
            Some(hub.placed(i, to.clone()))
        }
        Ok(_) => {
            if there.is_file() && there.len() == 0 && i.size > 0 {
                let _ = fs::remove_file(to); // our empty place holder
            }
            None
        }
        Err(_) => (there.is_file() && there.len() == i.size).then(|| hub.placed(i, to.clone())),
    }
}
