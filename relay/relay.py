import asyncio
import json
import os
import hashlib
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

import requests
import websockets
from pypresence import Presence, PipeClosed, InvalidID
from PIL import Image, ImageDraw
from dotenv import dotenv_values, load_dotenv, set_key

HOST = "127.0.0.1"
PORT = 13337

# Only the browser extension may connect. Browsers send the page's origin
# with every WebSocket and websites can't fake it, so without this check any
# site you visit could set your Discord status (and its button link).
# The extension connects from its background script, whose origin is
# moz-extension://<id> in Firefox and chrome-extension://<id> in Chromium
# browsers. The id differs per install, so only the scheme is checked.
ALLOWED_ORIGINS = [re.compile(r"^(moz|chrome)-extension://[^/]+$")]

YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


APP_NAME = "ytdc"
# The relay's own version, separate from the extension's. Releasing: bump
# it, commit, and move the "relay" tag to that commit; see README "Releases".
APP_VERSION = "1.0.1"
FIREFOX_ADDON_URL = "https://addons.mozilla.org/firefox/addon/ytdc-presence/"

_frozen = getattr(sys, "frozen", False)  # running as a PyInstaller build
_program_dir = os.path.dirname(sys.executable if _frozen else os.path.abspath(__file__))

# Files shipped with the app (icon, browser extension). In a build they're
# unpacked to PyInstaller's folder; from source they sit next to relay.py.
RESOURCE_DIR = getattr(sys, "_MEIPASS", _program_dir)


def _user_data_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_NAME)


def _pick_data_dir() -> str:
    """Where .env and relay.log live. Running from source, or a portable build
    that already has a .env next to it: that folder, as before. Otherwise the
    user's config folder, because an installed app's folder is read-only
    (/opt for the .deb, a temporary mount for the AppImage)."""
    if not _frozen or os.path.isfile(os.path.join(_program_dir, ".env")):
        return _program_dir
    return _user_data_dir()


DATA_DIR = _pick_data_dir()
os.makedirs(DATA_DIR, exist_ok=True)
LOG_PATH = os.path.join(DATA_DIR, "relay.log")
ENV_PATH = os.path.join(DATA_DIR, ".env")
ICON_PATH = os.path.join(RESOURCE_DIR, "icon.png")


def log(msg: str):
    try:
        print(msg)
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass

# ---------------------------------------------------------------------
# Config (.env) - asks for any missing key on startup and saves it
# ---------------------------------------------------------------------

# (env var name, label shown to the user, where to get it)
REQUIRED_KEYS = [
    ("CLIENT_ID", "Discord Application ID",
     "discord.com/developers/applications -> your app -> General Information"),
    ("YT_API_KEY", "YouTube API key",
     "console.cloud.google.com -> enable YouTube Data API v3 -> Credentials"),
]


def _validate(name: str, value: str):
    """Return an error message for a bad value, or None if it looks fine."""
    if not value:
        return "This field is required."
    if name == "CLIENT_ID" and not value.isdigit():
        return "The Application ID should be only numbers."
    if any(c.isspace() for c in value):
        return "This value shouldn't contain spaces."
    return None


_SETUP_TEXT = "Enter your keys to finish setting up.\nThey're saved to .env, so you only do this once."


