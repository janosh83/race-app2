import { fireEvent, render, screen } from '@testing-library/react';
import React from 'react';

import RaceOverview from './RaceOverview';

vi.mock('./CheckpointMap', () => ({
  default: ({ checkpoints, markers }) => <div>map with {checkpoints.length} checkpoints and {markers.length} places</div>,
}));

const race = {
  id: 1,
  name: 'City Race',
  race_greeting: 'Welcome!',
  description: 'Run around.',
  default_language: 'en',
  supported_languages: ['en', 'cs'],
  registration_enabled: true,
  registration_slug: 'city-race',
  registration_currency: 'czk',
  allow_team_registration: true,
  allow_individual_registration: false,
  min_team_size: 2,
  max_team_size: 4,
  registration_team_amount_cents: 60000,
  registration_driver_amount_cents: 40000,
  registration_codriver_amount_cents: 20000,
  finish_description: 'Pub',
  finish_latitude: 50.1,
  finish_longitude: 14.2,
};

describe('RaceOverview', () => {
  it('shows the team price and size for team registration', () => {
    render(<RaceOverview race={race} checkpoints={[{ id: 1, latitude: 50, longitude: 14 }]} tasks={[]} />);

    expect(screen.getByText('Team · 2–4 members')).toBeInTheDocument();
    expect(screen.getByText('Team price')).toBeInTheDocument();
    expect(screen.queryByText('Driver price')).not.toBeInTheDocument();
    expect(screen.getByText('Open')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '/register/city-race' })).toHaveAttribute('href', expect.stringContaining('/register/city-race'));
    expect(screen.getByText('map with 1 checkpoints and 1 places')).toBeInTheDocument();
  });

  it('shows windows relative to registration for a registration-shifted race', () => {
    const day = 24 * 3600;
    render(
      <RaceOverview
        race={{
          ...race,
          time_constraint_mode: 'registration_shift',
          start_showing_checkpoints_at: '2020-01-01T10:00:00Z',
          end_showing_checkpoints_at: '2020-01-02T10:00:00Z',
          start_showing_offset_seconds: 0,
          end_showing_offset_seconds: 33 * day,
          start_logging_offset_seconds: 30 * day,
          end_logging_offset_seconds: 32 * day + 12 * 3600,
        }}
      />,
    );

    expect(screen.getByText('0 hr – 33 days after registration')).toBeInTheDocument();
    expect(screen.getByText('30 days – 32 days 12 hr after registration')).toBeInTheDocument();
    expect(screen.queryByText(/2020/)).not.toBeInTheDocument();
  });

  it('shows driver and codriver prices for individual registration', () => {
    render(<RaceOverview race={{ ...race, allow_team_registration: false, allow_individual_registration: true }} />);

    expect(screen.getByText('Driver price')).toBeInTheDocument();
    expect(screen.getByText('Codriver price')).toBeInTheDocument();
    expect(screen.queryByText('Team price')).not.toBeInTheDocument();
  });

  it('previews translated texts from a flag', () => {
    render(
      <RaceOverview
        race={race}
        translations={[{ language: 'cs', race_greeting: 'Vítejte!', description: 'Běhejte.' }]}
      />,
    );

    fireEvent.click(screen.getByAltText('cs'));

    expect(screen.getByText('Vítejte!')).toBeInTheDocument();
    expect(screen.getByText('Běhejte.')).toBeInTheDocument();
  });

  it('previews translated finish and bivak names, falling back to the original', () => {
    render(
      <RaceOverview
        race={{ ...race, bivak_1_name: 'Camp', bivak_1_latitude: 50.2, bivak_1_longitude: 14.3 }}
        translations={[{ language: 'cs', finish_description: 'Hospoda', bivak_1_name: null }]}
      />,
    );

    expect(screen.getByText(/: Pub/)).toBeInTheDocument();
    fireEvent.click(screen.getByAltText('cs'));

    expect(screen.getByText(/: Hospoda/)).toBeInTheDocument();
    expect(screen.getByText(/: Camp/)).toBeInTheDocument();
  });
});
