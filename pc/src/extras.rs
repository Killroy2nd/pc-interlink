// SPDX-License-Identifier: GPL-3.0-or-later
//! Everything on the line that is not a file: names, how long to stay, battery, ringing,
//! notifications, text messages, copied text. What people write is never stored on the disk.
use crate::hub::Hub;
use crate::identity::Fp;
use crate::names::{cut, device};
use crate::now;
use serde_json::{Value, json};
use std::time::Duration;

const NOTES: usize = 60;
const TALKS: usize = 60;
const HOUR: u64 = 3600;
pub const CLIP_MAX: usize = 100_000;

#[derive(Default)]
pub struct Extras {
    pub battery: Option<(u64, bool)>,
    pub notes: Vec<Value>,
    /// the version both sides of the line speak; 0: no hello yet
    pub version: u64,
    /// what the phone says about its own app: {version, own}; own: it can renew itself
    pub app: Option<Value>,
    /// what became of an app it was given
    pub app_state: Option<Value>,
    /// the list of conversations, newest first; None: nothing heard yet
    pub texts: Option<Value>,
}

/// The highest version of the protocol this program speaks.
pub const SPEAKS: u64 = 1;

/// Both sides use the highest version that both know. Somebody newer is welcome: the newer one
/// keeps to what the older one knows. Without a number, or with nonsense, it is the first version.
pub fn agreed(v: &Value) -> u64 {
    v.as_u64().filter(|v| *v > 0).unwrap_or(1).min(SPEAKS)
}

fn short(v: &Value, k: &str, max: usize) -> String {
    let s: String = v[k].as_str().unwrap_or("").chars().filter(|c| !c.is_control() || *c == '\n').collect();
    cut(&s, max).into()
}

/// "1.2.3", or nothing
fn version(v: &Value, k: &str) -> String {
    v[k].as_str().filter(|s| s.len() <= 12 && s.split('.').count() == 3 && s.split('.').all(|n| n.parse::<u16>().is_ok())).unwrap_or("").into()
}

/// The phone app takes a newer copy of itself over the line from this version on. Earlier ones close
/// when it arrives, and again each time it is offered: for them it is a usual file, which a person opens.
const TAKES_APP: &str = "0.2.4";

/// 1.2.3 and nothing else; a word that is none is not newer.
pub fn newer(a: &str, b: &str) -> bool {
    let n = |v: &str| v.split('.').map(|x| x.parse().ok()).collect::<Option<Vec<u32>>>().filter(|l| l.len() == 3);
    n(a).zip(n(b)).is_some_and(|(a, b)| a > b)
}

fn word(v: &Value, k: &str) -> String {
    v[k].as_str().filter(|s| s.len() <= 16 && s.bytes().all(|b| b.is_ascii_lowercase())).unwrap_or("").into()
}

