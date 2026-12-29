import { readStoredUser } from './currentUser';
import { logger } from './logger';
import { CONTENT, dbDelete, dbGet, dbGetAll, dbPut, offlineStorageAvailable } from './offlineDb';

// With a saved copy at hand, don't make the user wait longer than this for a
// connection that barely works.
export const SLOW_NETWORK_MS = 5000;

const DONE_FIELD = { checkpoint: 'visited', task: 'completed' };

const prefixOf = (userId, kind, raceId, teamId) => `${userId}|${kind}|${raceId}|${teamId}|`;

async function findCopy(prefix, language) {
  try {
    const exact = await dbGet(CONTENT, prefix + language);
    if (exact) return exact;
    // Another language is still better than nothing.
    return (await dbGetAll(CONTENT)).find(entry => entry.key.startsWith(prefix)) ?? null;
  } catch (err) {
    logger.warn('OFFLINE', 'Failed to read saved content', err?.message || err);
    return null;
  }
}

/**
 * Load a team's checkpoints or tasks with `fetcher` and keep a copy in the
 * device. When the server can't be reached (or is very slow), return the copy.
 * Refusals (e.g. 403 outside the showing window) are passed on, never masked.
 */
export async function loadWithOfflineCopy({ kind, raceId, teamId, language }, fetcher) {
  const userId = readStoredUser()?.id;
  if (!offlineStorageAvailable() || !userId) return fetcher();

  const prefix = prefixOf(userId, kind, raceId, teamId);
  const network = fetcher().then(async (data) => {
    if (Array.isArray(data)) {
      try {
        await dbPut(CONTENT, { key: prefix + (language || ''), items: data, savedAt: Date.now() });
      } catch (err) {
        logger.warn('OFFLINE', 'Failed to save content for offline use', err?.message || err);
      }
    }
    return data;
  });

  let timer;
  const slow = new Promise((resolve) => { timer = setTimeout(() => resolve('slow'), SLOW_NETWORK_MS); });
  try {
    const first = await Promise.race([network, slow]);
    if (first !== 'slow') return first;
    const copy = await findCopy(prefix, language || '');
    if (!copy) return await network;
    network.catch(() => undefined);
    logger.info('OFFLINE', 'Slow connection, using saved content', { kind, raceId });
    return copy.items;
  } catch (err) {
    if (err?.status && err.status < 500) throw err;
    const copy = await findCopy(prefix, language || '');
    if (!copy) throw err;
    logger.info('OFFLINE', 'No connection, using saved content', { kind, raceId });
    return copy.items;
  } finally {
    clearTimeout(timer);
  }
}

/** Whether both checkpoints and tasks of the race are saved in this device. */
export async function isRaceSaved(raceId, teamId) {
  const userId = readStoredUser()?.id;
  if (!offlineStorageAvailable() || !userId) return false;
  const copies = await Promise.all(
    Object.keys(DONE_FIELD).map(kind => findCopy(prefixOf(userId, kind, raceId, teamId), '')),
  );
  return copies.every(Boolean);
}

/** A saved log reached the server: show it as done in the copies as well. */
export async function markDoneInCopies({ userId, kind, raceId, teamId, itemId }) {
  const prefix = prefixOf(userId, kind, raceId, teamId);
  const entries = (await dbGetAll(CONTENT)).filter(entry => entry.key.startsWith(prefix));
  await Promise.all(entries.map(entry => dbPut(CONTENT, {
    ...entry,
    items: entry.items.map(item => (item.id === itemId ? { ...item, [DONE_FIELD[kind]]: true } : item)),
  })));
}

export async function clearOfflineContent() {
  const entries = await dbGetAll(CONTENT);
  await Promise.all(entries.map(entry => dbDelete(CONTENT, entry.key)));
}
