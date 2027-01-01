// SPDX-License-Identifier: GPL-3.0-or-later
//! How much of a file may be under way. A file could fill every queue between the two
//! devices, and the touchpad would wait behind it. So we watch how long a piece takes until
//! it is confirmed: if that grows, queues are filling, and we send less.
use std::collections::VecDeque;
use std::time::{Duration, Instant};

const LEAST: f64 = 48.0 * 1024.0;
/// this much waiting is accepted, so that the line is never idle
const TARGET: f64 = 0.012;
const MEMORY: Duration = Duration::from_secs(8);

pub struct Pace {
    max: f64,
    window: f64,
    /// (end of the piece, when it was handed over)
    sent: VecDeque<(u64, Instant)>,
    /// shortest times seen in the last two spans: what the way costs without any queue
    best: [f64; 2],
    span: Instant,
    cut: Instant,
    searching: bool,
}

impl Pace {
    pub fn new(max: u64) -> Pace {
        let now = Instant::now();
        Pace { max: max as f64, window: 128.0 * 1024.0, sent: VecDeque::new(), best: [f64::MAX; 2], span: now, cut: now, searching: true }
    }
    pub fn window(&self) -> u64 {
        self.window as u64
    }
    /// Small pieces on a slow line: nothing overtakes a piece that has begun.
    pub fn piece(&self) -> u64 {
        if self.window < 512.0 * 1024.0 { 16 * 1024 } else { 64 * 1024 }
    }
    pub fn sent(&mut self, end: u64) {
        self.sent.push_back((end, Instant::now()));
    }
    pub fn confirmed(&mut self, at: u64) {
        let (mut last, mut n) = (None, 0);
        while let Some((end, t)) = self.sent.front().copied().filter(|s| s.0 <= at) {
            self.sent.pop_front();
            (last, n) = (Some((end, t)), n + 1);
        }
        let Some((_, t)) = last else { return };
        let now = Instant::now();
        let took = (now - t).as_secs_f64();
        if now - self.span > MEMORY {
            self.best = [f64::MAX, self.best[0]];
            self.span = now;
        }
        self.best[0] = self.best[0].min(took);
        let best = self.best[0].min(self.best[1]);
        let waiting = took - best;
        let piece = self.piece() as f64;
        if waiting > TARGET {
            self.searching = false;
            // once per round: the effect must be seen first
            if (now - self.cut).as_secs_f64() > took {
                self.cut = now;
                self.window *= ((best + TARGET) / took).clamp(0.5, 0.95);
            }
        } else if self.searching {
            self.window += n as f64 * piece;
        } else {
            self.window += n as f64 * piece * (1.0 - waiting / TARGET) * (2.0 * piece / self.window).min(1.0);
        }
        self.window = self.window.clamp(LEAST, self.max);
    }
}
