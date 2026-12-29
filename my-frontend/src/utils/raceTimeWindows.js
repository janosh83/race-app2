import { timeStateForRace } from '../contexts/TimeContext';

import { formatDateRange, formatShortDateTime } from './dateRange';

const WINDOWS = {
  showing: {
    start: ['start_showing_offset_seconds', 'start_showing_checkpoints_at', 'start_showing_checkpoints'],
    end: ['end_showing_offset_seconds', 'end_showing_checkpoints_at', 'end_showing_checkpoints'],
  },
  logging: {
    start: ['start_logging_offset_seconds', 'start_logging_at', 'start_logging'],
    end: ['end_logging_offset_seconds', 'end_logging_at', 'end_logging'],
  },
};

const absoluteTime = (race, [, ...keys]) => keys.map(key => race[key]).find(Boolean) ?? null;

// Seconds from a team's registration to one end of a window, or null when the
// race's own date applies. Mirrors _shifted_time_windows in app/utils.py: a
// race with no offsets set uses its dates relative to its start of logging.
function offsetSeconds(race, fields) {
  if (race.time_constraint_mode !== 'registration_shift') return null;
  const hasOffsets = Object.values(WINDOWS).some(({ start, end }) => (
    [start, end].some(([offsetKey]) => race[offsetKey] !== null && race[offsetKey] !== undefined)
  ));
  if (hasOffsets) return race[fields[0]] ?? null;

  const base = absoluteTime(race, WINDOWS.logging.start);
  const value = absoluteTime(race, fields);
  return base && value ? Math.trunc((Date.parse(value) - Date.parse(base)) / 1000) : null;
}

// True when at least one end of a window depends on when the team registered,
// so the race as a whole has no single schedule.
export const hasPerTeamWindows = (race) => Object.values(WINDOWS).some(({ start, end }) => (
  offsetSeconds(race, start) !== null || offsetSeconds(race, end) !== null
));

// "30 days", "1 day 12 hr", "0 hr", with units in the given language
export function formatOffset(seconds, locale) {
  const totalMinutes = Math.round(Math.abs(seconds) / 60);
  const parts = [
    ['day', Math.floor(totalMinutes / (24 * 60))],
    ['hour', Math.floor((totalMinutes % (24 * 60)) / 60)],
    ['minute', totalMinutes % 60],
  ].filter(([, value]) => value > 0);
  if (parts.length === 0) parts.push(['hour', 0]);
  const text = parts
    .map(([unit, value]) => new Intl.NumberFormat(locale, { style: 'unit', unit, unitDisplay: 'short' }).format(value))
    .join(' ');
  return seconds < 0 ? `−${text}` : text;
}

// A race's 'showing' or 'logging' window for admin: dates for a fixed race,
// e.g. "30 days – 32 days after registration" for a registration-shifted one.
export function formatRaceWindow(race, windowName, t, locale) {
  const { start, end } = WINDOWS[windowName];
  const from = offsetSeconds(race, start);
  const to = offsetSeconds(race, end);
  const afterRegistration = (time) => t('admin.timeWindow.afterRegistration', { time });

  if (from === null && to === null) return formatDateRange(absoluteTime(race, start), absoluteTime(race, end));
  if (from !== null && to !== null) {
    return afterRegistration(`${formatOffset(from, locale)} – ${formatOffset(to, locale)}`);
  }
  // Only one end is shifted; the other keeps the race's date.
  const side = (offset, fields) => (offset !== null
    ? afterRegistration(formatOffset(offset, locale))
    : formatShortDateTime(absoluteTime(race, fields)));
  return `${side(from, start)} – ${side(to, end)}`;
}

// Phase of the race as a whole; with per-team windows there isn't one.
export const adminRacePhase = (race, now = Date.now()) => (
  hasPerTeamWindows(race) ? 'PER_REGISTRATION' : timeStateForRace(now, race).state
);
