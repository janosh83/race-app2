import { act, render, screen, waitFor, within } from '@testing-library/react';
import React from 'react';


import { raceApi } from '../services/raceApi';

import Standings from './Standings';

// Mock dependencies
vi.mock('../services/raceApi');
vi.mock('../utils/api');

describe('Standings Component', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  describe('Loading state', () => {
    test('shows loading message while fetching', () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockImplementation(() => new Promise(() => {})); // never resolves

      render(<Standings />);

      expect(screen.getByText('Loading results...')).toBeInTheDocument();
    });
  });

  describe('Active race detection', () => {
    test('shows error when no active race is set', async () => {
      localStorage.removeItem('activeRace');

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('No active race found.')).toBeInTheDocument();
      });
    });

    test('fetches results using race_id property', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 5 }));
      raceApi.getResults.mockResolvedValue([]);

      render(<Standings />);

      await waitFor(() => {
        expect(raceApi.getResults).toHaveBeenCalledWith(5);
      });
    });

    test('fetches results using id property when race_id not available', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ id: 7 }));
      raceApi.getResults.mockResolvedValue([]);

      render(<Standings />);

      await waitFor(() => {
        expect(raceApi.getResults).toHaveBeenCalledWith(7);
      });
    });

    test('fetches results using raceId property as fallback', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ raceId: 9 }));
      raceApi.getResults.mockResolvedValue([]);

      render(<Standings />);

      await waitFor(() => {
        expect(raceApi.getResults).toHaveBeenCalledWith(9);
      });
    });
  });

  describe('Results display', () => {
    test('displays results table with correct data', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = [
        {
          team: 'Team A',
          category: 'Category 1',
          points_for_checkpoints: 50,
          points_for_tasks: 30,
          total_points: 80,
        },
        {
          team: 'Team B',
          category: 'Category 2',
          points_for_checkpoints: 40,
          points_for_tasks: 20,
          total_points: 60,
        },
      ];
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Team A')).toBeInTheDocument();
        expect(screen.getByText('Team B')).toBeInTheDocument();
        expect(screen.getByText('Category 1')).toBeInTheDocument();
        expect(screen.getByText('Category 2')).toBeInTheDocument();
      });
    });

    test('displays correct column headers', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = [
        { team: 'Team A', total_points: 80, points_for_checkpoints: 50, points_for_tasks: 30, category: 'Cat 1' },
      ];
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      // Wait for loading to complete
      await waitFor(() => {
        expect(screen.queryByText('Loading results...')).not.toBeInTheDocument();
      });

      expect(screen.getByText('#')).toBeInTheDocument();
      expect(screen.getByText('Team')).toBeInTheDocument();
      expect(screen.getByText('Category')).toBeInTheDocument();
      expect(screen.getByText('Points for Checkpoints')).toBeInTheDocument();
      expect(screen.getByText('Points for Tasks')).toBeInTheDocument();
      expect(screen.getByText('Total Points')).toBeInTheDocument();
    });

    test('shows message when no results available', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockResolvedValue([]);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('No results available for this race.')).toBeInTheDocument();
      });
    });

    test('shows points only for the logged-in team', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1, team_id: 10 }));
      raceApi.getResults.mockResolvedValue([
        {
          team_id: 10,
          team: 'My Team',
          category: 'Category 1',
          points_for_checkpoints: 50,
          points_for_tasks: 30,
          total_points: 80,
        },
        {
          team_id: 20,
          team: 'Other Team',
          category: 'Category 2',
          points_for_checkpoints: 40,
          points_for_tasks: 20,
          total_points: 60,
        },
      ]);

      render(<Standings />);

      await act(async () => {
        await Promise.resolve();
      });

      expect(screen.getByText('My Team')).toBeInTheDocument();
      expect(screen.getByText('Other Team')).toBeInTheDocument();

      const ownRow = screen.getByRole('row', { name: /My Team/i });
      const otherRow = screen.getByRole('row', { name: /Other Team/i });

      expect(ownRow).toHaveClass('standings-own-team');
      expect(otherRow).not.toHaveClass('standings-own-team');
      expect(within(ownRow).getByText('Your team')).toBeInTheDocument();
      expect(within(otherRow).queryByText('Your team')).not.toBeInTheDocument();

      expect(within(ownRow).getByText('50')).toBeInTheDocument();
      expect(within(ownRow).getByText('30')).toBeInTheDocument();
      expect(within(ownRow).getByText('80')).toBeInTheDocument();

      expect(within(otherRow).queryByText('40')).not.toBeInTheDocument();
      expect(within(otherRow).queryByText('20')).not.toBeInTheDocument();
      expect(within(otherRow).queryByText('60')).not.toBeInTheDocument();
      expect(within(otherRow).getAllByLabelText('hidden-points')).toHaveLength(3);
    });
  });

  describe('Ranking', () => {
    // Ranked by the server; it doesn't send other teams' points.
    const ranked = (team, from, to = from) => ({
      team, position_from: from, position_to: to, points_for_checkpoints: null, points_for_tasks: null, total_points: null,
    });
    const rowTexts = () => screen.getAllByRole('row').slice(1).map(row => row.textContent);

    test('keeps the order and places from the server', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockResolvedValue([
        ranked('Team A', 1), ranked('Team C', 2, 3), ranked('Team B', 2, 3), ranked('Team D', 4),
      ]);

      render(<Standings />);

      await screen.findByText('Team A');
      expect(rowTexts()).toEqual([
        expect.stringMatching(/^1\.Team A/),
        expect.stringMatching(/^2\.-3\.Team C/),
        expect.stringMatching(/^2\.-3\.Team B/),
        expect.stringMatching(/^4\.Team D/),
      ]);
    });
  });

  test('a disqualified team keeps its place but is marked as out of competition', async () => {
    localStorage.setItem('activeRace', JSON.stringify({ race_id: 1, team_id: 10 }));
    raceApi.getResults.mockResolvedValue([
      { team_id: 20, team: 'Out Team', position_from: 1, position_to: 1, disqualified: true },
      { team_id: 10, team: 'My Team', position_from: 2, position_to: 2, disqualified: false, total_points: 4 },
    ]);

    render(<Standings />);

    const outRow = await screen.findByRole('row', { name: /Out Team/ });
    expect(outRow).toHaveTextContent(/^1\./);
    expect(outRow).toHaveClass('standings-out-of-competition');
    expect(within(outRow).getByText('Out of competition')).toBeInTheDocument();
    const ownRow = screen.getByRole('row', { name: /My Team/ });
    expect(ownRow).toHaveTextContent(/^2\./);
    expect(ownRow).not.toHaveClass('standings-out-of-competition');
    expect(screen.getByText(/They keep their place in the results/)).toBeInTheDocument();
  });

  describe('Error handling', () => {
    test('displays error message when API call fails', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockRejectedValue(new Error('Network error'));

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Network error')).toBeInTheDocument();
      });
    });

    test('displays generic error when error has no message', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockRejectedValue({});

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Failed to fetch results')).toBeInTheDocument();
      });
    });
  });

  describe('API response normalization', () => {
    test('handles direct array response', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = [
        { team: 'Team A', total_points: 80, points_for_checkpoints: 50, points_for_tasks: 30 },
      ];
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Team A')).toBeInTheDocument();
      });
    });

    test('handles response with data property', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = {
        data: [
          { team: 'Team A', total_points: 80, points_for_checkpoints: 50, points_for_tasks: 30 },
        ],
      };
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Team A')).toBeInTheDocument();
      });
    });

    test('handles response with results property', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = {
        results: [
          { team: 'Team A', total_points: 80, points_for_checkpoints: 50, points_for_tasks: 30 },
        ],
      };
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Team A')).toBeInTheDocument();
      });
    });

    test('handles response with standings property', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = {
        standings: [
          { team: 'Team A', total_points: 80, points_for_checkpoints: 50, points_for_tasks: 30 },
        ],
      };
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Team A')).toBeInTheDocument();
      });
    });

    test('handles non-array response by defaulting to empty array', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockResolvedValue({ someOtherProperty: 'value' });

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('No results available for this race.')).toBeInTheDocument();
      });
    });
  });

  describe('Component rendering', () => {
    test('renders heading', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      raceApi.getResults.mockResolvedValue([]);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByText('Race Results')).toBeInTheDocument();
      });
    });

    test('renders table structure', async () => {
      localStorage.setItem('activeRace', JSON.stringify({ race_id: 1 }));
      const mockResults = [
        { team: 'Team A', total_points: 80, points_for_checkpoints: 50, points_for_tasks: 30, category: 'Cat 1' },
      ];
      raceApi.getResults.mockResolvedValue(mockResults);

      render(<Standings />);

      await waitFor(() => {
        expect(screen.getByRole('table')).toBeInTheDocument();
        expect(screen.getByRole('row', { name: /Team A/i })).toBeInTheDocument();
      });
    });
  });
});
