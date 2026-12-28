import { render, screen, fireEvent } from '@testing-library/react';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

import { TimeProvider } from '../../contexts/TimeContext';
import { adminApi } from '../../services/adminApi';
import { logoutAndRedirect } from '../../utils/api';

import AdminLayout from './AdminLayout';

vi.mock('../../utils/api');
vi.mock('../../services/adminApi', () => ({
  adminApi: { getStripeMode: vi.fn() },
}));

const renderLayout = () => render(
  <MemoryRouter initialEntries={['/admin']}>
    <TimeProvider>
      <AdminLayout />
    </TimeProvider>
  </MemoryRouter>
);

describe('AdminLayout', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.setItem('user', JSON.stringify({ username: 'admin', is_administrator: true }));
    adminApi.getStripeMode.mockResolvedValue({ mode: 'live', test_mode: false });
  });

  afterEach(() => {
    localStorage.clear();
  });

  test('shows the logo, app name and an Admin label in the slim brand bar', () => {
    render(
      <MemoryRouter initialEntries={['/admin']}>
        <TimeProvider>
          <AdminLayout />
        </TimeProvider>
      </MemoryRouter>
    );

    const nav = screen.getByRole('navigation');
    expect(nav).toHaveClass('brand-navbar', 'brand-navbar-admin');
    expect(nav.querySelector('img')).toHaveAttribute('src', '/logo192.png');
    expect(screen.getByText('Race App')).toBeInTheDocument();
    expect(screen.getByText('Admin')).toHaveClass('brand-navbar-admin-label');
  });

  test('logout ends the session the same way as the race view', () => {
    render(
      <MemoryRouter initialEntries={['/admin']}>
        <TimeProvider>
          <AdminLayout />
        </TimeProvider>
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole('button', { name: 'Logout' }));

    expect(logoutAndRedirect).toHaveBeenCalled();
  });

  test('warns when Stripe payments run in test mode', async () => {
    adminApi.getStripeMode.mockResolvedValue({ mode: 'test', test_mode: true });

    renderLayout();

    expect(await screen.findByTestId('stripe-test-mode-banner')).toHaveTextContent(/Stripe test mode/);
  });

  test('shows no test-mode warning in live mode', async () => {
    renderLayout();

    await vi.waitFor(() => expect(adminApi.getStripeMode).toHaveBeenCalled());
    expect(screen.queryByTestId('stripe-test-mode-banner')).not.toBeInTheDocument();
  });
});
