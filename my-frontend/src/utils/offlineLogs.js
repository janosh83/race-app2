import { raceApi } from '../services/raceApi';

import { readStoredUser } from './currentUser';
import { logger } from './logger';
import { markDoneInCopies } from './offlineContent';
import { dbDelete, dbGet, dbGetAll, dbPut, LOGS, offlineStorageAvailable } from './offlineDb';

// Checkpoint visits and task completions are saved in the device first and
// then sent, so a weak or missing connection can't lose them. They stay saved
// until the server confirms them. The server checks the logging window when a
// log arrives, so logs must be sent before logging closes.

export const OFFLINE_LOGS_EVENT = 'offline-logs-changed';
// How long the user waits for the server before "saved in your phone" is
// shown instead; sending goes on in the background.
export const FOREGROUND_WAIT_MS = 10_000;
const UPLOAD_TIMEOUT_MS = 90_000;
const SYNC_LOCK_NAME = 'race-app-offline-sync';

const SENDERS = {
  checkpoint: { idField: 'checkpoint_id', send: (...args) => raceApi.logVisitWithImage(...args) },
  task: { idField: 'task_id', send: (...args) => raceApi.logTaskWithImage(...args) },
};

const keyOf = ({ userId, kind, raceId, teamId, itemId }) => [userId, kind, raceId, teamId, itemId].join('|');

// `sent` is the log the server has just confirmed, if any.
function notify(sent = null) {
  window.dispatchEvent(new CustomEvent(OFFLINE_LOGS_EVENT, { detail: { sent } }));
}

function send({ kind, raceId, teamId, itemId, position }, image, options) {
  const { idField, send: sendLog } = SENDERS[kind];
  const formData = new FormData();
  formData.append(idField, itemId);
  formData.append('team_id', teamId);
  if (position) {
    formData.append('user_latitude', position.latitude);
    formData.append('user_longitude', position.longitude);
  }
  if (image) formData.append('image', image);
  return options ? sendLog(raceId, formData, options) : sendLog(raceId, formData);
}

function uploadTimeout() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), UPLOAD_TIMEOUT_MS);
  return { signal: controller.signal, clear: () => clearTimeout(timer) };
}

// The server looked at the log and refused it; sending it again unchanged
// won't help. Anything else (no connection, expired session, server error or
// overload) is worth another try later.
const isRefusal = (err) => err?.status >= 400 && err.status < 500 && ![401, 408, 409, 429].includes(err.status);

/** The current user's saved logs, oldest first. */
export async function listLogs() {
  const userId = readStoredUser()?.id;
  if (!offlineStorageAvailable() || !userId) return [];
  try {
    return (await dbGetAll(LOGS)).filter(log => log.userId === userId).sort((a, b) => a.savedAt - b.savedAt);
  } catch (err) {
    logger.warn('OFFLINE', 'Failed to read saved logs', err?.message || err);
    return [];
  }
}

let inFlightKey = null;

async function sendSaved(log) {
  const timeout = uploadTimeout();
  try {
    // Photos are stored as raw bytes: Safari has had trouble keeping files.
    const image = log.image ? new File([log.image.data], log.image.name, { type: log.image.type }) : null;
    await send(log, image, { signal: timeout.signal });
  } catch (err) {
    // 409: already logged, by a teammate or by an earlier attempt whose
    // answer got lost. The checkpoint counts either way.
    if (err?.status !== 409) throw err;
  } finally {
    timeout.clear();
  }
}

