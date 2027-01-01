# PC Interlink

Phone and PC, joined: files, notifications and a remote between an Android phone and a Linux PC, over your own Wi-Fi.
No account, no server, no advertising, no counting.

**State: an early version. It has not yet been tried on a real phone.** What is here passes its tests, which run the real PC program, the real phone code and a pretend Android and desktop. There are no finished downloads yet; you build it yourself.

| | |
|---|---|
| ![PC window, Home](pictures/pc-home.png) | ![PC window, Files](pictures/pc-files.png) |
| ![PC window, Messages](pictures/pc-messages.png) | ![PC window, Connection](pictures/pc-connection.png) |

<p><img src="pictures/phone-connection.png" width="200" alt="Phone, Connection"> <img src="pictures/phone-media.png" width="200" alt="Phone, Media"> <img src="pictures/phone-touchpad.png" width="200" alt="Phone, Touchpad"> <img src="pictures/phone-power.png" width="200" alt="Phone, Power"></p>

The devices and files in the pictures are invented.

## Why it exists

To have more choice among the programs that link a phone and a PC, with files, connection and remote laid out the way its author, Killroy2nd, wanted them. It is open so that others can build on it: another client, another system, another look. How to do that stands in [docs/build-on-it.md](docs/build-on-it.md), and the way the two ends talk in [docs/protocol.md](docs/protocol.md).

## What it does

- **Files both ways.** One folder per device, a list of what went where, open it or show it in its folder. If the other side is away, files wait and go later; after a break they go on where they stopped.
- **A connection you decide about:** until you leave home, for one hour, or always. One Reconnect button, and a plain reason when something is wrong.
- **Notifications** of the phone on the PC, app by app, with an answer where the app offers one.
- **Remote:** touchpad, keyboard, play, pause, next and volume, and lock, sleep, restart or turn off the PC with five seconds to undo.
- Battery level, ring the other device, send copied text, your own names for your devices.

Notifications, remote and power are off until you switch them on.

## Build and install

You need a Linux PC with a desktop, and for the phone app Android 10 or newer.

```
git clone <address of this repository> pc-interlink
cd pc-interlink
```

### 1. The phone app

Needed: a JDK 21 (`JAVA_HOME`, or `javac` in the path) and the Android SDK with `ANDROID_HOME` pointing to it. With Google's [command line tools](https://developer.android.com/studio#command-line-tools-only), which ask you to accept Google's licence:

```
sdkmanager "platforms;android-37.2" "build-tools;37.0.0"
```

Gradle comes by itself through the wrapper, checked against its checksum.

```
dev/apk.sh           # builds into out/new
dev/apk.sh --swap    # moves the finished files to out/
```

This gives `out/PC-Interlink-debug.apk`, signed with the debug key of your own PC. (`PC-Interlink-small.apk` is the same app, made smaller; it is the less tested one.) Keep that key (usually `~/.android/debug.keystore`): an app signed with another key cannot be installed over this one.

### 2. The PC app

Needed: Rust 1.89 or newer (tested with 1.101) and a C compiler; Python 3, PyGObject, GTK 4 and libadwaita. On Fedora: `gcc python3-gobject gtk4 libadwaita`; on Debian and Ubuntu: `gcc python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`.

```
dev/menu.sh          # builds, puts the finished app into out/app and an entry into your app menu
```

Keep the folder where it is, the menu entry points into it. `dev/menu.sh --remove` takes the entry away again. Nothing is installed system-wide and nothing starts by itself. To run it without the menu entry: `cargo build --manifest-path pc/Cargo.toml`, then `python3 pc/window/app.py`.

Useful, if present: `wpctl` (WirePlumber) for the volume. Pointer and keys need a desktop with the "Remote Desktop" portal, such as GNOME or KDE Plasma.

### 3. Join them

Open PC Interlink on the PC and follow it. If you did step 1 first, it offers the app to your phone as a QR code. You can also copy the APK over by cable. Android warns about apps from outside a store; for notifications it may also want *App info → three dots → Allow restricted settings*.

If your PC has a firewall, it must let in TCP port 47110 from your home network, and UDP port 5353 (mDNS) for finding each other. Handing over the app by QR code uses a random TCP port while that page is open.

## What the phone app asks for, and why

| Permission | Why | When |
|---|---|---|
| Network, network state, multicast | the line to the PC, noticing the Wi-Fi, finding the PC in it | given at installation |
| Foreground service, wake lock | keeping the line while the screen is off | given at installation |
| No battery saving for this app | otherwise Android cuts the line in sleep | asked, you can say no |
| Showing notifications | files that arrived, ringing | asked |
| Camera | reading the QR code on the PC's screen | asked when you scan; the phone's own camera app works too |
| Reading notifications | showing them on the PC | only if you switch it on, in Android's settings |

No location, no contacts, no access to all your files.

## What goes over the network

Only connections between your own devices, in your own network. Nothing goes to the makers of this app or to anyone else.

- **Between phone and PC:** one TCP connection, TLS 1.3 only. Inside it: names of the devices, battery level, the files you send, and, if switched on, notifications and remote orders.
- **To find each other:** mDNS, readable by everybody in the same network. It carries a tag made from the device's certificate, its address and port; no names.
- **Handing over the app:** while its page is open, the PC offers the APK at a secret address over plain HTTP, because phones refuse self-made certificates. In a network you do not trust, use a cable instead.

What stays on the PC: your devices and their last addresses, settings, the names of files sent and received, and the PC's own key, in `~/.local/share/io.github.killroy2nd.PCInterlink` and `~/.config/io.github.killroy2nd.PCInterlink`. Notifications and copied text are not stored by this app; your desktop may keep notifications in its own list. One line about the state ("2 devices connected", never a name) goes into `~/.local/share/pc-suite/status/connect.json` while the window is open, for a launcher or panel that wants to show it.

