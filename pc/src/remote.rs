// SPDX-License-Identifier: GPL-3.0-or-later
//! The phone as a remote: power, media, pointer and keyboard. Nothing here runs a command that came
//! from a phone: it can only name one of a few things, and each needs the PC's own switch for it.
//!
//! Power goes through logind, media through the players' own interface (MPRIS), pointer and keys
//! through the desktop's portal for remote control, where the user says yes once.
use crate::hub::Hub;
use crate::identity::Fp;
use crate::names::cut;
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::sync::{Notify, mpsc};
use tokio::time::{sleep, timeout};
use zbus::{Connection, MatchRule, MessageStream, OwnedObjectPath, OwnedVariant as OwnedValue, Variant as V};

/// Time to change one's mind.
const UNDO: u64 = 5;
const ANSWER: Duration = Duration::from_secs(5);
/// The user may need a while to read the desktop's question.
const PERSON: Duration = Duration::from_secs(120);
/// So long the desktop shows "remote controlled" after the last touch.
const IDLE: Duration = Duration::from_secs(120);

type Props = HashMap<String, OwnedValue>;
type Ask<'a> = HashMap<&'a str, V<'a>>;

pub struct Remote {
    input: mpsc::Sender<(Fp, Value)>,
    take: Mutex<Option<mpsc::Receiver<(Fp, Value)>>>,
    count: Mutex<Option<Count>>,
    media: Notify,
    /// the loudness somebody wants, until its turn comes
    loud: Mutex<Option<Value>>,
    turn: tokio::sync::Mutex<()>,
    /// who looks at the media page, and until when
    looking: Mutex<HashMap<Fp, Instant>>,
    /// "", "asking", "ready", "denied" (a person said no), "late" (nobody answered), "missing"
    portal: Mutex<&'static str>,
    serial: AtomicU64,
}
struct Count {
    n: u64,
    peer: Fp,
    what: &'static str,
    until: Instant,
}

impl Default for Remote {
    fn default() -> Self {
        let (input, rx) = mpsc::channel(1024);
        Remote { input, take: Mutex::new(Some(rx)), count: Default::default(), media: Notify::new(), loud: Mutex::new(None), turn: tokio::sync::Mutex::new(()), looking: Default::default(), portal: Mutex::new(""), serial: AtomicU64::new(1) }
    }
}

/// zbus tells an error of the other side by its name.
fn why(e: &zbus::Error) -> &'static str {
    let s = e.to_string();
    if s.contains("AccessDenied") || s.contains("InteractiveAuthorizationRequired") || s.contains("NotAuthorized") {
        "forbidden"
    } else if s.contains("OperationInProgress") || s.contains("BlockedByInhibitorLock") {
        "busy"
    } else if s.contains("SleepVerbNotSupported") || s.contains("NotSupported") {
        "cannot"
    } else {
        "failed"
    }
}

impl Hub {
    pub(crate) fn may(&self, p: Fp, power: bool) -> bool {
        self.look(|s| s.peer(&p.hex()).is_some_and(|o| if power { o.may_power } else { o.may_control }))
    }
    /// The PC's switches. Off at first; only this PC can change them.
    pub fn allow(&self, p: Fp, what: &str, on: bool) -> bool {
        let ok = self.change(|s| match (s.peer_mut(&p.hex()), what) {
            (Some(o), "control") => { o.may_control = on; true }
            (Some(o), "power") => { o.may_power = on; true }
            _ => false,
        });
        if ok {
            if !on && what == "power" && self.remote.count.lock().unwrap().as_ref().is_some_and(|c| c.peer == p) {
                self.power_undo("undone")
            }
            if what == "control" {
                // while the user is at the PC anyway: the desktop's question
                let _ = self.remote.input.try_send((p, json!({"t": if on { "ask" } else { "let_go" }})));
            }
            self.hello_again(p);
            self.event(json!({"ev": "peer", "peer": p.hex()}));
        }
        ok
    }
    pub fn remote_status(&self) -> Value {
        let c = self.remote.count.lock().unwrap();
        json!({"portal": *self.remote.portal.lock().unwrap(), "power": c.as_ref().map(|c| json!({"do": c.what, "peer": c.peer.hex(), "left": left(c)})), "light": self.light_status()})
    }

