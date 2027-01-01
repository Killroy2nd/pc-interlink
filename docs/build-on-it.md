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

## From a launcher or a script

**Open a page.** The menu entry starts `python3 .../pc/window/app.py`. Add `--open` and one of `home`, `files`, `messages`, `remote`, `connection`, `settings` (the list `PAGES` in `pc/window/app.py`). A second start hands the wish to the window that is already open. It only shows a page; an open question, such as pairing, stays in front.

**Read the state.** While the window is open it keeps one small file up to date (`pc/window/suite.py`): `connect.json` in `~/.local/share/pc-suite/status`, or in the folder that `PCSUITE_STATUS` names. It is replaced as a whole, so it is never half written, and removed when the window closes.

```
{"app": "connect", "at": 1798803170, "line": "2 devices connected", "state": "ok", "progress": null, "open": "home"}
```

| Field | Meaning |
|---|---|
| `app` | always `connect` |
| `at` | Unix time of writing. Written when something changes, at most every five seconds; while busy, at least every two minutes |
| `line` | one sentence for people, in English. Never the name of a device, file or person |
| `state` | `ok`, `busy` (starting, or files on the way), `look` (somebody should have a look) |
| `progress` | 0 to 1 while files are on the way, else null |
| `open` | the page to show for it, for `--open` |

If the file is missing, the window is closed (or was killed: then the file is old, see `at`).

**Files and notices from your own programs:** the command `pcinterlink`. `install.sh` puts it into `~/.local/bin`, `install.sh --remove` takes it away. (The Flatpak has no such command.)

```
pcinterlink devices                 # 3f9a21c0  connected      Pocket
pcinterlink devices --json          # {"allowed": true, "devices": [{"id": "3f9a21c0", "name": "Pocket", "kind": "phone", "connected": true}]}
pcinterlink send Pocket report.pdf "photo 1.jpg"
pcinterlink notice 3f9a21c0 "Print is ready" "Page 1 of 1"
pcinterlink --as "My printer" send Pocket label.pdf
```

- A device is named by its name or, better in scripts, by its short id: names can change, and two devices can have the same.
- **It does nothing until you allow it:** Settings, "Let other programs of mine send files and notices", off at first. What was sent stands there, with the program that asked. `--as` says who asks; without it, it is the name of the program that started the command.
- **This switch is for order, it is no wall.** Every program that runs as your user can reach the local socket below, and your files. It does not protect you from harmful software.
- If the device is away, **a file waits** and goes by itself later, for as long as PC Interlink runs then. **A notice does not wait.** Notices only go to phones and tablets, cut to 80 and 400 characters, at most 6 a minute. On the phone they have a kind of their own in Android's notification settings, where they can be silenced.
- If the background program is not running, the command starts it. It ends again after ten quiet minutes, unless you chose that it stays when the window is closed.
- Done, or a file is waiting: exit code 0 and a sentence. Otherwise one sentence on the error output and

| Code | Meaning |
|---|---|
| 2 | wrong order, or a notice without a title |
| 3 | not allowed in the settings, or PC Interlink is switched off |
| 4 | nothing linked yet |
| 5 | no such device, more than one of that name, or a notice to something that is no phone |
| 6 | the device is not connected (notices only) |
| 7 | the background program is missing, does not start or is an older version |
| 8 | a file that is not there, may not be read, or is a folder |
| 9 | the phone did not show the notice: silenced there, too many, or an app older than 0.2.3 |

**Everything else** goes through the local socket of `pcinterlinkd`, `io.github.killroy2nd.PCInterlink.sock` in `$XDG_RUNTIME_DIR`, for example `{"do": "status"}` and a line break.

- `{"do": "switch", "on": false}` switches everything off: lines closed, no search, no port open, also after a restart of the program. `"on": true` undoes it. With `"stay": true` the program goes on when the window that started it is closed.
- `{"do": "watch", "brief": true}` answers with a short state, `{"on": …, "peers": [{"fp", "name", "state", "battery"}]}`, and sends it again as `{"ev": "brief", …}` whenever it changes. The button for GNOME lives on this.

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
