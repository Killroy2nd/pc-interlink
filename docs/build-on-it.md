# Building on it

You are welcome to take this further, under the same licence (GPL-3.0-or-later): a feature, a fork, or a program for another system. The author, Killroy2nd, builds it for Android and Linux and does not plan a Windows version; that one is free for somebody else to make.

Code written by an AI is fine here, as all of it was so far. Say so, and test it.

## Where things are

| | PC | Phone |
|---|---|---|
| Line, files, pairing | `pc/src` (Rust, program `pcinterlinkd`) | `phone/core` (plain Kotlin, no Android) |
| Screen | `pc/window` (Python, GTK 4) | `phone/app` (Kotlin, Compose) |

On the PC the window and `pcinterlinkd` are two programs. They talk over a local socket, one JSON object a line: orders in `order()` in `pc/src/main.rs`, and events back. So another window, or a command line tool, needs no Rust.

## Adding a feature

Example: the phone shows how warm the PC is.

1. **Name the message** and write it into the table in [protocol.md](protocol.md): `warmth` with `celsius`, from the PC. Keep to names, numbers and short texts. Never send a command to be run.
2. **Wish or permission?** If it shows something private, add a switch that is off at first. A wish goes into `want` in `hello`, a permission into `may` (`hello_for` in `pc/src/hub.rs`, `introduced` in `phone/core/.../Extras.kt`). The side that *gives* must check it, not the one that shows it.
3. **Send it** with `hub.say(device, message)`; both sides have it.
4. **Receive it** in `heard()` in `pc/src/extras.rs`, or on the phone in `Extras.kt` or as an event of the kind `msg` in `phone/app/.../App.kt`. Check every field and cut what is too long: the other side may be broken or hostile.
5. **Show it** in `pc/window/app.py` or `phone/app/.../Screens.kt`.
6. **Test it.** In `tests/hard.py` two real programs talk in a private network; copy a small test. Try it with nonsense, with the switch off, and with the line cut in the middle.
7. Run `python3 tests/kinds.py`. It fails if the message or one of its fields is missing in protocol.md.

An older program on the other side ignores the new message. So never wait for an answer without a time limit.

## Writing another program that speaks it

For Windows, macOS, another desktop, a tablet. [protocol.md](protocol.md) is meant to be enough; where it is not, the Kotlin in `phone/core` is the shorter of the two to read (and a bug report is welcome).

**On Windows**, two shorter ways than starting from nothing: `phone/core` is plain Kotlin and already runs on a PC in the tests (`phone/tool`), so it can carry a JVM program. Or the Rust in `pc/src`: what ties it to Linux is mostly the local socket, file calls through `rustix`, and `remote.rs`, which needs the Windows ways for power, media and pointer. Nobody has tried either yet.

An order that works from scratch:

1. Make a P-256 key and a self-signed certificate once; keep the key where only its user can read it. Your fingerprint is the SHA-256 of the certificate.
2. TLS 1.3 with certificates on both sides. Switch off the usual check of names and issuers, and **put the check of the fingerprint in its place**. Without that, everything else is worth nothing. Use a well-known library.
3. The frames, with their limits checked *before* memory is taken.
4. Pairing as the guest, from a pasted code. Check your words against `protocol/words.check`.
5. `hello`, `welcome`, `ping`, `pong`, `bye`. Now the other side shows you as connected. The smaller fingerprint decides; try both cases.
6. Receive files, then send them. Then whatever else you like: all the other messages can be left out.

**Testing against this one.** `tests/net.py` starts each device as its own program in a private network. Your program can take a place in it if it understands the arguments in `Device.start()` and the orders `status`, `invite`, `join`, `answer`, `send` and `say` on its socket; `phone/tool` is an example of such a thin wrapper. Then the hard tests (cut lines, sleeping devices, full disks) work for yours too.

**Please use a name and app id of your own**, so that people know whose program they have. You may say that it works with PC Interlink.
