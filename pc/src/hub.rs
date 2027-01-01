// SPDX-License-Identifier: GPL-3.0-or-later
//! Everything together: who may call, who is called, which line counts.
use crate::extras::Extras;
use crate::frame::{Frame, Reader, bye};
use crate::identity::{Fp, Identity};
use crate::pairing::{self, GOOD_FOR, Invite};
use crate::session::{self, Live};
use crate::store::{In, Out, Past, Peer, State, Store};
use crate::{code::Code, finder, inbox, names, now, outbox};
use bytes::BytesMut;
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet, VecDeque};
use std::io;
use std::net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::io::{AsyncWrite, AsyncWriteExt};
use tokio::net::{TcpListener, TcpSocket, TcpStream};
use tokio::sync::{Notify, broadcast, mpsc};
use tokio::task::AbortHandle;
use tokio::time::timeout;
use tokio_rustls::{TlsAcceptor, TlsConnector};

pub const MAX_WAIT_PERSON: Duration = Duration::from_secs(180);
const STRANGER: Duration = Duration::from_secs(10);
const STRANGERS: usize = 64;
const STRANGERS_PER_ADDRESS: usize = 16;

#[derive(Clone, Debug)]
pub struct Timing {
    /// nothing heard for this long: ask
    pub idle: Duration,
    /// no sign of life this long after asking: dead
    pub answer: Duration,
    /// the same when somebody already suspects it
    pub probe: Duration,
    pub connect: Duration,
    pub back: Duration,
    pub back_max: Duration,
}

impl Default for Timing {
    fn default() -> Self {
        let s = Duration::from_secs;
        Timing { idle: s(20), answer: s(8), probe: s(3), connect: s(3), back: s(1), back_max: s(60) }
    }
}

#[derive(Clone, Debug)]
pub struct Config {
    /// identity and state
    pub dir: PathBuf,
    /// where folders per device are made if the user chose none
    pub downloads: PathBuf,
    pub port: u16,
    pub timing: Timing,
    pub mdns: bool,
    pub name: String,
    pub kind: String,
}

/// Why there is no line. Said to the user in plain words by the window.
#[derive(Clone, Debug, PartialEq)]
pub enum Lost {
    /// no sign of life: asleep, or out of the network
    Silent,
    Closed,
    /// turned off by a person over there / here
    OffThere,
    OffHere,
    /// the other side does not know this device any more
    NotPaired,
    Replaced,
    Unreachable,
    /// another device answers at that address
    Stranger,
    Bad,
}

impl Lost {
    pub fn word(&self) -> &'static str {
        match self {
            Lost::Silent => "silent",
            Lost::Closed => "closed",
            Lost::OffThere => "off_there",
            Lost::OffHere => "off_here",
            Lost::NotPaired => "not_paired",
            Lost::Replaced => "replaced",
            Lost::Unreachable => "unreachable",
            Lost::Stranger => "stranger",
            Lost::Bad => "bad",
        }
    }
    pub fn from_bye(v: &Value) -> Lost {
        match v["why"].as_str() {
            Some("off") => Lost::OffThere,
            Some("not_paired") => Lost::NotPaired,
            Some("replaced") => Lost::Replaced,
            _ => Lost::Closed,
        }
    }
    pub fn from(e: &io::Error) -> Lost {
        match e.kind() {
            io::ErrorKind::TimedOut | io::ErrorKind::HostUnreachable | io::ErrorKind::NetworkUnreachable => Lost::Silent,
            io::ErrorKind::InvalidData if e.get_ref().is_some_and(|i| i.is::<rustls::Error>()) => Lost::Closed,
            io::ErrorKind::InvalidData => Lost::Bad,
            _ => Lost::Closed,
        }
    }
    /// calling again makes no sense before a person does something
    fn rest(&self) -> bool {
        matches!(self, Lost::OffThere | Lost::OffHere | Lost::NotPaired)
    }
}

pub enum Kick {
    Replaced,
    Off,
    Forgotten,
    /// the program ends
    Close,
    /// not the line, only this incoming file
    Stop(String),
}

impl Kick {
    pub fn why(&self) -> &'static str {
        match self {
            Kick::Replaced => "replaced",
            Kick::Off => "off",
            Kick::Forgotten => "not_paired",
            _ => "closed",
        }
    }
    pub fn lost(&self) -> Lost {
        match self {
            Kick::Replaced => Lost::Replaced,
            Kick::Off => Lost::OffHere,
            Kick::Forgotten => Lost::NotPaired,
            _ => Lost::Closed,
        }
    }
}

/// What is known about a device while the program runs.
#[derive(Default)]
pub struct PeerRt {
    live: Mutex<Option<Live>>,
    why: Mutex<Option<Lost>>,
    /// wakes the caller
    change: Notify,
    /// wakes the sender of files
    pub files: Notify,
    found: Mutex<Vec<SocketAddr>>,
    pub extras: Mutex<Extras>,
    caller: Mutex<Option<AbortHandle>>,
}

