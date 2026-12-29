import { formatDateRange } from './dateRange';
import { adminRacePhase, formatOffset, formatRaceWindow } from './raceTimeWindows';

const t = (key, { time }) => `${time} after registration`;
const HOUR = 3600;
const dates = {
  start_showing_checkpoints_at: '2026-05-01T08:00:00Z',
  end_showing_checkpoints_at: '2026-05-03T10:00:00Z',
  start_logging_at: '2026-05-01T10:00:00Z',
  end_logging_at: '2026-05-02T10:00:00Z',
};

describe('formatOffset', () => {
  it('splits into days, hours and minutes', () => {
    expect(formatOffset(0, 'en')).toBe('0 hr');
    expect(formatOffset(24.5 * HOUR, 'en')).toBe('1 day 30 min');
    expect(formatOffset(-2 * HOUR, 'en')).toBe('−2 hr');
  });
});

describe('formatRaceWindow', () => {
  it('shows dates for a fixed race, even with leftover offsets', () => {
    const race = { ...dates, time_constraint_mode: 'fixed', start_logging_offset_seconds: HOUR };
    expect(formatRaceWindow(race, 'logging', t, 'en')).toBe(formatDateRange(dates.start_logging_at, dates.end_logging_at));
    expect(adminRacePhase(race, Date.parse('2026-05-01T12:00:00Z'))).toBe('LOGGING');
  });

  it('keeps the race date for an end without an offset', () => {
    const race = { ...dates, time_constraint_mode: 'registration_shift', start_logging_offset_seconds: 2 * HOUR };
    expect(formatRaceWindow(race, 'logging', t, 'en')).toMatch(/^2 hr after registration – \d/);
    expect(formatRaceWindow(race, 'showing', t, 'en')).not.toMatch(/registration/);
  });

  it('derives offsets from the start of logging when the race has none', () => {
    const race = { ...dates, time_constraint_mode: 'registration_shift' };
    expect(formatRaceWindow(race, 'showing', t, 'en')).toBe('−2 hr – 2 days after registration');
    expect(formatRaceWindow(race, 'logging', t, 'en')).toBe('0 hr – 1 day after registration');
    expect(adminRacePhase(race)).toBe('PER_REGISTRATION');
  });
});
