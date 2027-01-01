# PC Interlink on a Steam Deck

Step by step, for somebody who has never done this. About ten minutes.

**Honest first: this has never been tried on a real Steam Deck yet**, only on a PC in a pretend Steam Deck screen. The pictures of PC Interlink are real; those of the Deck's own menus are drawings, and may look a little different on yours. The pink ring shows what to press. What comes from reading instead of trying is marked with a number and listed under [Sources](#sources).

## What you need

- The file `pc-interlink.flatpak` (about 3 MB).
- The Deck in the same Wi-Fi as your PC, and with internet: the Deck fetches one more part, the GNOME runtime 51, from Flathub. That is about 435 MB; if another app brought it already, nothing is fetched.
- PC Interlink on your PC, version with the button "Another PC or Steam Deck".

## 1. Go to desktop mode

Press the **STEAM** button, then **Power**, then **Switch to Desktop** [1].

Good to know there: the right trackpad moves the pointer, R2 clicks. **STEAM + X** brings up the keyboard [2]. Steam must be running for that.

![STEAM, Power, Switch to Desktop](../pictures/deck-guide-1-desktop.png)

## 2. Get the file onto the Deck

A USB stick or an SD card works, or a download in the browser. Put the file into the folder **Downloads**, and leave its name as it is.

## 3. Install it

There are two ways. **Way A never asks for a password**, so take that one unless you have set a password on your Deck.

### Way A: one line

1. Open the app menu (bottom left) and then **System**, **Konsole**. A window with a line of text appears.
   ![System, Konsole](../pictures/deck-guide-2-konsole.png)

2. Type this line, or copy it here and paste it there with a right click, **Paste**:

   ```
   flatpak install --user ~/Downloads/pc-interlink.flatpak
   ```

3. Press Enter. It asks a question or two; type `y` and Enter each time. Your Deck may say a little more in between.

   ![The line and the questions](../pictures/deck-guide-3-line.png)

4. When it says *Installation complete*, close the window.

### Way B: with the mouse, in Discover

1. Open the folder **Downloads** and double-click `pc-interlink.flatpak`. Discover opens and shows PC Interlink [3].
2. Press **Install**.

   ![Double-click the file, Install](../pictures/deck-guide-4-discover.png)

3. It asks for a password, perhaps twice [4]. Discover installs such a file for all users of the device [3], and for a file that does not come from a store that needs the password of an administrator [5]. **A new Steam Deck has no password**, so this only works once you have set one (*System Settings*, *Users*). Do not set one only for this: way A does without.

## 4. Link it with your PC

1. On the Deck: app menu, **Utilities**, **PC Interlink**.

   ![Utilities, PC Interlink](../pictures/deck-guide-5-menu.png)

2. On the Deck: press **Another PC or Steam Deck**.

   ![Another PC or Steam Deck](../pictures/deck-guide-6-another.png)

   On the PC: **Settings**, **Add a device**, then **Another PC or Steam Deck** there too.

   ![Settings, Add a device](../pictures/deck-guide-7-pc-add.png)

3. Each shows the other one. Press the name on **one** of them.

   ![The other one in the list](../pictures/deck-guide-8-name.png)

4. Both show a number. Is it the same? Press **Yes, the same** on **both**. If it differs, press No on both.

   ![Yes, the same](../pictures/deck-guide-9-number.png)

5. Give them names and press **Done, connect them**.

   ![Done, connect them](../pictures/deck-guide-10-names.png)

*The list stays empty?* Each page shows a short code under "Not in the list?". Type the code of the one into the other. If that fails too, the two are not in the same Wi-Fi (a guest Wi-Fi counts as another one), or a firewall on the PC keeps the Deck out.

## 5. In game mode

In desktop mode, find PC Interlink in the app menu, right-click it, **Add to Steam** [2]. Back in game mode it is in the library under **Non-Steam** [1].

![Add to Steam](../pictures/deck-guide-11-steam.png)

