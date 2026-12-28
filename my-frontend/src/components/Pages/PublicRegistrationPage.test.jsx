import { render, screen } from '@testing-library/react';
import React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

import { TimeProvider } from '../../contexts/TimeContext';
import { raceApi } from '../../services/raceApi';

import PublicRegistrationPage from './PublicRegistrationPage';

vi.mock('../../utils/api');
vi.mock('../../services/raceApi', () => ({
  raceApi: { getRegistrationBySlug: vi.fn() },
}));

const raceSettings = (overrides = {}) => ({
  id: 1,
  registration_slug: 'spring-ride',
  registration_enabled: true,
  name: 'Spring Ride',
  description: 'A test race',
  min_team_size: 1,
  max_team_size: 2,
  allow_team_registration: true,
  allow_individual_registration: false,
  registration_currency: 'czk',
  registration_pricing_strategy: 'team_flat',
  registration_team_amount_cents: 50000,
  categories: [{ id: 3, name: 'Open', description: '' }],
  supported_languages: ['en'],
  default_language: 'en',
  ...overrides,
});

const renderPage = () => render(
  <MemoryRouter initialEntries={['/register/spring-ride']}>
    <TimeProvider>
      <Routes>
        <Route path="/register/:slug" element={<PublicRegistrationPage />} />
      </Routes>
    </TimeProvider>
  </MemoryRouter>
);

describe('PublicRegistrationPage Stripe test mode', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  test('tells testers that no real payment is taken', async () => {
    raceApi.getRegistrationBySlug.mockResolvedValue(raceSettings({ payment_test_mode: true }));

    renderPage();

    expect(await screen.findByTestId('stripe-test-mode-banner')).toHaveTextContent(/4242 4242 4242 4242/);
  });

  test('shows no test-mode notice when payments are live', async () => {
    raceApi.getRegistrationBySlug.mockResolvedValue(raceSettings({ payment_test_mode: false }));

    renderPage();

    expect(await screen.findByText('Spring Ride')).toBeInTheDocument();
    expect(screen.queryByTestId('stripe-test-mode-banner')).not.toBeInTheDocument();
  });
});
