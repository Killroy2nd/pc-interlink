# PC Interlink

Phone and PC, joined: files, notifications and a remote between an Android phone and a Linux PC, over your own Wi-Fi.
No account, no server, no advertising, no counting.

**State: an early version. With a real phone, these have been tried so far: linking it to a PC, dragging a file from the PC to it, receiving files on both sides, the PC's volume, and installing a newer app over the older one.** What is here passes its tests, which run the real PC program, the real phone code and a pretend Android and desktop. Finished downloads are on the [releases page](https://github.com/Killroy2nd/pc-interlink/releases) as soon as there is a first one; you can also build it yourself, and for the PC one script does that.

| | |
|---|---|
| ![PC window, Home](pictures/pc-home.png) | ![PC window, Files](pictures/pc-files.png) |
| ![PC window, Text messages](pictures/pc-messages.png) | ![PC window, Connection](pictures/pc-connection.png) |

<p><img src="pictures/phone-connection.png" width="200" alt="Phone, Connection"> <img src="pictures/phone-media.png" width="200" alt="Phone, Media"> <img src="pictures/phone-touchpad.png" width="200" alt="Phone, Touchpad"> <img src="pictures/phone-power.png" width="200" alt="Phone, Power"></p>

The devices, files and messages in the pictures are invented.

**New here? [The first ten minutes](docs/first-ten-minutes.md)**, step by step: from the app on your phone to files, notifications, the remote and text messages.

## Why it exists

To have more choice among the programs that link a phone and a PC, with files, connection and remote laid out the way its author, Killroy2nd, wanted them. It is open so that others can build on it: another client, another system, another look. How to do that stands in [docs/build-on-it.md](docs/build-on-it.md), and the way the two ends talk in [docs/protocol.md](docs/protocol.md).

## What it does

- **Files both ways.** One folder per device, a list of what went where, open it or show it in its folder. If the other side is away, files wait and go later; after a break they go on where they stopped.
- **A connection you decide about:** until you leave home, for one hour, or always. One Reconnect button, and a plain reason when something is wrong.
- **Notifications** of the phone on the PC, app by app, with an answer where the app offers one.
- **Text messages (SMS)** read and answered on the PC. No picture messages, no new conversations and no groups.
- **Remote:** touchpad, keyboard, play, pause and next, the PC's volume (also with the phone's volume keys) with mute, the brightness of the PC's screen (with one button to dim it for the night and back), and lock, sleep, restart or turn off the PC with five seconds to undo.
- **On and off** for everything at once: off means no line, no search and nothing open to the network, also after a restart. On GNOME, if you want it, as a button beside Wi-Fi and Bluetooth; on KDE Plasma and others as a sign in the tray.
- **Updates** for both apps, when you press the button for it.
- Battery level, ring the other device, send copied text, your own names for your devices.

Notifications, text messages, remote and power are off until you switch them on.

## Build and install

You need a Linux PC with a desktop, and for the phone app Android 10 or newer.

```
git clone <address of this repository> pc-interlink
cd pc-interlink
```

### 1. The phone app (can wait)

Needed: a JDK 21 (`JAVA_HOME`, or `javac` in the path) and the Android SDK with `ANDROID_HOME` pointing to it. With Google's [command line tools](https://developer.android.com/studio#command-line-tools-only), which ask you to accept Google's licence:

```
sdkmanager "platforms;android-37.2" "build-tools;37.0.0"
```

Gradle comes by itself through the wrapper, checked against its checksum.

```
dev/apk.sh           # builds into out/new
dev/apk.sh --swap    # moves the finished files to out/
dev/app-version.py next  # counts the version up, for both apps
```

This gives `out/PC-Interlink-debug.apk`, signed with the debug key of your own PC. (`PC-Interlink-small.apk` is the same app, made smaller; it is the less tested one.) Keep that key (usually `~/.android/debug.keystore`): an app signed with another key cannot be installed over this one.

### 2. The PC app

```
./install.sh            # looks whether everything is there, builds, puts an entry into your app menu
./install.sh --remove   # takes the entry away again
```

If something is missing it says what, with the command for your system (Fedora, Bazzite and Silverblue, Debian and Ubuntu), and changes nothing. Needed are Rust 1.89 or newer and a C compiler to build it; Python 3, PyGObject, GTK 4.16 or newer and libadwaita to run it. So the system must be about as new as Fedora 41, Debian 13 or Ubuntu 24.10; it has been built and run on Fedora 45 so far.

