// SPDX-License-Identifier: GPL-3.0-or-later
//! Files and notices that other programs of the same user ask for (pc/window/command.py). The switch and the
//! list are for order, not a wall: whoever runs as this user can reach the local socket and its other orders too.
use crate::hub::Hub;
use crate::identity::Fp;
use crate::names::cut;
use crate::store::Asked;
use serde_json::{Value, json};
use std::path::Path;
use std::time::Duration;

const KEPT: usize = 50;

fn clean(s: &str, max: usize) -> String {
    let s: String = s.chars().map(|c| if c.is_control() { ' ' } else { c }).collect();
    cut(s.trim(), max).into()
}

impl Hub {
    fn asked(&self, by: &str, p: Fp, file: Option<String>) {
        let by = Some(clean(by, 40)).filter(|b| !b.is_empty()).unwrap_or("a program".into());
        self.change(|s| {
            s.asked.push(Asked { at: crate::now(), by, peer: p.hex(), file });
            let n = s.asked.len();
            s.asked.drain(..n.saturating_sub(KEPT));
        });
        self.event(json!({"ev": "asked"}));
    }

    pub fn program_send(&self, by: &str, p: Fp, path: &str) -> Value {
        if !self.look(|s| s.programs) {
            return json!({"error": "off"});
        }
        let path = Path::new(path);
        if !path.is_absolute() {
            return json!({"error": "bad"});
        }
        match self.send(p, path) {
            Ok(o) => {
                self.asked(by, p, Some(o.name));
                json!({"id": o.id})
            }
            Err(e) => json!({"error": e.to_string()}),
        }
    }

    /// The phone says what became of it: "shown", "off" (silenced there) or "many" (too many in a minute).
    pub async fn program_notice(&self, by: &str, p: Fp, title: &str, text: &str) -> Value {
        if !self.look(|s| s.programs) {
            return json!({"error": "off"});
        }
        let (title, text) = (clean(title, 80), clean(text, 400));
        if title.is_empty() {
            return json!({"error": "empty"});
        }
        let id: String = crate::pairing::random::<8>().iter().map(|b| format!("{b:02x}")).collect();
        let (tx, rx) = tokio::sync::oneshot::channel();
        self.notices.lock().unwrap().insert(id.clone(), (p, tx));
        let went = self.say(p, json!({"t": "notice", "id": id, "title": title, "text": text}));
        if went {
            self.asked(by, p, None);
        }
        let r = if went { tokio::time::timeout(Duration::from_secs(5), rx).await.ok().and_then(Result::ok) } else { None };
        self.notices.lock().unwrap().remove(&id);
        if went { json!({"state": r.unwrap_or("silent".into())}) } else { json!({"error": "away"}) }
    }

    /// Only the phone that got the notice can answer for it.
    pub fn notice_done(&self, p: Fp, id: &str, state: String) {
        let mut l = self.notices.lock().unwrap();
        if l.get(id).is_some_and(|(q, _)| *q == p)
            && let Some((_, tx)) = l.remove(id)
        {
            let _ = tx.send(state);
        }
    }

    /// A file moves, or is about to: its device is connected.
    pub fn busy(&self) -> bool {
        let (outs, ins) = self.look(|s| (s.outs.iter().filter(|o| o.problem.is_none()).map(|o| o.peer.clone()).collect::<Vec<_>>(), s.ins.iter().map(|i| i.peer.clone()).collect::<Vec<_>>()));
        outs.iter().chain(&ins).filter_map(|p| Fp::parse(p)).any(|p| self.live(p).is_some())
    }
}
