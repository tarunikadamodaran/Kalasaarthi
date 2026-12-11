const DB_NAME = "kalasaarthi-offline";
const STORE_NAME = "drafts";
const DB_VERSION = 1;

/**
 * @typedef {object} OfflineDraft
 * @property {string} id
 * @property {string} language
 * @property {string} transcriptHint
 * @property {Blob | null} imageBlob
 * @property {Blob | null} voiceBlob
 * @property {string} createdAt
 */

/**
 * Open the IndexedDB database for offline artisan drafts.
 * @returns {Promise<IDBDatabase>}
 */
function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/**
 * Queue a draft offline in IndexedDB and request Background Sync when supported.
 * @param {OfflineDraft} draft
 * @returns {Promise<void>}
 */
export async function enqueueOfflineDraft(draft) {
  const db = await openDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).put(draft);
    tx.oncomplete = () => resolve(undefined);
    tx.onerror = () => reject(tx.error);
  });
  db.close();

  if ("serviceWorker" in navigator) {
    try {
      const reg = await navigator.serviceWorker.ready;
      const syncReg = /** @type {{ sync?: { register: (tag: string) => Promise<void> } }} */ (
        /** @type {unknown} */ (reg)
      );
      if (syncReg.sync) {
        await syncReg.sync.register("kalasaarthi-draft-sync");
      }
    } catch {
      // Background Sync optional; falls back to online event flush
    }
  }
}

/**
 * List all queued offline drafts.
 * @returns {Promise<OfflineDraft[]>}
 */
export async function listOfflineDrafts() {
  const db = await openDb();
  const items = await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).getAll();
    req.onsuccess = () => resolve(/** @type {OfflineDraft[]} */ (req.result || []));
    req.onerror = () => reject(req.error);
  });
  db.close();
  return items;
}

/**
 * Remove a synced draft from IndexedDB.
 * @param {string} id
 * @returns {Promise<void>}
 */
export async function removeOfflineDraft(id) {
  const db = await openDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    tx.objectStore(STORE_NAME).delete(id);
    tx.oncomplete = () => resolve(undefined);
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}