def _prompt_gui(missing, initial=None, title="YT Discord Relay - setup", intro=_SETUP_TEXT,
                cancel_label="Quit", save_label="Save & start"):
    """Show one window with a field per key. `initial` pre-fills the fields.
    Returns {name: value}, or None if the user closed the window."""
    import tkinter as tk

    initial = initial or {}
    result = {}
    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    try:
        root.iconphoto(True, tk.PhotoImage(file=ICON_PATH))
    except Exception:
        pass

    frame = tk.Frame(root, padx=16, pady=14)
    frame.pack()
    tk.Label(frame, text=intro, justify="left").grid(row=0, column=0, sticky="w", pady=(0, 10))

    entries = {}
    row = 1
    for name, label, hint in missing:
        tk.Label(frame, text=label + ":", font=("TkDefaultFont", 10, "bold")).grid(row=row, column=0, sticky="w")
        entry = tk.Entry(frame, width=48)
        entry.insert(0, initial.get(name, ""))
        entry.grid(row=row + 1, column=0, sticky="we")
        tk.Label(frame, text=hint, fg="gray40").grid(row=row + 2, column=0, sticky="w", pady=(0, 8))
        entries[name] = entry
        row += 3

    error = tk.Label(frame, text="", fg="red")
    error.grid(row=row, column=0, sticky="w")

    def submit(event=None):
        for name, label, _ in missing:
            value = entries[name].get().strip()
            problem = _validate(name, value)
            if problem:
                error.config(text=f"{label}: {problem}")
                entries[name].focus_set()
                return
            result[name] = value
        root.destroy()

    buttons = tk.Frame(frame)
    buttons.grid(row=row + 1, column=0, sticky="e", pady=(6, 0))
    tk.Button(buttons, text=cancel_label, command=root.destroy).pack(side="left", padx=(0, 6))
    tk.Button(buttons, text=save_label, command=submit, default="active").pack(side="left")

    root.bind("<Return>", submit)
    root.bind("<Escape>", lambda e: root.destroy())
    entries[missing[0][0]].focus_set()
    root.eval("tk::PlaceWindow . center")
    root.mainloop()
    return result if len(result) == len(missing) else None


def _prompt_console(missing):
    result = {}
    for name, label, hint in missing:
        print(f"{label} ({hint})")
        while True:
            value = input(f"{label}: ").strip()
            problem = _validate(name, value)
            if not problem:
                break
            print(f"  {problem}")
        result[name] = value
    return result


def ensure_config():
    """Load .env, ask for any missing/empty key, save the answers back."""
    load_dotenv(ENV_PATH)
    missing = [k for k in REQUIRED_KEYS if not os.getenv(k[0], "").strip()]
    if not missing:
        return

    log(f"[relay] Missing config: {', '.join(k[0] for k in missing)} - asking for it.")
    try:
        values = _prompt_gui(missing)
    except Exception as e:
        # No display / tkinter not installed - fall back to the terminal if there is one.
        if not (sys.stdin and sys.stdin.isatty()):
            log(f"[relay] Can't show the setup window ({e}) and there's no terminal. "
                f"Add {', '.join(k[0] for k in missing)} to {ENV_PATH} and restart.")
            sys.exit(1)
        values = _prompt_console(missing)

    if not values:
        log("[relay] Setup cancelled, exiting.")
        sys.exit(1)

    for name, value in values.items():
        set_key(ENV_PATH, name, value, quote_mode="never")
        os.environ[name] = value
    log(f"[relay] Saved config to {ENV_PATH}")


# Exit codes for `relay.py --setup` (the "Change API Keys" tray window)
SETUP_SAVED, SETUP_CANCELLED, SETUP_NO_GUI = 0, 1, 2


def change_keys_dialog():
    """Entry point for `relay.py --setup`: edit every key, pre-filled with
    the current values. Runs in its own process, launched from the tray."""
    current = dotenv_values(ENV_PATH) if os.path.exists(ENV_PATH) else {}
    try:
        values = _prompt_gui(
            REQUIRED_KEYS, initial=current, title="YT Discord Relay - change API keys",
            intro="Change your keys below. The relay picks them up as soon as you save.",
            cancel_label="Cancel", save_label="Save")
    except Exception as e:
        log(f"[relay] Can't show the change-keys window ({e}).")
        return SETUP_NO_GUI
    if not values:
        return SETUP_CANCELLED
    for name, value in values.items():
        set_key(ENV_PATH, name, value, quote_mode="never")
    return SETUP_SAVED


if __name__ == "__main__" and "--setup" in sys.argv[1:]:
    sys.exit(change_keys_dialog())

ensure_config()
CLIENT_ID = os.getenv("CLIENT_ID")
YT_API_KEY = os.getenv("YT_API_KEY")

rpc = Presence(CLIENT_ID)
rpc_connected = False

