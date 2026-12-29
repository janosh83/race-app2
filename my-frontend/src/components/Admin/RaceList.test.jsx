import { sortRacesForAdmin } from './RaceList';

describe('sortRacesForAdmin', () => {
  it('sorts races by the end of logging, latest first, races without it last', () => {
    const races = [
      { id: 1, name: 'Spring', end_logging_at: '2026-04-10T18:00:00Z' },
      { id: 2, name: 'No dates' },
      { id: 3, name: 'Autumn', end_logging_at: '2026-10-10T18:00:00Z' },
      { id: 4, name: 'Next year', end_logging_at: '2027-05-01T18:00:00Z' },
    ];

    const order = sortRacesForAdmin(races, Date.parse('2026-11-01T12:00:00Z')).map(({ race }) => race.name);

    expect(order).toEqual(['Next year', 'Autumn', 'Spring', 'No dates']);
  });

  it('puts registration-shifted races first, ignoring their leftover dates', () => {
    const shifted = { time_constraint_mode: 'registration_shift', start_logging_offset_seconds: 0, end_logging_at: '2020-01-01T00:00:00Z' };
    const races = [
      { id: 1, end_logging_at: '2027-05-01T18:00:00Z' },
      { id: 3, ...shifted },
      { id: 2, ...shifted },
    ];

    expect(sortRacesForAdmin(races).map(({ race, state }) => [race.id, state])).toEqual([
      [2, 'PER_REGISTRATION'], [3, 'PER_REGISTRATION'], [1, 'UNKNOWN'],
    ]);
  });
});
