// App name shown in the top bar and on the login screens. Set per deployment
// with VITE_APP_NAME (read at build time); vite.config.mjs uses the same value
// for the browser tab title and the web app manifest.
export const APP_NAME = import.meta.env.VITE_APP_NAME || 'Race App';

// Contact on the help page when no race with its own contact is selected (e.g.
// before logging in). Same address as the backend's SUPPORT_EMAIL.
export const SUPPORT_EMAIL = import.meta.env.VITE_SUPPORT_EMAIL || '';
