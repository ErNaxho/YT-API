# YouTube -> Discord Rich Presence

Shows the YouTube video you're watching as your Discord status: title,
thumbnail, a playing/paused icon, elapsed time, the channel's name and
avatar, and a "Watch on YouTube" button.

Two pieces:
- `ext/`: browser extension for Chrome, Edge, Opera GX and Firefox 142+.
  `content.js` reads the YouTube tab, `background.js` forwards it to the relay.
- `relay/`: a small local app (`relay.py`) that runs in the system tray on
  Windows and Linux. It receives the video from the extension and pushes it
  to Discord.

Rich Presence only works through the **Discord desktop app**, not Discord
in the browser. The relay talks to it over a local pipe, so the desktop app
has to be running.

## 1. Create a Discord Application

1. Go to https://discord.com/developers/applications
2. "New Application" -> name it anything (e.g. "YouTube"). The name is what
   shows after "Watching" in your status.
3. Copy the **Application ID** from the General Information page
4. Optionally upload an app icon there. Some clients show it as a small badge.

## 2. Get a YouTube API key

Used for the channel name, avatar, subscriber and like counts:

1. Open https://console.cloud.google.com/
2. Create or select a project
3. Enable **YouTube Data API v3**
4. Create an API key and copy it

## 3. Set up the relay

Requires Python 3. Tested on Windows and Linux; macOS should work but is
untested.

```bash
pip install -r relay/requirements.txt
python relay/relay.py
```

The first time it runs, a setup window asks for your Discord Application ID
and YouTube API key, and saves them to `relay/.env`. After that it starts
straight away. If a key is ever missing or blank, it asks again for just
that one.

The relay then sits in the system tray. Its menu has:
- **Open log**: opens `relay.log`, which records connections and every update
- **Change API Keys**: edit your keys. They apply right away, no restart.
- **Quit**: clears your Discord status and exits

With no tray available (e.g. over SSH) it runs in the terminal instead;
Ctrl+C clears your status and stops it.

You can also edit `.env` by hand (restart the relay afterwards):

```env
CLIENT_ID=YOUR_DISCORD_APPLICATION_ID_HERE
YT_API_KEY=YOUR_YOUTUBE_API_KEY_HERE
```

### Linux extras

- The setup window needs Tk: `sudo apt install python3-tk` (Debian/Ubuntu)
  or `sudo dnf install python3-tkinter` (Fedora). Without it, the relay asks
  for the keys in the terminal instead.
- The tray menu needs PyGObject and AppIndicator. Without them the tray icon
  still shows, but clicking it only opens the log, and you quit with Ctrl+C.
  ```bash
  sudo apt install libgirepository-2.0-dev libcairo2-dev gir1.2-ayatanaappindicator3-0.1
  pip install PyGObject
  ```
  On GNOME you also need the AppIndicator extension. Ubuntu ships it
  enabled; on other distros install "AppIndicator and KStatusNotifierItem
  Support".
- Discord installed as a Flatpak or Snap works too. The relay finds it
  automatically.

## 4. Load the browser extension

**Chrome / Edge / Opera GX:**
1. Go to `chrome://extensions` (`edge://extensions` in Edge,
   `opera://extensions` in Opera GX)
2. Enable "Developer mode" (top right)
3. Click "Load unpacked" and select the `ext` folder

Chromium browsers keep it loaded until you remove it.

### Firefox

Install ytdc from addons.mozilla.org:
https://addons.mozilla.org/firefox/addon/ytdc-presence/

Click **Add to Firefox**. It stays installed and updates by itself.
Requires Firefox 142 or newer.

If you loaded the extension temporarily before, remove that copy in
`about:debugging` first.

The extension needs access to youtube.com. If Firefox doesn't grant that
automatically, open `about:addons`, click ytdc -> Permissions, and allow it.

### Firefox (temporary, for development)

1. Go to `about:debugging#/runtime/this-firefox`
2. Click "Load Temporary Add-on"
3. Select `ext/manifest.json`

Firefox unloads it when it closes, so you'll need to load it again next time.

## 5. Use it

1. Make sure the relay is running and Discord desktop is open
2. Open any YouTube video in a browser with the extension loaded
3. Within a few seconds your Discord status shows the video

The status updates by itself when you:

- ▶️ Play or ⏸️ pause the video
- ⏩ Skip around in it
- 🔄 Go to another video
- ❌ Close the tab or leave YouTube (the status clears)

With several YouTube tabs open, the tab that most recently started playing
controls your status. Other tabs (paused videos, the homepage) can't
override it until that tab stops or closes.

## Build a standalone executable (optional)

To run the relay without Python installed, build it with PyInstaller. It
can't cross-compile, so build on the system you want the executable for.

**Windows** (makes `relay\dist\ytdc.exe`):
```bash
pip install pyinstaller
cd relay
pyinstaller --onefile --windowed --icon icon.ico --name ytdc relay.py
copy icon.png dist\
```

**Linux** (makes `relay/dist/ytdc`):
```bash
pip install pyinstaller
cd relay
pyinstaller --onefile --windowed --name ytdc relay.py
cp icon.png dist/
```

Keep `icon.png` next to the executable. The executable also keeps its `.env`
and `relay.log` next to itself, so on first run from a new folder it shows
the setup window again.

On Linux, install PyGObject (see [Linux extras](#linux-extras)) *before*
building to get the tray menu. A Linux build runs on the distro it was built
on and newer ones, not older.

## Troubleshooting

**Rich Presence isn't showing**

Open the log (tray -> **Open log**, or `relay/relay.log`). It says when the
extension connects and when Discord connects, which tells you which side is
broken.
- The relay is running
- Discord desktop (not browser Discord) is running
- The Application ID is correct (`Could not connect to Discord ... Client ID
  is Invalid` in the log means it isn't; fix it with **Change API Keys**)
- The browser extension is loaded and enabled
- In Firefox, the extension has permission for youtube.com
- The log says `rejected WebSocket connection` / HTTP 403: something other
  than the extension tried to connect. The relay only accepts connections
  from browser extensions, so websites can't change your status.

**Channel name, avatar or counts are missing**

The YouTube API key is wrong, or the API isn't enabled for its project. The
log shows `Video metadata fetch failed` with the reason.

**Thumbnail isn't showing**

Discord downloads and caches the thumbnail, so the first one can take a few
seconds.

**Status doesn't clear**

It normally clears when you close the tab or leave YouTube. If it ever gets
stuck, reload the YouTube tab or restart the relay.

## Notes

- Nothing here uses your Discord account token or a self-bot. This is the
  standard Rich Presence mechanism apps and games use (a local pipe plus
  your own Application ID), not account automation.
- Everything runs on your computer. The only network calls are the relay
  asking the YouTube Data API for channel and video stats, and Discord
  downloading the thumbnail and avatar.
- Your keys live in `relay/.env`, which is git-ignored. Don't commit them.

## Project structure

```
YT-API/
├── ext/                    browser extension
│   ├── manifest.json
│   ├── background.js       connection to the relay
│   ├── content.js          reads the YouTube tab
│   └── icons/
├── relay/
│   ├── relay.py            tray app that updates Discord
│   ├── requirements.txt
│   ├── icon.png            tray icon
│   ├── icon.ico            Windows executable icon
│   ├── .env                your keys (created on first run)
│   └── relay.log
└── README.md
```
