// YouTube Discord Presence - content script
// Watches the current YouTube tab and reports video state to background.js,
// which forwards it to the local relay (relay.py) and Discord Rich Presence.

// Content scripts can't reliably open a localhost WebSocket from youtube.com
// (Chrome's local-network restrictions, Firefox's page CSP), so the socket
// lives in background.js and this script only reports state to it.
const HEARTBEAT_MS = 5000;   // periodic "keep timestamp in sync" send
const MIN_EVENT_GAP_MS = 3000; // floor between event-triggered direct sends
const RECONNECT_MS = 1000;

let port = null;
let heartbeatTimer = null;
let lastSentAt = 0;
let lastKey = null; // dedupe key, only used to know if state actually changed
let currentVideoEl = null;
let extensionGone = false;

function connect() {
  if (extensionGone) return;
  try {
    port = chrome.runtime.connect({ name: "ytdc" });
  } catch (e) {
    // "Extension context invalidated": the extension was reloaded or
    // removed; this copy of the script is orphaned, so shut it down.
    shutdown();
    return;
  }

  port.onDisconnect.addListener(() => {
    port = null;
    // Chrome stops idle service workers and Firefox unloads idle event
    // pages; reconnecting wakes the background script back up.
    setTimeout(() => {
      connect();
      lastKey = null;
      sendDirect(true);
    }, RECONNECT_MS);
  });
}

function shutdown() {
  extensionGone = true;
  port = null;
  if (heartbeatTimer) clearInterval(heartbeatTimer);
}

function rawSend(payload) {
  if (extensionGone) return false;
  if (!port) connect();
  if (!port) return false;
  try {
    port.postMessage(payload);
  } catch (e) {
    port = null;
    return false;
  }
  lastSentAt = Date.now();
  return true;
}

function getVideoId(url) {
  try {
    const u = new URL(url);
    if (u.hostname.includes("youtu.be")) {
      return u.pathname.slice(1);
    }
    return u.searchParams.get("v");
  } catch (e) {
    return null;
  }
}

function getTitle() {
  const el = document.querySelector(
    "h1.ytd-watch-metadata yt-formatted-string, h1.title yt-formatted-string, #title h1"
  );
  if (el && el.textContent.trim()) return el.textContent.trim();
  // fallback to document.title, stripping the trailing " - YouTube"
  return document.title.replace(/ - YouTube$/, "").trim();
}

function collectState() {
  const url = location.href;
  const videoId = getVideoId(url);

  if (!videoId || !location.pathname.startsWith("/watch")) {
    return { type: "stop" };
  }

  const video = document.querySelector("video");
  const title = getTitle();
  const playing = video ? !video.paused && !video.ended : false;
  const currentTime = video ? video.currentTime : 0;
  const duration = video ? video.duration : 0;

  return {
    type: "update",
    videoId,
    title,
    url: `https://www.youtube.com/watch?v=${videoId}`,
    thumbnail: `https://img.youtube.com/vi/${videoId}/hqdefault.jpg`,
    playing,
    currentTime: Math.floor(currentTime || 0),
    duration: Math.floor(duration || 0),
  };
}

function stateKey(state) {
  return state.type === "stop"
    ? "stop"
    : `${state.videoId}|${state.title}|${state.playing}`;
}

// Heartbeat: fires every HEARTBEAT_MS regardless of whether anything
// changed, so the timestamp/progress the relay sees stays fresh.
function sendHeartbeat() {
  const state = collectState();
  lastKey = stateKey(state);
  rawSend(state);
}

// Direct send: used for discrete events (video change, play, pause,
// entering a video). Always includes the current timestamp.
// `force` bypasses the MIN_EVENT_GAP_MS floor (used for things like the
// very first send after connecting, or a genuine video change).
function sendDirect(force = false) {
  const state = collectState();
  const key = stateKey(state);

  const elapsedSinceLastSend = Date.now() - lastSentAt;
  if (!force && elapsedSinceLastSend < MIN_EVENT_GAP_MS) {
    // Too soon after the last send; the next heartbeat (max 5s away)
    // will pick up this state anyway, but if the key actually changed
    // we still want it to go out once the floor clears.
    if (key !== lastKey) {
      setTimeout(() => sendDirect(true), MIN_EVENT_GAP_MS - elapsedSinceLastSend);
    }
    return;
  }

  lastKey = key;
  rawSend(state);
}

function resetHeartbeat() {
  if (heartbeatTimer) clearInterval(heartbeatTimer);
  heartbeatTimer = setInterval(sendHeartbeat, HEARTBEAT_MS);
}

function attachVideoListeners() {
  const video = document.querySelector("video");
  if (!video || video === currentVideoEl) return;

  currentVideoEl = video;
  video.addEventListener("play", () => sendDirect(true));
  video.addEventListener("pause", () => sendDirect(true));
  video.addEventListener("seeked", () => sendDirect(true));
}

// Closing the tab or leaving YouTube disconnects the port, and
// background.js clears the presence when that happens.

// YouTube fires this custom event on client-side navigation (new video,
// or leaving /watch entirely)
document.addEventListener("yt-navigate-finish", () => {
  lastKey = null;
  setTimeout(() => {
    attachVideoListeners();
    sendDirect(true); // video change -> always send immediately
  }, 500); // give the DOM a moment to update title/video element
});

// Initial load (e.g. page opened directly on a /watch URL)
connect();
attachVideoListeners();
sendDirect(true);
resetHeartbeat();
