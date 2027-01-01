// SPDX-License-Identifier: GPL-3.0-or-later
//! Cutting the stream into messages. Lengths are checked before memory is taken.
use bytes::{Buf, BufMut, Bytes, BytesMut};
use serde_json::{Value, json};
use std::io;
use tokio::io::{AsyncRead, AsyncReadExt};

pub const MAX_JSON: usize = 256 * 1024;
pub const MAX_JSON_STRANGER: usize = 4 * 1024;
pub const MAX_PIECE: usize = 64 * 1024;
const PIECE_HEAD: usize = 16 + 8;

pub type Id = [u8; 16];

#[derive(Debug, Clone, PartialEq)]
pub enum Frame {
    Msg(Value),
    Piece { id: Id, at: u64, data: Bytes },
}

fn bad(why: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, why)
}

impl Frame {
    pub fn t(&self) -> &str {
        match self {
            Frame::Msg(v) => v["t"].as_str().unwrap_or(""),
            _ => "",
        }
    }
    pub fn encode(&self, out: &mut BytesMut) -> io::Result<()> {
        match self {
            Frame::Msg(v) => {
                let b = serde_json::to_vec(v)?;
                if b.len() > MAX_JSON {
                    return Err(bad("message too long"));
                }
                out.put_u32(b.len() as u32 + 1);
                out.put_u8(1);
                out.put_slice(&b);
            }
            Frame::Piece { id, at, data } => {
                if data.is_empty() || data.len() > MAX_PIECE {
                    return Err(bad("bad piece"));
                }
                out.put_u32((1 + PIECE_HEAD + data.len()) as u32);
                out.put_u8(2);
                out.put_slice(id);
                out.put_u64(*at);
                out.put_slice(data);
            }
        }
        Ok(())
    }
    /// One whole message out of `buf`, or None if more bytes are needed.
    pub fn decode(buf: &mut BytesMut, max_json: usize, pieces: bool) -> io::Result<Option<Frame>> {
        if buf.len() < 5 {
            return Ok(None);
        }
        let len = u32::from_be_bytes([buf[0], buf[1], buf[2], buf[3]]) as usize;
        let ok = match buf[4] {
            1 => len > 1 && len - 1 <= max_json,
            2 => pieces && len > 1 + PIECE_HEAD && len <= 1 + PIECE_HEAD + MAX_PIECE,
            _ => false,
        };
        if !ok {
            return Err(bad("not a message of ours"));
        }
        if buf.len() < 4 + len {
            buf.reserve(4 + len - buf.len());
            return Ok(None);
        }
        let mut b = buf.split_to(4 + len).freeze();
        b.advance(4);
        if b.get_u8() == 1 {
            let v: Value = serde_json::from_slice(&b).map_err(|_| bad("broken message"))?;
            if !v["t"].is_string() {
                return Err(bad("message without a name"));
            }
            return Ok(Some(Frame::Msg(v)));
        }
        let mut id = [0; 16];
        b.copy_to_slice(&mut id);
        let at = b.get_u64();
        Ok(Some(Frame::Piece { id, at, data: b }))
    }
}

pub struct Reader<R> {
    pub io: R,
    pub buf: BytesMut,
    pub max_json: usize,
    pub pieces: bool,
}

impl<R: AsyncRead + Unpin> Reader<R> {
    pub fn stranger(io: R) -> Self {
        Reader { io, buf: BytesMut::new(), max_json: MAX_JSON_STRANGER, pieces: false }
    }
    /// Next message. `heard` is called whenever bytes arrive, also for half a message.
    pub async fn next(&mut self, mut heard: impl FnMut()) -> io::Result<Frame> {
        loop {
            if let Some(f) = Frame::decode(&mut self.buf, self.max_json, self.pieces)? {
                return Ok(f);
            }
            if self.io.read_buf(&mut self.buf).await? == 0 {
                return Err(io::ErrorKind::UnexpectedEof.into());
            }
            heard();
        }
    }
}

pub fn bye(why: &str) -> Value {
    json!({"t": "bye", "why": why})
}

pub fn parse_id(s: &str) -> Option<Id> {
    if s.len() != 32 || s.bytes().any(|c| !matches!(c, b'0'..=b'9' | b'a'..=b'f')) {
        return None;
    }
    let mut id = [0; 16];
    hex::decode_to_slice(s, &mut id).ok()?;
    Some(id)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn there_and_back_in_any_cut() {
        let a = Frame::Msg(json!({"t": "offer", "name": "Ä 漢字 🙂\n"}));
        let b = Frame::Piece { id: [7; 16], at: 1 << 40, data: Bytes::from(vec![5; MAX_PIECE]) };
        let mut all = BytesMut::new();
        a.encode(&mut all).unwrap();
        b.encode(&mut all).unwrap();
        for step in [1, 3, 4, 5, 1000, all.len()] {
            let (mut buf, mut got) = (BytesMut::new(), vec![]);
            for c in all.chunks(step) {
                buf.extend_from_slice(c);
                while let Some(f) = Frame::decode(&mut buf, MAX_JSON, true).unwrap() {
                    got.push(f)
                }
            }
            assert_eq!(got, [a.clone(), b.clone()]);
        }
    }

    #[test]
    fn nonsense_is_refused_before_memory_is_taken() {
        for head in [
            [0xff, 0xff, 0xff, 0xff, 1], // 4 GB message
            [0, 0, 0, 0, 1],
            [0, 0, 0, 1, 1],
            [0, 0, 0, 20, 2], // piece without data
            [0, 2, 0, 0, 2],  // piece too long
            [0, 0, 0, 9, 3],
            *b"GET /",
        ] {
            let mut b = BytesMut::from(&head[..]);
            assert!(Frame::decode(&mut b, MAX_JSON, true).is_err(), "{head:?}");
        }
        // a stranger gets 4 KiB and no pieces
        let mut b = BytesMut::from(&[0, 0, 0x20, 0, 1][..]);
        assert!(Frame::decode(&mut b, MAX_JSON_STRANGER, false).is_err());
        let mut b = BytesMut::from(&[0, 0, 0, 30, 2][..]);
        assert!(Frame::decode(&mut b, MAX_JSON_STRANGER, false).is_err());
        // very deep JSON must not blow the stack
        let deep = "[".repeat(100_000);
        let mut b = BytesMut::new();
        b.put_u32(deep.len() as u32 + 1);
        b.put_u8(1);
        b.put_slice(deep.as_bytes());
        assert!(Frame::decode(&mut b, MAX_JSON, true).is_err());
    }

    #[test]
    fn ids() {
        assert!(parse_id("00112233445566778899aabbccddeeff").is_some());
        for s in ["", "../../../../../../etc/passwd....", "00112233445566778899AABBCCDDEEFF", "0011"] {
            assert!(parse_id(s).is_none());
        }
    }
}
