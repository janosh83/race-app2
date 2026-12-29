import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatDate, isContentShown, timeStateForRace, useTime } from '../contexts/TimeContext';
import { raceApi } from '../services/raceApi';
import { logger } from '../utils/logger';
import { isRaceSaved } from '../utils/offlineContent';
import { offlineStorageAvailable } from '../utils/offlineDb';
import { discardLog, retryLog, syncLogs } from '../utils/offlineLogs';
import { useOfflineLogs } from '../utils/useOfflineLogs';

const SYNC_INTERVAL_MS = 30_000;

const raceIdOf = (race) => race?.race_id ?? race?.id;

function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine !== false);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine !== false);
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    return () => {
      window.removeEventListener('online', update);
      window.removeEventListener('offline', update);
    };
  }, []);
  return online;
}

// Whether the app itself would open without a connection.
function useAppSaved() {
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    let cancelled = false;
    navigator.serviceWorker?.ready?.then(() => { if (!cancelled) setSaved(true); });
    return () => { cancelled = true; };
  }, []);
  return saved;
}

/**
 * Keeps the app usable without a connection while a racer uses it: downloads
 * checkpoints and tasks as soon as they are shown, sends saved logs whenever
 * possible, and tells the racer what is going on.
 */
function OfflineStatus({ onResize }) {
  const { t } = useTranslation();
  const { activeRace, signedRaces, timeInfo, selectedLanguage } = useTime();
  const online = useOnline();
  const appSaved = useAppSaved();
  const logs = useOfflineLogs();
  const [raceSaved, setRaceSaved] = useState(false);

  // Send saved logs now, when the connection or the user comes back, and
  // every now and then (being "online" doesn't mean the server is reachable).
  useEffect(() => {
    if (!offlineStorageAvailable()) return undefined;
    const sync = () => { if (document.visibilityState !== 'hidden') syncLogs(); };
    sync();
    const id = setInterval(sync, SYNC_INTERVAL_MS);
    window.addEventListener('online', sync);
    window.addEventListener('focus', sync);
    document.addEventListener('visibilitychange', sync);
    return () => {
      clearInterval(id);
      window.removeEventListener('online', sync);
      window.removeEventListener('focus', sync);
      document.removeEventListener('visibilitychange', sync);
    };
  }, []);

  // The team may be registered for several races and switch between them in
  // the field, so download all that are shown now. As a string, the list only
  // changes when a race really starts or stops being shown (timeInfo makes
  // this component re-render at that moment for the selected race).
  const shownRaces = JSON.stringify((signedRaces || [])
    .filter(race => race.team_id && isContentShown(timeStateForRace(Date.now(), race)))
    .map(race => [raceIdOf(race), race.team_id]));

  useEffect(() => {
    if (!offlineStorageAvailable() || !online || shownRaces === '[]') return;
    // Ask the browser not to clear our data when the phone runs low on space.
    navigator.storage?.persist?.().catch(() => undefined);
    JSON.parse(shownRaces).forEach(([raceId, teamId]) => {
      Promise.all([
        raceApi.getCheckpointsStatus(raceId, teamId, selectedLanguage),
        raceApi.getTasksStatus(raceId, teamId, selectedLanguage),
      ]).then(() => window.dispatchEvent(new Event('offline-content-saved')))
        .catch(err => logger.warn('OFFLINE', 'Download for offline use failed', err?.message || err));
    });
  }, [shownRaces, online, selectedLanguage]);

  const raceId = raceIdOf(activeRace);
  const teamId = activeRace?.team_id;
  useEffect(() => {
    let cancelled = false;
    const check = () => isRaceSaved(raceId, teamId).then((saved) => { if (!cancelled) setRaceSaved(saved); });
    check();
    window.addEventListener('offline-content-saved', check);
    return () => {
      cancelled = true;
      window.removeEventListener('offline-content-saved', check);
    };
  }, [raceId, teamId]);

  const pending = logs.filter(log => log.status === 'pending');
  const refused = logs.filter(log => log.status === 'refused');
  // Logs count only if they arrive before logging closes.
  const deadlines = pending
    .map(log => (signedRaces || []).find(race => raceIdOf(race) === log.raceId))
    .map(race => timeStateForRace(Date.now(), race).endLogging)
    .filter(Boolean);
  const showReady = online && pending.length === 0 && timeInfo?.state === 'SHOW_ONLY' && raceSaved && appSaved;

  const layoutKey = [online, pending.length, refused.length, showReady].join();
  useEffect(() => { onResize?.(); }, [layoutKey, onResize]);

  const handleDiscard = (log) => {
    if (window.confirm(t('offline.confirmDiscard', { title: log.title }))) discardLog(log);
  };

  return (
    <>
      {refused.map(log => (
        <div className="race-navbar-notice" role="alert" key={log.key}>
          <span>{t('offline.refused', { title: log.title, message: log.error })}</span>
          <button type="button" className="btn btn-link btn-sm race-navbar-notice-link" onClick={() => retryLog(log)}>
            {t('offline.tryAgain')}
          </button>
          <button type="button" className="btn btn-link btn-sm race-navbar-notice-link" onClick={() => handleDiscard(log)}>
            {t('offline.discard')}
          </button>
        </div>
      ))}
      {pending.length > 0 && (
        <div className="race-navbar-notice" role="status">
          <span>
            {t('offline.pending', { count: pending.length })}
            {deadlines.length > 0 && ` ${t('offline.sendBefore', { time: formatDate(Math.min(...deadlines)) })}`}
          </span>
          {online && (
            <button type="button" className="btn btn-link btn-sm race-navbar-notice-link" onClick={() => syncLogs()}>
              {t('offline.sendNow')}
            </button>
          )}
        </div>
      )}
      {!online && pending.length === 0 && (
        <div className="race-navbar-notice" role="status">{t('offline.offline')}</div>
      )}
      {showReady && (
        <div className="race-navbar-notice" role="status">{t('offline.ready')}</div>
      )}
    </>
  );
}

export default OfflineStatus;
