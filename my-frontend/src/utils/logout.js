import { logoutAndRedirect } from './api';
import { clearOfflineContent } from './offlineContent';
import { offlineStorageAvailable } from './offlineDb';
import { listLogs } from './offlineLogs';

/**
 * Log out on the user's request: warn about logs that haven't been sent (they
 * stay in the device for the next login) and remove the saved race content.
 */
export async function logoutKeepingUnsentLogs(t) {
  if (offlineStorageAvailable()) {
    const unsent = (await listLogs()).length;
    if (unsent > 0 && !window.confirm(t('offline.confirmLogout', { count: unsent }))) return;
    await clearOfflineContent().catch(() => undefined);
  }
  logoutAndRedirect();
}
