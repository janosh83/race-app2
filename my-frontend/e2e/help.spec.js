import { expect, login, MAP_URL, test } from './fixtures';

test('help opens from the login screen and from the menu, and leads back', async ({ page }) => {
  await page.goto('/login');
  await page.getByRole('link', { name: 'Help' }).click();
  await expect(page.getByRole('heading', { name: 'Help' })).toBeVisible();
  await page.getByText('Without a connection', { exact: true }).click();
  await expect(page.getByText('Everything is sent on its own.')).toBeVisible();
  await page.getByRole('button', { name: 'Back' }).click();
  await expect(page).toHaveURL(/\/login$/);

  await login(page, 'solo');
  await expect(page).toHaveURL(MAP_URL);
  await page.getByRole('button', { name: 'Help' }).click();
  await page.getByRole('button', { name: 'Back' }).click();
  await expect(page).toHaveURL(MAP_URL);
});
