// SPDX-License-Identifier: GPL-3.0-or-later
//! How bright the screen is. A built-in one through logind, an outside one through the program
//! `ddcutil`, always with the same few arguments: nothing but a number from 5 to 100 gets in from
//! outside, and no other setting of the monitor is ever touched. One thing at a time.
use crate::hub::Hub;
use crate::identity::Fp;
use serde_json::{Value, json};
use std::collections::HashMap;
use std::io::ErrorKind;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::sync::Notify;
use tokio::time::{Instant, sleep_until, timeout};
use zbus::Connection;

const LEAST: u64 = 5;
const NIGHT: u64 = 10;
/// At most two changes a second: monitors are slow.
const PAUSE: Duration = Duration::from_millis(500);
const TOOL: Duration = Duration::from_secs(8);
/// So long a device that asked is told about changes.
const LOOKING: Duration = Duration::from_secs(600);
const LAMPS: &str = "/sys/class/backlight";

#[derive(Clone, Copy, PartialEq, Debug)]
enum Order {
    Set(u64),
    Dim,
    Back,
}

#[derive(Default)]
pub struct Bright {
    /// what to do next and who wants it (None: this PC); a newer wish replaces an older one
    next: Mutex<Option<(Option<Fp>, Order)>>,
    bell: Notify,
    looking: Mutex<HashMap<Fp, Instant>>,
    now: Mutex<Value>,
}

enum Screen {
    Lamp { dir: PathBuf, max: u64 },
    Monitor { max: u64 },
}

async fn ddcutil(args: &[&str]) -> Result<String, &'static str> {
    let run = tokio::process::Command::new("ddcutil").args(args).env("LC_ALL", "C").stdin(Stdio::null()).kill_on_drop(true).output();
    match timeout(TOOL, run).await {
        Err(_) => Err("no_monitor"),
        Ok(Err(e)) if matches!(e.kind(), ErrorKind::NotFound | ErrorKind::PermissionDenied) => Err("no_tool"),
        Ok(Err(_)) => Err("failed"),
        Ok(Ok(o)) => {
            let out = String::from_utf8_lossy(&o.stdout).into_owned();
            if o.status.success() {
                return Ok(out);
            }
            let all = out + &String::from_utf8_lossy(&o.stderr);
            Err(if all.contains("ermission") || all.contains("EACCES") { "no_access" } else { "no_monitor" })
        }
    }
}

fn number(f: PathBuf) -> Option<u64> {
    std::fs::read_to_string(f).ok()?.trim().parse().ok()
}

/// The screen that can be set, and how bright it is now, in percent.
async fn read() -> Result<(Screen, u64), &'static str> {
    let mut lamps: Vec<PathBuf> = std::fs::read_dir(LAMPS).into_iter().flatten().flatten().map(|d| d.path()).collect();
    lamps.sort();
    for dir in lamps {
        if let (Some(now), Some(max)) = (number(dir.join("brightness")), number(dir.join("max_brightness")).filter(|m| *m > 0)) {
            return Ok((Screen::Lamp { dir, max }, percent(now, max)));
        }
    }
    let (now, max) = answer(&ddcutil(&["--brief", "getvcp", "10"]).await?).ok_or("no_monitor")?;
    Ok((Screen::Monitor { max }, percent(now, max)))
}

/// "VCP 10 C 50 100": now 50 of 100.
fn answer(s: &str) -> Option<(u64, u64)> {
    let w: Vec<&str> = s.lines().find(|l| l.starts_with("VCP 10 C "))?.split_whitespace().collect();
    let (now, max) = (w.get(3)?.parse().ok()?, w.get(4)?.parse().ok()?);
    (max > 0 && max <= 0xffff && now <= max).then_some((now, max))
}
fn percent(now: u64, max: u64) -> u64 {
    (now.min(max) * 200 + max) / (2 * max)
}
/// Rounded up, so that it is never below the least.
fn steps(pct: u64, max: u64) -> u64 {
    (pct.clamp(LEAST, 100) * max).div_ceil(100)
}

async fn write(s: &Screen, pct: u64) -> Result<(), &'static str> {
    match s {
        Screen::Monitor { max } => ddcutil(&["setvcp", "10", &steps(pct, *max).to_string()]).await.map(|_| ()),
        Screen::Lamp { dir, max } => {
            let name = dir.file_name().and_then(|n| n.to_str()).ok_or("failed")?;
            let args = ("backlight", name, u32::try_from(steps(pct, *max)).map_err(|_| "failed")?);
            let set = async {
                let c = Connection::system().await?;
                c.call_method(Some("org.freedesktop.login1"), "/org/freedesktop/login1/session/auto", Some("org.freedesktop.login1.Session"), "SetBrightness", &args).await
            };
            timeout(TOOL, set).await.map_err(|_| "failed")?.map(|_| ()).map_err(|_| "failed")
        }
    }
}

