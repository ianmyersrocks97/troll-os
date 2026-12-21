/* Isolated-world top-frame adapter. Capability is substituted by the host. */
(function () {
  var CAP = "__HG_CAP__";
  var pendingCoord = Object.create(null);
  var pendingSway = Object.create(null);
  function post(handler, payload) {
    var h = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers[handler];
    if (!h || typeof h.postMessage !== "function") return false;
    h.postMessage(payload);
    return true;
  }
  function onCall(ev) {
    var raw = ev && ev.detail;
    var msg;
    try { msg = typeof raw === "string" ? JSON.parse(raw) : raw; } catch (e) { return; }
    if (!msg || typeof msg !== "object" || typeof msg.id !== "string") return;
    var handler = msg.handler === "hgSway" ? "hgSway" : "hg";
    var payload;
    if (handler === "hgSway") {
      payload = {v: 1, id: msg.id, cap: CAP, op: String(msg.op || "")};
      pendingSway[msg.id] = 1;
    } else {
      payload = {v: 1, id: msg.id, cap: CAP, method: String(msg.method || "GET"), path: String(msg.path || ""), body: msg.body == null ? null : msg.body};
      pendingCoord[msg.id] = 1;
    }
    if (!post(handler, payload)) {
      document.dispatchEvent(new CustomEvent("hg-kiosk-reply", {detail: JSON.stringify({v: 1, id: msg.id, cap: CAP, ok: false, result: null, error: "disconnect"})}));
    }
  }
  window.__hgKioskReply = function (reply) {
    var msg = reply;
    if (typeof reply === "string") {
      try { msg = JSON.parse(reply); } catch (e) { return; }
    }
    if (!msg || typeof msg !== "object") return;
    if (msg.cap !== CAP) return;
    var bag = Object.prototype.hasOwnProperty.call(pendingSway, msg.id) ? pendingSway : pendingCoord;
    if (!Object.prototype.hasOwnProperty.call(bag, msg.id)) return;
    delete pendingCoord[msg.id];
    delete pendingSway[msg.id];
    document.dispatchEvent(new CustomEvent("hg-kiosk-reply", {detail: JSON.stringify(msg)}));
  };
  document.addEventListener("hg-kiosk-call", onCall);
  document.documentElement.setAttribute("data-hg-kiosk", "1");
  document.dispatchEvent(new CustomEvent("hg-kiosk-ready", {detail: "1"}));
})();
