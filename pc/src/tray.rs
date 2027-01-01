// SPDX-License-Identifier: GPL-3.0-or-later
//! A sign in the tray of desktops that have one (KDE Plasma, also on a Steam Deck), by the StatusNotifierItem
//! standard with its menu. GNOME gets a button in its quick settings instead, see pc/window/panel.
//! Names of devices are only shown. What it starts is the window of this app, with fixed words.
use crate::hub::Hub;
use crate::identity::Fp;
use futures_lite::StreamExt;
use serde_json::{Value as Json, json};
use std::collections::HashMap;
use std::process::{Command, Stdio};
use std::sync::atomic::Ordering::Relaxed;
use std::sync::{Arc, Mutex};
use zbus::object_server::SignalEmitter;
use zbus::{OwnedVariant as OwnedValue, Str, Structure, Variant as Value};
use zbus::{Connection, interface};

const ITEM: &str = "/StatusNotifierItem";
const MENU: &str = "/StatusNotifierItem/Menu";
const WATCHER: &str = "org.kde.StatusNotifierWatcher";

#[derive(Clone, PartialEq, Eq, Hash, Debug)]
enum Do {
    Nothing,
    Switch(bool),
    Open,
    Pick(Fp),
    Ring(Fp, bool),
}
#[derive(Clone, PartialEq, Debug)]
struct Line {
    id: i32,
    words: String,
    act: Do,
    on: bool,
    /// a line between groups
    gap: bool,
}

/// A number belongs to one device and one action and is never given to another: a click in a menu that
/// was drawn a moment ago does what stood there, or nothing.
type Ids = HashMap<(Do, Option<Fp>, bool), i32>;

/// The menu as one plain list.
fn lines(b: &Json, ringing: &[Fp], ids: &mut Ids) -> Vec<Line> {
    let mut put = |w: &str, act: Do, of: Option<Fp>, on: bool, gap: bool| {
        let next = ids.len() as i32 + 1;
        Line { id: *ids.entry((act.clone(), of, gap)).or_insert(next), words: w.into(), act, on, gap }
    };
    let on = b["on"] == true;
    let mut l = vec![put(if on { "Switch off" } else { "Switch on" }, Do::Switch(!on), None, true, false), put("", Do::Nothing, None, false, true)];
    for p in b["peers"].as_array().into_iter().flatten().filter(|_| on) {
        let Some(fp) = p["fp"].as_str().and_then(Fp::parse) else { continue };
        let there = p["state"] == "on";
        let more = match (there, p["battery"]["pct"].as_u64()) {
            (true, Some(n)) => format!("{n} %"),
            (true, None) => "Connected".into(),
            _ => "Not connected".into(),
        };
        l.push(put(&format!("{}   {more}", p["name"].as_str().unwrap_or("")), Do::Nothing, Some(fp), false, false));
        l.push(put("Send a file", Do::Pick(fp), None, true, false));
        let rings = ringing.contains(&fp);
        l.push(put(if rings { "Stop ringing" } else { "Ring" }, Do::Ring(fp, !rings), None, there, false));
        l.push(put("", Do::Nothing, Some(fp), false, true));
    }
    l.push(put(&format!("Open {}", crate::app("name")), Do::Open, None, true, false));
    l
}
/// A single underscore would mark a key in the menu.
fn props(l: &Line) -> HashMap<String, Value<'static>> {
    if l.gap {
        return HashMap::from([("type".into(), Value::from("separator"))]);
    }
    HashMap::from([("label".into(), Value::from(l.words.replace('_', "__"))), ("enabled".into(), Value::from(l.on))])
}

struct Shared {
    hub: Arc<Hub>,
    now: Mutex<(u32, Vec<Line>)>,
    ringing: Mutex<Vec<Fp>>,
}
impl Shared {
    fn line(&self, id: i32) -> Option<Line> {
        self.now.lock().unwrap().1.iter().find(|l| l.id == id).cloned()
    }
    fn act(&self, a: Do) {
        match a {
            Do::Nothing => {}
            Do::Switch(on) => {
                crate::OURS.store(false, Relaxed);
                if let Err(e) = self.hub.switch(on) {
                    eprintln!("switching: {e}")
                }
            }
            Do::Open => window(&["--open", "home"]),
            Do::Pick(p) => window(&["--pick", &p.hex()]),
            Do::Ring(p, on) => {
                self.hub.say(p, json!({"t": "ring", "on": on}));
                let mut r = self.ringing.lock().unwrap();
                r.retain(|x| *x != p);
                if on {
                    r.push(p)
                }
                drop(r);
                self.hub.event(json!({"ev": "tray"}));
            }
        }
    }
}
/// The window lies beside this program.
fn window(words: &[&str]) {
    let Some(f) = std::env::current_exe().ok().and_then(|p| Some(p.parent()?.join("app.py"))).filter(|f| f.exists()) else { return };
    let c = Command::new("python3").arg(f).args(words).stdin(Stdio::null()).spawn();
    if let Ok(mut c) = c {
        std::thread::spawn(move || c.wait());
    }
}