impl Hub {
    /// A message that the line itself does not know.
    pub fn heard(self: &std::sync::Arc<Self>, p: Fp, v: Value) {
        if self.heard_remote(p, &v) {
            return;
        }
        let peer = p.hex();
        let rt = self.rt(p);
        match v["t"].as_str().unwrap_or("") {
            "hello" => self.introduced(p, &v),
            "rename" => {
                let (name, pic) = (v["name"].as_str().unwrap_or(""), word(&v, "pic"));
                self.change(|s| {
                    s.name = device(name, &s.name);
                    if !pic.is_empty() {
                        s.pic = pic
                    }
                });
                self.introduce();
            }
            "keep" => self.take_keep(p, &v),
            "battery" => {
                let Some(pct) = v["pct"].as_u64().filter(|n| *n <= 100) else { return };
                rt.extras.lock().unwrap().battery = Some((pct, v["charging"] == true));
                self.event(json!({"ev": "battery", "peer": peer, "pct": pct, "charging": v["charging"] == true}));
            }
            "ring" => self.event(json!({"ev": "ring", "peer": peer, "on": v["on"] == true})),
            "clip" => {
                let text = v["text"].as_str().unwrap_or("");
                if !text.is_empty() && text.len() <= CLIP_MAX {
                    self.event(json!({"ev": "clip", "peer": peer, "text": text}))
                }
            }
            "texts" | "talk" | "text_sent" => {
                if !self.look(|s| s.peer(&peer).is_some_and(|p| p.texts)) {
                    return; // asked not to send any
                }
                let list = |f: &dyn Fn(&Value) -> Value| v["list"].as_array().into_iter().flatten().take(TALKS).map(f).collect::<Vec<_>>();
                let t = v["t"].as_str().unwrap_or("");
                let mut out = match t {
                    "texts" => json!({"state": word(&v, "state"), "list": list(&|x| json!({"id": short(x, "id", 40), "who": short(x, "who", 120),
                        "at": x["at"].as_u64().unwrap_or(0), "last": short(x, "last", 200), "me": x["me"] == true, "new": x["new"] == true, "answer": x["answer"] == true}))}),
                    "talk" => json!({"id": short(&v, "id", 40), "more": v["more"] == true, "before": v["before"].as_u64(), "list": list(&|x| json!({"id": short(x, "id", 40),
                        "at": x["at"].as_u64().unwrap_or(0), "text": short(x, "text", 4000), "me": x["me"] == true, "state": word(x, "state")}))}),
                    _ => json!({"ref": short(&v, "ref", 40), "state": word(&v, "state"), "why": word(&v, "why")}),
                };
                if t == "texts" {
                    rt.extras.lock().unwrap().texts = Some(out);
                    out = json!({});
                }
                (out["ev"], out["peer"]) = (t.into(), peer.into());
                self.event(out);
            }
            "note" => {
                if !self.look(|s| s.peer(&peer).is_some_and(|p| p.notes)) {
                    return; // asked not to send any
                }
                let id = short(&v, "id", 200);
                let n = json!({"id": id, "app": short(&v, "app", 80), "title": short(&v, "title", 300), "text": short(&v, "text", 4000),
                    "answer": v["answer"] == true, "at": now()});
                {
                    let l = &mut rt.extras.lock().unwrap().notes;
                    l.retain(|x| x["id"] != id.as_str());
                    l.insert(0, n.clone());
                    l.truncate(NOTES);
                }
                self.event(json!({"ev": "note", "peer": peer, "old": v["old"] == true, "note": n}));
            }
            // the phone's person pressed "Update" there; it gets the app this PC has, and nothing else starts here
            "app_get" => {
                let _ = self.send_app(p);
            }
            "app_state" => {
                let s = json!({"version": version(&v, "version"), "state": word(&v, "state")});
                rt.extras.lock().unwrap().app_state = Some(s);
                self.event(json!({"ev": "app_state", "peer": peer}));
            }
            "notice_done" => self.notice_done(p, &short(&v, "id", 40), word(&v, "state")),
            "note_gone" => {
                rt.extras.lock().unwrap().notes.retain(|x| x["id"] != v["id"]);
                self.event(json!({"ev": "note_gone", "peer": peer, "id": v["id"]}));
            }
            _ => self.event(json!({"ev": "msg", "peer": peer, "msg": v})),
        }
    }