pub struct Hub {
    pub cfg: Config,
    pub me: Identity,
    store: Mutex<Store>,
    peers: Mutex<HashMap<Fp, Arc<PeerRt>>>,
    pub invite: Mutex<Option<Invite>>,
    pub answer: Mutex<Option<mpsc::Sender<bool>>>,
    pub near: crate::near::Near,
    events: broadcast::Sender<Value>,
    serial: AtomicU64,
    /// open windows: somebody is looking, so a dead line should show soon
    pub watchers: AtomicU64,
    port: AtomicU64,
    strangers: Mutex<VecDeque<(u64, IpAddr, AbortHandle)>>,
    #[allow(clippy::type_complexity)]
    file_locks: Mutex<HashMap<(Fp, String), Arc<Mutex<()>>>>,
    tls: TlsAcceptor,
    /// what is open to the network while switched on
    open: Mutex<Option<Open>>,
    pub remote: crate::remote::Remote,
    /// notices a phone has not confirmed yet
    pub notices: Mutex<HashMap<String, (Fp, tokio::sync::oneshot::Sender<String>)>>,
    pub bright: crate::bright::Bright,
}

pub async fn write_msg<W: AsyncWrite + Unpin>(w: &mut W, v: &Value) -> io::Result<()> {
    let mut b = BytesMut::new();
    Frame::Msg(v.clone()).encode(&mut b)?;
    let put = async {
        w.write_all(&b).await?;
        w.flush().await
    };
    timeout(Duration::from_secs(5), put).await.map_err(|_| io::ErrorKind::TimedOut)?
}

/// A file must not fill long queues, or the touchpad would lag behind it.
fn prompt(tcp: &TcpStream) {
    let _ = tcp.set_nodelay(true);
    let _ = rustix::net::sockopt::set_socket_send_buffer_size(tcp, 128 * 1024);
}

/// Says a last word so that it really arrives.
async fn part<R, W>(r: &mut Reader<R>, w: &mut W, why: &str)
where
    R: tokio::io::AsyncRead + Unpin,
    W: AsyncWrite + Unpin,
{
    let _ = write_msg(w, &bye(why)).await;
    let _ = timeout(Duration::from_secs(1), async {
        let _ = w.shutdown().await;
        while r.next(|| ()).await.is_ok() {}
    })
    .await;
}

/// The open port and the search; both end with this.
struct Open {
    accept: AbortHandle,
    _finder: Option<finder::Finder>,
}
impl Drop for Open {
    fn drop(&mut self) {
        self.accept.abort();
    }
}

/// Gives a stranger's place free again.
struct Place(Arc<Hub>, u64);
impl Drop for Place {
    fn drop(&mut self) {
        self.0.strangers.lock().unwrap().retain(|s| s.0 != self.1);
    }
}

impl Hub {
    pub async fn start(cfg: Config) -> io::Result<Arc<Hub>> {
        use std::os::unix::fs::DirBuilderExt;
        std::fs::DirBuilder::new().recursive(true).mode(0o700).create(&cfg.dir)?;
        let me = Identity::load(&cfg.dir)?;
        let mut store = Store::open(&cfg.dir)?;
        // an hour that ran out meanwhile is over, before anybody is called
        let over = |p: &Peer| p.line && p.until.is_some_and(|u| u <= now());
        if store.st.peers.iter().any(over) {
            store.change(|s| s.peers.iter_mut().filter(|p| over(p)).for_each(|p| (p.line, p.until) = (false, None)));
        }
        // an app file is sent when somebody presses for it, not out of a list that outlived this program
        if store.st.outs.iter().any(|o| o.app) {
            store.change(|s| s.outs.retain(|o| !o.app));
        }
        if store.st.name.is_empty() {
            let (n, k) = (names::device(&cfg.name, "My PC"), cfg.kind.clone());
            store.change(|s| (s.name, s.kind) = (n, k));
        }
        let tls = TlsAcceptor::from(Arc::new(me.server().map_err(io::Error::other)?));
        let hub = Arc::new(Hub {
            port: AtomicU64::new(0),
            cfg,
            me,
            tls,
            open: Default::default(),
            store: Mutex::new(store),
            peers: Default::default(),
            invite: Default::default(),
            answer: Default::default(),
            near: Default::default(),
            events: broadcast::channel(4096).0,
            serial: AtomicU64::new(1),
            watchers: AtomicU64::new(0),
            notices: Default::default(),
            strangers: Default::default(),
            file_locks: Default::default(),
            remote: Default::default(),
            bright: Default::default(),
        });
        crate::remote::start(&hub);
        crate::bright::start(&hub);
        hub.tidy();
        if !hub.off() {
            hub.open_up()?;
        }
        for p in hub.store.lock().unwrap().paired() {
            hub.start_calling(p);
        }
        let h = hub.clone();
        tokio::spawn(async move { h.watch_hours().await });
        let h = hub.clone();
        tokio::spawn(async move { watch_sleep(h).await });
        Ok(hub)
    }