    /// Messages of the remote. False: not one of them.
    pub fn heard_remote(self: &Arc<Self>, p: Fp, v: &Value) -> bool {
        let t = v["t"].as_str().unwrap_or("");
        match t {
            "power" => self.power(p, v["do"].as_str().unwrap_or("")),
            "power_undo" => {
                if self.remote.count.lock().unwrap().as_ref().is_some_and(|c| c.peer == p) {
                    self.power_undo("undone")
                }
            }
            "light" | "media_look" | "media" | "move" | "scroll" | "click" | "press" | "type" | "key" => {
                if !self.may(p, false) {
                    self.say(p, json!({"t": "remote_is", "state": "off"}));
                } else if t == "light" {
                    self.light(Some(p), &v["set"], &v["do"])
                } else if t == "media_look" {
                    let mut l = self.remote.looking.lock().unwrap();
                    if v["on"] == true { l.insert(p, Instant::now() + Duration::from_secs(45)) } else { l.remove(&p) };
                    self.remote.media.notify_one();
                } else if t == "media" {
                    let (hub, mut v) = (self.clone(), v.clone());
                    // quick steps of the loudness: one at a time, and only the newest counts
                    let loud = v["vol"].is_u64();
                    if loud {
                        *hub.remote.loud.lock().unwrap() = Some(v.clone());
                    }
                    tokio::spawn(async move {
                        let _one = if loud { Some(hub.remote.turn.lock().await) } else { None };
                        if loud {
                            let Some(new) = hub.remote.loud.lock().unwrap().take() else { return };
                            v = new;
                        }
                        media_do(&v).await;
                        drop(_one);
                        sleep(Duration::from_millis(120)).await; // the player needs a moment to say so itself
                        hub.remote.media.notify_one()
                    });
                } else {
                    let _ = self.remote.input.try_send((p, v.clone()));
                }
            }
            _ => return false,
        }
        true
    }

    // ---- power ----

    fn power(self: &Arc<Self>, p: Fp, what: &str) {
        let Some((what, can)) = [("lock", ""), ("sleep", "CanSuspend"), ("restart", "CanReboot"), ("off", "CanPowerOff")].into_iter().find(|w| w.0 == what) else { return };
        let hub = self.clone();
        let tell = move |hub: &Hub, state: &str, why: &str| {
            let v = json!({"do": what, "state": state, "why": why, "left": if state == "counting" { UNDO } else { 0 }});
            let (mut a, mut b) = (v.clone(), v);
            (a["t"], b["ev"], b["peer"]) = ("power_is".into(), "power".into(), p.hex().into());
            hub.say(p, a);
            hub.event(b);
        };
        if !self.may(p, true) {
            return tell(&hub, "failed", "off_here");
        }
        tokio::spawn(async move {
            if what == "lock" {
                return match login("/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session", "Lock").await {
                    Ok(()) => tell(&hub, "done", ""),
                    Err(e) => tell(&hub, "failed", why(&e)),
                };
            }
            match able(can).await {
                Ok(s) if s == "yes" => (),
                Ok(s) => return tell(&hub, "failed", if s == "challenge" || s == "no" { "forbidden" } else { "cannot" }),
                Err(e) => return tell(&hub, "failed", why(&e)),
            }
            let n = hub.remote.serial.fetch_add(1, Relaxed);
            {
                let mut c = hub.remote.count.lock().unwrap();
                if c.is_some() {
                    return; // one at a time; both screens already show it
                }
                *c = Some(Count { n, peer: p, what, until: Instant::now() + Duration::from_secs(UNDO) });
            }
            tell(&hub, "counting", "");
            loop {
                sleep(Duration::from_millis(100)).await;
                let over = match &*hub.remote.count.lock().unwrap() {
                    Some(c) if c.n == n => Instant::now() >= c.until,
                    _ => return, // undone
                };
                // whoever asked must still be there: they could not undo it any more
                if hub.live(p).is_none() || !hub.may(p, true) {
                    return hub.power_undo("line");
                }
                if over {
                    break;
                }
            }
            // the last moment for an undo is this lock
            if !hub.remote.count.lock().unwrap().take().is_some_and(|c| c.n == n) {
                return;
            }
            tell(&hub, "done", "");
            sleep(Duration::from_millis(300)).await; // so that the phone hears it
            let m = match what { "sleep" => "Suspend", "restart" => "Reboot", _ => "PowerOff" };
            if let Err(e) = login("/org/freedesktop/login1", "org.freedesktop.login1.Manager", m).await {
                tell(&hub, "failed", why(&e));
            }
        });
    }
    /// From the phone or from this PC.
    pub fn power_undo(&self, why: &str) {
        if let Some(c) = self.remote.count.lock().unwrap().take() {
            self.say(c.peer, json!({"t": "power_is", "do": c.what, "state": "undone", "why": why, "left": 0}));
            self.event(json!({"ev": "power", "peer": c.peer.hex(), "do": c.what, "state": "undone", "why": why, "left": 0}));
        }
    }
}