    /// The phone app this PC can hand on, if the file is still the one that was looked at.
    pub fn phone_app(&self) -> Option<crate::store::PhoneApp> {
        self.look(|s| s.phone_app.clone()).filter(|a| crate::outbox::look_at(&a.path).is_ok_and(|x| x == (a.size, a.mtime)))
    }
    /// The version of the app on that phone, if it can take a newer copy of itself over the line.
    fn takes_app(&self, p: Fp) -> Option<String> {
        let rt = self.rt(p);
        let x = rt.extras.lock().unwrap();
        let a = x.app.as_ref().filter(|a| a["own"] == true)?;
        a["version"].as_str().filter(|v| !v.is_empty() && !newer(TAKES_APP, v)).map(String::from)
    }
    /// What the hello names: only what that phone can take, and newer than what it has.
    pub fn app_for(&self, p: Fp) -> Option<String> {
        let has = self.takes_app(p)?;
        self.phone_app().map(|a| a.version).filter(|v| newer(v, &has))
    }
    /// May this waiting app file be offered? Not to a phone that says nothing of itself, or has it meanwhile.
    pub fn app_fits(&self, p: Fp, name: &str) -> bool {
        let v = name.strip_prefix("PC-Interlink-").and_then(|n| n.strip_suffix(".apk")).unwrap_or("");
        self.takes_app(p).is_some_and(|has| newer(v, &has))
    }
    pub fn app_said(&self, p: Fp, name: &str, state: &str) {
        let v = name.strip_prefix("PC-Interlink-").and_then(|n| n.strip_suffix(".apk")).unwrap_or("");
        self.rt(p).extras.lock().unwrap().app_state = Some(json!({"version": v, "state": state}));
        self.event(json!({"ev": "app_state", "peer": p.hex()}));
    }
    /// The window found it, looked inside and says its version.
    pub fn have_app(&self, path: &std::path::Path, v: &Value) -> bool {
        let version = version(v, "version");
        let new = match crate::outbox::look_at(path) {
            Ok((size, mtime)) if path.is_absolute() && !version.is_empty() => Some(crate::store::PhoneApp { path: path.into(), version, size, mtime }),
            _ => None,
        };
        let there = new.is_some();
        if self.look(|s| s.phone_app != new) {
            self.change(|s| s.phone_app = new);
            self.introduce();
        }
        there
    }
    /// One that cannot renew itself (an older one, or from a store) keeps it as a usual file, for a person to open.
    pub fn send_app(&self, p: Fp) -> Result<String, String> {
        let a = self.phone_app().ok_or("missing")?;
        let fp = p.hex();
        if let Some(o) = self.look(|s| s.outs.iter().find(|o| o.peer == fp && o.path == a.path && o.problem.is_none()).cloned()) {
            return Ok(o.id); // on its way already
        }
        self.rt(p).extras.lock().unwrap().app_state = None;
        // the one that found no room is replaced by this one
        self.change(|s| s.outs.retain(|o| !(o.app && o.peer == fp)));
        let app = self.takes_app(p).is_some();
        self.send_as(p, &a.path, Some(format!("PC-Interlink-{}.apk", a.version)), app).map(|o| o.id).map_err(|e| e.to_string())
    }

    /// Tells all connected devices who we are now.
    pub fn introduce(&self) {
        self.event(json!({"ev": "me"}));
        for p in self.paired() {
            self.hello_again(p)
        }
    }
    pub fn hello_again(&self, p: Fp) {
        self.say(p, self.hello_for(p));
    }

    /// What a hello says about the other side: its name, its wishes.
    pub fn introduced(&self, p: Fp, hello: &Value) {
        let named = self.app_for(p);
        {
            let rt = self.rt(p);
            let mut x = rt.extras.lock().unwrap();
            x.version = agreed(&hello["v"]);
            let app = hello["app"].is_object().then(|| json!({"version": version(&hello["app"], "version"), "own": hello["app"]["own"] == true}));
            if app != x.app {
                x.app_state = None
            }
            x.app = app;
        }
        // our own hello went out before we knew what is there
        if self.app_for(p) != named {
            self.hello_again(p)
        }
        let fp = p.hex();
        let n = crate::pairing::peer_from(hello, p, None);
        let mut pending = None;
        self.change(|s| {
            let Some(o) = s.peer_mut(&fp) else { return };
            o.kind = n.kind;
            match &o.rename {
                // renamed here while it was away, and it does not know yet
                Some(r) if *r != n.name => pending = Some((r.clone(), o.pic.clone())),
                _ => (o.name, o.pic, o.rename) = (n.name, n.pic, None),
            }
        });
        if let Some((name, pic)) = pending {
            self.say(p, json!({"t": "rename", "name": name, "pic": pic}));
        }
        if hello["keep"].is_object() {
            self.take_keep(p, &hello["keep"]);
        }
        self.event(json!({"ev": "peer", "peer": fp}));
    }

