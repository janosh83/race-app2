import { fireEvent, render, screen } from '@testing-library/react';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

import { useTime } from '../../contexts/TimeContext';
import cs from '../../locales/cs/translation.json';
import de from '../../locales/de/translation.json';
import en from '../../locales/en/translation.json';
import InstallHint from '../InstallHint';

import HelpPage from './HelpPage';

const brand = vi.hoisted(() => ({ APP_NAME: 'Race App', SUPPORT_EMAIL: '' }));
vi.mock('../../utils/brand', () => brand);
vi.mock('../../contexts/TimeContext', async (importOriginal) => ({ ...(await importOriginal()), useTime: vi.fn() }));

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1';
const useAgent = (agent) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(agent);
const show = (element) => render(<MemoryRouter>{element}</MemoryRouter>);
const isOpen = (title) => screen.getByText(title).closest('details').open;

beforeEach(() => {
  localStorage.clear();
  useTime.mockReturnValue({ activeRace: null, setSelectedLanguage: vi.fn() });
});
afterEach(() => vi.restoreAllMocks());

test('names buttons exactly as the app does', () => {
  const { container } = show(<HelpPage />);
  expect(screen.getByText(`Tap “${en.map.logVisit}”.`)).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/\$t\(|help\./);
});

test('opens the instructions for the phone in hand', () => {
  useAgent(IPHONE);
  show(<HelpPage />);
  expect(isOpen('Installing on iPhone')).toBe(true);
  expect(isOpen('Installing on Android')).toBe(false);
});

test("shows the selected race's contact, or where to find it", () => {
  const { unmount } = show(<HelpPage />);
  expect(screen.getByText(/in your registration email/)).toBeInTheDocument();
  unmount();
  useTime.mockReturnValue({ activeRace: { contact_email: 'info@race.test', contact_note: 'Call us' }, setSelectedLanguage: vi.fn() });
  show(<HelpPage />);
  expect(screen.getByRole('link', { name: 'info@race.test' })).toHaveAttribute('href', 'mailto:info@race.test');
  expect(screen.getByText('Call us')).toBeInTheDocument();
});

test('without a race contact, shows the address of the deployment', () => {
  brand.SUPPORT_EMAIL = 'help@app.test';
  show(<HelpPage />);
  brand.SUPPORT_EMAIL = '';
  expect(screen.getByRole('link', { name: 'help@app.test' })).toBeInTheDocument();
  expect(screen.queryByText(/in your registration email/)).not.toBeInTheDocument();
});

test('every language has the same help sections, and refers to existing texts', () => {
  const shape = ({ help }) => Object.entries(help.sections).map(([id, s]) => [id, s.steps.length, Boolean(s.note)]);
  for (const locale of [cs, de]) expect(shape(locale)).toEqual(shape(en));
  for (const locale of [en, cs, de]) {
    for (const [, key] of JSON.stringify(locale.help).matchAll(/\$t\(([^)]+)\)/g)) {
      expect(key.split('.').reduce((node, part) => node?.[part], locale), key).toEqual(expect.any(String));
    }
  }
});

describe('InstallHint', () => {
  test('is shown on an iPhone in the browser until closed for good', () => {
    useAgent(IPHONE);
    const { unmount } = show(<InstallHint />);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    unmount();
    show(<InstallHint />);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  test('is not shown on other devices or in the installed app', () => {
    const { unmount } = show(<InstallHint />);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    unmount();
    useAgent(IPHONE);
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    show(<InstallHint />);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
