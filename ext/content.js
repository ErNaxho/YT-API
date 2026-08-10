// YouTube Discord Presence - content script
// Watches the current YouTube tab and streams video state to a local relay
// (relay.py) over WebSocket, which pushes it into Discord Rich Presence.

const RELAY_URL = "ws://127.0.0.1:13337";
const POLL_MS = 2000;

let ws = null;
let wsReady = false;
let lastSentKey = null; // dedupe identical updates
let pollTimer = null;

function connect() {
  try {
    ws = new WebSocket(RELAY_URL);
  } catch (e) {
    scheduleReconnect();
    return;
  }

  ws.onopen = () => {
    wsReady = true;
    lastSentKey = null; // force a fresh update once connected
  };

  ws.onclose = () => {
    wsReady = false;
    scheduleReconnect();
  };

  ws.onerror = () => {
    // onclose will fire right after; just let that handle reconnect
  };
}

function scheduleReconnect() {
  setTimeout(connect, 3000);
}

function send(payload) {
  if (!wsReady || ws.readyState !== WebSocket.OPEN) return;
  ws.send(JSON.stringify(payload));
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

function tick() {
  const state = collectState();
  // Dedupe: only send if something meaningful changed (video, title, play state)
  const key =
    state.type === "stop"
      ? "stop"
      : `${state.videoId}|${state.title}|${state.playing}`;
  if (key !== lastSentKey) {
    lastSentKey = key;
    send(state);
  }
}

// Poll periodically to catch play/pause and SPA navigation changes
pollTimer = setInterval(tick, POLL_MS);

// YouTube fires these custom events on client-side navigation
document.addEventListener("yt-navigate-finish", () => {
  lastSentKey = null;
  setTimeout(tick, 500); // give the DOM a moment to update title/video element
});

// Tell the relay to clear presence when the tab/page is closed
window.addEventListener("beforeunload", () => {
  send({ type: "stop" });
});

connect();