fn left(c: &Count) -> u64 {
    c.until.saturating_duration_since(Instant::now()).as_millis().div_ceil(1000) as u64
}

async fn in_time<T>(f: impl Future<Output = zbus::Result<T>>) -> zbus::Result<T> {
    timeout(ANSWER, f).await.map_err(|_| zbus::Error::Failure("no answer".into()))?
}
/// "false": never with a password question, which nobody at the phone could answer.
async fn login(path: &str, iface: &str, method: &str) -> zbus::Result<()> {
    in_time(async {
        let c = Connection::system().await?;
        let to = Some("org.freedesktop.login1");
        if method == "Lock" { c.call_method(to, path, Some(iface), method, &()).await? } else { c.call_method(to, path, Some(iface), method, &(false,)).await? };
        Ok(())
    }).await
}
async fn able(method: &str) -> zbus::Result<String> {
    in_time(async {
        let c = Connection::system().await?;
        c.call_method(Some("org.freedesktop.login1"), "/org/freedesktop/login1", Some("org.freedesktop.login1.Manager"), method, &()).await?.body().deserialize()
    }).await
}

// ---- media ----

const PLAYER: &str = "org.mpris.MediaPlayer2.Player";
const AT: &str = "/org/mpris/MediaPlayer2";

struct Playing {
    bus: String,
    name: String,
    state: String,
    title: String,
    artist: String,
    next: bool,
    prev: bool,
    vol: Option<f64>,
}

fn text(v: Option<&OwnedValue>) -> String {
    fn walk(v: &V) -> String {
        match v {
            V::Str(s) => s.to_string(),
            V::Array(a) => a.iter().map(walk).collect::<Vec<_>>().join(", "),
            V::Variant(v) => walk(v),
            _ => String::new(),
        }
    }
    let s: String = v.map(|v| walk(v)).unwrap_or_default().chars().filter(|c| !c.is_control()).collect();
    cut(&s, 300).into()
}

async fn players(c: &Connection) -> zbus::Result<Vec<Playing>> {
    let names: Vec<String> = c.call_method(Some("org.freedesktop.DBus"), "/org/freedesktop/DBus", Some("org.freedesktop.DBus"), "ListNames", &()).await?.body().deserialize()?;
    let mut all = vec![];
    // the last two: players of a phone that another app shows here, not of this PC
    for bus in names.into_iter().filter(|n| n.starts_with("org.mpris.MediaPlayer2.") && !n.contains(".GSConnect") && !n.contains(".kdeconnect")).take(12) {
        let get = async {
            let m = c.call_method(Some(bus.as_str()), AT, Some("org.freedesktop.DBus.Properties"), "GetAll", &(PLAYER,)).await?;
            let p: Props = m.body().deserialize()?;
            let m = c.call_method(Some(bus.as_str()), AT, Some("org.freedesktop.DBus.Properties"), "Get", &("org.mpris.MediaPlayer2", "Identity")).await;
            let name = m.ok().and_then(|m| m.body().deserialize::<OwnedValue>().ok());
            zbus::Result::Ok((p, text(name.as_ref())))
        };
        // one player that hangs must not hold up the others
        let Ok(Ok((p, name))) = timeout(Duration::from_millis(700), get).await else { continue };
        let meta: Props = p.get("Metadata").and_then(|m| m.try_clone().ok()).and_then(|m| m.try_into().ok()).unwrap_or_default();
        let yes = |k: &str| p.get(k).and_then(|v| bool::try_from(v).ok()).unwrap_or(false);
        let state = text(p.get("PlaybackStatus"));
        if state == "Stopped" && !yes("CanPlay") {
            continue;
        }
        all.push(Playing {
            name: if name.is_empty() { bus["org.mpris.MediaPlayer2.".len()..].split('.').next().unwrap_or("").into() } else { name },
            title: text(meta.get("xesam:title")), artist: text(meta.get("xesam:artist")),
            next: yes("CanGoNext"), prev: yes("CanGoPrevious"), vol: p.get("Volume").and_then(|v| f64::try_from(v).ok()), state, bus,
        });
    }
    // what plays comes first
    all.sort_by_key(|p| (match p.state.as_str() { "Playing" => 0, "Paused" => 1, _ => 2 }, p.bus.clone()));
    Ok(all)
}

