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

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  return {
    plugins: [react(), appBrand(env.VITE_APP_NAME || DEFAULT_APP_NAME)],
    test: {
      globals: true,
      environment: 'jsdom',
      setupFiles: './src/setupTests.js',
      // Playwright end-to-end tests run separately: npm run test:e2e
      exclude: [...configDefaults.exclude, 'e2e/**']
    }
  };
});