    fn open_up(self: &Arc<Self>) -> io::Result<()> {
        let mut open = self.open.lock().unwrap();
        if open.is_some() {
            return Ok(());
        }
        let l = listen(self.cfg.port)?;
        self.port.store(l.local_addr()?.port() as u64, Relaxed);
        let accept = tokio::spawn(accept_loop(self.clone(), l)).abort_handle();
        let finder = self.cfg.mdns.then(|| finder::start(self)).and_then(|f| f.inspect_err(|e| eprintln!("searching the network does not work: {e}")).ok());
        *open = Some(Open { accept, _finder: finder });
        Ok(())
    }
    pub fn off(&self) -> bool {
        self.look(|s| s.off)
    }
    /// The one switch for everything. Off: every line closed, no search, no open port, and it stays
    /// so after a restart. The single lines keep their own choice.
    pub fn switch(self: &Arc<Self>, on: bool) -> io::Result<()> {
        if on {
            self.open_up()?;
            self.change(|s| s.off = false);
            for p in self.paired() {
                if self.wanted(p) == Some(true) {
                    self.nudge(p)
                }
            }
        } else {
            self.change(|s| s.off = true);
            self.close_invite();
            self.open_near(false);
            drop(self.open.lock().unwrap().take());
            self.strangers.lock().unwrap().drain(..).for_each(|s| s.2.abort());
            for p in self.paired() {
                if let Some(l) = self.live(p) {
                    let _ = l.kick.send(Kick::Off);
                }
            }
        }
        self.event(json!({"ev": "switch", "on": on}));
        Ok(())
    }

    pub fn port(&self) -> u16 {
        self.port.load(Relaxed) as u16
    }
    pub fn serial(&self) -> u64 {
        self.serial.fetch_add(1, Relaxed)
    }
    pub fn look<R>(&self, f: impl FnOnce(&State) -> R) -> R {
        f(&self.store.lock().unwrap().st)
    }
    pub fn change<R>(&self, f: impl FnOnce(&mut State) -> R) -> R {
        self.store.lock().unwrap().change(f)
    }
    pub fn event(&self, v: Value) {
        let _ = self.events.send(v);
    }
    pub fn watch(&self) -> broadcast::Receiver<Value> {
        self.events.subscribe()
    }
    pub fn rt(&self, p: Fp) -> Arc<PeerRt> {
        self.peers.lock().unwrap().entry(p).or_default().clone()
    }
    pub fn hello(&self) -> Value {
        self.look(|s| json!({"t": "hello", "v": crate::extras::SPEAKS, "name": s.name, "kind": s.kind, "pic": s.pic, "port": self.port()}))
    }
    /// The hello for a device we know: also says what we want from it.
    pub fn hello_for(&self, p: Fp) -> Value {
        let mut v = self.hello();
        v["keep"] = self.keep_words(p).unwrap_or(Value::Null);
        let o = self.look(|s| s.peer(&p.hex()).cloned()).unwrap_or_default();
        v["want"] = json!({"notes": o.notes, "texts": o.texts});
        v["may"] = json!({"control": o.may_control, "power": o.may_power});
        v["app"] = json!({"version": crate::app("version"), "phone": self.app_for(p)});
        v
    }
    pub fn paired(&self) -> Vec<Fp> {
        self.store.lock().unwrap().paired()
    }
    /// How long silence is fine before we ask.
    pub fn idle(&self) -> Duration {
        let t = self.cfg.timing.idle;
        if self.watchers.load(Relaxed) > 0 { t / 4 } else { t }
    }
    /// A short message. Somebody did something and expects an effect: if nothing was heard
    /// for a while, find out quickly whether the line still lives.
    pub fn say(&self, p: Fp, v: Value) -> bool {
        let Some(l) = self.live(p) else { return false };
        self.doubt(&l);
        if v["t"] == "note_close" {
            self.rt(p).extras.lock().unwrap().notes.retain(|x| x["id"] != v["id"]);
        }
        l.tell.send(v).is_ok()
    }
    fn doubt(&self, l: &Live) {
        if l.born.elapsed().as_millis() as u64 > l.heard.load(Relaxed) + 2000 {
            l.probe.notify_one()
        }
    }
    fn wanted(&self, p: Fp) -> Option<bool> {
        self.look(|s| s.peer(&p.hex()).map(|p| p.line && !s.off))
    }

    /// After a crash or a long time.
    fn tidy(&self) {
        for i in self.look(|s| s.ins.clone()) {
            if inbox::finish_placing(self, &i).is_none() && i.at + inbox::OLD < now() {
                let _ = std::fs::remove_file(&i.part);
                self.change(|s| s.ins.retain(|x| x.id != i.id || x.peer != i.peer));
            }
        }
    }

    // ---- lines ----

