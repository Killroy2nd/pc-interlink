// SPDX-License-Identifier: GPL-3.0-or-later
//! The background program. The window talks to it over a local socket that only
//! this user can open: one JSON object per line, both ways.
use pcinterlink::hub::{Config, Hub, Timing};
use pcinterlink::identity::Fp;
use pcinterlink::{OURS, app, code::Code, near};
use serde_json::{Value, json};
use std::io;
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{UnixListener, UnixStream};
use tokio::signal::unix::{SignalKind, signal};
use tokio::sync::Notify;

const MAX_LINE: u64 = 1024 * 1024;

fn env(k: &str) -> Option<String> {
    std::env::var(k).ok().filter(|v| !v.is_empty())
}

static QUIT: Notify = Notify::const_new();
static QUIET: AtomicU64 = AtomicU64::new(0);
static LAST: AtomicU64 = AtomicU64::new(0);

fn main() -> io::Result<()> {
    let home = PathBuf::from(env("HOME").unwrap_or("/".into()));
    let base = |k, or: &str| env(k).map(PathBuf::from).unwrap_or_else(|| home.join(or));
    // Valve's names for its two models
    let board = std::fs::read_to_string("/sys/devices/virtual/dmi/id/board_name").unwrap_or_default();
    let deck = ["Jupiter", "Galileo"].contains(&board.trim());
    let mut cfg = Config {
        dir: base("XDG_DATA_HOME", ".local/share").join(app("id")),
        downloads: home.join("Downloads"),
        port: 47110,
        // a PC has power enough to try often, so the phone need not
        timing: Timing { back_max: Duration::from_secs(10), ..Timing::default() },
        mdns: true,
        name: if deck { "Steam Deck" } else { "My PC" }.into(),
        kind: if deck { "deck" } else { "pc" }.into(),
    };
    let mut socket = base("XDG_RUNTIME_DIR", ".cache").join(format!("{}.sock", app("id")));
    let mut a = std::env::args().skip(1);
    let usage = |x: &str| io::Error::new(io::ErrorKind::InvalidInput, format!("unknown or incomplete option {x}"));
    while let Some(k) = a.next() {
        if k == "--version" {
            println!("{} {}", app("name"), app("version"));
            return Ok(());
        }
        if k == "--no-mdns" {
            cfg.mdns = false;
            continue;
        }
        // started by a window, which may end it again
        if k == "--for-window" {
            OURS.store(true, Relaxed);
            continue;
        }
        let v = a.next().ok_or_else(|| usage(&k))?;
        let ms = || v.parse().map(Duration::from_millis).map_err(|_| usage(&k));
        match k.as_str() {
            "--dir" => cfg.dir = v.into(),
            "--downloads" => cfg.downloads = v.into(),
            "--socket" => socket = v.into(),
            "--name" => cfg.name = v,
            "--kind" => cfg.kind = v,
            // started by a command: ends by itself after so many seconds without an order, a window or a moving file
            "--quiet-end" => QUIET.store(v.parse().map_err(|_| usage(&k))?, Relaxed),
            "--port" => cfg.port = v.parse().map_err(|_| usage(&k))?,
            // only for tests
            "--idle-ms" => cfg.timing.idle = ms()?,
            "--answer-ms" => cfg.timing.answer = ms()?,
            "--probe-ms" => cfg.timing.probe = ms()?,
            "--back-ms" => cfg.timing.back = ms()?,
            "--back-max-ms" => cfg.timing.back_max = ms()?,
            _ => return Err(usage(&k)),
        }
    }
    tokio::runtime::Builder::new_multi_thread().worker_threads(3).enable_all().build()?.block_on(run(cfg, socket))
}

async fn run(cfg: Config, socket: PathBuf) -> io::Result<()> {
    if UnixStream::connect(&socket).await.is_ok() {
        return Err(io::Error::new(io::ErrorKind::AddrInUse, "already running"));
    }
    let _ = std::fs::remove_file(&socket);
    let hub = Hub::start(cfg).await?;
    pcinterlink::tray::start(&hub);
    let old = rustix::process::umask(rustix::fs::Mode::from_raw_mode(0o177));
    let l = UnixListener::bind(&socket);
    rustix::process::umask(old);
    let l = l?;
    let (mut term, mut int) = (signal(SignalKind::terminate())?, signal(SignalKind::interrupt())?);
    LAST.store(pcinterlink::now(), Relaxed);
    let mut tick = tokio::time::interval(Duration::from_secs(1));
    loop {
        tokio::select! {
            _ = tick.tick(), if QUIET.load(Relaxed) > 0 => {
                if hub.watchers.load(Relaxed) > 0 || hub.busy() { LAST.store(pcinterlink::now(), Relaxed) }
                if pcinterlink::now().saturating_sub(LAST.load(Relaxed)) >= QUIET.load(Relaxed) { break }
            }
            c = l.accept() => if let Ok((c, _)) = c { tokio::spawn(window(hub.clone(), c)); },
            _ = term.recv() => break,
            _ = int.recv() => break,
            _ = QUIT.notified() => break,
        }
    }
    hub.close().await;
    let _ = std::fs::remove_file(&socket);
    Ok(())
}

