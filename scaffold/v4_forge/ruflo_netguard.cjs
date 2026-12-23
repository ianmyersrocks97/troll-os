'use strict';
// Preloaded into the pinned Ruflo node process (NODE_OPTIONS, so child nodes inherit it): refuse any TCP
// connection that is not loopback. A JavaScript-level fence, not a kernel one; native code bypasses it.
const net = require('net');
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  let a = args;
  if (Array.isArray(a[0])) a = a[0]; // net.connect passes its normalized [options, cb] array
  const o = typeof a[0] === 'object' && a[0] !== null ? a[0]
    : typeof a[0] === 'number' || /^\d+$/.test(a[0]) ? { port: a[0], host: typeof a[1] === 'string' ? a[1] : 'localhost' }
      : { path: a[0] };
  const host = String(o.host || 'localhost').toLowerCase();
  if (!o.path && !['127.0.0.1', '::1', 'localhost'].includes(host)) {
    // Fail like a real connect error: a synchronous throw leaves fetch() pending forever.
    process.nextTick(() => this.destroy(new Error('HIVE netguard refused non-loopback connection to ' + host)));
    return this;
  }
  return connect.apply(this, args);
};