    /// Makes `l` the line that counts. False: this device is not wanted (any more).
    pub fn install(&self, p: Fp, l: Live) -> bool {
        let rt = self.rt(p);
        let mut cur = rt.live.lock().unwrap();
        if self.wanted(p) != Some(true) {
            return false;
        }
        if let Some(old) = cur.replace(l) {
            let _ = old.kick.send(Kick::Replaced);
        }
        true
    }
    pub fn greeted(&self, p: Fp, hello: &Value, at: SocketAddr, i_called: bool) {
        let addr = if i_called { Some(at.to_string()) } else { pairing::peer_from(hello, p, Some(at)).addrs.first().cloned() };
        let fp = p.hex();
        self.change(|s| {
            s.log(&fp, "on");
            if let Some(a) = addr {
                s.seen_at(&fp, a)
            }
        });
        *self.rt(p).why.lock().unwrap() = None;
        self.introduced(p, hello);
        self.event(json!({"ev": "line", "peer": fp, "state": "on", "at": at.to_string()}));
    }
    pub fn remove(&self, p: Fp, serial: u64, why: Lost) {
        let rt = self.rt(p);
        {
            let mut cur = rt.live.lock().unwrap();
            if cur.as_ref().map(|l| l.serial) != Some(serial) {
                return; // a newer line took over
            }
            *cur = None;
        }
        *rt.why.lock().unwrap() = Some(why.clone());
        {
            let mut x = rt.extras.lock().unwrap();
            // text messages and notifications are only here while the phone is; it sends them again
            (x.battery, x.texts) = (None, None);
            x.notes.clear();
        }
        if self.wanted(p).is_some() {
            self.change(|s| s.log(&p.hex(), why.word()));
        }
        self.event(json!({"ev": "line", "peer": p.hex(), "state": "off", "why": why.word()}));
        rt.change.notify_one();
    }
    pub fn live(&self, p: Fp) -> Option<Live> {
        self.rt(p).live.lock().unwrap().clone()
    }

    /// "Reconnect", or: the network changed, the PC woke up.
    pub fn nudge(&self, p: Fp) {
        let rt = self.rt(p);
        if let Some(l) = self.live(p) {
            l.probe.notify_one();
        } else {
            *rt.why.lock().unwrap() = None;
            rt.change.notify_one();
        }
    }
    pub fn nudge_all(&self) {
        for p in self.store.lock().unwrap().paired() {
            self.nudge(p)
        }
    }
    /// The PC slept: nobody knows yet which lines still live, so ask now and not after the usual time.
    /// What a person turned off stays off.
    fn woke(&self) {
        for p in self.paired() {
            let rt = self.rt(p);
            match self.live(p) {
                Some(l) => l.probe.notify_one(),
                None if rt.why.lock().unwrap().as_ref().is_some_and(|w| w.rest()) => {}
                None => rt.change.notify_one(),
            }
        }
    }
    pub fn found(&self, p: Fp, at: Vec<SocketAddr>) {
        let rt = self.rt(p);
        let mut f = rt.found.lock().unwrap();
        if *f != at {
            *f = at;
            f.truncate(8);
            rt.change.notify_one();
        }
    }
    pub fn set_line(&self, p: Fp, on: bool) {
        self.change(|s| {
            if let Some(x) = s.peer_mut(&p.hex()) {
                x.line = on;
                // turned on again: another hour
                x.until = (on && x.keep == "hour").then(|| now() + 3600);
            }
        });
        if on {
            self.nudge(p)
        } else {
            match self.live(p) {
                Some(l) => drop(l.kick.send(Kick::Off)),
                None => self.event(json!({"ev": "line", "peer": p.hex(), "state": "off", "why": "off_here"})),
            }
            *self.rt(p).why.lock().unwrap() = Some(Lost::OffHere);
        }
    }
    pub fn forget(&self, p: Fp) {
        let fp = p.hex();
        let parts = self.change(|s| {
            s.peers.retain(|x| x.fp != fp);
            s.outs.retain(|x| x.peer != fp);
            let (gone, stay) = std::mem::take(&mut s.ins).into_iter().partition::<Vec<In>, _>(|i| i.peer == fp);
            s.ins = stay;
            gone
        });
        let rt = self.rt(p);
        if let Some(l) = self.live(p) {
            let _ = l.kick.send(Kick::Forgotten);
        }
        if let Some(c) = rt.caller.lock().unwrap().take() {
            c.abort()
        }
        for i in parts {
            let _ = std::fs::remove_file(i.part);
        }
        self.event(json!({"ev": "forgotten", "peer": fp}));
    }
    pub async fn close(&self) {
        let all: Vec<_> = self.peers.lock().unwrap().keys().copied().collect();
        for p in all {
            if let Some(l) = self.live(p) {
                let _ = l.kick.send(Kick::Close);
            }
        }
        tokio::time::sleep(Duration::from_millis(200)).await;
    }

    // ---- pairing ----

