// Where finished builds, the queue, the measured speed, stills and clips live: IndexedDB
// `hexgenie-arena`, or plain memory when the browser refuses it (then `persistent` is false and
// `reason` says why, so the page can tell the player nothing will survive a reload).
export const STORES = Object.freeze(['builds', 'queue', 'speed', 'stills', 'clips'])

const request = req => new Promise((resolve, reject) => {
  req.onsuccess = () => resolve(req.result)
  req.onerror = () => reject(req.error)
})

function openDatabase(idb, name) {
  if (!idb) return Promise.reject(new Error('IndexedDB is not available'))
  return new Promise((resolve, reject) => {
    const req = idb.open(name, 1)
    req.onupgradeneeded = () => { for (const name of STORES) if (!req.result.objectStoreNames.contains(name)) req.result.createObjectStore(name) }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
    req.onblocked = () => reject(new Error('IndexedDB is blocked by another tab'))
  })
}

function memory(reason) {
  const maps = Object.fromEntries(STORES.map(name => [name, new Map()]))
  const map = name => { if (!Object.hasOwn(maps, name)) throw new Error(`unknown store: ${name}`); return maps[name] }
  return {
    persistent: false, reason,
    put: async (name, key, value) => { map(name).set(key, structuredClone(value)) },
    get: async (name, key) => structuredClone(map(name).get(key)),
    all: async name => [...map(name).values()].map(value => structuredClone(value)),
    remove: async (name, key) => { map(name).delete(key) },
  }
}

/** openStore(idb?, name?): another place keeps its own things under another name.
 *  -> {persistent, reason, put(store,key,value), get(store,key), all(store), remove(store,key)} */
export async function openStore(...given) {
  let db
  // Even reading globalThis.indexedDB throws in some locked-down frames.
  try { db = await openDatabase(given.length ? given[0] : globalThis.indexedDB, given[1] ?? 'hexgenie-arena') } catch (error) { return memory(String(error?.message || error)) }
  const transact = (name, mode, act) => new Promise((resolve, reject) => {
    if (!STORES.includes(name)) return reject(new Error(`unknown store: ${name}`))
    const tx = db.transaction(name, mode)
    const result = request(act(tx.objectStore(name)))
    // Resolve on commit, not on request success: a quota failure aborts after the request succeeds.
    tx.oncomplete = () => result.then(resolve, reject)
    tx.onerror = tx.onabort = () => reject(tx.error || new Error('the storage write was aborted'))
  })
  return {
    persistent: true, reason: null,
    put: async (name, key, value) => { await transact(name, 'readwrite', store => store.put(value, key)) },
    get: (name, key) => transact(name, 'readonly', store => store.get(key)),
    all: name => transact(name, 'readonly', store => store.getAll()),
    remove: async (name, key) => { await transact(name, 'readwrite', store => store.delete(key)) },
  }
}