## How pairing and encryption work

Every device makes its own key and certificate (P-256). A device *is* the SHA-256 fingerprint of that certificate.

1. The PC shows a QR code with its fingerprint, its addresses and a secret that is good for one pairing and ten minutes.
2. The phone connects, checks the fingerprint and shows the secret.
3. Both show three words, worked out from both fingerprints and two random numbers that were fixed before they were shown. If the words are the same, nobody sits in between. You say yes on both sides.

After that both sides check each other's certificate on every connection, and strangers are turned away. The TLS comes from rustls with aws-lc on the PC and from Android itself on the phone; there is no home-made cipher. The order of steps for the three words is the known "commit, then compare" method, put together here from SHA-256. **Nobody from outside has reviewed it yet.** Every message is written down in [docs/protocol.md](docs/protocol.md).

The PC checks the switches for remote and power itself. A phone can only name one of a fixed list of things; there is no way to send a command.

## Known limits

- Not yet tried on a real phone. Untested there: Android's key store, its TLS, its network search, and how well the line survives its sleep.
- On the PC only tested with a pretend desktop: the real question for remote control, real players, real turning off.
- No text messages on the PC yet (they are being worked on), no clipboard that follows by itself, no connection from outside your home.
- Android hides some notifications, such as one-time codes, from apps like this one.
- Some phone makers stop background apps whatever the settings say.
- The PC program is built and tested on x86-64 only. No Flatpak yet, not on F-Droid, no Windows version.

## And KDE Connect?

[KDE Connect](https://kdeconnect.kde.org/) is the well-known program for this, and for most people the one to try first: it has been used for years, does more and runs on more systems. **PC Interlink is not connected to KDE and shares no code with it**, nor with GSConnect: no code, pictures or texts. The two do not talk to each other, each needs its own app on both sides. (The names of both appear once in the source, in a filter that leaves media players mirrored by them out of the list.)

What KDE Connect's public pages say, read on 1 January 2027, beside what is here:

| | KDE Connect | PC Interlink |
|---|---|---|
| Systems | Linux, Android, Windows, macOS, iOS, SailfishOS [1] | Linux and Android |
| Where to get it | distributions, Google Play, F-Droid and other stores [1] | build it yourself |
| Files, notifications with answers, media, touchpad and keyboard, ring, battery | yes [2] [3] | yes |
| Text messages on the PC | yes, SMS and MMS [2] | not yet |
| Shared clipboard | yes, with steps of its own for automatic syncing on Android 10 and newer [3] | only by pressing a button |
| Browsing the phone's files, presentation remote, Bluetooth, use over a VPN | yes [2] [3] | no |
| Commands on the PC | yes, your own ones, also to shut down or lock [2] [4] | no; lock, sleep, restart and turn off are built in |
| Pairing | find each other in the network, ask, accept [3] | scan a QR code, compare three words |
| Encryption | TLS [2] | TLS 1.3 |
| Licence | GPL 2 and GPL 3 [2] | GPL-3.0-or-later |

Nobody has measured the two against each other, so there is no claim here that one is faster or more reliable.

[1] [Download page](https://kdeconnect.kde.org/download.html) · [2] [its README](https://invent.kde.org/network/kdeconnect-kde/-/blob/master/README.md) · [3] [KDE UserBase](https://userbase.kde.org/KDEConnect) · [4] [Home page](https://kdeconnect.kde.org/). KDE is a registered trademark of KDE e.V.

## Tests

```
cd pc && ../dev/run.sh cargo test && ../dev/run.sh cargo build && cd ..
python3 tests/kinds.py                       # are all messages written down?
dev/gradle.sh :core:test :tool:installDist   # the phone's side of the line
dev/app-test.sh                              # the phone app in a pretend Android (Robolectric)
dev/hard.sh                                  # PC with PC: cut lines, sleep, full disks, liars
dev/hard.sh --phone                          # the phone's code with the PC program
dev/window.sh                                # the PC window, used like a person would
dev/all.sh                                   # all of it, then the APKs and the menu entry
```

The last three need unprivileged user namespaces, `ip`, `nsenter`, `dbus-daemon`, and for the window `weston` and `curl`. They live in a private network of their own and cannot reach the real desktop: a "turn off" in a test only reaches a stand-in. Pictures from the tests go to `phone/pictures` and `pc/window/pictures`. `dev/run.sh` keeps heavy work at low priority and, where systemd allows, under 3 GB of memory.

| Folder | What |
|---|---|
| `pc/` | the PC's background program (Rust), `pc/window/` its window (Python, GTK 4) |
| `phone/app/`, `phone/core/` | the Android app, and its side of the line in plain Kotlin |
| `phone/tool/` | runs `phone/core` on a PC, for the tests only |
| `docs/` | the protocol, and how to build on this |
| `protocol/` | the list of words for pairing |
| `shared/` | typeface, icons and device pictures for both |
| `design/` | a click-through sketch of the design (`index.html`); it also shows things that are not built |
| `tests/`, `dev/` | tests, helpers for building |

The name and id of the app stand in `app.conf`.

## How this was made

The code, the design and this text were written by an AI, Claude by Anthropic, directed by a person who decided what it should be; it was not written by hand. Judge it accordingly, and look before you trust it. Reports of faults are welcome.


## Licence

Copyright (C) 2027 Killroy2nd. [GPL-3.0-or-later](LICENSE): you may use, change and pass it on under the same terms. There is no warranty.

Parts made by others, each with version and licence: [THIRD-PARTY.md](THIRD-PARTY.md). In short: Rust crates and Android libraries under MIT, Apache-2.0, ISC, BSD and similar licences, and the typeface Barlow under the SIL Open Font License 1.1.