    pub fn open_invite(&self) -> String {
        let secret = pairing::random();
        *self.invite.lock().unwrap() = Some(Invite { secret, until: Instant::now() + GOOD_FOR, wrong: 0 });
        Code { fp: self.me.fp, secret, addrs: addresses(), port: self.port(), name: self.look(|s| s.name.clone()) }.text()
    }
    pub fn close_invite(&self) {
        *self.invite.lock().unwrap() = None;
        self.answer(false);
    }
    /// Only one pairing at a time: the person can only compare one set of words.
    pub fn ask_person(&self) -> io::Result<mpsc::Receiver<bool>> {
        let mut a = self.answer.lock().unwrap();
        if a.as_ref().is_some_and(|s| !s.is_closed()) {
            return Err(io::Error::other("busy"));
        }
        let (tx, rx) = mpsc::channel(1);
        *a = Some(tx);
        Ok(rx)
    }
    pub fn answer(&self, yes: bool) -> bool {
        self.answer.lock().unwrap().as_ref().is_some_and(|a| a.try_send(yes).is_ok())
    }
    pub fn add_peer(self: &Arc<Self>, mut p: Peer) {
        let fp = Fp::parse(&p.fp).expect("made here");
        self.change(|s| {
            if let Some(old) = s.peer(&p.fp) {
                (p.folder, p.notes) = (old.folder.clone(), old.notes);
            }
            s.peers.retain(|x| x.fp != p.fp);
            s.peers.push(p);
        });
        *self.rt(fp).why.lock().unwrap() = None;
        self.start_calling(fp);
    }
    /// The side that read the code.
    pub async fn join(self: &Arc<Self>, c: Code) -> bool {
        let mut why = "unreachable";
        for a in c.sockets() {
            match self.call(a, Some(c.fp)).await {
                Ok((_, r, w)) => return pairing::guest(self, c.fp, a, Some(c.secret), r, w).await,
                Err(Lost::Stranger) => why = "stranger",
                Err(_) => {}
            }
        }
        self.event(json!({"ev": "pair", "step": "failed", "why": why}));
        false
    }
    /// A PC from the list, or the address somebody typed. Without a fingerprint to expect, whoever
    /// answers there is taken: the number on both screens hangs on both fingerprints and decides.
    pub async fn join_near(self: &Arc<Self>, p: Option<Fp>, at: Vec<SocketAddr>) -> bool {
        let mut why = "unreachable";
        for a in at {
            match self.call(a, p).await {
                Ok((fp, _, _)) if fp == self.me.fp => why = "myself",
                Ok((fp, r, w)) => return pairing::guest(self, fp, a, None, r, w).await,
                Err(Lost::Stranger) => why = "stranger",
                Err(_) => {}
            }
        }
        self.event(json!({"ev": "pair", "step": "failed", "why": why}));
        false
    }

    // ---- calling ----

    fn start_calling(self: &Arc<Self>, p: Fp) {
        let rt = self.rt(p);
        let mut c = rt.caller.lock().unwrap();
        if c.as_ref().is_none_or(|c| c.is_finished()) {
            *c = Some(tokio::spawn(call_loop(self.clone(), p)).abort_handle());
        } else {
            rt.change.notify_one();
        }
    }

    #[allow(clippy::type_complexity)]
    async fn call(
        &self,
        a: SocketAddr,
        p: Option<Fp>,
    ) -> Result<(Fp, Reader<impl tokio::io::AsyncRead + Unpin + Send + use<>>, impl AsyncWrite + Unpin + Send + use<>), Lost> {
        if self.off() {
            return Err(Lost::OffHere);
        }
        let tcp = timeout(self.cfg.timing.connect, TcpStream::connect(a))
            .await
            .map_err(|_| Lost::Unreachable)?
            .map_err(|_| Lost::Unreachable)?;
        prompt(&tcp);
        let c = TlsConnector::from(Arc::new(self.me.client(p).map_err(|_| Lost::Bad)?));
        let name = rustls::pki_types::ServerName::IpAddress(Ipv4Addr::LOCALHOST.into()); // not sent, not checked
        let tls = timeout(Duration::from_secs(8), c.connect(name, tcp)).await.map_err(|_| Lost::Silent)?.map_err(|e| {
            match e.get_ref().and_then(|e| e.downcast_ref::<rustls::Error>()) {
                Some(rustls::Error::InvalidCertificate(_)) => Lost::Stranger,
                _ => Lost::Closed,
            }
        })?;
        let fp = tls.get_ref().1.peer_certificates().and_then(|c| c.first()).map(|c| Fp::of(c)).ok_or(Lost::Bad)?;
        let (r, w) = tokio::io::split(tls);
        Ok((fp, Reader::stranger(r), w))
    }

    // ---- files ----

