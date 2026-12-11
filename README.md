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

## 3. Install the relay

### Ready-made builds

No Python needed; you only need the Discord desktop app. Download from the
[Releases page](https://github.com/ErNaxho/YT-API/releases):

- **Windows:** `ytdc.exe`. Everything is inside; just run it.
- **Debian / Ubuntu (24.04 or newer):** `ytdc_<version>_amd64.deb`. Install
  it with `sudo apt install ./ytdc_<version>_amd64.deb`, then start **YT
  Discord Relay** from the app menu (or run `ytdc`). apt installs anything
  missing.
- **Any other Linux:** `ytdc-<version>-x86_64.AppImage`. Make it executable
  (`chmod +x ytdc-*.AppImage`) and run it.

The Linux packages bundle Python and the browser extension, but use the
desktop's own GTK and AppIndicator libraries for the tray, as bundled copies
clash with newer systems. Desktop installs normally have them; if the tray
icon has no menu with the AppImage, install GTK 3 and AyatanaAppIndicator
(on Fedora: `sudo dnf install libayatana-appindicator-gtk3`).

### From source

Requires Python 3. Tested on Windows and Linux; macOS should work but is
untested.

```bash
pip install -r relay/requirements.txt
python relay/relay.py
```

On Linux, see [Linux extras](#linux-extras) for the tray menu.

### First run

A setup window asks for your Discord Application ID and YouTube API key,
and saves them to a `.env` file. After that it starts straight away. If a
key is ever missing or blank, it asks again for just that one.

Where `.env` and the log (`relay.log`) are kept:

| Running                            | Folder                           |
|------------------------------------|----------------------------------|
| From source                        | `relay/`, next to `relay.py`     |
| Windows `.exe`                     | `%APPDATA%\ytdc\`                |
| `.deb` or AppImage                 | `~/.config/ytdc/`                |

(A Windows `.exe` with a `.env` already next to it keeps using that one.)

The relay then sits in the system tray. Its menu has:
- **Open log**: opens `relay.log`, which records connections and every update
- **Change API Keys**: edit your keys. They apply right away, no restart.
- **Get Firefox extension** and **Open Chrome extension folder**: both open
  the download page, <https://naxho.xyz/ytdc/download>, with the extension
  for every browser
- **Quit**: clears your Discord status and exits

With no tray available (e.g. over SSH) it runs in the terminal instead;
Ctrl+C clears your status and stops it. Starting it a second time does
nothing: the copy already running keeps going.

You can also edit `.env` by hand (restart the relay afterwards):

```env
CLIENT_ID=YOUR_DISCORD_APPLICATION_ID_HERE
YT_API_KEY=YOUR_YOUTUBE_API_KEY_HERE
```

### Linux extras

Only needed when running from source or building; the ready-made builds
include all of this.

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
3. Click "Load unpacked" and select the `ext` folder. With a ready-made
   build, get the extension from <https://naxho.xyz/ytdc/download> (tray ->
   **Open Chrome extension folder** opens that page) and pick its unzipped
   folder.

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

## Building the packages

PyInstaller can't cross-compile, so each system builds its own.

**On GitHub (Windows and Linux):** the workflow in
`.github/workflows/build.yml` builds `ytdc.exe`, the `.deb` and the
AppImage. Run it from the repository's Actions tab ("Build" -> "Run
workflow") and download the files from the run's Artifacts, or push a
`relay-v*` tag to publish them as a release (see [Releases](#releases)). The
Linux packages are built on Ubuntu 24.04, so they run on it and anything
newer.

**Locally on Linux:** with the venv set up as in [From source](#from-source)
plus PyGObject (see [Linux extras](#linux-extras)):

```bash
venv/bin/pip install pyinstaller
packaging/build_linux.sh
```

It writes `dist/ytdc_<version>_amd64.deb` and
`dist/ytdc-<version>-x86_64.AppImage` (downloading `appimagetool` into
`.build-tools/` the first time). The version is `APP_VERSION` in
`relay/relay.py`. Packages built locally only run on your distro version
and newer.

**Locally on Windows:**

```bash
pip install -r relay/requirements.txt pyinstaller
python -m PyInstaller --onefile --windowed --name ytdc --icon relay/icon.ico --add-data "relay/icon.png;." --add-data "ext;extension" relay/relay.py
```

## Releases

The relay and the extension are released separately:

| Part      | Tag                              | Release name          | Version comes from                 | Release contains                |
|-----------|----------------------------------|-----------------------|------------------------------------|---------------------------------|
| Relay     | `relay-v<version>`, one per version | Relay `<version>`  | `APP_VERSION` in `relay/relay.py`  | `ytdc.exe`, `.deb`, `.AppImage` |
| Extension | `extension`, moved each release  | Extension `<version>` | `"version"` in `ext/manifest.json` | `ytdc-extension-<version>.zip`  |

**Relay:** every version keeps its own release. To release:

1. Bump `APP_VERSION`, commit and push `main`
2. Tag that commit and push the tag:
   ```bash
   git tag -a relay-v1.0.2 -m "Relay 1.0.2"
   git push origin relay-v1.0.2
   ```
3. GitHub builds everything and creates the release, with the changes
   since the previous version (the Actions tab shows progress). If the tag
   doesn't match `APP_VERSION`, the build stops instead of releasing.

**Extension:** there is only the current release. Bump the version, commit
and push `main`, then move the tag:

```bash
git tag -f -a extension -m "Extension 1.3"
git push -f origin extension
```

GitHub replaces the previous extension release with the new one. Each
extension version also gets a fixed tag, `extension-v<version>`, on the
commit it was first released from; the build creates it and never moves it.
Others who already fetched the old `extension` tag need
`git fetch --tags --force` to see where it moved.

For the extension, also upload the release's `.zip` to
[addons.mozilla.org](https://addons.mozilla.org/developers/) as a new
version. Mozilla won't accept a version number it has seen before.

## Troubleshooting

**Rich Presence isn't showing**

Open the log (tray -> **Open log**, or `relay.log` in the folder from
[First run](#first-run)). It says when the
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
- Your keys live in `.env` (see [First run](#first-run)). In the repository
  it's git-ignored; don't commit it.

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
│   ├── .env                your keys (created on first run from source)
│   └── relay.log
├── packaging/
│   ├── build_linux.sh      builds the .deb and the AppImage
│   └── ytdc.desktop        app menu entry
├── .github/workflows/
│   └── build.yml           builds Windows + Linux packages on GitHub
└── README.md
```
