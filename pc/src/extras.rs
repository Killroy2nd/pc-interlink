// SPDX-License-Identifier: GPL-3.0-or-later
//! Everything on the line that is not a file: names, how long to stay, battery, ringing,
//! notifications, copied text. Notifications and texts are never written to the disk.
use crate::hub::Hub;
use crate::identity::Fp;
use crate::names::{cut, device};
use crate::now;
use serde_json::{Value, json};
use std::time::Duration;

const NOTES: usize = 60;
const HOUR: u64 = 3600;
pub const CLIP_MAX: usize = 100_000;

#[derive(Default)]
pub struct Extras {
    pub battery: Option<(u64, bool)>,
    pub notes: Vec<Value>,
}

fn short(v: &Value, k: &str, max: usize) -> String {
    let s: String = v[k].as_str().unwrap_or("").chars().filter(|c| !c.is_control() || *c == '\n').collect();
    cut(&s, max).into()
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
                self.event(json!({"ev": "note", "peer": peer, "note": n}));
            }
            "note_gone" => {
                rt.extras.lock().unwrap().notes.retain(|x| x["id"] != v["id"]);
                self.event(json!({"ev": "note_gone", "peer": peer, "id": v["id"]}));
            }
            _ => self.event(json!({"ev": "msg", "peer": peer, "msg": v})),
        }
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
                (o.keep, o.keep_at) = (mode.into(), now());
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