async fn window(hub: Arc<Hub>, c: UnixStream) {
    let (r, mut w) = c.into_split();
    let mut r = BufReader::new(r);
    struct Looking(Arc<Hub>);
    impl Drop for Looking {
        fn drop(&mut self) {
            if self.0.watchers.fetch_sub(1, std::sync::atomic::Ordering::Relaxed) == 1 {
                self.0.open_near(false) // the window is gone, and its page with it
            }
        }
    }
    let mut looking = None;
    let mut events: Option<tokio::sync::broadcast::Receiver<Value>> = None;
    // a button in the panel: hears only what it shows, and does not count as somebody who looks
    let mut brief: Option<Value> = None;
    let mut line = Vec::new();
    loop {
        let out = tokio::select! {
            n = async { (&mut r).take(MAX_LINE).read_until(b'\n', &mut line).await } => {
                if !matches!(n, Ok(n) if n > 0) || line.last() != Some(&b'\n') { return }
                let v: Value = serde_json::from_slice(&line).unwrap_or(Value::Null);
                line.clear();
                if v["do"] == "watch" && v["brief"] == true {
                    events = Some(hub.watch());
                    brief = Some(hub.brief());
                } else if v["do"] == "watch" {
                    events = Some(hub.watch());
                    looking.get_or_insert_with(|| {
                        hub.watchers.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                        Looking(hub.clone())
                    });
                }
                json!({"re": v["do"], "n": v["n"], "is": if let (Some(b), "watch") = (&brief, v["do"].as_str().unwrap_or("")) { b.clone() } else { order(&hub, &v).await }})
            }
            e = async { match events.as_mut() { Some(e) => e.recv().await, None => std::future::pending().await } } => match e {
                Ok(v) if brief.is_some() => {
                    if v["ev"] == "file" {
                        continue;
                    }
                    let mut new = hub.brief();
                    if brief.as_ref() == Some(&new) {
                        continue;
                    }
                    brief = Some(new.clone());
                    new["ev"] = json!("brief");
                    new
                }
                Ok(v) => v,
                // too slow: the window must read everything again
                Err(tokio::sync::broadcast::error::RecvError::Lagged(_)) => json!({"ev": "reload"}),
                Err(_) => return,
            }
        };
        if w.write_all(format!("{out}\n").as_bytes()).await.is_err() {
            return;
        }
    }
}

/// 1.2.3 and nothing else; a word that is none is not newer.
fn newer(a: &str, b: &str) -> bool {
    let n = |v: &str| v.split('.').map(|x| x.parse().ok()).collect::<Option<Vec<u32>>>().filter(|l| l.len() == 3);
    n(a).zip(n(b)).is_some_and(|(a, b)| a > b)
}