    pub fn send(&self, p: Fp, path: &Path) -> io::Result<Out> {
        self.send_as(p, path, None, false)
    }
    /// `app`: the phone's own app, under this name
    pub fn send_as(&self, p: Fp, path: &Path, name: Option<String>, app: bool) -> io::Result<Out> {
        let (size, mtime) = outbox::look_at(path)?;
        let o = Out {
            id: hex::encode(pairing::random::<16>()),
            peer: p.hex(),
            path: std::path::absolute(path)?,
            app,
            name: name.unwrap_or_else(|| path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()),
            size,
            mtime,
            tries: 0,
            problem: None,
        };
        if !self.change(|s| {
            let known = s.peer(&o.peer).is_some();
            if known {
                s.outs.push(o.clone())
            }
            known
        }) {
            return Err(io::Error::new(io::ErrorKind::NotFound, "unknown device"));
        }
        self.file_event(&o.peer, false, &o.id, &o.name, size, "waiting", json!({}));
        self.rt(p).files.notify_one();
        if let Some(l) = self.live(p) {
            self.doubt(&l)
        }
        Ok(o)
    }
    pub fn retry(&self, id: &str) -> bool {
        let peer = self.change(|s| {
            s.outs.iter_mut().find(|o| o.id == id).map(|o| {
                (o.problem, o.tries) = (None, 0);
                o.peer.clone()
            })
        });
        let p = peer.and_then(|p| Fp::parse(&p));
        if let Some(p) = p {
            self.rt(p).files.notify_one()
        }
        p.is_some()
    }
    pub fn cancel(&self, id: &str) -> bool {
        let out = self.change(|s| {
            let o = s.outs.iter().position(|o| o.id == id)?;
            Some(s.outs.remove(o))
        });
        if let Some(o) = out {
            let p = Fp::parse(&o.peer).unwrap();
            match self.live(p) {
                Some(_) => self.rt(p).files.notify_one(),
                None => self.file_event(&o.peer, false, id, &o.name, o.size, "cancelled", json!({})),
            }
            return true;
        }
        let Some(i) = self.look(|s| s.ins.iter().find(|i| i.id == id).cloned()) else { return false };
        self.change(|s| {
            s.ins.retain(|x| x.id != i.id || x.peer != i.peer);
            s.remember(past_in(&i, "", false));
        });
        if let Some(l) = Fp::parse(&i.peer).and_then(|p| self.live(p)) {
            let _ = l.kick.send(Kick::Stop(id.into()));
        }
        let _ = std::fs::remove_file(&i.part);
        self.file_event(&i.peer, true, id, &i.name, i.size, "cancelled", json!({}));
        true
    }
    /// The sender took back a file that is not moving right now.
    pub fn forget_part(&self, p: Fp, id: &str) {
        let Some(i) = self.look(|s| s.incoming(&p.hex(), id).cloned()) else { return };
        let _ = std::fs::remove_file(&i.part);
        self.change(|s| s.ins.retain(|x| x.id != i.id || x.peer != i.peer));
    }
    pub fn placed(&self, i: &In, to: PathBuf) -> Past {
        let mut p = past_in(i, &to.to_string_lossy(), true);
        p.name = to.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        self.change(|s| {
            s.ins.retain(|x| x.id != i.id || x.peer != i.peer);
            s.remember(p.clone());
        });
        self.file_event(&i.peer, true, &i.id, &p.name, i.size, "done", json!({"place": p.place}));
        p
    }
    pub fn folder_for(&self, peer: &str) -> io::Result<PathBuf> {
        let (own, name) = self
            .look(|s| s.peer(peer).map(|p| (p.folder.clone(), p.name.clone())))
            .ok_or(io::ErrorKind::NotFound)?;
        // a chosen folder is never made again: its drive may be unplugged
        let d = match own {
            Some(d) => d,
            None => {
                let d = self.cfg.downloads.join(names::clean(&name));
                std::fs::create_dir_all(&d)?;
                d
            }
        };
        if !std::fs::metadata(&d)?.is_dir() {
            return Err(io::ErrorKind::NotADirectory.into());
        }
        Ok(d)
    }
    /// "Downloads/Pocket" instead of the whole path: the other side needs no more.
    pub fn folder_words(&self, d: &str) -> String {
        let home = std::env::var("HOME").unwrap_or_default();
        match Path::new(d).strip_prefix(&home) {
            Ok(r) if !home.is_empty() => r.to_string_lossy().into_owned(),
            _ => {
                let p = Path::new(d);
                let n = p.components().count();
                p.components().skip(n.saturating_sub(2)).collect::<PathBuf>().to_string_lossy().into_owned()
            }
        }
    }
    pub fn file_lock(&self, p: &Fp, id: &str) -> Arc<Mutex<()>> {
        let mut l = self.file_locks.lock().unwrap();
        l.retain(|_, v| Arc::strong_count(v) > 1);
        l.entry((*p, id.into())).or_default().clone()
    }
    #[allow(clippy::too_many_arguments)]
    pub fn file_event(&self, peer: &str, incoming: bool, id: &str, name: &str, size: u64, state: &str, more: Value) {
        let mut v = json!({"ev": "file", "peer": peer, "in": incoming, "id": id, "name": name, "size": size, "state": state});
        if let Value::Object(m) = more {
            v.as_object_mut().unwrap().extend(m)
        }
        self.event(v)
    }

