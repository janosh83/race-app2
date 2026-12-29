// Keeps the app itself in the device, so it opens without a connection.
// Data (checkpoints, tasks, unsent visits) is handled by src/utils/offline*.js.
// vite.config.mjs fills in the two placeholders and writes dist/sw.js.
const APP_FILES = self.__APP_FILES__;
const CACHE = `race-app-${self.__APP_VERSION__}`;
const NAVIGATION_TIMEOUT_MS = 4000;

// Marker images used by src/components/Map.jsx.
const MARKER_ICONS = 'https://raw.githubusercontent.com/pointhi/leaflet-color-markers/master/img';
const EXTERNAL_FILES = [
  `${MARKER_ICONS}/marker-icon-blue.png`,
  `${MARKER_ICONS}/marker-icon-green.png`,
  `${MARKER_ICONS}/marker-icon-gold.png`,
  'https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(APP_FILES.map(url => new Request(url, { cache: 'reload' })));
    // Nice to have: another site being down must not block the installation.
    await Promise.allSettled(EXTERNAL_FILES.map(url => cache.add(new Request(url, { mode: 'cors' }))));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith('race-app-') && name !== CACHE).map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

// Online users always get the current version; the saved one is used when the
// server can't be reached or takes too long.
async function openPage(request) {
  const saved = await caches.match('/', { cacheName: CACHE });
  if (!saved) return fetch(request);
  const timeout = new Promise((resolve) => { setTimeout(() => resolve(saved.clone()), NAVIGATION_TIMEOUT_MS); });
  try {
    const response = await Promise.race([fetch(request), timeout]);
    return response.status >= 500 ? saved : response;
  } catch {
    return saved;
  }
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  if (request.mode === 'navigate') {
    event.respondWith(openPage(request));
    return;
  }
  const url = new URL(request.url);
  const isAppFile = url.origin === self.location.origin && APP_FILES.includes(url.pathname);
  if (isAppFile || EXTERNAL_FILES.includes(request.url)) {
    event.respondWith(caches.match(request.url, { cacheName: CACHE }).then(saved => saved || fetch(request)));
  }
});
