// SPDX-License-Identifier: GPL-3.0-or-later
//! What must survive a restart: devices, folders, waiting files, what went where.
use crate::identity::{Fp, write_private};
use serde::{Deserialize, Serialize};
use std::io;
use std::path::{Path, PathBuf};

const PAST: usize = 2000;
const ADDRS: usize = 4;

#[derive(Serialize, Deserialize, Clone, Debug, Default)]
#[serde(default)]
pub struct Peer {
    pub fp: String,
    pub name: String,
    pub kind: String,
    pub pic: String,
    /// "address:port", newest first
    pub addrs: Vec<String>,
    /// None: a folder with the device's name inside the usual download folder
    pub folder: Option<PathBuf>,
    /// does the user want this line at all
    pub line: bool,
    /// "home", "hour" or "always"; set at; for "hour": until when
    pub keep: String,
    pub keep_at: u64,
    pub until: Option<u64>,
    /// a new name it was given here and does not know yet
    pub rename: Option<String>,
    /// show its notifications here
    pub notes: bool,
    /// show its text messages here
    pub texts: bool,
    /// pointer, keys and media from there; turn off, restart, sleep, lock from there
    pub may_control: bool,
    pub may_power: bool,
}

/// A file on its way out. Stays until it has arrived or the user gives up.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct Out {
    pub id: String,
    pub peer: String,
    pub path: PathBuf,
    pub name: String,
    pub size: u64,
    pub mtime: i64,
    pub tries: u32,
    /// set: waits for the user
    pub problem: Option<String>,
    /// the phone's own app, asked for there or sent with the button for it
    #[serde(default)]
    pub app: bool,
}

/// A file on its way in.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct In {
    pub id: String,
    pub peer: String,
    pub name: String,
    pub size: u64,
    pub part: PathBuf,
    /// set just before the finished file gets its final name
    pub placing: Option<PathBuf>,
    pub at: u64,
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Past {
    pub id: String,
    pub peer: String,
    pub incoming: bool,
    pub name: String,
    pub size: u64,
    /// where it is now: here (incoming) or as the other side said
    pub place: String,
    pub at: u64,
    pub ok: bool,
}

/// "Connected at 17:32": for the page about the connection.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Line {
    pub at: u64,
    pub peer: String,
    /// "on", or why it ended
    pub what: String,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct PhoneApp {
    pub path: PathBuf,
    pub version: String,
    pub size: u64,
    pub mtime: i64,
}

/// Another program of this user sent something. The words of a notice are not kept.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Asked {
    pub at: u64,
    pub by: String,
    pub peer: String,
    /// the name of the file; None: a notice
    pub file: Option<String>,
}

#[derive(Serialize, Deserialize, Clone, Debug, Default)]
#[serde(default)]
pub struct State {
    pub name: String,
    pub kind: String,
    pub pic: String,
    pub peers: Vec<Peer>,
    pub outs: Vec<Out>,
    pub ins: Vec<In>,
    pub past: Vec<Past>,
    pub log: Vec<Line>,
    /// the desktop's word for "this was allowed already"
    pub desk_token: Option<String>,
    /// switched off altogether by a person: no line, no search, no open port, also after a restart
    pub off: bool,
    /// the phone app this PC can hand on
    pub phone_app: Option<PhoneApp>,
    /// other programs of this user may send files and notices, and what they asked for
    pub programs: bool,
    pub asked: Vec<Asked>,
    /// how bright the screen was before "dim for the night"
    pub light_before: Option<u64>,
}

impl State {
    pub fn peer(&self, fp: &str) -> Option<&Peer> {
        self.peers.iter().find(|p| p.fp == fp)
    }
    pub fn peer_mut(&mut self, fp: &str) -> Option<&mut Peer> {
        self.peers.iter_mut().find(|p| p.fp == fp)
    }
    pub fn incoming(&self, peer: &str, id: &str) -> Option<&In> {
        self.ins.iter().find(|i| i.peer == peer && i.id == id)
    }
    pub fn past_in(&self, peer: &str, id: &str) -> Option<&Past> {
        self.past.iter().rev().find(|p| p.incoming && p.peer == peer && p.id == id)
    }
    pub fn remember(&mut self, p: Past) {
        self.past.push(p);
        let n = self.past.len();
        if n > PAST {
            self.past.drain(..n - PAST);
        }
    }
    /// A break of a few seconds is not worth a line.
    pub fn log(&mut self, peer: &str, what: &str) {
        let at = crate::now();
        let mut same = self.log.iter().rposition(|l| l.peer == peer);
        if what == "on"
            && let Some(i) = same.filter(|i| self.log[*i].what != "on" && self.log[*i].at + 5 > at)
        {
            self.log.remove(i);
            same = self.log.iter().rposition(|l| l.peer == peer);
        }
        if same.is_none_or(|i| self.log[i].what != what) {
            self.log.push(Line { at, peer: peer.into(), what: what.into() });
        }
        let n = self.log.len();
        if n > 200 {
            self.log.drain(..n - 200);
        }
    }
    pub fn seen_at(&mut self, fp: &str, addr: String) {
        if let Some(p) = self.peer_mut(fp) {
            p.addrs.retain(|a| *a != addr);
            p.addrs.insert(0, addr);
            p.addrs.truncate(ADDRS);
        }
    }
}

pub struct Store {
    file: PathBuf,
    pub st: State,
    /// the last save failed (full disk, mostly)
    pub unsaved: bool,
}

impl Store {
    pub fn open(dir: &Path) -> io::Result<Store> {
        let file = dir.join("state.json");
        let st = match std::fs::read(&file) {
            Ok(b) => serde_json::from_slice(&b).or_else(|_| {
                // should never happen; keep the broken one for a look
                std::fs::rename(&file, dir.join("state.broken.json")).map(|_| State::default())
            })?,
            Err(e) if e.kind() == io::ErrorKind::NotFound => State::default(),
            Err(e) => return Err(e),
        };
        Ok(Store { file, st, unsaved: false })
    }

    /// Every change goes through here and is on the disk when this returns.
    pub fn change<R>(&mut self, f: impl FnOnce(&mut State) -> R) -> R {
        let r = f(&mut self.st);
        let saved = serde_json::to_vec(&self.st).map_err(io::Error::from).and_then(|b| write_private(&self.file, &b));
        if let Err(e) = &saved {
            eprintln!("could not save the state: {e}");
        }
        self.unsaved = saved.is_err();
        r
    }

    pub fn paired(&self) -> Vec<Fp> {
        self.st.peers.iter().filter_map(|p| Fp::parse(&p.fp)).collect()
    }
}