| | Desktop mode | Game mode |
|---|---|---|
| Files and copied text from and to other devices | yes | yes |
| Picking a file to send | yes | perhaps not: game mode is reported to have no window for it [6] |
| Staying connected after you close the window | yes, if you switch it on in Settings | no: the line lasts as long as the window. It may stay open behind a game |
| A phone as touchpad and keyboard | yes, after the Deck asked you | no, game mode has no way to ask you |
| A phone for pause, play, lock, sleep, brightness | yes | yes, if the player runs |

**When the Deck sleeps** nothing arrives. Files wait on the other side and come by themselves after it wakes up; you need not do anything.

## What does not work in the Flatpak

The app says this too, on the page where it matters.

- **The volume of the whole Deck or PC.** A phone changes the volume of the music or video player instead, if that player allows it.
- **The brightness of an outside monitor.** The Deck's own screen works.
- **Folders outside Downloads.** Received files go into Downloads, or into a folder with the sender's name in it.
- **Handing the phone app over by QR code.** The file is not in this package, so there is no button for it.
- **Updating itself.** The app tells you when there is a newer version, if you ask; see below.

## What it may do, and why

| Permission | Why |
|---|---|
| Network (`--share=network`) | the line to your other devices |
| Window (`--socket=wayland`, `--socket=fallback-x11`, `--share=ipc`) | showing the window; the older X11 only where there is no Wayland, as in game mode |
| Graphics (`--device=dri`) | drawing with the graphics chip |
| Downloads (`--filesystem=xdg-download`) | received files. It cannot see any other folder; files you pick or drop are handed to it one by one |
| Media players (`--talk-name=org.mpris.MediaPlayer2.*`) | pause and play from a phone, only after you allowed it |
| Tray (`--talk-name=org.kde.StatusNotifierWatcher`) | a sign on the Deck's desktop, with on, off, ring and "Send a file" |
| Power (`--system-talk-name=org.freedesktop.login1`) | lock, sleep, turn off, brightness of the built-in screen, only after you allowed it |

Pointer and keyboard, notifications, and going on without a window are no fixed permissions: it asks the desktop each time, and the desktop asks you or tells you.

## Update or remove

A newer file is installed the same way, over the old one; devices and settings stay. *Look for updates* in Settings tells you whether there is a newer version; Discover does not know, as this is in no store.

Remove: open Discover, **Installed**, PC Interlink, **Remove**. Or in Konsole: `flatpak uninstall --user io.github.killroy2nd.PCInterlink`. Received files stay in Downloads.

## Sources

Read on 1 January 2027.

1. Valve, [Steam Deck Desktop FAQ](https://help.steampowered.com/faqs/view/671A-4453-E8D2-323C): the way to desktop mode, Discover installs Flatpaks, they can be started from game mode under Non-Steam. (Read through a search engine's summary; the page itself did not open for a program.)
2. GamingOnLinux, [How to install extra software, apps and games on SteamOS](https://www.gamingonlinux.com/guides/view/how-to-install-extra-software-apps-and-games-on-steamos-and-steam-deck/): STEAM + X, Add to Steam, Flathub in Discover.
3. Source of Discover, [CMakeLists.txt](https://github.com/KDE/discover/blob/master/discover/CMakeLists.txt) (opens `.flatpak` files) and [FlatpakBackend](https://github.com/KDE/discover/tree/master/libdiscover/backends/FlatpakBackend) (takes the first installation, which is the one for all users). The newest source; the Deck may have an older one.
4. KDE bug [458657](https://bugs.kde.org/show_bug.cgi?id=458657): Discover asks for the password twice for a `.flatpak` file.
5. Source of Flatpak, [system helper](https://github.com/flatpak/flatpak/tree/main/system-helper): "install-bundle" is not among the things an administrator may do without a password. Whether Valve changed that on the Deck is not known to us.
6. A [report in the Steam forum](https://steamcommunity.com/app/1675200/discussions/2/3267932441830585132) about file windows of Flatpaks in game mode; some years old.

That the runtime comes from Flathub stands in the file itself, as described in Flatpak's [page on single files](https://docs.flatpak.org/en/latest/single-file-bundles.html); installing the real file for a new user on our PC set up Flathub for that user by itself.