Keep the folder where it is, the menu entry points into it. Nothing is installed system-wide, and nothing starts by itself unless you switch on "Start with the computer" in the settings. To run it without the menu entry: `cargo build --manifest-path pc/Cargo.toml`, then `python3 pc/window/app.py`.

Useful, if present: `wpctl` (WirePlumber) for the volume, and [`ddcutil`](https://www.ddcutil.com) (GPL-2.0-or-later, a separate program that is only called) for the brightness of an outside monitor. It must work without a password for your user; laptops and the Steam Deck do not need it. With several monitors it sets the first one that ddcutil finds. Pointer and keys need a desktop with the "Remote Desktop" portal, such as GNOME or KDE Plasma.

**The button in GNOME's top right menu** is a small extension for GNOME 50 and 51. `install.sh` asks whether you want it, and it is a switch in the settings, too. It is installed for your user only, `./install.sh --remove` takes it away, and GNOME shows it only after you have logged out and in once.

### 3. Join them

Open PC Interlink on the PC and follow it, or take [the first ten minutes](docs/first-ten-minutes.md) beside it. If you did step 1 first, it offers the app to your phone as a QR code. You can also copy the APK over by cable. Android warns about apps from outside a store; for notifications, and from Android 15 on for text messages, it may also want *App info → three dots → Allow restricted settings*. That entry only shows up after Android has refused the switch once; the app shows the way when it happens.

If your PC has a firewall, it must let in TCP port 47110 from your home network, and UDP port 5353 (mDNS) for finding each other. Handing over the app by QR code uses a random TCP port while that page is open.

### Steam Deck, or any PC with Flatpak

**Never tried on a real Steam Deck yet.** So far it has only run on a PC, with a Deck-sized screen and a pretend desktop.

Put `pc-interlink.flatpak` into Downloads (from the releases, or make it with `dev/flatpak.sh`), then in Konsole:

```
flatpak install --user ~/Downloads/pc-interlink.flatpak
```

It needs no password. The first time it also fetches the GNOME runtime 51 from Flathub, about 435 MB, unless another app brought it. Every step with pictures, and what does not work in it: [docs/steam-deck.md](docs/steam-deck.md).

| What it may do | Why |
|---|---|
| Network | the line to your other devices |
| Window (Wayland; X11 only where there is no Wayland), graphics chip | showing and drawing the window |
| The folder Downloads | received files; it sees no other folder |
| Media players | pause and play from a phone, only after you allowed it |
| The tray | a sign with on, off and "Send a file" on the Deck's desktop |
| The system's power service (logind) | lock, sleep, turn off, brightness of a built-in screen, only after you allowed it |

Not allowed, and so not working: the volume of the whole device, the brightness of an outside monitor, updating itself.

### Another PC or a Steam Deck

On both: *Add a device*, *Another PC or Steam Deck*. Each shows the other one in a list; press the name on one of them, compare the number on both screens, say yes on both. If the list stays empty, type the short code of the other one. Files and copied text then go both ways; messages, notifications and the remote need a phone.

## For launchers and scripts

- **Open a page:** `python3 pc/window/app.py --open PAGE` with `home`, `files`, `messages`, `remote`, `connection` or `settings`. If the window is open already, that one shows the page. It only shows: nothing is sent, started or confirmed this way, and an unknown page is `home`.
- **Send a file or a notice from a script:** `pcinterlink send Pocket report.pdf`, `pcinterlink notice Pocket "Print is ready"`. Off until you allow it in the settings. All of it: [docs/build-on-it.md](docs/build-on-it.md#from-a-launcher-or-a-script).
- **The state in one line:** while the window is open, `~/.local/share/pc-suite/status/connect.json` says how things are, without any names. What stands in it: [docs/build-on-it.md](docs/build-on-it.md#from-a-launcher-or-a-script).

## What the phone app asks for, and why

| Permission | Why | When |
|---|---|---|
| Network, network state, multicast | the line to the PC, noticing the Wi-Fi, finding the PC in it | given at installation |
| Foreground service, wake lock | keeping the line while the screen is off | given at installation |
| Start after a restart | the line comes back if it was on and its time is not over; otherwise nothing is started | given at installation |
| No battery saving for this app | otherwise Android cuts the line in sleep | asked, you can say no |
| Showing notifications | files that arrived, ringing | asked |
| Camera | reading the QR code on the PC's screen | asked when you scan; the phone's own camera app works too |
| Reading notifications | showing them on the PC | only if you switch it on, in Android's settings |

| Reading and sending SMS | showing and answering them on the PC | only when you switch text messages on |
| Installing apps | only for newer versions of this app itself; not in a copy from a store | Android asks when you first update |
| Contacts | names instead of numbers beside the texts | only when you switch that on as well |

No location, no access to all your files.

## What goes over the network

Only connections between your own devices, in your own network, with one exception: the look for updates at GitHub, if you ask for it. Nothing goes to the makers of this app.

- **Between phone and PC:** one TCP connection, TLS 1.3 only. Inside it: names of the devices, battery level, the files you send, and, if switched on, notifications, text messages and remote orders.
- **To find each other:** mDNS, readable by everybody in the same network. It carries a tag made from the device's certificate, its address and port; no names. The one exception: while the page "Another PC or Steam Deck" is open, for ten minutes at most, a PC also tells its name and kind, so that it can be pressed on the other one.
- **Handing over the app:** while its page is open, the PC offers the APK at a secret address over plain HTTP, because phones refuse self-made certificates. In a network you do not trust, use a cable instead.

- **Looking for updates:** only when you press the button, or once a day if you switch that on (off at first). It asks the page of this project's releases on GitHub over HTTPS. Nothing about you or your devices is sent, but GitHub sees your network's address, as with every web page.

What stays on the PC: your devices and their last addresses, settings, the names of files sent and received, and the PC's own key, in `~/.local/share/io.github.killroy2nd.PCInterlink` and `~/.config/io.github.killroy2nd.PCInterlink`. Notifications, text messages and copied text are not stored by this app, they are only in its memory while it runs; your desktop may keep notifications in its own list. One line about the state ("2 devices connected", never a name) goes into `~/.local/share/pc-suite/status/connect.json` while the window is open, for a launcher or panel that wants to show it.

## How pairing and encryption work

Every device makes its own key and certificate (P-256). A device *is* the SHA-256 fingerprint of that certificate.

1. The PC shows a QR code with its fingerprint, its addresses and a secret that is good for one pairing and ten minutes.
2. The phone connects, checks the fingerprint and shows the secret.
3. Both show three words, worked out from both fingerprints and two random numbers that were fixed before they were shown. If the words are the same, nobody sits in between. You say yes on both sides.

After that both sides check each other's certificate on every connection, and strangers are turned away. The TLS comes from rustls with aws-lc on the PC and from Android itself on the phone; there is no home-made cipher. The order of steps for the three words (between two PCs: the number) is the known "commit, then compare" method, put together here from SHA-256. **Nobody from outside has reviewed it yet.** Every message is written down in [docs/protocol.md](docs/protocol.md).

The PC checks the switches for remote and power itself. A phone can only name one of a fixed list of things; there is no way to send a command.

## Known limits

- On a real phone these have been tried: linking, dragging a file from the PC, receiving files on both sides, the PC's volume, and installing a newer app over the older one. Not yet tried there: everything else, the update button among it, and how well the line survives its sleep.
- On the PC only tested with a pretend desktop: the real question for remote control, real players, real turning off.
- Text messages have only been tried with a pretend phone so far. Each answer costs what a text costs; the phone sends at most 20 in ten minutes this way. Your PC also sees codes that arrive by SMS: leave it off if you do not want that.
- The button for GNOME has run in GNOME 51 without a screen, the sign in the tray only against a pretend tray, not in a real KDE Plasma.
- No clipboard that follows by itself, no connection from outside your home.
- Android hides some notifications, such as one-time codes, from apps like this one.
- Some phone makers stop background apps whatever the settings say.
- The PC program is built and tested on x86-64 only. The Flatpak has run on one PC with a pretend desktop, **never on a real Steam Deck**; it is on no store. Not on F-Droid, no Windows version.

## Updates

- **PC:** Settings, “Look for updates”. It loads the finished program for x86-64 from the newest [release](https://github.com/Killroy2nd/pc-interlink/releases), compares its checksum, tries it out beside the one in use and only then changes over. If the new one does not come up, the old one comes back. This works for the copy that `./install.sh` puts into your app menu. If you run the program straight from the source, use `git pull` and `./install.sh`.
- **Phone:** Settings, “Updates”: from the linked PC if that has a newer app, or from the same release. The app compares checksum, version and signature, then Android asks you. Nothing is installed without your yes.
- The checksums lie on the same page as the files. They find damage, not somebody who got into the GitHub account. On the phone the signature protects against that, too; on the PC nothing does yet.
- **The app you built yourself and the one from the release have different signatures.** Android does not put one over the other: remove the app once, install the other, link again. Files it has received stay.
- For a store such as F-Droid: `-Pstore` builds the app without the update button and without the permission to install apps.

## And KDE Connect?

[KDE Connect](https://kdeconnect.kde.org/) is the well-known program for this, and for most people the one to try first: it has been used for years, does more and runs on more systems. **PC Interlink is not connected to KDE and shares no code with it**, nor with GSConnect: no code, pictures or texts. The two do not talk to each other, each needs its own app on both sides. (The names of both appear once in the source, in a filter that leaves media players mirrored by them out of the list.)

What KDE Connect's public pages say, read on 1 January 2027, beside what is here:

| | KDE Connect | PC Interlink |
|---|---|---|
| Systems | Linux, Android, Windows, macOS, iOS, SailfishOS [1] | Linux and Android |
| Where to get it | distributions, Google Play, F-Droid and other stores [1] | build it yourself |
| Files, notifications with answers, media, touchpad and keyboard, ring, battery | yes [2] [3] | yes |
| Text messages on the PC | yes, SMS and MMS [2] | SMS only, answers only |
| Shared clipboard | yes, with steps of its own for automatic syncing on Android 10 and newer [3] | only by pressing a button |
| Browsing the phone's files, presentation remote, Bluetooth, use over a VPN | yes [2] [3] | no |
| Commands on the PC | yes, your own ones, also to shut down or lock [2] [4] | no; lock, sleep, restart and turn off are built in |
| Pairing | find each other in the network, ask, accept [3] | scan a QR code and compare three words; PC with PC: find each other, compare a number |
| Encryption | TLS [2] | TLS 1.3 |
| Licence | GPL 2 and GPL 3 [2] | GPL-3.0-or-later |

Nobody has measured the two against each other, so there is no claim here that one is faster or more reliable.

[1] [Download page](https://kdeconnect.kde.org/download.html) · [2] [its README](https://invent.kde.org/network/kdeconnect-kde/-/blob/master/README.md) · [3] [KDE UserBase](https://userbase.kde.org/KDEConnect) · [4] [Home page](https://kdeconnect.kde.org/). KDE is a registered trademark of KDE e.V.

## Tests

```
cd pc && ../dev/run.sh cargo test && ../dev/run.sh cargo build && cd ..
python3 tests/kinds.py                       # are all messages written down?
python3 tests/install.py                     # install.sh on pretend systems
dev/gradle.sh :core:test :tool:installDist   # the phone's side of the line
dev/drag.sh                                  # real drags over the window, in GNOME's compositor without a screen (needs mutter)
dev/app-test.sh                              # the phone app in a pretend Android (Robolectric)
dev/hard.sh                                  # PC with PC: cut lines, sleep, full disks, liars
dev/hard.sh --phone                          # the phone's code with the PC program
dev/run.sh python3 tests/program.py          # the command for scripts, with two devices of the same name
dev/window.sh                                # the PC window, used like a person would
dev/run.sh python3 tests/deck.py             # the same on a screen like a Steam Deck's, linking two PCs
dev/run.sh python3 tests/colors.py           # can every text be read, in both looks?
dev/run.sh python3 tests/tray.py             # the sign in the tray, against a pretend one
dev/run.sh python3 tests/panel.py            # the button in GNOME's menu, in a GNOME without a screen (needs gnome-shell)
dev/flatpak.sh && dev/run.sh python3 tests/flatpak.py   # the Flatpak, installed for a made-up person (needs the GNOME runtime 51)
dev/all.sh                                   # all of it, then the APKs and the menu entry
```

Those from `dev/hard.sh` on need unprivileged user namespaces, `ip`, `nsenter`, `dbus-daemon`, and for the window `weston` and `curl`. They live in a private network of their own and cannot reach the real desktop: a "turn off" in a test only reaches a stand-in. Pictures from the tests go to `phone/pictures` and `pc/window/pictures`. `dev/run.sh` keeps heavy work at low priority and, where systemd allows, under 3 GB of memory.

| Folder | What |
|---|---|
| `pc/` | the PC's background program (Rust), `pc/window/` its window (Python, GTK 4), `pc/window/panel/` the button for GNOME |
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