/// The PC's own loudness. A fixed program with a number, nothing from the phone gets into it.
async fn sound(set: Option<f64>) -> Option<(f64, bool)> {
    let run = |a: Vec<String>| async move { timeout(Duration::from_secs(1), tokio::process::Command::new("wpctl").args(a).stdin(std::process::Stdio::null()).kill_on_drop(true).output()).await.ok()?.ok() };
    const OUT: &str = "@DEFAULT_AUDIO_SINK@";
    if let Some(v) = set {
        run(vec!["set-volume".into(), OUT.into(), format!("{:.2}", v.clamp(0., 1.))]).await?;
        if v > 0. {
            run(vec!["set-mute".into(), OUT.into(), "0".into()]).await?;
        }
    }
    let o = run(vec!["get-volume".into(), OUT.into()]).await.filter(|o| o.status.success())?;
    let s = String::from_utf8_lossy(&o.stdout).into_owned();
    let v: f64 = s.split_whitespace().nth(1)?.parse().ok()?;
    Some((v, s.contains("MUTED")))
}

async fn media_now() -> Value {
    let l = match Connection::session().await {
        Ok(c) => in_time(players(&c)).await.unwrap_or_default(),
        Err(_) => vec![],
    };
    let pc = sound(None).await;
    let list: Vec<Value> = l.iter().map(|p| json!({"id": p.bus, "app": p.name, "state": p.state.to_lowercase(), "title": p.title, "artist": p.artist, "next": p.next, "prev": p.prev})).collect();
    let vol = pc.map(|v| if v.1 { 0. } else { v.0 }).or(l.first().and_then(|p| p.vol));
    json!({"t": "media_is", "players": list, "vol": vol.map(|v| (v.clamp(0., 1.) * 100.).round() as u64), "vol_of": if pc.is_some() { "pc" } else { "player" }})
}

async fn media_do(v: &Value) {
    let Ok(c) = Connection::session().await else { return };
    let Ok(l) = in_time(players(&c)).await else { return };
    let p = l.iter().find(|p| v["id"] == p.bus.as_str()).or(l.first());
    if let Some(n) = v["vol"].as_u64() {
        let n = n.min(100) as f64 / 100.;
        if sound(Some(n)).await.is_none() && let Some(p) = p {
            let _ = in_time(c.call_method(Some(p.bus.as_str()), AT, Some("org.freedesktop.DBus.Properties"), "Set", &(PLAYER, "Volume", V::from(n)))).await;
        }
        return;
    }
    let m = match v["do"].as_str().unwrap_or("") { "toggle" => "PlayPause", "play" => "Play", "pause" => "Pause", "next" => "Next", "prev" => "Previous", _ => return };
    if let Some(p) = p {
        let _ = in_time(c.call_method(Some(p.bus.as_str()), AT, Some(PLAYER), m, &())).await;
    }
}

/// Tells phones that look at the media page what plays. Nobody looks: nothing runs.
async fn media_loop(hub: Arc<Hub>) {
    let mut last: HashMap<Fp, Value> = HashMap::new();
    loop {
        let who: Vec<Fp> = {
            let mut l = hub.remote.looking.lock().unwrap();
            l.retain(|p, t| *t > Instant::now() && hub.live(*p).is_some() && hub.may(*p, false));
            l.keys().copied().collect()
        };
        last.retain(|p, _| who.contains(p));
        if who.is_empty() {
            hub.remote.media.notified().await;
            continue;
        }
        let v = media_now().await;
        for p in who {
            if last.get(&p) != Some(&v) {
                hub.say(p, v.clone());
                last.insert(p, v.clone());
            }
        }
        let _ = timeout(Duration::from_secs(1), hub.remote.media.notified()).await;
    }
}