async fn order(hub: &Arc<Hub>, v: &Value) -> Value {
    let text = |k: &str| v[k].as_str().unwrap_or("");
    let peer = Fp::parse(text("peer")).filter(|p| hub.look(|s| s.peer(&p.hex()).is_some()));
    let error = |e: String| json!({"error": e});
    LAST.store(pcinterlink::now(), Relaxed);
    match (text("do"), peer) {
        ("status" | "watch", _) => hub.status(),
        // the last window closes; only if a window started this program
        // or a newer window, which then starts its own: that holds whoever wanted this one to stay
        ("quit", _) if OURS.load(Relaxed) || newer(text("newer"), pcinterlink::app("version")) => {
            QUIT.notify_one();
            json!(true)
        }
        // everything on or off. "stay": somebody other than the window wants it, so it does not end with the window
        ("switch", _) => {
            if v["stay"] == true {
                OURS.store(false, Relaxed);
            }
            match hub.switch(v["on"] == true) {
                Ok(()) => json!(true),
                Err(e) => error(e.to_string()),
            }
        }
        ("invite", _) if hub.off() => error("off".into()),
        ("invite", _) => json!({"code": hub.open_invite()}),
        ("uninvite", _) => {
            hub.close_invite();
            json!(true)
        }
        // the page for linking another PC is open, or closed again
        ("near", _) => {
            hub.open_near(v["on"] == true);
            if v["on"] != true {
                hub.answer(false);
            }
            json!(true)
        }
        // one of the PCs in that list, or what the other one shows: "code"
        ("join_near", _) => {
            let p = Fp::parse(text("fp"));
            let at = match p {
                Some(p) => hub.near_at(p),
                None => near::parse_short(text("code")).into_iter().collect(),
            };
            if at.is_empty() {
                return error("code".into());
            }
            let hub = hub.clone();
            tokio::spawn(async move { hub.join_near(p, at).await });
            json!(true)
        }
        ("answer", _) => json!(hub.answer(v["yes"] == true)),
        ("join", _) => match Code::parse(text("code")) {
            Some(c) => {
                let hub = hub.clone();
                tokio::spawn(async move { hub.join(c).await });
                json!(true)
            }
            None => error("code".into()),
        },
        ("send", Some(p)) => match hub.send(p, text("path").as_ref()) {
            Ok(o) => json!({"id": o.id}),
            Err(e) => error(e.to_string()),
        },
        // the phone's app: where the window found it, and hand it on
        ("phone_app", _) => json!(hub.have_app(text("path").as_ref(), v)),
        ("app_send", Some(p)) => match hub.send_app(p) {
            Ok(id) => json!({"id": id}),
            Err(e) => error(e),
        },
        // from another program, see pc/window/command.py
        ("programs", _) => {
            hub.change(|s| s.programs = v["on"] == true);
            json!(true)
        }
        ("program_send", Some(p)) => hub.program_send(text("by"), p, text("path")),
        ("program_notice", Some(p)) => hub.program_notice(text("by"), p, text("title"), text("text")).await,
        ("cancel", _) => json!(hub.cancel(text("id"))),
        ("retry", _) => json!(hub.retry(text("id"))),
        ("line", Some(p)) => {
            hub.set_line(p, v["on"] == true);
            json!(true)
        }
        ("nudge", Some(p)) => {
            hub.nudge(p);
            json!(true)
        }
        ("nudge", None) => {
            hub.nudge_all();
            json!(true)
        }
        ("folder", Some(p)) => {
            let d = PathBuf::from(text("path"));
            if !d.is_absolute() || !d.is_dir() {
                return error("folder".into());
            }
            hub.change(|s| s.peer_mut(&p.hex()).unwrap().folder = Some(d));
            json!(true)
        }
        // this device, or another one: the name belongs to the device and changes on both
        ("rename", Some(p)) => {
            hub.rename(p, text("name"), text("pic"));
            json!(true)
        }
        ("rename", None) if v["peer"].is_null() => {
            let pic = text("pic").to_string();
            hub.change(|s| {
                s.name = pcinterlink::names::device(text("name"), &s.name);
                if !pic.is_empty() {
                    s.pic = pic
                }
            });
            hub.introduce();
            json!(true)
        }
        ("keep", Some(p)) => json!(hub.set_keep(p, text("mode"))),
        ("texts", Some(p)) => {
            hub.want_texts(p, v["on"] == true);
            json!(true)
        }
        ("notes", Some(p)) => {
            hub.want_notes(p, v["on"] == true);
            json!(true)
        }
        // what this device may do here: "control" or "power"
        ("allow", Some(p)) => json!(hub.allow(p, text("what"), v["on"] == true)),
        // how bright the screen is; with "set" (5 to 100) or "to" ("dim", "back") it changes
        ("light", _) => {
            hub.light(None, &v["set"], &v["to"]);
            json!(true)
        }
        ("power_undo", _) => {
            hub.power_undo("undone");
            json!(true)
        }
        ("forget", Some(p)) => {
            hub.forget(p);
            json!(true)
        }
        ("say", Some(p)) if v["msg"]["t"].is_string() => json!(hub.say(p, v["msg"].clone())),
        _ => error("unknown order or device".into()),
    }
}

#[test]
fn a_newer_window() {
    for (a, b, yes) in [("0.3.0", "0.2.9", true), ("0.2.10", "0.2.9", true), ("0.2.3", "0.2.3", false), ("0.2.2", "0.2.3", false), ("", "0.2.3", false), ("99", "0.2.3", false), ("9.x.1", "0.2.3", false)] {
        assert_eq!(newer(a, b), yes, "{a} {b}");
    }
}
