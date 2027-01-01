# The protocol, version 1

How two devices running PC Interlink talk. Written from the code in `pc/src` and `phone/core`; `tests/kinds.py` fails if the kinds of messages or their fields here and in the code differ. It is this project's own protocol and not compatible with that of KDE Connect.

Both ends are equal: either may call, either may send files. "PC" and "phone" below only matter for the remote, notifications and battery.

## Encryption

- TCP, by default port 47110. If that is taken the PC tries the next nine, then any free one. The real port travels in the code, in `hello` and by mDNS.
- **TLS 1.3 only**, directly after connecting, with the application protocol (ALPN) `pcinterlink/1`. The caller is the TLS client.
- Libraries: on the PC [rustls](https://github.com/rustls/rustls) with aws-lc-rs as its cryptography and its default TLS 1.3 cipher suites; on the phone Android's own TLS. This project has no cipher or handshake of its own.
- Each device makes one key (ECDSA on P-256) and one self-signed certificate at its first start. On the phone the key is made in Android's key store, on the PC it is a file only its user can read. **Both** sides show their certificate on every connection. There are no session tickets: every start is a full handshake.
- A device *is* the SHA-256 of its certificate (DER), its **fingerprint**. Names, dates and issuers in the certificate mean nothing.
- The caller knows which fingerprint it expects and ends the handshake at any other. The called side lets any certificate through the handshake, TLS proves that the caller holds its key, and then the fingerprint decides: a paired device goes on, anybody else may only pair.

## Messages on the wire

`length (4 bytes, big endian) | kind (1 byte) | body`. The length counts the kind byte and the body.

- Kind byte 1: one JSON object in UTF-8. Its field `t` is the name of the message.
- Kind byte 2: a piece of a file: `id (16 bytes) | position (8 bytes, big endian) | 1 to 65536 bytes of data`.
- Any other kind byte, a length beyond the limits, broken JSON or a missing `t` ends the connection.

## Limits

| What | Limit |
|---|---|
| JSON of one message | 256 KiB; 4 KiB until the first `hello` of a paired device has been accepted, and during pairing |
| Time for a stranger to finish TLS, and then to say something | 10 s each |
| Strangers at the same time (PC) | 64, at most 16 from one address; a new one pushes out an older one |
| Start of a line (`hello`, `welcome`) | 8 s |
| Files arriving at once | 4, more get `fail` with `busy`; 200 begun ones per device |
| Size of a file | 4 TiB |
| Pieces sent ahead of the last `ack` | 2 MiB |
| Copied text | 100 000 bytes |
| Notification | id 200, app 80, title 300, text 4000 bytes; the newest 60 are kept in memory |
| Name of a device / of a file | 80 / 200 bytes, without control characters and marks that turn or hide text |
| One `type` | 2000 characters |
| One `move` or `scroll` | ±4000 each way |

What is too long is cut or ignored, except where the table says that the connection ends. A receiver must check everything itself.

## Pairing

The side that shows the code is the host, the one that scans it the guest. The code:

```
pcinterlink://pair?v=1&f=<fingerprint>&s=<secret>&a=<addresses, comma between>&p=<port>&n=<name, percent-encoded>
```

Fingerprint (32 bytes) and secret (16 random bytes) are base64url without padding. The secret is good for one pairing and ten minutes, and gone after five wrong tries. Hex is used inside the messages.

| Step | Message | Fields | Meaning |
|---|---|---|---|
| 1, guest | `pair_start` | `secret`, `near`, `v`, `name`, `kind`, `pic`, `port` | after checking the host's fingerprint against the code; the rest as in `hello`. Either `secret` or `near`: true, see [Two PCs](#two-pcs) |
| 2, host | `pair_commit` | `c`, `name`, `kind` | the host has made 32 random bytes B; c = SHA-256("pcinterlink commit" ‖ B). `name` and `kind` only with `near` |
| 3, guest | `pair_nonce` | `n` | 32 random bytes A |
| 4, host | `pair_reveal` | `n` | B; the guest checks it against c and stops if it is wrong |
| 5, both | `pair_ok` | | a person said that the words are the same |
| 6, host | `pair_done` | | both said yes and the host has stored the guest; now the guest stores the host |
| any, both | `pair_no` | `why` | over: `wrong_code`, `no_code`, `refused`, `too_late`, `silent`, `busy`, `bad`, `lost`, `not_open` |

After step 4 both show three words. They are the first three bytes of

SHA-256("pcinterlink words" ‖ host fingerprint ‖ guest fingerprint ‖ B ‖ A)

each byte picking a line (from 0) of `protocol/words.txt`. Each step has 10 seconds, the people 180.

Because B is fixed before A is known, somebody in between cannot search for fitting words; one blind try succeeds once in 16 777 216. This is the known "commit, then compare" method, as in Bluetooth's numeric comparison. It matters most when the code came through a web page; scanned straight from the screen, the fingerprint in it already settles who the host is. Nobody from outside has reviewed this yet.

The connection ends after pairing. The normal line is a new one. A known device that calls may see the host's `hello` before `pair_commit`; it skips it.

### Two PCs

Between two PCs (or a PC and a Steam Deck) nobody has a camera. Both open the page for it, and only while it is open

- the device announces the mDNS service `_pcinterlink-new._tcp` with `v=1`, `f` (its fingerprint, base64url), `n` (its name) and `k` (`pc` or `deck`), and lists others that do;
- it takes a `pair_start` with `near`: true instead of a `secret`. Otherwise the answer is `pair_no` with `not_open`. The page closes by itself after ten minutes, and with its window.

The steps are those above, with the same values. Instead of three words both show the same 24 bits as a number: the first three bytes of that SHA-256, big endian, as eight decimal digits with zeros in front, in two groups of four. So a blind try has the same single chance in 16 777 216.

**Here the number is all there is.** Names and fingerprints in mDNS can be made up by anybody in the network, and there is no secret. That is why both people must compare and say yes, and why a PC asks nobody while the page is closed.

If mDNS does not get through, the address can be typed. The page shows it as eight signs of `0123456789ABCDEFGHJKMNPQRSTVWXYZ` (five bits each, highest first): the IPv4 address (32 bits), the port minus 47110 (4 bits, 0 to 9), and a check against slips (4 bits). With the bytes of the address d0 to d3, the check is the sum over i of (di mod 16)·(2i+1) + (di div 16)·(2i+3), plus 7 times the port's digit, modulo 16. Small letters, spaces and dashes do not matter; O is read as 0, I and L as 1. A plain `address:port` works too. The caller then does not know the fingerprint beforehand and takes the certificate that answers; the number, made from both fingerprints, settles whether it is the right one. This is the only case in which a caller does so.

## Start and end of a line

1. Both send `hello`; the called side does so as soon as it sees a fingerprint it knows.
2. Both sides may have called at the same moment. The device with the **smaller fingerprint** decides: it takes the newest connection, ends the older one with `bye` `replaced`, and sends `welcome`. The other side uses a connection only after `welcome`.
3. When nothing was heard for 20 seconds (5 while the PC's window is open) a side sends `ping`. Without any sign of life in 8 seconds the line is dead. If somebody presses something, the answer must come in 3.

| Message | Fields | Meaning |
|---|---|---|
| `hello` | `v`, `name`, `kind`, `pic`, `port`, `keep`, `want`, `may`, `app` | who I am and what I wish; `v`: the highest version I speak, see [Versions](#versions-and-older-programs); sent again whenever something in it changes. `kind`: `pc`, `phone`, `deck`. `pic`: the picture chosen for it. `keep`: as the message `keep`, or null. `want`: `{notes, texts}`, true if notifications or text messages are wanted. `may`: from a PC, `{control, power}`, what the other side is allowed; only for showing it |
| `welcome` | | this is the connection that counts |
| `ping`, `pong` | `n` | the answer carries the same `n` |
| `bye` | `why` | the last message. `off`: switched off by a person, do not call back; `not_paired`: do not call back, pair again; `replaced`; `bad` |

## Files

| Message | Fields | From | Meaning |
|---|---|---|---|
| `offer` | `id`, `name`, `size`, `app` | sender | id: 32 small hex digits, the same over all attempts. `app`: true if it is a newer copy of the phone's own app, see [Newer versions](#newer-versions) |
| `accept` | `id`, `from` | receiver | send from this position; more than 0 after a break |
| `ack` | `id`, `at` | receiver | written up to here; sent when nothing more waits to be written, at the latest every 512 KiB |
| `end` | `id`, `sha` | sender | SHA-256 of the whole file, hex |
| `done` | `id`, `name`, `where` | receiver | its final name and folder, for people to read |
| `fail` | `id`, `why` | receiver | `space`, `folder`, `denied`, `checksum`, `cancelled`, `busy` (try again in a moment), `bad` |
| `cancel` | `id` | sender | forget it, also what has arrived |

- Pieces come in order, without gaps, from the position in `accept`. A piece at the wrong place or beyond the window is `bad`.
- `offer` and `end` must go through the same queue as the pieces. All other messages may overtake pieces, and should: this is how they stay quick beside a big file.
- After a break the sender offers the same id again. The receiver keeps its part for 14 days and says where to go on. A file that had already arrived is answered with `done` at once and not stored twice.
- If the file has changed meanwhile, the sender sends `cancel` and offers it under a new id.
- The receiver alone decides name and folder. `name` is a wish; no folder in it is followed, nothing is overwritten (`name (2).ext`).
- Recommended: watch how long an `ack` takes and keep only as much on the way as the line needs (here the aim is 12 ms).

## Newer versions

`app` in `hello` is, from a phone, `{version, own}`: its version, and whether it can renew itself (false in a copy from a store). From a PC it is `{version, phone}`: its own version, and that of the phone app it can hand on, or null. It names one only to a phone with `own` that has 0.2.4 or newer and less than that: the phone apps before 0.2.4 close when a file marked `app` arrives, and again each time it is offered. They get the app as a usual file, without `app`. Versions are three numbers, `1.2.3`.

| Message | Fields | From | Meaning |
|---|---|---|---|
| `app_get` | | phone | a person there pressed "Update": send the phone app you have. It comes as a file whose `offer` has `app` |
| `app_state` | `version`, `state` | phone | what became of it. `ready`: checked, the person is asked; `older`, `other` (another app), `key` (signed with another key), `broken` |

- The phone keeps such a file apart from all others and checks the app's id, that its version is higher, and that its signature is its own, before it asks Android. Android checks the signature again and asks the person. A phone that does not know `app` stores it like any file.
- There is no message by which a phone could make a PC renew itself.

## Small messages

| Message | Fields | From | Meaning |
|---|---|---|---|
| `rename` | `name`, `pic` | both | you were given this name here. The renamed device takes it and answers with a new `hello` |
| `keep` | `mode`, `at`, `left` | both | how long to stay connected: `home`, `hour`, `always`. `at`: Unix time of the choice, the newer one counts. `left`: seconds left of the hour |
| `battery` | `pct`, `charging` | phone | 0 to 100 |
| `ring` | `on` | both | where are you? |
| `clip` | `text` | both | copied text, sent when a person presses the button |
| `note` | `id`, `app`, `title`, `text`, `answer`, `old` | phone | a notification, new or changed; only to a device whose `want` has `notes`. Sent again after every break, because the PC forgets them with the line. `answer`: it can be answered; `old`: show it, but do not make it pop up (again) |
| `note_gone` | `id` | phone | it is gone there, or may not be shown any more |
| `note_answer` | `id`, `text` | PC | answer it |
| `note_close` | `id` | PC | remove it on the phone |
| `notice` | `id`, `title`, `text` | PC | show this: words of a program on the PC. Cut to 80 and 400 characters, at most 6 a minute |
| `notice_done` | `id`, `state` | phone | `shown`, `off` (silenced on the phone) or `many` (more than 6 in a minute, not shown) |

## Text messages

Off until somebody turns them on twice: on the phone (only then does Android ask for the permission) and on the PC for this device (`want.texts`). The phone checks both at every message. The PC names a conversation, never a number, so it cannot write to strangers; the phone sends at most 20 texts in ten minutes and takes each `ref` once. The PC program keeps what it was sent in memory only, for its window, and writes nothing of it into a file.

| Message | Fields | From | Meaning |
|---|---|---|---|
| `texts` | `state`, `list` | phone | the newest 50 conversations, after every change. `state`: `ready`, `off` (turned off on the phone), `denied` (Android's permission is missing), `trouble`; `list` only with `ready`, newest first: `{id, who, at, last, me, new, answer}`. `who`: the number, or the name from the contacts if the phone's user allowed that; `me`: the last one was written here; `answer`: false for senders nobody can answer and for groups |
| `texts_open` | `id`, `before` | PC | show me this conversation; `before` (seconds) for older ones, or null |
| `talk` | `id`, `list`, `more`, `before` | phone | up to 50 texts, oldest first: `{id, at, me, text, state}`, `state`: empty, `sending`, `failed`. `more`: there are older ones; `before`: as asked |
| `text_send` | `ref`, `id`, `text` | PC | answer in this conversation, 1500 characters at most. `ref`: made up by the PC, for the answers |
| `text_sent` | `ref`, `state`, `why` | phone | `state`: `sending`, `sent`, `failed`. `why`: `off`, `long`, `many`, `nobody` (cannot be answered), `signal`, `phone` |

## Remote

The PC has two switches for each device, `control` and `power`, both off at first, and checks them at every message. A phone can only name one of the things below, never a command.

| Message | Fields | From | Meaning |
|---|---|---|---|
| `power` | `do` | phone | `lock` works at once; `sleep`, `restart`, `off` after five seconds counted by the PC. Dropped if the line breaks meanwhile. Needs `power` |
| `power_undo` | | phone | only from the device that asked |
| `power_is` | `do`, `state`, `why`, `left` | PC | `state`: `counting`, `done`, `undone`, `failed`. `why`: `off_here`, `forbidden`, `busy`, `cannot`, `failed`; with `undone`: `undone` or `line` |
| `light` | `set`, `do` | phone | how bright the screen is: `set` 5 to 100 (a whole number; the PC never goes below 5), or `do`: `dim` (to 10, the PC remembers what it was) or `back`. Without either: only tell me. Falls under "may control this PC". A newer one replaces one that still waits; at most two changes a second |
| `light_is` | `state`, `pct`, `night`, `why` | PC | the answer, and for ten minutes every change made here. `state`: `ready` or `missing`; `pct` read back from the screen, null if missing; `night`: what the button would do, `dim`, `back` or empty. `why`: `no_monitor` (none answers), `no_tool` (`ddcutil` is not installed), `no_access` (this user may not reach the monitor), `failed` |
| `media_look` | `on` | phone | tell me what plays; ends by itself 45 s after the last one |
| `media` | `do`, `id`, `vol` | phone | `do`: `toggle`, `play`, `pause`, `next`, `prev`; or `vol` 0 to 100. `id` from `media_is`; without it the player that plays |
| `media_is` | `players`, `vol`, `vol_of` | PC | when something changed. `players`: list of `{id, app, state, title, artist, next, prev}`; `vol` may be null; `vol_of`: `pc` or `player` |
| `move` | `x`, `y` | phone | steps of the pointer, added up if they come too fast |
| `scroll` | `x`, `y`, `end` | phone | `end`: the fingers left the pad |
| `click` | `b` | phone | `left`, `right`, `middle`; without it: left |
| `press` | `b`, `on` | phone | hold (true) or let go; `b` as above. Let go by itself if the phone vanishes |
| `type` | `text` | phone | `\b` is one step back, `\n` Enter |
| `key` | `k`, `with` | phone | `k`: `Esc Tab Enter Back Del Space Left Right Up Down Home End PageUp PageDown F1`–`F12 Shift Ctrl Alt Super` or one letter; `with`: list of `Ctrl`, `Alt`, `Shift`, `Super` |
| `remote_is` | `state` | PC | `off` (not allowed), or where the desktop's own question stands: `asking`, `ready`, `denied`, `late`, `missing` |

## Finding each other

Last known addresses first. Then mDNS, service `_pcinterlink._tcp`; the instance name is the first 8 bytes, as 16 hex digits, of SHA-256("pcinterlink tag" ‖ fingerprint), with the text entry `v=1`. Only devices that already know the fingerprint can tell whose it is. An address found this way is only a hint: the fingerprint is checked as always. (A second service exists only while a page is open, see [Two PCs](#two-pcs).) A PC that notices that it slept asks on every line at once whether it still lives, and calls again where there is none. After a break the first new try comes after about a second, then less and less often, at most a minute apart.

## Versions, and older programs

This is the first version and there has been no second one yet, so the rules below are what the code does today, not experience.

- **Small additions need no new version.** A message whose `t` a program does not know, and a field it does not know, are ignored; the line stays. A missing field counts as empty, false or "not given". So an older program simply does not do what is new, and a newer one must not wait for an answer to something new.
- To find out whether the other side can do something, add a field to `want` or `may` in `hello`. Older programs do not send it.
- **`v` in `hello` is the highest version a program speaks**, today 1, and it speaks all lower ones too. Both sides use the smaller of the two numbers. An unknown higher number is no reason to refuse, warn or end the line: the newer program keeps to what the older one knows. A missing number, zero or anything that is not a whole number counts as 1. Until the other side's `hello` is there, version 1 applies. In the code: `agreed` in `pc/src/extras.rs` and `phone/core/src/main/kotlin/Extras.kt`.
- `v` in `pair_start` has the same meaning and never stops a pairing; what counts is the `hello` that follows.
- A higher `v` is for additions that both sides must know about at once. So far there has been no need for one.
- **A change that older programs would misread** needs a new ALPN name, such as `pcinterlink/2`. A caller that offers only a name the other side does not have is refused in the handshake. To serve both for a while, offer both names and use the one that was agreed. (A caller that offers no name at all is let in and treated as version 1.)
- The `v` in a pairing code, and in the mDNS entry, is something else: the number of that format. A pairing code with another one than 1 is not accepted, because its secret could not be read safely (a higher one is worth the sentence that a newer program is needed, from 0.2.2 on); the mDNS entry's is not looked at.

## Values to check another program against

With host fingerprint 32 × `01`, guest fingerprint 32 × `02`, B = 32 × `03`, A = 32 × `04`, the words are those in `protocol/words.check` and the number the one in `protocol/number.check`. The address 10.9.0.1 with port 47110 is `184G 008C`.