    /// The name belongs to the device: changed here, it changes there too.
    pub fn rename(&self, p: Fp, name: &str, pic: &str) {
        let pic = word(&json!({"p": pic}), "p");
        let new = self.change(|s| {
            let o = s.peer_mut(&p.hex())?;
            o.name = device(name, &o.name);
            if !pic.is_empty() {
                o.pic = pic
            }
            o.rename = Some(o.name.clone());
            Some((o.name.clone(), o.pic.clone()))
        });
        if let Some((name, pic)) = new {
            self.say(p, json!({"t": "rename", "name": name, "pic": pic}));
            self.event(json!({"ev": "peer", "peer": p.hex()}));
        }
    }

    // ---- how long the line stays ----

    pub fn set_keep(&self, p: Fp, mode: &str) -> bool {
        if !["home", "hour", "always"].contains(&mode) {
            return false;
        }
        self.change(|s| {
            if let Some(o) = s.peer_mut(&p.hex()) {
                // newer than the last one in any case: the other side only takes what is newer
                (o.keep, o.keep_at) = (mode.into(), now().max(o.keep_at + 1));
                o.until = (mode == "hour").then(|| now() + HOUR);
            }
        });
        if let Some(v) = self.keep_words(p) {
            self.say(p, v);
        }
        self.event(json!({"ev": "peer", "peer": p.hex()}));
        true
    }
    pub fn keep_words(&self, p: Fp) -> Option<Value> {
        self.look(|s| {
            let o = s.peer(&p.hex())?;
            (o.keep_at > 0).then(|| json!({"t": "keep", "mode": o.keep, "at": o.keep_at, "left": o.until.map(|u| u.saturating_sub(now()))}))
        })
    }
    /// Set on either side; the newer wish counts.
    fn take_keep(&self, p: Fp, v: &Value) {
        let (mode, at) = (word(v, "mode"), v["at"].as_u64().unwrap_or(0));
        let left = v["left"].as_u64().unwrap_or(HOUR).min(HOUR);
        if !["home", "hour", "always"].contains(&mode.as_str()) || at > now() + 2 * HOUR {
            return;
        }
        let new = self.change(|s| match s.peer_mut(&p.hex()) {
            Some(o) if at > o.keep_at => {
                o.until = (mode == "hour").then(|| now() + left);
                (o.keep, o.keep_at) = (mode, at);
                true
            }
            _ => false,
        });
        if new {
            self.event(json!({"ev": "peer", "peer": p.hex()}));
        }
    }
    /// Ends lines whose hour is over.
    pub async fn watch_hours(&self) {
        loop {
            tokio::time::sleep(Duration::from_secs(2)).await;
            let over = self.look(|s| {
                s.peers.iter().filter(|p| p.line && p.until.is_some_and(|u| u <= now())).filter_map(|p| Fp::parse(&p.fp)).collect::<Vec<_>>()
            });
            for p in over {
                self.set_line(p, false);
            }
        }
    }

    /// Shall this device show its text messages here? The phone has its own switch for it too.
    pub fn want_texts(&self, p: Fp, on: bool) {
        self.change(|s| {
            if let Some(o) = s.peer_mut(&p.hex()) {
                o.texts = on
            }
        });
        self.rt(p).extras.lock().unwrap().texts = None;
        self.hello_again(p);
        self.event(json!({"ev": "peer", "peer": p.hex()}));
    }

    /// Shall this device send its notifications here?
    pub fn want_notes(&self, p: Fp, on: bool) {
        self.change(|s| {
            if let Some(o) = s.peer_mut(&p.hex()) {
                o.notes = on
            }
        });
        if !on {
            self.rt(p).extras.lock().unwrap().notes.clear();
        }
        self.hello_again(p);
        self.event(json!({"ev": "peer", "peer": p.hex()}));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn versions() {
        for (v, n) in [(json!(1), 1), (json!(2), SPEAKS.min(2)), (json!(999_999), SPEAKS), (json!(0), 1), (json!(-3), 1), (json!(1.5), 1), (json!("2"), 1), (Value::Null, 1)] {
            assert_eq!(agreed(&v), n, "{v}");
        }
    }
}