// ---- pointer and keyboard ----

const DESK: &str = "org.freedesktop.portal.Desktop";
const DESK_AT: &str = "/org/freedesktop/portal/desktop";
const CONTROL: &str = "org.freedesktop.portal.RemoteDesktop";

struct Desk {
    c: Connection,
    session: OwnedObjectPath,
    closed: MessageStream,
    /// what is held down right now
    buttons: HashSet<i32>,
}

async fn signals(c: &Connection, iface: &str, member: &str, path: &str) -> zbus::Result<MessageStream> {
    let rule = format!("type='signal',interface='{iface}',member='{member}',path='{path}'");
    MessageStream::for_match_rule(MatchRule::try_from(rule.as_str())?, c, None).await
}

/// Asks the desktop's portal one thing and waits for its answer, which comes as a signal.
async fn portal<B>(c: &Connection, method: &str, token: &str, body: &B, wait: Duration) -> Result<Props, &'static str>
where B: serde::ser::Serialize + zbus::zvariant::DynamicType {
    let me = c.unique_name().ok_or("missing")?.trim_start_matches(':').replace('.', "_");
    let path = format!("/org/freedesktop/portal/desktop/request/{me}/{token}");
    let mut s = signals(c, "org.freedesktop.portal.Request", "Response", &path).await.map_err(|_| "missing")?;
    in_time(c.call_method(Some(DESK), DESK_AT, Some(CONTROL), method, body)).await.map_err(|_| "missing")?;
    use futures_lite::StreamExt;
    let Ok(m) = timeout(wait, s.next()).await else {
        // nobody answered: take the question off the screen again
        let _ = in_time(c.call_method(Some(DESK), path.as_str(), Some("org.freedesktop.portal.Request"), "Close", &())).await;
        return Err("late");
    };
    let m = m.ok_or("missing")?.map_err(|_| "missing")?;
    let (code, v): (u32, Props) = m.body().deserialize().map_err(|_| "missing")?;
    match code {
        0 => Ok(v),
        1 => Err("denied"),
        _ => Err("missing"), // for example: the screen is locked
    }
}

