import { BACKEND_URL, expect, login, MAP_URL, storedAccessToken, test, TEST_PHOTO } from './fixtures';

// Only the production build has the service worker: E2E_BUILD=1 npm run test:e2e
const needsBuild = () => test.skip(!process.env.E2E_BUILD, 'opening the app offline needs the production build');

const checkpointCard = (page, title) => page.locator('.checkpoint-list-card', { hasText: title });

async function openCheckpoints(page) {
  await login(page, 'offline');
  await expect(page).toHaveURL(MAP_URL);
  await page.getByRole('button', { name: 'Checkpoints' }).click();
  await expect(checkpointCard(page, 'Old Mill')).toContainText('Not visited');
}

async function logVisit(page, title, photo) {
  await checkpointCard(page, title).click();
  if (photo) await page.locator('input[type="file"]').setInputFiles(photo);
  await page.getByRole('button', { name: 'Log Visit' }).click();
}

async function deleteVisit(page, title) {
  await checkpointCard(page, title).click();
  await page.getByRole('button', { name: 'Delete Visit' }).click();
  await expect(checkpointCard(page, title)).toContainText('Not visited');
}

// What the server knows, read around the browser's emulated connection.
async function serverVisits(page, request) {
  const token = await storedAccessToken(page);
  const race = await page.evaluate(() => JSON.parse(localStorage.getItem('activeRace')));
  const response = await request.get(
    `${BACKEND_URL}/api/race/${race.race_id}/checkpoints/${race.team_id}/status/`,
    { headers: { Authorization: `Bearer ${token}` } },
  );
  return (await response.json()).filter(cp => cp.visited);
}

test('a visit with a photo made offline is sent when the connection returns', async ({ page, context, request }) => {
  await openCheckpoints(page);
  await context.setOffline(true);
  await expect(page.getByText('No connection.')).toBeVisible();

  await logVisit(page, 'Old Mill', TEST_PHOTO);
  await expect(page.getByText('Saved in your phone')).toBeVisible();
  await expect(checkpointCard(page, 'Old Mill')).toContainText('Waiting to send');
  await expect(page.getByText('Waiting to send: 1.')).toBeVisible();
  expect(await serverVisits(page, request)).toHaveLength(0);

  await context.setOffline(false);
  await expect(checkpointCard(page, 'Old Mill')).toContainText('Visited');
  await expect(page.getByText('Waiting to send: 1.')).toHaveCount(0);
  const visits = await serverVisits(page, request);
  expect(visits).toMatchObject([{ title: 'Old Mill' }]);
  expect(visits[0].image_filename).toBeTruthy();

  await deleteVisit(page, 'Old Mill');
});

test('an unsent visit can be deleted and is then never sent', async ({ page, context, request }) => {
  await openCheckpoints(page);
  await context.setOffline(true);
  await logVisit(page, 'Lookout Tower');
  await expect(checkpointCard(page, 'Lookout Tower')).toContainText('Waiting to send');
  await deleteVisit(page, 'Lookout Tower');
  await context.setOffline(false);
  await page.reload();
  await expect(checkpointCard(page, 'Lookout Tower')).toContainText('Not visited');
  expect(await serverVisits(page, request)).toHaveLength(0);
});

test('the app opens offline, even with an expired access token, and keeps unsent visits', async ({ page, context, request }) => {
  needsBuild();
  await openCheckpoints(page);
  await page.evaluate(() => navigator.serviceWorker.ready);
  // Checkpoints and tasks are both downloaded without opening the tasks page.
  await expect.poll(() => page.evaluate(() => new Promise((resolve) => {
    const open = indexedDB.open('race-app-offline');
    open.onsuccess = () => {
      const count = open.result.transaction('content').objectStore('content').count();
      count.onsuccess = () => { open.result.close(); resolve(count.result); };
    };
  }))).toBeGreaterThanOrEqual(2);

  await context.setOffline(true);
  await logVisit(page, 'Old Mill');
  await expect(checkpointCard(page, 'Old Mill')).toContainText('Waiting to send');
  // Same user, but the token has run out while in the field.
  await page.evaluate(() => {
    const payload = btoa(JSON.stringify({ sub: 'e2e', exp: Math.floor(Date.now() / 1000) - 60 }));
    localStorage.setItem('accessToken', `e2e.${payload}.expired`);
  });

  await page.reload();
  await expect(checkpointCard(page, 'Old Mill')).toContainText('Waiting to send');
  await expect(checkpointCard(page, 'Lookout Tower')).toContainText('Not visited');
  await page.getByRole('button', { name: 'Tasks' }).click();
  await expect(page.getByText('Sing a Song')).toBeVisible();
  await page.getByRole('button', { name: 'Checkpoints' }).click();

  await context.setOffline(false);
  await expect(checkpointCard(page, 'Old Mill')).toContainText('Visited');
  await expect.poll(async () => (await serverVisits(page, request)).length).toBe(1);
  await deleteVisit(page, 'Old Mill');
});

test('during the preview window the racer sees that everything is saved', async ({ page }) => {
  needsBuild();
  await login(page, 'preview');
  await expect(page.getByText('saved for use without a connection')).toBeVisible();
});