impl Hub {
    pub fn light_status(&self) -> Value {
        self.bright.now.lock().unwrap().clone()
    }
    /// From this PC (None) or a device that may control it. Without an order: only tell how it is.
    pub fn light(&self, who: Option<Fp>, set: &Value, what: &Value) {
        let order = match (set.as_u64(), what.as_str()) {
            (Some(n), _) => Some(Order::Set(n.clamp(LEAST, 100))),
            (_, Some("dim")) => Some(Order::Dim),
            (_, Some("back")) => Some(Order::Back),
            _ if set.is_null() && what.is_null() => None,
            _ => return,
        };
        if let Some(p) = who {
            self.bright.looking.lock().unwrap().insert(p, Instant::now() + LOOKING);
        }
        if let Some(o) = order {
            *self.bright.next.lock().unwrap() = Some((who, o));
        }
        self.bright.bell.notify_one();
    }

    async fn light_do(&self, order: Option<Order>) -> Result<u64, &'static str> {
        let (screen, pct) = read().await?;
        let before = self.look(|s| s.light_before);
        let to = match order {
            None => None,
            Some(Order::Set(n)) => Some(n),
            Some(Order::Dim) => (pct > NIGHT).then_some(NIGHT),
            Some(Order::Back) => before,
        };
        if order == Some(Order::Dim) && to.is_some() {
            self.change(|s| s.light_before = Some(pct)) // first remembered, then done
        }
        let pct = match to {
            Some(n) if n != pct => {
                write(&screen, n).await?;
                read().await?.1
            }
            _ => pct,
        };
        // bright again, by the button or by hand: nothing to go back to any more
        if before.is_some() && (order == Some(Order::Back) || matches!(order, Some(Order::Set(n)) if n > NIGHT)) {
            self.change(|s| s.light_before = None)
        }
        Ok(pct)
    }
}

async fn run(hub: Arc<Hub>) {
    loop {
        hub.bright.bell.notified().await;
        let order = hub.bright.next.lock().unwrap().take();
        // the switch may have gone off since
        let order = order.filter(|(who, _)| who.is_none_or(|p| hub.may(p, false))).map(|o| o.1);
        let start = Instant::now();
        let v = match hub.light_do(order).await {
            Ok(pct) => {
                let back = hub.look(|s| s.light_before.is_some());
                json!({"state": "ready", "pct": pct, "night": if pct > NIGHT { "dim" } else if back { "back" } else { "" }, "why": ""})
            }
            Err(why) => json!({"state": "missing", "pct": null, "night": "", "why": why}),
        };
        *hub.bright.now.lock().unwrap() = v.clone();
        let m = json!({"t": "light_is", "state": v["state"], "pct": v["pct"], "night": v["night"], "why": v["why"]});
        let who: Vec<Fp> = {
            let mut l = hub.bright.looking.lock().unwrap();
            l.retain(|_, t| *t > Instant::now());
            l.keys().copied().collect()
        };
        for p in who.into_iter().filter(|p| hub.may(*p, false)) {
            hub.say(p, m.clone());
        }
        hub.event(json!({"ev": "light"}));
        if order.is_some() {
            sleep_until(start + PAUSE).await;
        }
    }
}

pub fn start(hub: &Arc<Hub>) {
    tokio::spawn(run(hub.clone()));
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn numbers() {
        assert_eq!(answer("VCP 10 C 50 100\n"), Some((50, 100)));
        for bad in ["", "VCP 10 ERR", "VCP 12 C 50 100", "VCP 10 C 50", "VCP 10 C 50 0", "VCP 10 C 200 100", "Display not found"] {
            assert_eq!(answer(bad), None, "{bad}");
        }
        for max in [1, 7, 15, 100, 255, 1023, 65535, 4_000_000] {
            for p in 0..=100 {
                let s = steps(p, max);
                assert!(s >= 1 && s <= max && s * 100 >= LEAST * max, "{p} of {max}");
                if max >= 100 && p >= LEAST {
                    assert!(percent(s, max).abs_diff(p) <= 1, "{p} of {max}");
                }
            }
        }
    }
}
