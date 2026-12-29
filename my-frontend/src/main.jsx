import 'bootstrap/dist/css/bootstrap.min.css';
import React from 'react';
import ReactDOM from 'react-dom/client';

import './theme.css';
import './index.css';
import './i18n';
import App from './App';
import { logger } from './utils/logger';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

// Lets the app open without a connection. Only in the production build: the
// dev server's files change all the time.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch((err) => {
    logger.warn('OFFLINE', 'Service worker registration failed', err?.message || err);
  });
}