struct Item(Arc<Shared>);
#[interface(name = "org.kde.StatusNotifierItem")]
impl Item {
    #[zbus(property)]
    fn category(&self) -> &str {
        "Communications"
    }
    #[zbus(property)]
    fn id(&self) -> &str {
        crate::app("id")
    }
    #[zbus(property)]
    fn title(&self) -> &str {
        crate::app("name")
    }
    #[zbus(property)]
    fn status(&self) -> &str {
        "Active"
    }
    #[zbus(property)]
    fn icon_name(&self) -> &str {
        crate::app("id")
    }
    #[zbus(property)]
    fn item_is_menu(&self) -> bool {
        false
    }
    #[zbus(property)]
    fn menu(&self) -> zbus::ObjectPath<'_> {
        zbus::ObjectPath::from_static_str_unchecked(MENU)
    }
    #[zbus(property)]
    #[allow(clippy::type_complexity)]
    fn tool_tip(&self) -> (String, Vec<(i32, i32, Vec<u8>)>, String, String) {
        (crate::app("id").into(), vec![], crate::app("name").into(), tip(&self.0.hub.brief()))
    }
    fn activate(&self, _x: i32, _y: i32) {
        self.0.act(Do::Open)
    }
    fn secondary_activate(&self, _x: i32, _y: i32) {}
    fn context_menu(&self, _x: i32, _y: i32) {}
    fn scroll(&self, _delta: i32, _orientation: &str) {}
    #[zbus(signal)]
    async fn new_tool_tip(e: &SignalEmitter<'_>) -> zbus::Result<()>;
}
fn tip(b: &Json) -> String {
    if b["on"] != true {
        return "Off".into();
    }
    let on: Vec<&str> = b["peers"].as_array().into_iter().flatten().filter(|p| p["state"] == "on").filter_map(|p| p["name"].as_str()).collect();
    // some trays read marks in here
    if on.is_empty() { "Nobody connected".into() } else { on.join(", ").replace('&', "&amp;").replace('<', "&lt;") }
}

