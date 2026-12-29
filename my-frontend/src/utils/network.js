/** The request failed because the server couldn't be reached, not because it refused. */
export const needsConnection = (err) => !err?.status && navigator.onLine === false;
