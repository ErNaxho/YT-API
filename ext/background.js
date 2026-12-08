// YouTube Discord Presence - background script
// Owns the WebSocket to the local relay (relay.py). Content scripts in
// YouTube tabs send their video state here over a runtime port.
//
// Runs as a service worker in Chrome and as an event page in Firefox
// (see "background" in manifest.json), so it only uses APIs both support.

const RELAY_URL = "ws://127.0.0.1:13337";
const RECONNECT_MS = 3000;

let ws = null;
let reconnectTimer = null;

// The tab whose state is shown in Discord, and the last state it sent.
let ownerPort = null;
let ownerState = null;

function connect() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }
  try {
    ws = new WebSocket(RELAY_URL);
  } catch (e) {
    scheduleReconnect();
    return;
  }

  ws.onopen = () => {
    // fresh connection -> push whatever is currently showing
    if (ownerState) relaySend(ownerState);
  };
  ws.onclose = () => {
    ws = null;
    scheduleReconnect();
  };
  ws.onerror = () => {
    // onclose fires right after and handles the reconnect
  };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connect();
  }, RECONNECT_MS);
}

function relaySend(state) {
  if (!ws || ws.readyState !== WebSocket.OPEN) {
    connect();
    return;
  }
  ws.send(JSON.stringify(state));
}

// Decide whether a message from `port` should drive the presence.
// A tab takes over when it starts playing, or when nobody owns it yet.
// Other tabs (e.g. a paused video, or the YouTube homepage sending "stop")
// can't overwrite what the owning tab is showing.
function handleState(port, state) {
  const isOwner = port === ownerPort;

  if (state.type === "update") {
    if (isOwner || !ownerPort || state.playing) {
      ownerPort = port;
      ownerState = state;
      relaySend(state);
    }
    return;
  }

  if (state.type === "stop" && isOwner) {
    ownerPort = null;
    ownerState = null;
    relaySend({ type: "stop" });
  }
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "ytdc") return;

  port.onMessage.addListener((state) => handleState(port, state));

  // Tab closed, reloaded, or navigated off YouTube
  port.onDisconnect.addListener(() => {
    if (port === ownerPort) {
      ownerPort = null;
      ownerState = null;
      relaySend({ type: "stop" });
    }
  });
});

connect();