    /// For a button in the panel: no files, no messages.
    pub fn brief(&self) -> Value {
        let s = self.status();
        let keep = |p: &Value| json!({"fp": p["fp"], "name": p["name"], "kind": p["kind"], "state": p["state"], "battery": p["battery"]});
        json!({"on": s["on"], "version": s["version"], "peers": s["peers"].as_array().map(|l| l.iter().map(keep).collect::<Vec<_>>())})
    }
    pub fn status(&self) -> Value {
        let off = self.off();
        let peers: Vec<Value> = self.look(|s| s.peers.clone()).into_iter().map(|p| {
            let rt = self.rt(Fp::parse(&p.fp).unwrap());
            let why = rt.why.lock().unwrap().as_ref().map(|w| w.word());
            let state = if rt.live.lock().unwrap().is_some() { "on" } else if off || !p.line || why.is_some_and(|w| w != "replaced" && w != "closed") { "off" } else { "trying" };
            let x = rt.extras.lock().unwrap();
            json!({"v": x.version, "app": x.app, "app_state": x.app_state, "keep": p.keep, "until": p.until, "notes_on": p.notes, "texts_on": p.texts, "texts": x.texts, "may_control": p.may_control, "may_power": p.may_power, "battery": x.battery.map(|b| json!({"pct": b.0, "charging": b.1})), "notes": x.notes,
                "fp": p.fp, "name": p.name, "kind": p.kind, "pic": p.pic, "line": p.line, "state": state, "why": why,
                "folder": p.folder.clone().unwrap_or_else(|| self.cfg.downloads.join(names::clean(&p.name))), "addrs": p.addrs})
        }).collect();
        let unsaved = self.store.lock().unwrap().unsaved;
        let near = self.near_status();
        self.look(|s| json!({"version": crate::app("version"), "on": !off, "phone_app": s.phone_app.as_ref().map(|a| &a.version), "me": {"fp": self.me.fp.hex(), "name": s.name, "kind": s.kind, "pic": s.pic, "port": self.port()},
            "peers": peers, "outs": s.outs, "ins": s.ins, "past": s.past, "log": s.log, "programs": s.programs, "asked": s.asked, "unsaved": unsaved, "near": near, "remote": self.remote_status()}))
    }
}

fn past_in(i: &In, place: &str, ok: bool) -> Past {
    Past { id: i.id.clone(), peer: i.peer.clone(), incoming: true, name: i.name.clone(), size: i.size, place: place.into(), at: now(), ok }
}

fn listen(port: u16) -> io::Result<TcpListener> {
    let on = |port: u16| {
        let v6 = || {
            let s = TcpSocket::new_v6()?;
            rustix::net::sockopt::set_ipv6_v6only(&s, false)?;
            s.set_reuseaddr(true)?;
            s.bind((Ipv6Addr::UNSPECIFIED, port).into())?;
            s.listen(128)
        };
        let v4 = || {
            let s = TcpSocket::new_v4()?;
            s.set_reuseaddr(true)?;
            s.bind((Ipv4Addr::UNSPECIFIED, port).into())?;
            s.listen(128)
        };
        v6().or_else(|e| if e.kind() == io::ErrorKind::AddrInUse { Err(e) } else { v4() })
    };
    if port == 0 {
        return on(0);
    }
    (port..port.saturating_add(10)).map(on).find(|r| r.is_ok()).unwrap_or_else(|| on(0))
}

/// Own addresses a phone in the same network could reach.
pub fn addresses() -> Vec<IpAddr> {
    let mut l: Vec<IpAddr> = if_addrs::get_if_addrs()
        .unwrap_or_default()
        .into_iter()
        .filter(|i| !i.is_loopback())
        // container and virtual machine bridges lead nowhere for a phone
        .filter(|i| !["docker", "podman", "virbr", "veth", "br-", "waydroid"].iter().any(|b| i.name.starts_with(b)))
        .map(|i| i.ip())
        .filter(|a| match a {
            IpAddr::V4(a) => !a.is_link_local(),
            IpAddr::V6(a) => !a.is_unicast_link_local(),
        })
        .collect();
    l.sort_by_key(|a| match a {
        IpAddr::V4(a) => !a.is_private() as u8,
        _ => 2,
    });
    l.truncate(4);
    l
}

async fn accept_loop(hub: Arc<Hub>, l: TcpListener) {
    loop {
        let (tcp, at) = match l.accept().await {
            Ok(x) => x,
            Err(_) => {
                tokio::time::sleep(Duration::from_millis(100)).await;
                continue;
            }
        };
        let at = SocketAddr::new(at.ip().to_canonical(), at.port());
        let n = hub.serial();
        let mut s = hub.strangers.lock().unwrap();
        // who says nothing makes room for newer ones
        let same = s.iter().filter(|x| x.1 == at.ip()).count();
        let out = if same >= STRANGERS_PER_ADDRESS {
            s.iter().position(|x| x.1 == at.ip())
        } else if s.len() >= STRANGERS {
            Some(0)
        } else {
            None
        };
        if let Some(x) = out.and_then(|i| s.remove(i)) {
            x.2.abort()
        }
        let place = Place(hub.clone(), n);
        let h = tokio::spawn(answer(hub.clone(), tcp, at, place)).abort_handle();
        s.push_back((n, at.ip(), h));
    }
}