# pypresence isn't safe to call concurrently from multiple threads - two
# calls (e.g. an update racing a clear when a tab closes) can stomp on its
# internal event loop and throw "This event loop is already running".
# asyncio.to_thread() hands update_presence/clear_presence off to a thread
# pool, so without this lock two calls really can land at the same time.
_rpc_lock = threading.Lock()

current_video_id = None
current_start_ts = None
was_playing = False

_video_cache = {}
_channel_cache = {}

# Now that the extension can send updates fairly often (5s heartbeat +
# immediate sends on play/pause/video-change), guard against hammering
# Discord's local IPC with calls closer together than this. Discord can
# silently drop/ignore updates that arrive too fast back-to-back.
_MIN_RPC_UPDATE_GAP = 1.0  # seconds
_last_rpc_update_ts = 0.0


# ---------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------

def fmt_time(seconds: int) -> str:
    seconds = max(0, int(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def fmt_count(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    return str(n)


# ---------------------------------------------------------------------
# Discord RPC connection handling
# ---------------------------------------------------------------------

def ensure_rpc():
    global rpc_connected
    if rpc_connected:
        return
    try:
        with _rpc_lock:
            rpc.connect()
        rpc_connected = True
        log("[relay] Connected to Discord.")
    except Exception as e:
        log(f"[relay] Could not connect to Discord: {e}")
        rpc_connected = False


# ---------------------------------------------------------------------
# YouTube Data API metadata (optional)
# ---------------------------------------------------------------------

def fetch_video_metadata(video_id: str) -> dict:
    """Look up like count / channel info from the YouTube Data API, cached
    per video_id. Returns {} if no API key is set or the lookup fails."""
    if not YT_API_KEY:
        return {}
    if video_id in _video_cache:
        return _video_cache[video_id]
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={
                "part": "snippet,statistics",
                "id": video_id,
                "key": YT_API_KEY,
            },
            timeout=5,
        )
        resp.raise_for_status()
        items = resp.json().get("items", [])
        if not items:
            return {}
        item = items[0]
        meta = {
            "channel_id": item["snippet"]["channelId"],
            "channel_title": item["snippet"]["channelTitle"],
            "like_count": item.get("statistics", {}).get("likeCount"),
        }
        _video_cache[video_id] = meta
        return meta
    except Exception as e:
        log(f"[relay] Video metadata fetch failed: {e}")
        return {}


def fetch_channel_metadata(channel_id: str) -> dict:
    """Look up subscriber count / avatar for a channel, cached per channel_id."""
    if not YT_API_KEY or not channel_id:
        return {}
    if channel_id in _channel_cache:
        return _channel_cache[channel_id]
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={
                "part": "snippet,statistics",
                "id": channel_id,
                "key": YT_API_KEY,
            },
            timeout=5,
        )
        resp.raise_for_status()
        items = resp.json().get("items", [])
        if not items:
            return {}
        item = items[0]
        stats = item.get("statistics", {})
        meta = {
            "subscriber_count": None if stats.get("hiddenSubscriberCount") else stats.get("subscriberCount"),
            "avatar_url": item["snippet"]["thumbnails"]["default"]["url"],
        }
        _channel_cache[channel_id] = meta
        return meta
    except Exception as e:
        log(f"[relay] Channel metadata fetch failed: {e}")
        return {}


# ---------------------------------------------------------------------
# Presence update / clear
# ---------------------------------------------------------------------

def update_presence(state: dict):
    global current_video_id, current_start_ts, was_playing, rpc_connected
    global _last_rpc_update_ts

    ensure_rpc()
    if not rpc_connected:
        return

    video_id = state.get("videoId")
    if not isinstance(video_id, str) or not YOUTUBE_ID.match(video_id):
        log(f"[relay] Ignoring update with an invalid video id: {video_id!r}")
        return
    # Built here rather than taken from the message, so the button can only
    # ever point at a YouTube video.
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    title = state["title"][:128] if state["title"] else "YouTube video"
    thumbnail = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    playing = state["playing"]
    current_time = state["currentTime"]
    duration = state.get("duration", 0)

    video_changed = video_id != current_video_id
    resumed = playing and not was_playing

    # Detect seeks: if the reported currentTime drifts too far from what
    # we'd expect given the existing start timestamp, the user skipped
    # around in the video (fwd/back), so we need to resync. Without this,
    # current_start_ts only ever got recalculated on video change or on
    # resuming from pause - a seek while still playing was silently
    # ignored and Discord kept showing the stale elapsed time.
    seeked = False
    if not video_changed and current_start_ts is not None:
        expected_current_time = int(time.time()) - current_start_ts
        if abs(current_time - expected_current_time) > 2:
            seeked = True

    if video_changed or resumed or seeked:
        current_video_id = video_id
        current_start_ts = int(time.time()) - current_time

    was_playing = playing

    # Throttle actual calls to Discord's IPC. This only skips the RPC call
    # itself - our own start-timestamp tracking above still runs every
    # time, so playback position stays accurate even if this particular
    # message gets dropped.
    now = time.time()
    if now - _last_rpc_update_ts < _MIN_RPC_UPDATE_GAP:
        return
    _last_rpc_update_ts = now

    video_meta = fetch_video_metadata(video_id)
    channel_meta = fetch_channel_metadata(video_meta.get("channel_id"))

    status_icon = "▶️" if playing else "⏸️"
    state_parts = [status_icon, f"{fmt_time(current_time)} / {fmt_time(duration)}"]
    if video_meta.get("channel_title"):
        state_parts.append(video_meta["channel_title"])
    state_line = " · ".join(state_parts)[:128]

    small_image = channel_meta.get("avatar_url")
    small_text = None
    if video_meta.get("channel_title"):
        small_text = video_meta["channel_title"]
        if channel_meta.get("subscriber_count") is not None:
            small_text += f" · {fmt_count(channel_meta['subscriber_count'])} subscribers"
        if video_meta.get("like_count") is not None:
            small_text += f" · {fmt_count(video_meta['like_count'])} likes"
        small_text = small_text[:128]

    payload = dict(
        details=title,
        state=state_line,
        large_image=thumbnail,
        large_text=title,
        start=current_start_ts if playing else None,
        buttons=[{"label": "Watch on YouTube", "url": watch_url}],
    )
    if small_image:
        payload["small_image"] = small_image
        payload["small_text"] = small_text

    try:
        with _rpc_lock:
            rpc.update(**payload)
        log(f"[relay] Sent update: '{title}' ({state_line})")
    except (PipeClosed, InvalidID, BrokenPipeError):
        log("[relay] Lost connection to Discord, will reconnect.")
        rpc_connected = False
    except Exception as e:
        log(f"[relay] Update failed: {e}")


def clear_presence():
    global current_video_id, current_start_ts, was_playing, rpc_connected
    current_video_id = None
    current_start_ts = None
    was_playing = False
    if not rpc_connected:
        return
    try:
        with _rpc_lock:
            rpc.clear()
        log("[relay] Cleared presence.")
    except (PipeClosed, InvalidID, BrokenPipeError):
        rpc_connected = False
    except Exception as e:
        log(f"[relay] Clear failed: {e}")


# ---------------------------------------------------------------------
# WebSocket server (talks to the browser extension)
# ---------------------------------------------------------------------

async def handle_client(websocket):
    log("[relay] Extension connected.")
    try:
        async for message in websocket:
            try:
                state = json.loads(message)
            except json.JSONDecodeError:
                continue

            if state.get("type") == "stop":
                await asyncio.to_thread(clear_presence)
            elif state.get("type") == "update":
                await asyncio.to_thread(update_presence, state)
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        log("[relay] Extension disconnected.")
        await asyncio.to_thread(clear_presence)


async def main():
    try:
        server = await websockets.serve(handle_client, HOST, PORT, origins=ALLOWED_ORIGINS)
    except OSError as e:
        # Usually a second copy started from the app menu; the first one
        # keeps working, so this one just leaves.
        log(f"[relay] Port {PORT} is already in use ({e}). "
            f"The relay is probably running already; exiting.")
        os._exit(1)
    log(f"[relay] ytdc relay {APP_VERSION} listening on ws://{HOST}:{PORT}")
    await asyncio.to_thread(ensure_rpc)
    await server.serve_forever()


# ---------------------------------------------------------------------
# Changing API keys while running
# ---------------------------------------------------------------------

_change_keys_lock = threading.Lock()


def apply_new_keys():
    """Re-read .env and switch to the new keys without restarting."""
    global CLIENT_ID, YT_API_KEY, rpc, rpc_connected, _last_rpc_update_ts
    values = dotenv_values(ENV_PATH)
    new_client_id = (values.get("CLIENT_ID") or "").strip()
    new_yt_key = (values.get("YT_API_KEY") or "").strip()

    if new_yt_key != YT_API_KEY:
        YT_API_KEY = new_yt_key
        os.environ["YT_API_KEY"] = new_yt_key
        _video_cache.clear()
        _channel_cache.clear()
        log("[relay] YouTube API key updated.")

    if new_client_id != CLIENT_ID:
        CLIENT_ID = new_client_id
        os.environ["CLIENT_ID"] = new_client_id
        with _rpc_lock:
            try:
                if rpc_connected:
                    rpc.clear()
                rpc.close()
            except Exception:
                pass
            rpc = Presence(CLIENT_ID)
            rpc_connected = False
            # let the next heartbeat from the extension (<=5s) go straight out
            _last_rpc_update_ts = 0.0
        log("[relay] Discord Application ID updated; reconnecting on the next update.")


def _self_command(*args):
    """Command line that starts this relay again (script or built executable)."""
    if _frozen:
        return [sys.executable, *args]
    return [sys.executable, os.path.abspath(__file__), *args]


def _run_change_keys():
    if not _change_keys_lock.acquire(blocking=False):
        return  # window already open
    try:
        code = subprocess.call(_self_command("--setup"))
        if code == SETUP_SAVED:
            apply_new_keys()
        elif code == SETUP_NO_GUI:
            log(f"[relay] Opening {ENV_PATH} to edit by hand instead; "
                f"restart the relay after saving it.")
            open_path(ENV_PATH)
    except Exception as e:
        log(f"[relay] Change API keys failed: {e}")
    finally:
        _change_keys_lock.release()


def _change_keys(icon=None, item=None):
    # Run in its own thread: the window is a separate process, and waiting
    # for it here would freeze the tray menu.
    threading.Thread(target=_run_change_keys, daemon=True).start()


# ---------------------------------------------------------------------
# Browser extension
# ---------------------------------------------------------------------

def _folder_digest(folder: str) -> str:
    h = hashlib.sha256()
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(root, name)
            h.update(os.path.relpath(full, folder).encode() + b"\0")
            with open(full, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def extension_dir() -> str:
    """Folder to pick in Chrome/Edge/Opera's "Load unpacked". A build keeps a
    copy in the data folder, because its own folder can vanish (the AppImage
    mount changes every run) or be replaced by an update; the copy is
    refreshed whenever the bundled extension changes."""
    if not _frozen:
        return os.path.abspath(os.path.join(_program_dir, os.pardir, "ext"))
    bundled = os.path.join(RESOURCE_DIR, "extension")
    copy = os.path.join(DATA_DIR, "extension")
    if not os.path.isdir(copy) or _folder_digest(copy) != _folder_digest(bundled):
        shutil.rmtree(copy, ignore_errors=True)
        shutil.copytree(bundled, copy)
        log(f"[relay] Extension copied to {copy}")
    return copy


def _open_extension_folder(icon=None, item=None):
    try:
        open_path(extension_dir())
    except Exception as e:
        log(f"[relay] Could not open the extension folder: {e}")


def _open_firefox_addon(icon=None, item=None):
    try:
        open_path(FIREFOX_ADDON_URL)
    except Exception as e:
        log(f"[relay] Could not open {FIREFOX_ADDON_URL}: {e}")


# ---------------------------------------------------------------------
# System tray icon
# ---------------------------------------------------------------------

def _make_icon_image():
    try:
        return Image.open(ICON_PATH).convert("RGBA")
    except Exception as e:
        log(f"[relay] Could not load icon.png ({e}), using fallback icon.")
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((4, 4, 60, 60), fill=(230, 30, 30, 255))
        draw.polygon([(24, 18), (24, 46), (48, 32)], fill=(255, 255, 255, 255))
        return img


def open_path(path: str):
    """Open a file, folder or URL with the OS default app (Windows, macOS, Linux)."""
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        # A PyInstaller build on Linux sets LD_LIBRARY_PATH to its bundled
        # libs, which can break the system app xdg-open launches.
        env = dict(os.environ)
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if getattr(sys, "frozen", False):
            env.pop("LD_LIBRARY_PATH", None)
            if orig:
                env["LD_LIBRARY_PATH"] = orig
        subprocess.Popen(["xdg-open", path], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _open_log(icon=None, item=None):
    try:
        open_path(LOG_PATH)
    except Exception as e:
        log(f"[relay] Could not open log: {e}")


_tray_icon = None


def shutdown(reason: str):
    log(f"[relay] Exiting ({reason}).")
    try:
        if rpc_connected:
            with _rpc_lock:
                rpc.clear()
    except Exception:
        pass
    try:
        if _tray_icon:
            _tray_icon.stop()
    except Exception:
        pass
    os._exit(0)


def _quit(icon, item):
    shutdown("tray icon")


def _route_signals_through_glib(icon):
    """The GTK/AppIndicator tray backends sit in GLib's main loop, where
    Python's own signal handlers never get to run, and pystray resets Ctrl+C
    to "just die" when it starts. Either way Ctrl+C or `kill` would end the
    relay without clearing the Discord status, so let GLib deliver them.
    Called from the tray's setup callback, i.e. after pystray's reset."""
    if not type(icon).__module__.endswith(("_appindicator", "_gtk")):
        return
    try:
        from gi.repository import GLib
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, lambda *_: shutdown("signal"))
    except Exception as e:
        log(f"[relay] Could not hook Ctrl+C into the tray loop: {e}")


def run_tray() -> bool:
    """Show the tray icon and block until quit. Returns False if this system
    can't show a tray icon, so the caller can keep running without one."""
    global _tray_icon
    try:
        # Importing pystray picks a backend and, on Linux, connects to the
        # display - it raises when there is none (SSH, headless, no tray).
        import pystray
    except Exception as e:
        log(f"[relay] No tray icon available ({e}). Running without it; press Ctrl+C to quit.")
        return False

    menu = pystray.Menu(
        pystray.MenuItem(f"YT Discord Relay {APP_VERSION} · port {PORT}", None, enabled=False),
        # default=True: backends without a menu (plain X11) open the log on click
        pystray.MenuItem("Open log", _open_log, default=True),
        pystray.MenuItem("Change API Keys", _change_keys),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Get Firefox extension", _open_firefox_addon),
        pystray.MenuItem("Open Chrome extension folder", _open_extension_folder),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", _quit),
    )
    _tray_icon = pystray.Icon("ytdc-relay", _make_icon_image(), "YT Discord Relay", menu)
    if not _tray_icon.HAS_MENU:
        log("[relay] This tray backend has no menu: click the icon to open the log, "
            "Ctrl+C to quit. Install PyGObject for the full menu (see README).")
    def setup(icon):
        icon.visible = True  # what pystray does when no setup is given
        _route_signals_through_glib(icon)

    try:
        _tray_icon.run(setup=setup)  # blocks; keeps the process alive
    except KeyboardInterrupt:
        # PyGObject turns Ctrl+C inside the GTK loop into this exception
        shutdown("signal")
    except Exception as e:
        log(f"[relay] Tray icon failed ({e}). Running without it; press Ctrl+C to quit.")
        _tray_icon = None
        return False
    return True


if __name__ == "__main__":
    # Ctrl+C in the terminal, or `kill` / logout on Linux: clear presence first.
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: shutdown("signal"))
        except (ValueError, OSError):
            pass

    relay_thread = threading.Thread(target=lambda: asyncio.run(main()), daemon=True)
    relay_thread.start()
    if not run_tray():
        # No tray: keep the main thread alive in short sleeps so Ctrl+C
        # still gets through.
        while relay_thread.is_alive():
            relay_thread.join(0.5)
