# YouTube -> Discord Rich Presence

Shows the YouTube video you're watching as your Discord status: title, thumbnail,
a "Watching / Paused" state, elapsed time, and a "Watch on YouTube" button.

Two pieces:
- `ext/` — browser extension (Chrome, Edge, Opera GX, Firefox 121+).
  `content.js` reads the YouTube tab; `background.js` forwards it to the relay
- `relay.py` — local script that receives that and pushes it to Discord via IPC

Rich Presence only works through the **Discord desktop app** (not the browser
or the web version of Discord) — it connects over a local IPC pipe, so the
desktop client needs to be running.

## 1. Create a Discord Application

1. Go to https://discord.com/developers/applications
2. "New Application" -> name it anything (e.g. "YouTube")
3. Copy the **Application ID** from the General Information page
4. Optionally upload an app icon/cover there — some clients show it as a
   small badge

## 2. Get a YouTube API key

Used for the channel name, avatar, subscriber and like counts:

1. Open https://console.cloud.google.com/
2. Create or select a project
3. Enable **YouTube Data API v3**
4. Create an API key and copy it

## 3. Set up the relay

```bash
pip install pypresence websockets python-dotenv
```

The first time you run the relay, a setup window asks for your Discord
Application ID and YouTube API key, then saves them to a `.env` file next to
`relay.py` (or next to the `.exe`). After that it starts straight away. If a
key is ever missing or blank, it asks again for just that one.

You can also create or edit `.env` by hand:

```env
CLIENT_ID=YOUR_DISCORD_APPLICATION_ID_HERE
YT_API_KEY=YOUR_YOUTUBE_API_KEY_HERE
```

Your folder should look something like:

```
YT-API/
├── ext/
│   ├── manifest.json
│   ├── background.js
│   ├── content.js
│   └── icons/
├── relay/
│   ├── relay.py
│   └── .env
└── README.md
```

Run it:

```bash
python relay.py
```

Leave this running in the background while you use Discord.

## 4. Load the browser extension

Works the same way (unpacked/temporary load) in Chrome, Edge, Opera GX, and Firefox.

**Chrome / Edge / Opera GX:**
1. Go to `chrome://extensions` (or `opera://extensions` in Opera GX,
   `edge://extensions` in Edge)
2. Enable "Developer mode" (top right)
3. Click "Load unpacked" and select the `ext` folder

**Firefox:**
1. Go to `about:debugging#/runtime/this-firefox`
2. Click "Load Temporary Add-on"
3. Select `ext/manifest.json`

Firefox 121 or newer is required. The extension needs access to youtube.com.
If Firefox doesn't grant that automatically, open `about:addons`, click ytdc
-> Permissions, and allow it.

> Firefox's "Load Temporary Add-on" unloads the extension when you close
> Firefox — you'll need to reload it next time. Chromium browsers keep it
> loaded until you remove it.

## 5. Use it

1. Make sure `relay.py` is running and Discord desktop is open
2. Open any YouTube video in a browser with the extension loaded
3. Your Discord status should switch to **Watching** with the video's title
   and thumbnail within a couple seconds

The presence updates automatically when you:

- ▶️ Play the video
- ⏸️ Pause the video
- 🔄 Navigate to another video
- ❌ Close the YouTube tab

## Troubleshooting

**Rich Presence isn't showing**
- `relay.py` is running
- Discord desktop (not browser Discord) is running
- `CLIENT_ID` in `.env` is correct
- The browser extension is loaded
- `.env` is in the project root
- The extension can actually connect to `relay.py`

Check the `relay.py` terminal — it prints when the extension connects and
when Discord connects, which is the fastest way to narrow down where it's
breaking.

**Thumbnail isn't showing**
Discord fetches/caches external image URLs for Rich Presence, so the first
load can take a few seconds. Give it a moment before assuming it's broken.

**Presence doesn't clear**
Closing the tab or leaving YouTube clears it automatically. If it ever gets
stuck, reloading the YouTube tab or restarting `relay.py` clears it.

**Several YouTube tabs open**
The tab that most recently started playing owns the presence. Other tabs
(paused videos, the homepage) don't override it until that tab stops or
closes.

## Notes

- Nothing here uses your Discord account token or a self-bot — this is the
  standard, ToS-compliant Rich Presence mechanism apps and games use (local
  IPC + your own Application ID), not account automation.
- Everything runs locally; the only network calls are `relay.py` -> local
  Discord IPC pipe, and Discord's own client fetching the thumbnail URL.

## Project Structure

```
YT-API/
├── ext/
│   ├── manifest.json
│   ├── background.js
│   ├── content.js
│   └── icons/
├── relay/
│   ├── relay.py
│   └── .env
└── README.md
```

## Requirements

- Python 3.x
- Discord Desktop app
- Chrome, Edge, Opera GX, or Firefox
- A Discord Application (Application ID)
- A YouTube API key (if using the YouTube Data API)
- `pypresence`
- `websockets`
- `python-dotenv`