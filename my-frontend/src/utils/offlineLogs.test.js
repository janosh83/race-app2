import 'fake-indexeddb/auto';

import { raceApi } from '../services/raceApi';

import { isRaceSaved, loadWithOfflineCopy } from './offlineContent';
import { CONTENT, dbDelete, dbGetAll, LOGS } from './offlineDb';
import { discardLog, listLogs, OFFLINE_LOGS_EVENT, retryLog, submitLog, syncLogs } from './offlineLogs';

vi.mock('../services/raceApi', () => ({
  raceApi: { logVisitWithImage: vi.fn(), logTaskWithImage: vi.fn() },
}));

const visit = (itemId, extra = {}) => ({ kind: 'checkpoint', raceId: 1, teamId: 2, itemId, title: `CP ${itemId}`, ...extra });
const httpError = (status, message = `HTTP ${status}`) => Object.assign(new Error(message), { status });
const setOnline = (value) => vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(value);
const sentIds = () => raceApi.logVisitWithImage.mock.calls.map(([, form]) => form.get('checkpoint_id'));

beforeEach(async () => {
  vi.clearAllMocks();
  raceApi.logVisitWithImage.mockReset().mockResolvedValue({});
  raceApi.logTaskWithImage.mockReset().mockResolvedValue({});
  localStorage.setItem('user', JSON.stringify({ id: 7 }));
  setOnline(true);
  for (const store of [LOGS, CONTENT]) {
    for (const { key } of await dbGetAll(store)) await dbDelete(store, key);
  }
});

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('submitLog', () => {
  test('online: sends the log and keeps nothing', async () => {
    expect(await submitLog(visit(1, { position: { latitude: 49.1, longitude: 16.6 } }))).toBe('sent');
    const [raceId, form] = raceApi.logVisitWithImage.mock.calls[0];
    expect(raceId).toBe(1);
    expect(Object.fromEntries(form)).toEqual({ checkpoint_id: '1', team_id: '2', user_latitude: '49.1', user_longitude: '16.6' });
    expect(await listLogs()).toEqual([]);
  });

  test('offline: keeps the log with its photo and sends both later', async () => {
    setOnline(false);
    const photo = new File([new Uint8Array([1, 2, 3])], 'cp.jpg', { type: 'image/jpeg' });
    expect(await submitLog(visit(1, { image: photo }))).toBe('saved');
    expect(raceApi.logVisitWithImage).not.toHaveBeenCalled();

    setOnline(true);
    await syncLogs();
    const sent = raceApi.logVisitWithImage.mock.calls[0][1].get('image');
    expect([sent.name, sent.type, sent.size]).toEqual(['cp.jpg', 'image/jpeg', 3]);
    expect(await listLogs()).toEqual([]);
  });

  test.each([
    ['the connection drops', new TypeError('Failed to fetch')],
    ['the server is broken', httpError(503)],
    ['the session expired', httpError(401)],
    ['there are too many requests', httpError(429)],
  ])('keeps the log when %s', async (_name, error) => {
    raceApi.logVisitWithImage.mockRejectedValue(error);
    expect(await submitLog(visit(1))).toBe('saved');
    expect(await listLogs()).toMatchObject([{ itemId: 1, status: 'pending' }]);
  });

  test('throws the reason when the server refuses it, and keeps nothing', async () => {
    raceApi.logVisitWithImage.mockRejectedValue(httpError(403, 'Not allowed'));
    await expect(submitLog(visit(1))).rejects.toThrow('Not allowed');
    expect(await listLogs()).toEqual([]);
  });

  test('sends a log made while another one is being sent', async () => {
    let finishFirst;
    raceApi.logVisitWithImage.mockImplementationOnce(() => new Promise((resolve) => { finishFirst = resolve; }));
    const first = submitLog(visit(1));
    await vi.waitFor(() => expect(finishFirst).toBeDefined());
    const second = submitLog(visit(2));
    finishFirst({});
    expect(await Promise.all([first, second])).toEqual(['sent', 'sent']);
    expect(sentIds()).toEqual(['1', '2']);
  });
});

