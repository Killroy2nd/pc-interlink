// SPDX-License-Identifier: GPL-3.0-or-later
//! The line between a phone and a PC. The wire is described in docs/protocol.md.
pub mod code;
pub mod extras;
pub mod finder;
pub mod frame;
pub mod hub;
pub mod identity;
pub mod inbox;
pub mod names;
pub mod near;
pub mod outbox;
pub mod pace;
pub mod pairing;
pub mod bright;
pub mod programs;
pub mod remote;
pub mod session;
pub mod store;
pub mod tray;

/// Started by a window, which may end it again. A switch in the panel takes that right away.
pub static OURS: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Name and id of the app, from the one place where they stand.
pub fn app(key: &str) -> &'static str {
    include_str!("../../app.conf")
        .lines()
        .filter_map(|l| l.split_once('='))
        .find(|(k, _)| *k == key)
        .map(|(_, v)| v)
        .unwrap_or("")
}

pub fn now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}