/// Somebody calls.
async fn answer(hub: Arc<Hub>, tcp: TcpStream, at: SocketAddr, place: Place) {
    prompt(&tcp);
    let Ok(Ok(tls)) = timeout(STRANGER, hub.tls.accept(tcp)).await else { return };
    let Some(p) = tls.get_ref().1.peer_certificates().and_then(|c| c.first()).map(|c| Fp::of(c)) else { return };
    let (r, mut w) = tokio::io::split(tls);
    let mut r = Reader::stranger(r);
    let wanted = hub.wanted(p);
    if wanted == Some(true) && write_msg(&mut w, &hub.hello_for(p)).await.is_err() {
        return;
    }
    let Ok(Ok(Frame::Msg(first))) = timeout(STRANGER, r.next(|| ())).await else { return };
    match (first["t"].as_str(), wanted) {
        (Some("pair_start"), _) => {
            drop(place);
            pairing::host(&hub, p, at, first, r, w).await
        }
        (Some("hello"), Some(true)) => {
            drop(place);
            session::run(hub, p, at, false, Some(first), r, w).await;
        }
        (_, Some(false)) => part(&mut r, &mut w, "off").await,
        _ => part(&mut r, &mut w, "not_paired").await,
    }
}

/// Keeps one known device connected, for as long as it is wanted.
async fn call_loop(hub: Arc<Hub>, p: Fp) {
    let rt = hub.rt(p);
    let t = hub.cfg.timing.clone();
    let mut back = t.back;
    let mut said: Option<Lost> = None;
    loop {
        let resting = rt.why.lock().unwrap().as_ref().is_some_and(|w| w.rest());
        if hub.wanted(p) != Some(true) || resting || hub.live(p).is_some() {
            rt.change.notified().await;
            (back, said) = (t.back, None);
            continue;
        }
        let mut addrs: Vec<SocketAddr> = rt.found.lock().unwrap().clone();
        addrs.extend(hub.look(|s| s.peer(&p.hex()).map(|p| p.addrs.clone())).unwrap_or_default().iter().filter_map(|a| a.parse::<SocketAddr>().ok()));
        let mut seen = HashSet::new();
        addrs.retain(|a| seen.insert(*a));
        let (mut why, mut was_on) = (Lost::Unreachable, false);
        for a in addrs {
            if hub.live(p).is_some() {
                break;
            }
            match hub.call(a, Some(p)).await {
                Ok((_, r, mut w)) => {
                    if write_msg(&mut w, &hub.hello_for(p)).await.is_err() {
                        continue;
                    }
                    let before = Instant::now();
                    why = session::run(hub.clone(), p, a, true, None, r, w).await;
                    was_on = before.elapsed() > Duration::from_secs(5);
                    break;
                }
                Err(e) => {
                    if why == Lost::Unreachable {
                        why = e
                    }
                }
            }
        }
        if hub.live(p).is_some() {
            continue;
        }
        if said.as_ref() != Some(&why) && why != Lost::Replaced {
            hub.event(json!({"ev": "line", "peer": p.hex(), "state": "off", "why": why.word()}));
            *rt.why.lock().unwrap() = Some(why.clone());
            said = Some(why.clone());
        }
        if why.rest() {
            continue;
        }
        if was_on {
            back = t.back
        }
        // not all at the same moment
        let wait = back.mul_f64(0.5 + pairing::random::<1>()[0] as f64 / 256.0);
        tokio::select! {
            _ = tokio::time::sleep(wait) => back = (back * 2).min(t.back_max),
            _ = rt.change.notified() => back = t.back,
        }
    }
}

/// Time that also runs while the PC sleeps; the timers of a program stand still then.
fn with_sleep() -> Duration {
    let t = rustix::time::clock_gettime(rustix::time::ClockId::Boottime);
    Duration::new(t.tv_sec as u64, t.tv_nsec as u32)
}
/// Much more time went by than we waited: it was asleep. Right after waking the network is often
/// not back yet, so ask again a little later.
async fn watch_sleep(hub: Arc<Hub>) {
    const STEP: Duration = Duration::from_secs(2);
    let (mut last, mut again) = (with_sleep(), 0);
    loop {
        tokio::time::sleep(STEP).await;
        let now = with_sleep();
        if now.saturating_sub(last) > STEP + Duration::from_secs(4) {
            again = 5
        }
        last = now;
        if again > 0 {
            again -= 1;
            hub.woke();
        }
    }
}

/// Tells the window how far a file is, a few times a second.
pub struct Progress<'a> {
    hub: &'a Hub,
    what: (&'a str, bool, &'a str, &'a str, u64),
    last: Option<Instant>,
}

impl<'a> Progress<'a> {
    pub fn new(hub: &'a Hub, peer: &'a str, incoming: bool, id: &'a str, name: &'a str, size: u64) -> Self {
        Progress { hub, what: (peer, incoming, id, name, size), last: None }
    }
    pub fn at(&mut self, at: u64) {
        if self.last.is_none_or(|l| l.elapsed() > Duration::from_millis(200)) {
            self.last = Some(Instant::now());
            let (p, i, id, n, s) = self.what;
            self.hub.file_event(p, i, id, n, s, "moving", json!({"at": at}));
        }
    }
}