impl Desk {
    async fn open(hub: &Hub) -> Result<Desk, &'static str> {
        let c = Connection::session().await.map_err(|_| "missing")?;
        // tells the desktop which app asks; older ones do not know this yet
        let _ = in_time(c.call_method(Some(DESK), DESK_AT, Some("org.freedesktop.host.portal.Registry"), "Register", &(crate::app("id"), Ask::new()))).await;
        let t = |k: &str| format!("pcinterlink_{k}{}", hub.remote.serial.fetch_add(1, Relaxed));
        let (a, b) = (t("a"), t("s"));
        let r = portal(&c, "CreateSession", &a, &(Ask::from([("handle_token", V::from(a.as_str())), ("session_handle_token", V::from(b.as_str()))]),), ANSWER).await.map_err(|_| "missing")?;
        let session = OwnedObjectPath::try_from(text(r.get("session_handle"))).map_err(|_| "missing")?;
        let closed = signals(&c, "org.freedesktop.portal.Session", "Closed", session.as_str()).await.map_err(|_| "missing")?;
        let known = hub.look(|s| s.desk_token.clone());
        let a = t("b");
        // 1 keyboard, 2 pointer; 2: remembered until taken back
        let mut o = Ask::from([("handle_token", V::from(a.as_str())), ("types", V::from(3u32)), ("persist_mode", V::from(2u32))]);
        if let Some(k) = &known {
            o.insert("restore_token", V::from(k.as_str()));
        }
        portal(&c, "SelectDevices", &a, &(&session, o), ANSWER).await?;
        let a = t("c");
        let r = portal(&c, "Start", &a, &(&session, "", Ask::from([("handle_token", V::from(a.as_str()))])), PERSON).await?;
        // each of these is good once; the next one comes with the answer
        let new = Some(text(r.get("restore_token"))).filter(|t| !t.is_empty());
        if new != known {
            hub.change(|s| s.desk_token = new);
        }
        Ok(Desk { c, session, closed, buttons: HashSet::new() })
    }
    async fn call<B: serde::ser::Serialize + zbus::zvariant::DynamicType>(&self, m: &str, b: &B) -> zbus::Result<()> {
        in_time(self.c.call_method(Some(DESK), DESK_AT, Some(CONTROL), m, b)).await.map(|_| ())
    }
    async fn button(&mut self, b: i32, on: bool) -> zbus::Result<()> {
        if on { self.buttons.insert(b) } else { self.buttons.remove(&b) };
        self.call("NotifyPointerButton", &(&self.session, Ask::new(), b, on as u32)).await
    }
    async fn sym(&self, k: i32, on: bool) -> zbus::Result<()> {
        self.call("NotifyKeyboardKeysym", &(&self.session, Ask::new(), k, on as u32)).await
    }
    async fn act(&mut self, v: &Value) -> zbus::Result<()> {
        let n = |k: &str| v[k].as_f64().filter(|n| n.is_finite()).unwrap_or(0.).clamp(-4000., 4000.);
        let b = match v["b"].as_str() { Some("right") => 0x111, Some("middle") => 0x112, _ => 0x110 };
        match v["t"].as_str().unwrap_or("") {
            "move" => self.call("NotifyPointerMotion", &(&self.session, Ask::new(), n("x"), n("y"))).await,
            "scroll" => self.call("NotifyPointerAxis", &(&self.session, Ask::from([("finish", V::from(v["end"] == true))]), n("x"), n("y"))).await,
            "click" => {
                self.button(b, true).await?;
                self.button(b, false).await
            }
            "press" => self.button(b, v["on"] == true).await,
            "type" => {
                for c in v["text"].as_str().unwrap_or("").chars().take(2000) {
                    if let Some(k) = letter(c) {
                        self.sym(k, true).await?;
                        self.sym(k, false).await?;
                    }
                }
                Ok(())
            }
            "key" => {
                let Some(k) = key(v["k"].as_str().unwrap_or("")) else { return Ok(()) };
                let held: Vec<i32> = v["with"].as_array().into_iter().flatten().filter_map(|m| m.as_str()).filter(|m| ["Ctrl", "Alt", "Shift", "Super"].contains(m)).filter_map(key).take(4).collect();
                let mut r = Ok(());
                for m in &held {
                    r = r.and(self.sym(*m, true).await);
                }
                r = r.and(self.sym(k, true).await);
                // let go of everything, also if something failed on the way
                r = r.and(self.sym(k, false).await);
                for m in held.iter().rev() {
                    r = r.and(self.sym(*m, false).await);
                }
                r
            }
            _ => Ok(()),
        }
    }
    async fn close(mut self) {
        for b in std::mem::take(&mut self.buttons) {
            let _ = self.button(b, false).await;
        }
        let _ = in_time(self.c.call_method(Some(DESK), self.session.as_str(), Some("org.freedesktop.portal.Session"), "Close", &())).await;
    }
}

/// The number the desktop uses for a letter (X11's keysyms).
fn letter(c: char) -> Option<i32> {
    Some(match c {
        '\n' => 0xff0d,
        '\t' => 0xff09,
        '\u{8}' => 0xff08,
        c if c.is_control() => return None,
        ' '..='~' | '\u{a0}'..='\u{ff}' => c as i32,
        c => 0x0100_0000 + c as i32,
    })
}
fn key(k: &str) -> Option<i32> {
    Some(match k {
        "Esc" => 0xff1b, "Tab" => 0xff09, "Enter" => 0xff0d, "Back" => 0xff08, "Del" => 0xffff, "Space" => 0x20,
        "Left" => 0xff51, "Up" => 0xff52, "Right" => 0xff53, "Down" => 0xff54, "Home" => 0xff50, "End" => 0xff57, "PageUp" => 0xff55, "PageDown" => 0xff56,
        "Shift" => 0xffe1, "Ctrl" => 0xffe3, "Alt" => 0xffe9, "Super" => 0xffeb,
        _ => {
            if let Some(n) = k.strip_prefix('F').and_then(|n| n.parse::<i32>().ok()).filter(|n| (1..=12).contains(n)) {
                return Some(0xffbd + n);
            }
            let mut c = k.chars();
            return letter(c.next()?).filter(|_| c.next().is_none());
        }
    })
}