struct Menu(Arc<Shared>);
type Props = HashMap<String, Value<'static>>;
#[interface(name = "com.canonical.dbusmenu")]
impl Menu {
    #[zbus(property)]
    fn version(&self) -> u32 {
        3
    }
    #[zbus(property)]
    fn status(&self) -> &str {
        "normal"
    }
    #[zbus(property)]
    fn text_direction(&self) -> &str {
        "ltr"
    }
    #[zbus(property)]
    fn icon_theme_path(&self) -> Vec<String> {
        vec![]
    }
    fn get_layout(&self, parent: i32, _depth: i32, _names: Vec<String>) -> (u32, (i32, Props, Vec<OwnedValue>)) {
        let (n, l) = self.0.now.lock().unwrap().clone();
        let kid = |x: &Line| {
            let s = Structure::builder().add_field(x.id).add_field(props(x)).add_field(Vec::<Value>::new()).build().ok()?;
            Value::from(s).try_to_owned().ok()
        };
        if parent != 0 {
            return (n, (parent, self.0.line(parent).map(|l| props(&l)).unwrap_or_default(), vec![]));
        }
        (n, (0, HashMap::from([("children-display".to_string(), Value::Str(Str::from_static("submenu")))]), l.iter().filter_map(kid).collect()))
    }
    fn get_group_properties(&self, ids: Vec<i32>, _names: Vec<String>) -> Vec<(i32, Props)> {
        ids.into_iter().filter_map(|i| Some((i, props(&self.0.line(i)?)))).collect()
    }
    fn get_property(&self, id: i32, name: &str) -> zbus::fdo::Result<OwnedValue> {
        let v = self.0.line(id).and_then(|l| props(&l).remove(name)).ok_or_else(|| zbus::fdo::Error::InvalidArgs("no such thing".into()))?;
        v.try_to_owned().map_err(|e| zbus::fdo::Error::Failed(e.to_string()))
    }
    fn event(&self, id: i32, what: &str, _data: Value<'_>, _time: u32) {
        if what == "clicked"
            && let Some(l) = self.0.line(id).filter(|l| l.on)
        {
            self.0.act(l.act)
        }
    }
    fn event_group(&self, events: Vec<(i32, String, OwnedValue, u32)>) -> Vec<i32> {
        for (id, what, d, t) in events {
            self.event(id, &what, d.into(), t)
        }
        vec![]
    }
    fn about_to_show(&self, _id: i32) -> bool {
        false
    }
    fn about_to_show_group(&self, _ids: Vec<i32>) -> (Vec<i32>, Vec<i32>) {
        (vec![], vec![])
    }
    #[zbus(signal)]
    async fn layout_updated(e: &SignalEmitter<'_>, revision: u32, parent: i32) -> zbus::Result<()>;
    #[zbus(signal)]
    async fn items_properties_updated(e: &SignalEmitter<'_>, new: Vec<(i32, Props)>, gone: Vec<(i32, Vec<String>)>) -> zbus::Result<()>;
}

/// Only where there is a tray; GNOME has its own button, and a game mode has no panel.
pub fn start(hub: &Arc<Hub>) {
    let d = std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().to_uppercase();
    if d.is_empty() || d.split(':').any(|x| x == "GNOME" || x == "GAMESCOPE") {
        return;
    }
    let hub = hub.clone();
    tokio::spawn(async move {
        if let Err(e) = run(hub).await {
            eprintln!("no sign in the tray: {e}")
        }
    });
}
async fn run(hub: Arc<Hub>) -> zbus::Result<()> {
    let mut events = hub.watch();
    let mut ids = Ids::new();
    let s = Arc::new(Shared { now: Mutex::new((1, lines(&hub.brief(), &[], &mut ids))), hub: hub.clone(), ringing: Default::default() });
    let c = Connection::session().await?;
    c.object_server().at(ITEM, Item(s.clone())).await?;
    c.object_server().at(MENU, Menu(s.clone())).await?;
    let dbus = zbus::fdo::DBusProxy::new(&c).await?;
    let mut owner = dbus.receive_name_owner_changed_with_args(&[(0, WATCHER)]).await?;
    let me = c.unique_name().map(|n| n.to_string()).unwrap_or_default();
    // without a tray this fails; one that comes later is noticed below
    let sign_up = || c.call_method(Some(WATCHER), "/StatusNotifierWatcher", Some(WATCHER), "RegisterStatusNotifierItem", &me);
    let _ = sign_up().await;
    let (menu, item) = (SignalEmitter::new(&c, MENU)?, SignalEmitter::new(&c, ITEM)?);
    loop {
        tokio::select! {
            o = owner.next() => match o {
                Some(o) if o.args().is_ok_and(|a| a.new_owner().is_some()) => { let _ = sign_up().await; }
                Some(_) => {}
                None => return Ok(()),
            },
            e = events.recv() => {
                match e {
                    Ok(e) if e["ev"] == "file" => continue,
                    Err(tokio::sync::broadcast::error::RecvError::Closed) => return Ok(()),
                    _ => {}
                }
                let b = hub.brief();
                s.ringing.lock().unwrap().retain(|r| b["peers"].as_array().into_iter().flatten().any(|p| p["state"] == "on" && p["fp"] == r.hex().as_str()));
                let new = lines(&b, &s.ringing.lock().unwrap(), &mut ids);
                let n = {
                    let mut now = s.now.lock().unwrap();
                    if now.1 == new { continue }
                    *now = (now.0.wrapping_add(1), new);
                    now.0
                };
                Menu::layout_updated(&menu, n, 0).await?;
                Item::new_tool_tip(&item).await?;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn the_menu() {
        let fp = "a".repeat(64);
        let b = json!({"on": true, "peers": [{"fp": fp, "name": "My_Phone", "state": "on", "battery": {"pct": 82}}]});
        let ids = &mut Ids::new();
        let l = lines(&b, &[], ids);
        assert_eq!(l.iter().map(|l| l.words.as_str()).collect::<Vec<_>>(), ["Switch off", "", "My_Phone   82 %", "Send a file", "Ring", "", "Open PC Interlink"]);
        assert_eq!(props(&l[2])["label"], Value::from("My__Phone   82 %"));
        assert_eq!(lines(&b, &[Fp::parse(&fp).unwrap()], ids)[4].act, Do::Ring(Fp::parse(&fp).unwrap(), false));
        let off = lines(&json!({"on": false, "peers": [{"fp": fp, "name": "x", "state": "off"}]}), &[], ids);
        assert_eq!(off.iter().filter(|l| !l.gap).map(|l| l.act.clone()).collect::<Vec<_>>(), [Do::Switch(true), Do::Open]);
        // one goes, one comes: no number changes its meaning
        let peer = |c: &str| json!({"fp": c.repeat(64), "name": c, "state": "on"});
        let mut seen: HashMap<i32, (Do, Option<String>)> = HashMap::new();
        for who in [vec!["a", "b"], vec!["b"], vec!["c", "b"], vec!["b", "a"], vec![]] {
            let l = lines(&json!({"on": true, "peers": who.iter().map(|w| peer(w)).collect::<Vec<_>>()}), &[], ids);
            assert_eq!(l.iter().map(|l| l.id).collect::<std::collections::HashSet<_>>().len(), l.len());
            for x in l {
                let now = (x.act.clone(), (x.act == Do::Nothing).then(|| x.words.clone()));
                assert_eq!(seen.entry(x.id).or_insert(now.clone()), &now);
            }
        }
    }
}
