# The first ten minutes

From nothing to files, notifications and the remote. Names in “quotes” are on buttons, switches and pages of PC Interlink; *slanted* ones belong to Android or to your desktop and may read a little differently there.

Before this: the PC app is built and open ([README.md](../README.md#build-and-install)). The same list is in it, under “Settings”, “First steps”. **The times come from tests with pretend devices, not from a real phone.**

## 1. Put the app on your phone

- **PC:** Press “Add your phone”, then “The app is not on my phone yet”. A code appears.
- **Phone:** Point the phone’s own camera at the code and open the link.
- **Phone, Android itself:** Your browser says it may not install apps from unknown sources. Open the settings it offers, allow it there and go back. Then press *Install* and *Open*.
- **PC:** Press “Go on”.

**What happens:** The download is about 20 MB and takes seconds in a good Wi-Fi. Then PC Interlink opens on the phone.

**If not:** Both must be in the same Wi-Fi, and many guest networks keep devices apart. A cable works too: copy the file PC-Interlink-debug.apk to the phone and tap it there.

## 2. Link the two

- **Phone:** Press “Add a PC”. Android asks for the camera: allow it. Point the phone at the code on the PC.
- **Both:** Three words appear on both screens. If they are the same, press “Yes, the same” on both.
- **Both:** Give them names and press “Done, connect them”.

**What happens:** The words are there in a moment, and a few seconds after the last button both say “Connected”.

**If not:** Different words: press “No, start over”. If nothing happens, check the Wi-Fi on both and take the new code on the PC. A firewall on the PC must let in TCP port 47110.

## 3. Let the phone ask its questions

- **Phone:** A few pages follow, one question each, the first being “Hear when a file arrives” and “Stay connected while the screen is off”. Press the big button and say yes to Android, or press “Later”.

**What happens:** A green tick appears by itself once Android has agreed. What has a yes already may be passed over. The pages can be opened again: “Settings”, “Set up this phone”.

**If not:** If the line still drops while the phone lies still: some makers have a battery setting of their own for each app. Look for it under Android’s App info, Battery.

## 4. A file from the phone to the PC

- **Phone:** On “Home”, press “Send a file” and pick one. Or use *Share* in any other app and pick PC Interlink.

**What happens:** It starts at once. The PC says where it went, and “Show in folder” takes you there.

**If not:** If it says it is waiting: it goes by itself as soon as both are connected. On the phone, tap the big picture on “Home” to see what is in the way.

## 5. A file from the PC to the phone

- **PC:** On “Home”, press “Choose files”, or drop files onto that field.

**What happens:** It starts at once. The phone says where it went: Download, in a folder with the name of your PC.

**If not:** “Files” lists everything sent and received, and what went wrong.

## 6. See the phone’s notifications on the PC

- **Phone:** On the page “See this phone’s notifications on your PC”, press “Turn on notifications”. Or later: “Messages”, the switch “Notifications”. Android’s own list opens: turn on PC Interlink there.
- **Phone, Android itself:** If Android speaks of a *restricted setting*, go back to PC Interlink: it shows the way. Press “Open App info”, tap the three dots at the top right, then *Allow restricted settings*, and confirm with your fingerprint or PIN. Go back, press “Try again” and turn on PC Interlink in the list.
- **PC:** On “Messages”, choose “Notifications” and press “Turn on”.

**What happens:** What is on the phone now shows up at once; new ones also pop up on the PC.

**If not:** The entry *Allow restricted settings* only shows up after Android has refused the switch once; on some phones it is at the bottom of that page. The page is also under Android’s Settings, Apps, PC Interlink. Android asks because the app comes from outside a store and could then read private things: allow it only for apps you trust. Files, copied text and the remote work without it. Single apps can be turned off on the phone, below “Apps”.

## 7. Use the phone as a remote

- **PC:** On “Remote”, turn on the first switch: the phone may control this PC. Your system asks about remote control: turn on *Allow Remote Interaction*, tick *Remember This Selection* and press *Share*.
- **Phone:** On “Remote”, slide over the “Touchpad”. “Keys” types, “Media” plays and pauses. “Power” needs the second switch on the PC.

**What happens:** The pointer follows at once.

**If not:** If you answered no by mistake: press “Ask again” on the PC. Music and videos work without that question.

## 8. Volume and brightness of the PC

- **Phone:** On “Remote”, the bar at the top is the PC’s volume; the phone’s volume keys set it too while you are there. The button with the sun, “Brightness”, opens the brightness and “Dim for the night”.
- **PC:** The brightness is on “Remote” there too.

**What happens:** The sound follows at once, the screen within a second or two. “Back as before” brings the old brightness back.

**If not:** An outside monitor needs the small program ddcutil on the PC, and some monitors do not allow it at all. The app says which it is.

## 9. Read and answer texts on the PC

- **Phone:** On the page “Read and answer text messages on your PC”, press “Turn on text messages”. Or later: “Messages”, the switch “Text messages”. Android asks for SMS: allow it. If it refuses, take the same way around as in number 6.
- **PC:** On “Messages”, choose “Texts” and press “Turn on”.

**What happens:** Your conversations appear after a moment. An answer goes out from the phone and costs what a text costs.

**If not:** Chats of the newer kind (RCS), pictures and groups cannot be shown. Answer those through their notification.

## 10. After a restart

- **Phone:** Nothing to do. If the line was on, it comes back once you have unlocked the phone.
- **PC:** Open PC Interlink again. It does not start by itself.

**What happens:** A few seconds later both say “Connected”. Every switch is as you left it.

**If not:** Press “Reconnect” on “Connection”. It tells you what is in the way.