async fn input_loop(hub: Arc<Hub>, mut rx: mpsc::Receiver<(Fp, Value)>) {
    use futures_lite::StreamExt;
    let set = |s: &'static str| {
        if std::mem::replace(&mut *hub.remote.portal.lock().unwrap(), s) != s {
            hub.event(json!({"ev": "remote", "portal": s}));
        }
    };
    let mut desk: Option<Desk> = None;
    let mut kept: Option<(Fp, Value)> = None;
    let mut last = hub.me.fp;
    loop {
        let (p, mut v) = match kept.take() {
            Some(x) => x,
            None => {
                let wait = async {
                    match &mut desk {
                        Some(d) => {
                            let held = !d.buttons.is_empty();
                            tokio::select! { _ = d.closed.next() => 1, _ = sleep(if held { Duration::from_millis(300) } else { IDLE }) => if held { 2 } else { 3 } }
                        }
                        None => std::future::pending().await,
                    }
                };
                tokio::select! {
                    biased;
                    x = rx.recv() => match x { Some(x) => x, None => return },
                    w = wait => {
                        // a button must not stay down when the phone is gone
                        if w != 2 || hub.live(last).is_none() {
                            if let Some(d) = desk.take() && w != 1 { d.close().await }
                            set("");
                        }
                        continue;
                    }
                }
            }
        };
        if v["t"] == "let_go" {
            if let Some(d) = desk.take() { d.close().await }
            set("");
            continue;
        }
        if !hub.may(p, false) {
            continue;
        }
        last = p;
        // many small moves in one go: the pointer never lags behind the finger
        while v["t"] == "move" && let Ok(x) = rx.try_recv() {
            if x.0 == p && x.1["t"] == "move" {
                for k in ["x", "y"] { v[k] = json!(v[k].as_f64().unwrap_or(0.) + x.1[k].as_f64().unwrap_or(0.)) }
            } else {
                kept = Some(x);
                break;
            }
        }
        for again in [true, false] {
            if desk.is_none() {
                // after a "no" only the switch on this PC asks again, not every touch
                if *hub.remote.portal.lock().unwrap() == "denied" && v["t"] != "ask" {
                    hub.say(p, json!({"t": "remote_is", "state": "denied"}));
                    break;
                }
                set("asking");
                hub.say(p, json!({"t": "remote_is", "state": "asking"}));
                // switched off while the question stands there: it goes away with its connection
                let forbidden = async {
                    while hub.may(p, false) {
                        sleep(Duration::from_millis(300)).await
                    }
                };
                let got = tokio::select! { r = Desk::open(&hub) => r, _ = forbidden => Err("") };
                match got {
                    Ok(d) => {
                        // what was tried while the question stood there is old by now
                        while rx.try_recv().is_ok() {}
                        if !hub.may(p, false) {
                            d.close().await;
                            set("");
                            break;
                        }
                        desk = Some(d);
                        set("ready");
                        hub.say(p, json!({"t": "remote_is", "state": "ready"}));
                    }
                    Err(e) => { set(e); hub.say(p, json!({"t": "remote_is", "state": e})); while rx.try_recv().is_ok() {} break }
                }
            }
            if desk.as_mut().unwrap().act(&v).await.is_ok() {
                break;
            }
            // the desktop ended it, for example while the screen was locked
            desk = None;
            if !again { set("") }
        }
    }
}

pub fn start(hub: &Arc<Hub>) {
    let rx = hub.remote.take.lock().unwrap().take().expect("started once");
    tokio::spawn(media_loop(hub.clone()));
    tokio::spawn(input_loop(hub.clone(), rx));
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn letters_and_keys() {
        assert_eq!((letter('a'), letter('é'), letter('€'), letter('\n'), letter('\u{7}')), (Some(0x61), Some(0xe9), Some(0x10020ac), Some(0xff0d), None));
        assert_eq!((key("F1"), key("F12"), key("F13"), key("l"), key("rm -rf"), key("")), (Some(0xffbe), Some(0xffc9), None, Some(0x6c), None, None));
    }
}
