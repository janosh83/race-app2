import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import process from 'node:process';

import { defineConfig, loadEnv } from 'vite';
import { configDefaults } from 'vitest/config';
import react from '@vitejs/plugin-react';

const DEFAULT_APP_NAME = 'Race App';

const escapeHtml = (text) => text
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;');

// The deployment's app name (VITE_APP_NAME) in the browser tab title, the
// page description and the web app manifest, which can't read env values
// themselves. src/utils/brand.js uses the same variable inside the app.
function appBrand(appName) {
  const manifest = JSON.stringify({
    short_name: appName,
    name: appName,
    icons: [
      { src: 'favicon.ico', sizes: '64x64 32x32 24x24 16x16', type: 'image/x-icon' },
      { src: 'logo192.png', type: 'image/png', sizes: '192x192' },
      { src: 'logo512.png', type: 'image/png', sizes: '512x512' },
    ],
    start_url: '.',
    display: 'standalone',
    theme_color: '#000000',
    background_color: '#ffffff',
  }, null, 2);

  return {
    name: 'app-brand',
    transformIndexHtml: (html) => html.replaceAll('%APP_NAME%', escapeHtml(appName)),
    configureServer(server) {
      server.middlewares.use('/manifest.json', (req, res) => {
        res.setHeader('Content-Type', 'application/manifest+json');
        res.end(manifest);
      });
    },
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: 'manifest.json', source: manifest });
    },
  };
}

// Not needed for running the app offline (hosting configuration etc.).
const NOT_PRECACHED = /(^|\/)(sw\.js|index\.html|_redirects|static\.json|robots\.txt)$|\.map$/;

// Writes dist/sw.js from src/serviceWorker.js, with the list of built files.
// The version changes with their content, so a new deploy replaces the copy.
function offlineApp() {
  return {
    name: 'offline-app',
    apply: 'build',
    writeBundle({ dir }) {
      const files = readdirSync(dir, { recursive: true, withFileTypes: true })
        .filter(entry => entry.isFile())
        .map(entry => path.relative(dir, path.join(entry.parentPath, entry.name)).replaceAll('\\', '/'))
        .filter(file => !NOT_PRECACHED.test(file))
        .sort();
      const source = readFileSync(path.join(import.meta.dirname, 'src/serviceWorker.js'), 'utf8');
      const hash = createHash('sha256').update(source);
      ['index.html', ...files].forEach(file => hash.update(file).update(readFileSync(path.join(dir, file))));
      writeFileSync(path.join(dir, 'sw.js'), source
        .replace('self.__APP_FILES__', JSON.stringify(['/', ...files.map(file => `/${encodeURI(file)}`)], null, 2))
        .replace('self.__APP_VERSION__', JSON.stringify(hash.digest('hex').slice(0, 12))));
    },
  };
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  return {
    plugins: [react(), appBrand(env.VITE_APP_NAME || DEFAULT_APP_NAME), offlineApp()],
    test: {
      globals: true,
      environment: 'jsdom',
      setupFiles: './src/setupTests.js',
      // Playwright end-to-end tests run separately: npm run test:e2e
      exclude: [...configDefaults.exclude, 'e2e/**']
    }
  };
});
