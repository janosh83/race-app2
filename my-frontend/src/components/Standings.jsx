import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import './Standings.css';

import { raceApi } from '../services/raceApi';

const normalizeComparableId = (value) => (
  value === null || value === undefined ? null : String(value)
);

function Standings() {
  const { t } = useTranslation();
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const activeRace = useMemo(() => {
    try {
      return JSON.parse(localStorage.getItem('activeRace') || 'null');
    } catch {
      return null;
    }
  }, []);
  const activeRaceId = activeRace?.race_id ?? activeRace?.id ?? activeRace?.raceId;
  const activeTeamId = normalizeComparableId(activeRace?.team_id);

  // The server ranks and orders the teams, because it doesn't send other
  // teams' points. Teams with equal points share a place (e.g. 2.-4.).
  const rankedResults = useMemo(() => (Array.isArray(results) ? results : [])
    .map((result) => ({
      ...result,
      normalizedTeamId: normalizeComparableId(result?.team_id ?? result?.id),
      positionLabel: result.position_from === result.position_to
        ? `${result.position_from}.`
        : `${result.position_from}.-${result.position_to}.`,
    })),
  [results]);

  useEffect(() => {
    const fetchResults = async () => {
      if (!activeRaceId) {
        setError(t('results.noActiveRace'));
        setLoading(false);
        return;
      }

      try {
      // Use raceApi proxy which uses apiFetch under the hood
      const payload = await raceApi.getResults(activeRaceId);
        // normalize common shapes: array or { data: [...] } etc.
        const data = Array.isArray(payload) ? payload : (payload?.data || payload?.results || payload?.standings || []);
        setResults(data);
      } catch (err) {
        setError(err?.message || t('results.fetchFailed'));
      } finally {
        setLoading(false);
      }
    };

    fetchResults();
  }, [activeRaceId, t]);

  if (loading) return <div>{t('results.loading')}</div>;
  if (error) return <div className="alert alert-danger">{error}</div>;

  const isOwnTeam = (result) => activeTeamId !== null && result.normalizedTeamId === activeTeamId;

  const renderPointsCell = (result, value, emphasize = false) => {
    if (!isOwnTeam(result)) {
      return <span aria-label="hidden-points">-</span>;
    }

    return emphasize ? <strong>{value}</strong> : value;
  };

  return (
    <div className="container mt-5">
      <h1>{t('results.title')}</h1>
      {rankedResults.length === 0 ? (
        <p>{t('results.noResults')}</p>
      ) : (
        // Phones get rank, team, category and total; the per-section breakdown
        // starts at 768px. table-responsive keeps long names from widening the page.
        <div className="table-responsive">
          <table className="table align-middle">
            <thead>
              <tr>
                <th>{t('results.position')}</th>
                <th>{t('results.team')}</th>
                <th>{t('results.category')}</th>
                <th className="d-none d-md-table-cell">{t('results.pointsCheckpoints')}</th>
                <th className="d-none d-md-table-cell">{t('results.pointsTasks')}</th>
                <th>{t('results.pointsTotal')}</th>
              </tr>
            </thead>
            <tbody>
              {rankedResults.map((result, index) => (
                <tr
                  key={index}
                  className={[
                    isOwnTeam(result) && 'standings-own-team',
                    result.disqualified && 'standings-out-of-competition',
                  ].filter(Boolean).join(' ')}
                  aria-current={isOwnTeam(result) ? 'true' : undefined}
                >
                  <td style={{ fontWeight: 600 }}>{result.positionLabel}</td>
                  <td>
                    {result.team}
                    {isOwnTeam(result) && (
                      <span className="badge rounded-pill bg-primary ms-2">{t('results.yourTeam')}</span>
                    )}
                    {result.disqualified && (
                      <span className="badge rounded-pill bg-secondary ms-2">{t('results.outOfCompetition')}</span>
                    )}
                  </td>
                  <td>{result.category}</td>
                  <td className="d-none d-md-table-cell">{renderPointsCell(result, result.points_for_checkpoints)}</td>
                  <td className="d-none d-md-table-cell">{renderPointsCell(result, result.points_for_tasks)}</td>
                  <td>{renderPointsCell(result, result.total_points, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rankedResults.some(result => result.disqualified) && (
            <p className="text-muted small">{t('results.outOfCompetitionNote')}</p>
          )}
        </div>
      )}
    </div>
  );
}

export default Standings;