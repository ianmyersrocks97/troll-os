/* Isolated-world top-frame adapter. Registered once before the first load; starts INERT (no capability).
   The host delivers a fresh capability after the exact page has COMMITTED, through __hgKioskInstall (isolated
   world only: page scripts cannot see it). Until then every call is answered "not_ready" locally. */
(function () {
  var CAP = null;
  var pendingCoord = Object.create(null);
  var pendingSway = Object.create(null);
  function post(handler, payload) {
    var h = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers[handler];
    if (!h || typeof h.postMessage !== "function") return false;
    h.postMessage(payload);
    return true;
  }
  function fail(id, cap, error) {
    document.dispatchEvent(new CustomEvent("hg-kiosk-reply", {detail: JSON.stringify({v: 1, id: id, cap: cap || "", ok: false, result: null, error: error})}));
  }
  function onCall(ev) {
    var raw = ev && ev.detail;
    var msg;
    try { msg = typeof raw === "string" ? JSON.parse(raw) : raw; } catch (e) { return; }
    if (!msg || typeof msg !== "object" || typeof msg.id !== "string") return;
    if (CAP === null) { fail(msg.id, "", "not_ready"); return; }
    var handler = msg.handler === "hgSway" ? "hgSway" : "hg";
    var payload;
    if (handler === "hgSway") {
      payload = {v: 1, id: msg.id, cap: CAP, op: String(msg.op || "")};
      pendingSway[msg.id] = 1;
    } else {
      payload = {v: 1, id: msg.id, cap: CAP, method: String(msg.method || "GET"), path: String(msg.path || ""), body: msg.body == null ? null : msg.body};
      pendingCoord[msg.id] = 1;
    }
    if (!post(handler, payload)) fail(msg.id, CAP, "disconnect");
  }
  window.__hgKioskReply = function (reply) {
    var msg = reply;
    if (typeof reply === "string") {
      try { msg = JSON.parse(reply); } catch (e) { return; }
    }
    if (!msg || typeof msg !== "object" || CAP === null) return;
    if (msg.cap !== CAP) return;
    var bag = Object.prototype.hasOwnProperty.call(pendingSway, msg.id) ? pendingSway : pendingCoord;
    if (!Object.prototype.hasOwnProperty.call(bag, msg.id)) return;
    delete pendingCoord[msg.id];
    delete pendingSway[msg.id];
    document.dispatchEvent(new CustomEvent("hg-kiosk-reply", {detail: JSON.stringify(msg)}));
  };
  window.__hgKioskInstall = function (cap, generation) {
    if (typeof cap !== "string" || !cap) return false;
    gestureUntil = 0;
    CAP = cap;  // a later install (new COMMITTED) replaces the old capability and drops pending requests
    pendingCoord = Object.create(null);
    pendingSway = Object.create(null);
    document.documentElement.setAttribute("data-hg-kiosk", "1");
    document.dispatchEvent(new CustomEvent("hg-kiosk-ready", {detail: String(generation)}));
    return true;
  };
  document.addEventListener("hg-kiosk-call", onCall);
  // Only a recent, real interaction may offer a draft to the native window.
  // This channel has no submit operation, reply, user identity or route field.
  var gestureUntil = 0;
  function rememberGesture(ev) {
    if (CAP === null || ev.isTrusted !== true || ev.repeat) return;
    if (ev.type === "click" ? ev.button !== 0 : ev.key !== "Enter" && ev.key !== " ") return;
    gestureUntil = performance.now() + 1200;
  }
  document.addEventListener("click", rememberGesture, true);
  document.addEventListener("keydown", rememberGesture, true);
  document.addEventListener("hg-kiosk-intent", function (ev) {
    if (CAP === null || !gestureUntil || performance.now() > gestureUntil) return;
    gestureUntil = 0;
    if (typeof ev.detail !== "string" || ev.detail.length > 4096) return;
    post("hgIntent", {v: 1, cap: CAP, text: ev.detail});
  });
  try { document.documentElement.setAttribute("data-hg-kiosk", "0"); } catch (e) {}
})();
