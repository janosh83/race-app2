import { useEffect, useMemo, useRef, useState } from 'react';

import { listLogs, OFFLINE_LOGS_EVENT } from './offlineLogs';

/** All saved logs of the current user; `onSent` gets each one the server confirms. */
export function useOfflineLogs(onSent) {
  const [logs, setLogs] = useState([]);
  const onSentRef = useRef(onSent);
  useEffect(() => { onSentRef.current = onSent; });

  useEffect(() => {
    let cancelled = false;
    const reload = () => listLogs().then((next) => {
      // Keep the same (empty) array when there's nothing, to avoid re-renders.
      if (!cancelled) setLogs(prev => (prev.length === 0 && next.length === 0 ? prev : next));
    });
    const onChange = (event) => {
      if (event.detail?.sent) onSentRef.current?.(event.detail.sent);
      reload();
    };
    reload();
    window.addEventListener(OFFLINE_LOGS_EVENT, onChange);
    return () => {
      cancelled = true;
      window.removeEventListener(OFFLINE_LOGS_EVENT, onChange);
    };
  }, []);

  return logs;
}

/**
 * Checkpoints or tasks with the logs still waiting in the device shown as
 * done (`doneField`: 'visited' / 'completed') and marked `pending`.
 * When a log is sent, the item is marked done and `reload` gets fresh data.
 */
export function useItemsWithPending({ items, setItems, kind, doneField, raceId, teamId, reload }) {
  const logs = useOfflineLogs((sent) => {
    if (sent.kind !== kind || sent.raceId !== raceId || sent.teamId !== teamId) return;
    setItems(prev => prev.map(item => (item.id === sent.itemId ? { ...item, [doneField]: true } : item)));
    reload();
  });

  return useMemo(() => {
    const pendingIds = new Set(logs
      .filter(log => log.status === 'pending' && log.kind === kind && log.raceId === raceId && log.teamId === teamId)
      .map(log => log.itemId));
    if (pendingIds.size === 0) return items;
    return items.map(item => (pendingIds.has(item.id) && !item[doneField]
      ? { ...item, [doneField]: true, pending: true }
      : item));
  }, [items, logs, kind, doneField, raceId, teamId]);
}
