// Small IndexedDB wrapper for data that must survive without a connection:
// - "logs": visits and task completions made in the field, waiting to be sent
// - "content": the last downloaded checkpoints and tasks
const DB_NAME = 'race-app-offline';
const DB_VERSION = 1;
export const LOGS = 'logs';
export const CONTENT = 'content';

let dbPromise = null;

export const offlineStorageAvailable = () => typeof indexedDB !== 'undefined' && indexedDB !== null;

function openDb() {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(LOGS, { keyPath: 'key' });
      request.result.createObjectStore(CONTENT, { keyPath: 'key' });
    };
    request.onsuccess = () => {
      const db = request.result;
      // The browser may drop the connection (iOS does after a while in the
      // background); the next operation then opens a new one.
      db.onclose = () => { dbPromise = null; };
      db.onversionchange = () => { db.close(); dbPromise = null; };
      resolve(db);
    };
    request.onerror = () => reject(request.error);
  });
  dbPromise.catch(() => { dbPromise = null; });
  return dbPromise;
}

async function runOnce(store, mode, operation) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, mode);
    const request = operation(tx.objectStore(store));
    // Resolve on commit, not on request success: only then is the data safe.
    tx.oncomplete = () => resolve(request.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error('Storage transaction aborted'));
  });
}

async function run(store, mode, operation) {
  try {
    return await runOnce(store, mode, operation);
  } catch (err) {
    if (err?.name === 'QuotaExceededError') throw err;
    // Most likely a dropped connection: try once more with a new one.
    dbPromise = null;
    return runOnce(store, mode, operation);
  }
}

export const dbPut = (store, value) => run(store, 'readwrite', s => s.put(value));
export const dbGet = (store, key) => run(store, 'readonly', s => s.get(key));
export const dbGetAll = (store) => run(store, 'readonly', s => s.getAll());
export const dbDelete = (store, key) => run(store, 'readwrite', s => s.delete(key));
