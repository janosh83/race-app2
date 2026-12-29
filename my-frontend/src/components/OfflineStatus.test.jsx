import 'fake-indexeddb/auto';

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';

import { useTime } from '../contexts/TimeContext';
import { raceApi } from '../services/raceApi';
import { logoutAndRedirect } from '../utils/api';
import { logoutKeepingUnsentLogs } from '../utils/logout';
import { listLogs, submitLog, syncLogs } from '../utils/offlineLogs';

import OfflineStatus from './OfflineStatus';

vi.mock('../contexts/TimeContext', async (importOriginal) => ({ ...(await importOriginal()), useTime: vi.fn() }));
vi.mock('../utils/api');
vi.mock('../services/raceApi', () => ({
  raceApi: { logVisitWithImage: vi.fn(), getCheckpointsStatus: vi.fn(), getTasksStatus: vi.fn() },
}));

const HOUR = 3_600_000;
const at = (offset) => new Date(Date.now() + offset).toISOString();
const race = (id, start) => ({
  race_id: id, team_id: 5, start_showing_checkpoints: at(start), start_logging: at(start), end_logging: at(9 * HOUR), end_showing_checkpoints: at(9 * HOUR),
});
const setOnline = (value) => vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(value);
const saveVisit = async () => {
  setOnline(false);
  await submitLog({ kind: 'checkpoint', raceId: 1, teamId: 5, itemId: 3, title: 'Old Mill' });
};

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.setItem('user', JSON.stringify({ id: Math.random() })); // a fresh user = no saved logs
  raceApi.getCheckpointsStatus.mockResolvedValue([]);
  raceApi.getTasksStatus.mockResolvedValue([]);
  useTime.mockReturnValue({
    activeRace: race(1, -HOUR), signedRaces: [race(1, -HOUR), race(2, -HOUR), race(3, HOUR)],
    timeInfo: { state: 'LOGGING' }, selectedLanguage: 'en',
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

test('downloads every race shown now, and only those', async () => {
  setOnline(true);
  render(<OfflineStatus />);
  await waitFor(() => expect(raceApi.getTasksStatus).toHaveBeenCalledTimes(2));
  expect(raceApi.getCheckpointsStatus.mock.calls).toEqual([[1, 5, 'en'], [2, 5, 'en']]);
});

test('says how many logs wait and until when they must be sent', async () => {
  await saveVisit();
  render(<OfflineStatus />);
  expect(await screen.findByText(/Waiting to send: 1\. Open the app with a connection before/)).toBeInTheDocument();
});

test('shows why a log was refused and discards it only after confirmation', async () => {
  await saveVisit();
  setOnline(true);
  raceApi.logVisitWithImage.mockRejectedValue(Object.assign(new Error('Logging closed'), { status: 403 }));
  await syncLogs();
  render(<OfflineStatus />);
  expect(await screen.findByText('“Old Mill” was not accepted: Logging closed')).toBeInTheDocument();

  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  fireEvent.click(screen.getByRole('button', { name: 'Discard' }));
  expect(await listLogs()).toHaveLength(1);
  confirm.mockReturnValue(true);
  fireEvent.click(screen.getByRole('button', { name: 'Discard' }));
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  expect(await listLogs()).toEqual([]);
});

test('logging out with unsent logs asks first and keeps them', async () => {
  await saveVisit();
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  await logoutKeepingUnsentLogs((key) => key);
  expect(logoutAndRedirect).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  await logoutKeepingUnsentLogs((key) => key);
  expect(logoutAndRedirect).toHaveBeenCalled();
  expect(await listLogs()).toHaveLength(1);
});