async function sendAll(userId, refusals) {
  for (;;) {
    if (navigator.onLine === false || readStoredUser()?.id !== userId) return;
    const log = (await listLogs()).find(entry => entry.status === 'pending');
    if (!log) return;
    inFlightKey = log.key;
    try {
      await sendSaved(log);
      await markDoneInCopies(log).catch(() => undefined);
      await dbDelete(LOGS, log.key);
      logger.success('OFFLINE', 'Saved log sent', { kind: log.kind, itemId: log.itemId });
      notify(log);
    } catch (err) {
      if (!isRefusal(err)) {
        logger.info('OFFLINE', 'Sending postponed', err?.message || String(err));
        return;
      }
      logger.warn('OFFLINE', 'Saved log refused by the server', err.message);
      refusals.set(log.key, err);
      await dbPut(LOGS, { ...log, status: 'refused', error: err.message });
      notify();
    } finally {
      inFlightKey = null;
    }
  }
}

let syncPromise = null;

/**
 * Send all saved logs, one by one in the order they were made. Never throws.
 * Returns the refusals (log key -> error) of this run.
 */
export function syncLogs() {
  if (syncPromise) return syncPromise;
  const userId = readStoredUser()?.id;
  const refusals = new Map();
  if (!offlineStorageAvailable() || !userId || navigator.onLine === false) return Promise.resolve(refusals);

  const work = () => sendAll(userId, refusals);
  // One tab at a time, so two open tabs don't send the same photo twice.
  const locked = navigator.locks?.request ? navigator.locks.request(SYNC_LOCK_NAME, work) : work();
  syncPromise = Promise.resolve(locked)
    .catch(err => logger.warn('OFFLINE', 'Sending saved logs failed', err?.message || err))
    .then(() => refusals)
    .finally(() => { syncPromise = null; });
  return syncPromise;
}

async function saveLog(log, image) {
  const userId = readStoredUser()?.id;
  if (!offlineStorageAvailable() || !userId) return null;
  try {
    const record = {
      ...log,
      userId,
      key: keyOf({ ...log, userId }),
      image: image ? { data: await image.arrayBuffer(), name: image.name, type: image.type } : null,
      savedAt: Date.now(),
      status: 'pending',
    };
    await dbPut(LOGS, record);
    return record.key;
  } catch (err) {
    logger.warn('OFFLINE', 'Could not save the log in the device, sending it directly', err?.message || err);
    return null;
  }
}

/**
 * Log a checkpoint visit or a task completion.
 * Returns 'sent' when the server has it, or 'saved' when it waits in the
 * device. Throws when the server refuses it (nothing is kept then) or when it
 * could neither be saved nor sent.
 */
export async function submitLog({ image = null, ...log }) {
  const key = await saveLog(log, image);
  if (!key) {
    await send(log, image);
    return 'sent';
  }
  notify();

  let timer;
  const waited = new Promise((resolve) => { timer = setTimeout(() => resolve(null), FOREGROUND_WAIT_MS); });
  const attempt = async () => {
    // A run already in progress may have been just finishing without this log.
    const running = syncPromise;
    const earlier = running ? await running : null;
    if (earlier?.has(key)) return earlier;
    return (await dbGet(LOGS, key)) ? syncLogs() : new Map();
  };
  const refusals = await Promise.race([attempt(), waited]);
  clearTimeout(timer);

  const refusal = refusals?.get(key);
  if (refusal) {
    // The user is right here and sees the reason, so don't keep it as well.
    await dbDelete(LOGS, key);
    notify();
    throw refusal;
  }
  return (await dbGet(LOGS, key)) ? 'saved' : 'sent';
}

/**
 * Discard a saved log that hasn't been sent.
 * Returns 'removed', 'sending' (too late, it's on its way) or 'missing'
 * (not saved here any more, i.e. the server has it).
 */
export async function discardLog(log) {
  const key = log.key ?? keyOf({ ...log, userId: readStoredUser()?.id });
  if (inFlightKey === key) return 'sending';
  if (!(await dbGet(LOGS, key))) return 'missing';
  if (inFlightKey === key) return 'sending';
  await dbDelete(LOGS, key);
  notify();
  return 'removed';
}

/** Give a refused log another try. */
export async function retryLog(log) {
  await dbPut(LOGS, { ...log, status: 'pending', error: null });
  notify();
  return syncLogs();
}
