// SPDX-License-Identifier: GPL-3.0-or-later
//! A file name from the other side is only a wish. Here it becomes harmless.
use std::path::{Path, PathBuf};

const MAX: usize = 200; // bytes; leaves room for " (999)" below the usual limit of 255

/// Cuts at a character border so that at most `max` bytes stay.
pub fn cut(s: &str, max: usize) -> &str {
    let mut n = s.len().min(max);
    while !s.is_char_boundary(n) {
        n -= 1
    }
    &s[..n]
}

fn hidden_meaning(c: char) -> bool {
    // control characters, and marks that turn or hide text ("photo<turn>gpj.exe")
    c.is_control()
        || matches!(c, '\u{200b}'..='\u{200f}' | '\u{2028}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}' | '\u{fff9}'..='\u{fffb}')
}

pub fn clean(wish: &str) -> String {
    let s: String = wish
        .chars()
        .map(|c| if matches!(c, '/' | '\\' | ':' | '*' | '?' | '"' | '<' | '>' | '|') { '_' } else { c })
        .filter(|c| !hidden_meaning(*c))
        .collect();
    let s = s.trim_matches(|c: char| c == '.' || c.is_whitespace());
    if s.is_empty() {
        return "file".into();
    }
    if s.len() <= MAX {
        return s.into();
    }
    let (stem, ext) = split(s);
    let ext = if ext.len() > 20 { "" } else { ext };
    format!("{}{}", cut(stem, MAX - ext.len()).trim_end(), ext)
}

/// "a.tar.gz" -> ("a.tar", ".gz")
fn split(name: &str) -> (&str, &str) {
    match name.rfind('.') {
        Some(i) if i > 0 => name.split_at(i),
        _ => (name, ""),
    }
}

/// name.ext, name (2).ext, name (3).ext, ...
pub fn nth(name: &str, n: u32) -> String {
    if n < 2 {
        return name.into();
    }
    let (stem, ext) = split(name);
    format!("{stem} ({n}){ext}")
}

pub fn first_free(dir: &Path, name: &str) -> PathBuf {
    (1..).map(|n| dir.join(nth(name, n))).find(|p| p.symlink_metadata().is_err()).unwrap()
}

/// A name people give to a device.
pub fn device(wish: &str, or: &str) -> String {
    let s: String = wish.chars().filter(|c| !hidden_meaning(*c)).collect();
    let s = cut(s.trim(), 80).trim_end();
    if s.is_empty() { or.into() } else { s.into() }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn harmless() {
        for (a, b) in [
            ("photo.jpg", "photo.jpg"),
            ("Ä ö 漢字 🙂.txt", "Ä ö 漢字 🙂.txt"),
            ("../../.ssh/authorized_keys", "_.._.ssh_authorized_keys"),
            ("/etc/passwd", "_etc_passwd"),
            ("..\\..\\x.dll", "_.._x.dll"),
            (".bashrc", "bashrc"),
            ("...", "file"),
            ("", "file"),
            ("  ", "file"),
            ("a\0b\nc\x1b[31m.txt", "abc[31m.txt"),
            ("photo\u{202e}gpj.exe", "photogpj.exe"),
            ("C:\\x?*.txt", "C__x__.txt"),
            ("name. ", "name"),
            ("-rf", "-rf"),
        ] {
            assert_eq!(clean(a), b, "{a:?}");
        }
    }

    #[test]
    fn long_names_keep_their_ending() {
        for s in ["x".repeat(5000) + ".jpeg", "漢".repeat(300) + ".jpeg", "🙂".repeat(99) + ".jpeg"] {
            let c = clean(&s);
            assert!(c.len() <= MAX && c.ends_with(".jpeg"), "{c}");
        }
        assert!(clean(&("a.".to_string() + &"b".repeat(4000))).len() <= MAX);
        assert!(clean(&".".repeat(4000)) == "file");
    }

    #[test]
    fn always_one_part_inside_the_folder() {
        // whatever comes in: one plain name, never a path
        let parts = ["..", "/", "\\", ".", "\0", "a", "\u{202e}", " ", "~", "漢", "%2f"];
        for i in 0..parts.len().pow(4) {
            let (mut n, mut s) = (i, String::new());
            for _ in 0..4 {
                s += parts[n % parts.len()];
                n /= parts.len();
            }
            let c = clean(&s);
            let p = Path::new("/base").join(&c);
            assert_eq!(p.parent(), Some(Path::new("/base")), "{s:?} {c:?}");
            assert!(!c.starts_with('.') && !c.contains('/') && !c.is_empty());
        }
    }

    #[test]
    fn counting() {
        assert_eq!(nth("a.tar.gz", 2), "a.tar (2).gz");
        assert_eq!(nth("README", 3), "README (3)");
    }
}