describe('syncLogs', () => {
  const saveOffline = async (...logs) => {
    setOnline(false);
    for (const log of logs) await submitLog(log);
    setOnline(true);
  };

  test('sends visits and tasks once each and announces them', async () => {
    await saveOffline(visit(1), visit(1, { kind: 'task' }), visit(2));
    const announced = [];
    const listener = ({ detail }) => { if (detail.sent) announced.push(`${detail.sent.kind} ${detail.sent.itemId}`); };
    window.addEventListener(OFFLINE_LOGS_EVENT, listener);
    await Promise.all([syncLogs(), syncLogs()]);
    window.removeEventListener(OFFLINE_LOGS_EVENT, listener);
    expect(announced.sort()).toEqual(['checkpoint 1', 'checkpoint 2', 'task 1']);
    expect(raceApi.logVisitWithImage).toHaveBeenCalledTimes(2);
    expect(raceApi.logTaskWithImage).toHaveBeenCalledTimes(1);
  });

  test('"already logged" counts as delivered', async () => {
    await saveOffline(visit(1));
    raceApi.logVisitWithImage.mockRejectedValue(httpError(409));
    await syncLogs();
    expect(await listLogs()).toEqual([]);
  });

  test('a refused log is kept with the reason, does not block others and can be retried', async () => {
    await saveOffline(visit(1), visit(2));
    raceApi.logVisitWithImage.mockRejectedValueOnce(httpError(403, 'Logging closed'));
    await syncLogs();
    const [refused, ...rest] = await listLogs();
    expect(rest).toEqual([]);
    expect(refused).toMatchObject({ status: 'refused', error: 'Logging closed' });

    await syncLogs(); // not sent again on its own
    expect(raceApi.logVisitWithImage).toHaveBeenCalledTimes(2);
    await retryLog(refused);
    expect(await listLogs()).toEqual([]);
  });

  test("never sends another user's logs", async () => {
    await saveOffline(visit(1));
    localStorage.setItem('user', JSON.stringify({ id: 8 }));
    await syncLogs();
    expect(raceApi.logVisitWithImage).not.toHaveBeenCalled();
    localStorage.setItem('user', JSON.stringify({ id: 7 }));
    expect(await listLogs()).toHaveLength(1);
  });

  test('a log can be discarded until it is on its way', async () => {
    await saveOffline(visit(1), visit(2));
    expect(await discardLog(visit(1))).toBe('removed');
    let finish;
    raceApi.logVisitWithImage.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    const syncing = syncLogs();
    await vi.waitFor(() => expect(finish).toBeDefined());
    expect(await discardLog(visit(2))).toBe('sending');
    finish({});
    await syncing;
    expect(await discardLog(visit(2))).toBe('missing');
    expect(sentIds()).toEqual(['2']);
  });
});

describe('loadWithOfflineCopy', () => {
  const race = { kind: 'checkpoint', raceId: 1, teamId: 2, language: 'en' };
  const offline = () => Promise.reject(new TypeError('Failed to fetch'));

  test('returns the last downloaded data without a connection, in any language', async () => {
    const items = [{ id: 1, visited: false }];
    expect(await loadWithOfflineCopy(race, async () => items)).toEqual(items);
    expect(await loadWithOfflineCopy(race, offline)).toEqual(items);
    expect(await loadWithOfflineCopy({ ...race, language: 'cs' }, offline)).toEqual(items);
  });

  test('fails without a copy, and never masks a refusal with one', async () => {
    await expect(loadWithOfflineCopy(race, offline)).rejects.toThrow('Failed to fetch');
    await loadWithOfflineCopy(race, async () => []);
    await expect(loadWithOfflineCopy(race, () => Promise.reject(httpError(403)))).rejects.toMatchObject({ status: 403 });
  });

  test("another user does not see the copy", async () => {
    await loadWithOfflineCopy(race, async () => [{ id: 1 }]);
    localStorage.setItem('user', JSON.stringify({ id: 8 }));
    await expect(loadWithOfflineCopy(race, offline)).rejects.toThrow();
  });

  test('a sent visit shows as visited in the copy', async () => {
    await loadWithOfflineCopy(race, async () => [{ id: 1, visited: false }, { id: 2, visited: false }]);
    await submitLog(visit(1));
    expect(await loadWithOfflineCopy(race, offline)).toEqual([{ id: 1, visited: true }, { id: 2, visited: false }]);
  });

  test('a race is saved once both checkpoints and tasks are', async () => {
    await loadWithOfflineCopy(race, async () => []);
    expect(await isRaceSaved(1, 2)).toBe(false);
    await loadWithOfflineCopy({ ...race, kind: 'task' }, async () => []);
    expect(await isRaceSaved(1, 2)).toBe(true);
  });
});
