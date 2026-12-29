import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import './CheckpointsList.css';
import { useTime, formatDate, isContentShown, SHOW_START_RETRIES, SHOW_START_RETRY_MS } from '../contexts/TimeContext';
import { raceApi } from '../services/raceApi';
import { getCheckpointReadOnlyMessage } from '../utils/checkpointStatus';
import { resizeImageWithExif } from '../utils/image';
import { logger } from '../utils/logger';
import { copyCoordinatesToClipboard, getNavigationTarget } from '../utils/navigation';
import { needsConnection } from '../utils/network';
import { discardLog, submitLog } from '../utils/offlineLogs';
import { useItemsWithPending } from '../utils/useOfflineLogs';

import CoordinateActions from './CoordinateActions';
import FavouriteButton from './FavouriteButton';
import FilePickerButton from './FilePickerButton';
import SafeDescription from './SafeDescription';
import StatusBadge from './StatusBadge';
import Toast from './Toast';

const getCheckpointUploadErrorMessage = (t, err) => {
  if (err?.status === 413) return t('map.uploadTooLarge');

  if (err?.status === 400) {
    const backendMessage = String(err?.message || '').toLowerCase();
    if (backendMessage.includes('invalid image') || backendMessage.includes('extension')) {
      return t('map.invalidImageUpload');
    }
  }

  return t('map.visitLogFailed', { message: err?.message || t('map.unknownError') });
};

const getStatusTone = ({ visited, pending }) => {
  if (pending) return 'bg-warning text-dark';
  return visited ? 'bg-success' : 'bg-secondary';
};

const getStatusLabel = (t, { visited, pending }) => {
  if (pending) return t('offline.waitingToSend');
  return visited ? t('map.visited') : t('map.notVisited');
};

function CheckpointsList({ topOffset = 56 }) {
  const { t } = useTranslation();

  const getCheckpointPoints = (checkpoint) => {
    if (checkpoint?.numOfPoints !== null && checkpoint?.numOfPoints !== undefined) return checkpoint.numOfPoints;
    if (checkpoint?.num_of_points !== null && checkpoint?.num_of_points !== undefined) return checkpoint.num_of_points;
    if (checkpoint?.points !== null && checkpoint?.points !== undefined) return checkpoint.points;
    return 0;
  };

  const { activeRace, timeInfo, selectedLanguage } = useTime();
  const [loadedCheckpoints, setCheckpoints] = useState([]);
  const [selectedCheckpoint, setSelectedCheckpoint] = useState(null);
  const [selectedImage, setSelectedImage] = useState(null);
  const [imagePreview, setImagePreview] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [toast, setToast] = useState(null);
  const [checkpointError, setCheckpointError] = useState(false);
  const [showScrollTop, setShowScrollTop] = useState(false);
  const userLocationRef = useRef(null);

  const apiUrl = import.meta.env.VITE_API_URL;
  const activeRaceId = activeRace?.race_id ?? activeRace?.id ?? null;
  const activeTeamId = activeRace?.team_id ?? null;
  const showCheckpoints = isContentShown(timeInfo);

  useEffect(() => {
    if (!navigator.geolocation) return undefined;

    const onPosition = ({ coords }) => {
      userLocationRef.current = {
        latitude: coords.latitude,
        longitude: coords.longitude,
        timestamp: Date.now(),
      };
    };
    const onError = (error) => {
      logger.warn('GEOLOCATION', 'Checkpoint list location unavailable', error.message);
    };

    navigator.geolocation.getCurrentPosition(onPosition, onError, {
      enableHighAccuracy: false,
      timeout: 5000,
    });
    const watchId = navigator.geolocation.watchPosition(onPosition, onError, {
      enableHighAccuracy: true,
      maximumAge: 3000,
      timeout: 8000,
    });

    return () => navigator.geolocation.clearWatch(watchId);
  }, []);

  useEffect(() => {
    if (!activeRaceId || !activeTeamId) return undefined;
    // The API refuses checkpoints outside the showing window: fetch only while
    // they're shown, and again when showing starts.
    if (!showCheckpoints) {
      setCheckpoints([]);
      return undefined;
    }
    let cancelled = false;
    let retryTimer = null;
    let retriesLeft = SHOW_START_RETRIES;

    const fetchCheckpoints = () => {
      logger.info('RACE', 'Fetching checkpoints for list', { raceId: activeRaceId, teamId: activeTeamId, language: selectedLanguage });
      setCheckpointError(false);

      raceApi
        .getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage)
        .then((data) => {
          if (cancelled) return;
          logger.success('RACE', 'Checkpoints loaded for list', { count: data?.length || 0 });
          setCheckpoints(data);
          setCheckpointError(false);
        })
        .catch((err) => {
          if (cancelled) return;
          if (err.status === 403 && retriesLeft > 0) {
            retriesLeft -= 1;
            retryTimer = setTimeout(fetchCheckpoints, SHOW_START_RETRY_MS);
            return;
          }
          logger.error('RACE', 'Failed to fetch checkpoints for list', err.message);
          setCheckpointError(true);
          setToast({
            message: t('map.checkpointsLoadFailed'),
            type: 'error',
            duration: 0,
          });
        });
    };

    fetchCheckpoints();
    return () => {
      cancelled = true;
      clearTimeout(retryTimer);
    };
  }, [activeRaceId, activeTeamId, selectedLanguage, showCheckpoints, t]);

  const loggingAllowed = timeInfo.state === 'LOGGING';

  const checkpoints = useItemsWithPending({
    items: loadedCheckpoints,
    setItems: setCheckpoints,
    kind: 'checkpoint',
    doneField: 'visited',
    raceId: activeRaceId,
    teamId: activeTeamId,
    reload: () => {
      raceApi.getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage).then(setCheckpoints).catch(() => undefined);
    },
  });

  const handleImageSelect = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const { resizedFile, previewDataUrl } = await resizeImageWithExif(file);
      setSelectedImage(resizedFile);
      setImagePreview(previewDataUrl);
    } catch (err) {
      logger.error('IMAGE', 'Failed to process image', err?.message || err);
      setToast({
        message: t('map.imageProcessFailed'),
        type: 'error',
        duration: 5000,
      });
    }
  };

  const refreshCheckpoints = async () => {
    try {
      const data = await raceApi.getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage);
      logger.success('RACE', 'Checkpoints refreshed for list', { count: data?.length || 0 });
      setCheckpoints(data);
      setCheckpointError(false);
    } catch (err) {
      logger.error('RACE', 'Failed to refresh checkpoints', err.message);
      setToast({
        message: t('map.visitLogFailed', { message: err.message || t('map.unknownError') }),
        type: 'error',
        duration: 5000,
      });
      throw err;
    }
  };

  const handleLogVisit = async () => {
    if (!selectedCheckpoint) return;
    logger.info('RACE', 'Logging checkpoint from list', { checkpointId: selectedCheckpoint.id, hasImage: !!selectedImage });
    setIsUploading(true);
    try {
      const outcome = await submitLog({
        kind: 'checkpoint',
        raceId: activeRaceId,
        teamId: activeTeamId,
        itemId: selectedCheckpoint.id,
        title: selectedCheckpoint.title,
        position: userLocationRef.current,
        image: selectedImage,
      });
      if (outcome === 'saved') {
        setToast({ message: t('offline.savedInPhone'), type: 'info', duration: 5000 });
        handleCloseOverlay();
        return;
      }
      await refreshCheckpoints();
      setToast({
        message: t('map.visitLogged'),
        type: 'success',
        duration: 3000,
      });
      handleCloseOverlay();
    } catch (err) {
      logger.error('RACE', 'Failed to log checkpoint from list', err.message);
      setToast({
        message: getCheckpointUploadErrorMessage(t, err),
        type: 'error',
        duration: 5000,
      });
    } finally {
      setIsUploading(false);
    }
  };

  const handleDeleteVisit = async () => {
    if (!selectedCheckpoint) return;
    logger.info('RACE', 'Deleting checkpoint visit from list', { checkpointId: selectedCheckpoint.id });
    try {
      if (shownCheckpoint.pending) {
        // Not sent yet: just drop it from the phone, unless it's leaving now.
        const outcome = await discardLog({ kind: 'checkpoint', raceId: activeRaceId, teamId: activeTeamId, itemId: shownCheckpoint.id });
        if (outcome === 'sending') {
          setToast({ message: t('offline.beingSent'), type: 'warning', duration: 5000 });
          return;
        }
        if (outcome === 'removed') {
          setToast({ message: t('checkpointsList.deleteSuccess'), type: 'success', duration: 3000 });
          handleCloseOverlay();
          return;
        }
      }
      await raceApi.deleteVisit(activeRaceId, { checkpoint_id: selectedCheckpoint.id, team_id: activeTeamId });
      await refreshCheckpoints();
      setToast({
        message: t('checkpointsList.deleteSuccess'),
        type: 'success',
        duration: 3000,
      });
      handleCloseOverlay();
    } catch (err) {
      logger.error('RACE', 'Failed to delete checkpoint visit from list', err.message);
      setToast({
        message: needsConnection(err) ? t('offline.needsConnection') : t('map.visitDeleteFailed', { message: err.message || t('map.unknownError') }),
        type: 'error',
        duration: 5000,
      });
    }
  };

  const handleRetry = () => {
    if (!activeRaceId || !activeTeamId) return;
    logger.info('RACE', 'Retrying checkpoint fetch for list', { raceId: activeRaceId, teamId: activeTeamId });
    setToast(null);
    setCheckpointError(false);

    raceApi
      .getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage)
      .then((data) => {
        setCheckpoints(data);
        setCheckpointError(false);
        setToast({
          message: t('map.checkpointsLoaded'),
          type: 'success',
          duration: 3000,
        });
      })
      .catch((err) => {
        logger.error('RACE', 'Retry failed for checkpoint list', err.message);
        setCheckpointError(true);
        setToast({
          message: t('map.checkpointsLoadFailed'),
          type: 'error',
          duration: 0,
        });
      });
  };

  const handleFavouriteError = (err) => {
    setToast({
      message: needsConnection(err) ? t('offline.needsConnection') : t('favourites.saveFailed', { message: err?.message || t('map.unknownError') }),
      type: 'error',
      duration: 5000,
    });
  };

  const handleCloseOverlay = () => {
    setSelectedCheckpoint(null);
    setSelectedImage(null);
    setImagePreview(null);
  };

  const handleCopyCoordinates = async (point) => {
    try {
      const copied = await copyCoordinatesToClipboard(point);
      setToast({
        message: copied ? t('map.coordinatesCopied') : t('map.coordinatesCopyFailed'),
        type: copied ? 'success' : 'error',
        duration: copied ? 2500 : 4000,
      });
    } catch (err) {
      logger.error('NAVIGATION', 'Failed to copy coordinates', err?.message || err);
      setToast({
        message: t('map.coordinatesCopyFailed'),
        type: 'error',
        duration: 4000,
      });
    }
  };

  const selectedCheckpointNavigationTarget = selectedCheckpoint
    ? getNavigationTarget({
        latitude: selectedCheckpoint.latitude,
        longitude: selectedCheckpoint.longitude,
        title: selectedCheckpoint.title,
      })
    : null;

  useEffect(() => {
    const onScroll = () => {
      setShowScrollTop(window.scrollY > 240);
    };

    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const handleScrollTop = () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  // What's left to do comes first (favourites on top); visited checkpoints
  // sink to the bottom.
  const sortedCheckpoints = [...checkpoints].sort(
    (a, b) => Number(a.visited) - Number(b.visited) || Number(Boolean(b.is_favourite)) - Number(Boolean(a.is_favourite)),
  );
  const visitedCount = checkpoints.filter(cp => cp.visited).length;
  // The overlay shows the selected checkpoint from the list, so favourite
  // changes made in the overlay are reflected right away.
  const shownCheckpoint = selectedCheckpoint
    ? checkpoints.find(cp => cp.id === selectedCheckpoint.id) ?? selectedCheckpoint
    : null;

  return (
    <>
      {toast && (
        <Toast
          message={toast.message}
          type={toast.type}
          duration={toast.duration}
          onClose={() => setToast(null)}
        />
      )}

      {checkpointError && (
        <div
          className="checkpoint-list-error"
          style={{ top: `${topOffset + 10}px` }}
        >
          <span className="checkpoint-list-error-text">⚠ {t('map.checkpointsLoadFailed')}</span>
          <button className="btn btn-sm btn-primary" onClick={handleRetry}>
            {t('map.retry')}
          </button>
        </div>
      )}

      {isUploading && (
        <div className="checkpoint-list-loading-overlay">
          <div className="checkpoint-list-loading-dialog">
            <div className="spinner-border text-primary mb-3 checkpoint-list-loading-spinner" role="status">
              <span className="visually-hidden">{t('map.loading')}</span>
            </div>
            <div className="checkpoint-list-loading-text">{t('map.uploading')}</div>
          </div>
        </div>
      )}

      <StatusBadge
        topOffset={topOffset}
        isShown={showCheckpoints}
        loggingAllowed={loggingAllowed}
        timeInfo={timeInfo}
        itemName={t('map.checkpoints')}
      />

      <div className="container mt-4">
        <div className="d-flex justify-content-between align-items-center mb-3">
          <h3 className="mb-0">{t('map.checkpoints')}</h3>
        </div>
        {showCheckpoints && checkpoints.length > 0 && (
          <p className="text-muted small mb-2 checkpoint-list-progress">
            {t('checkpointsList.progress', { visited: visitedCount, total: checkpoints.length })}
          </p>
        )}

        {!showCheckpoints && (
          <div className="alert alert-warning">
            {t('map.checkpointsNotShown')}
            {timeInfo.state === 'BEFORE_SHOW' && <div>{t('map.checkpointsShowAt', { time: formatDate(timeInfo.startShow) })}</div>}
            {timeInfo.state === 'AFTER_SHOW' && <div>{t('map.checkpointsEndedAt', { time: formatDate(timeInfo.endShow) })}</div>}
          </div>
        )}

        {showCheckpoints && (
          <div className="row g-2">
            {sortedCheckpoints.map((checkpoint) => (
              <div className="col-12 col-md-6 col-lg-3" key={checkpoint.id}>
                <div
                  className={`card h-100 checkpoint-list-card ${checkpoint.is_favourite ? 'checkpoint-list-card-favourite' : ''} ${checkpoint.visited ? 'checkpoint-list-card-visited' : ''}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => setSelectedCheckpoint(checkpoint)}
                  onKeyDown={(e) => {
                    if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
                      e.preventDefault();
                      setSelectedCheckpoint(checkpoint);
                    }
                  }}
                >
                  <span className="checkpoint-list-card-chevron" aria-hidden="true">›</span>
                  <div className="card-body p-2 pe-4">
                    <div className="d-flex justify-content-between align-items-start gap-2 mb-1">
                      <div className="d-flex align-items-start">
                        <FavouriteButton
                          raceId={activeRaceId}
                          checkpoint={checkpoint}
                          setCheckpoints={setCheckpoints}
                          onError={handleFavouriteError}
                        />
                        <h6 className="card-title mb-0 checkpoint-list-card-title">
                          {checkpoint.title}
                        </h6>
                      </div>
                      <span className={`badge ${getStatusTone(checkpoint)}`}>
                        {getStatusLabel(t, checkpoint)}
                      </span>
                    </div>
                    <div className="d-flex justify-content-between align-items-center">
                      <span className="badge bg-primary small">{t('tasks.points', { count: getCheckpointPoints(checkpoint) })}</span>
                    </div>
                  </div>
                </div>
              </div>
            ))}
            {checkpoints.length === 0 && (
              <div className="col-12">
                <div className="alert alert-info">{t('checkpointsList.noneAvailable')}</div>
              </div>
            )}
          </div>
        )}
      </div>

      {shownCheckpoint && (
        <div
          className="checkpoint-list-overlay"
          style={{ top: topOffset }}
        >
          <div className="container">
            <div className="d-flex justify-content-between align-items-start gap-2 mb-3">
              <div className="d-flex align-items-center gap-1">
                {showCheckpoints && (
                  <FavouriteButton
                    raceId={activeRaceId}
                    checkpoint={shownCheckpoint}
                    setCheckpoints={setCheckpoints}
                    onError={handleFavouriteError}
                    size="lg"
                  />
                )}
                <h3 className="mb-0">{shownCheckpoint.title}</h3>
              </div>
              <button className="btn btn-sm btn-outline-secondary flex-shrink-0 text-nowrap" onClick={handleCloseOverlay}>
                ✕ {t('map.close')}
              </button>
            </div>

            <div className="mb-3">
              <span className={`badge ${getStatusTone(shownCheckpoint)}`}>
                {shownCheckpoint.visited && !shownCheckpoint.pending ? '✓ ' : ''}{getStatusLabel(t, shownCheckpoint)}
              </span>
              <span className="badge bg-primary ms-2">{t('tasks.points', { count: getCheckpointPoints(shownCheckpoint) })}</span>
            </div>

            <CoordinateActions
              point={shownCheckpoint}
              label={t('checkpointsList.coordinates')}
              coordinatesText={`${shownCheckpoint.latitude}, ${shownCheckpoint.longitude}`}
              canNavigate={Boolean(selectedCheckpointNavigationTarget)}
              onCopy={handleCopyCoordinates}
            />

            {shownCheckpoint.description && (
              <SafeDescription html={shownCheckpoint.description} className="mb-3" />
            )}

            {shownCheckpoint.visited && shownCheckpoint.image_filename && (
              <div className="mb-3">
                <label className="form-label">{t('map.visitPhotoLabel')}</label>
                <div>
                  <img
                    src={`${apiUrl}/static/images/${shownCheckpoint.image_filename}`}
                    alt={t('map.visitPhotoAlt')}
                    className="checkpoint-list-visit-photo"
                  />
                </div>
              </div>
            )}

            {loggingAllowed && imagePreview && (
              <div className="mb-3">
                <label className="form-label">{t('tasks.previewLabel')}</label>
                <div>
                  <img
                    src={imagePreview}
                    alt={t('tasks.previewAlt')}
                    className="checkpoint-list-image-preview"
                  />
                </div>
              </div>
            )}

            {loggingAllowed ? (
              <>
                {!shownCheckpoint.pending && (
                  <div className="mb-4">
                    <label className="form-label">{t('map.attachPhoto')}</label>
                    <FilePickerButton accept="image/*" onChange={handleImageSelect} fileName={selectedImage?.name} />
                    <div className="form-text">{t('checkpointsList.imageHelp')}</div>
                  </div>
                )}

                <div className="overlay-action-bar">
                  {!shownCheckpoint.pending && (
                    <button className="btn btn-primary btn-lg" onClick={handleLogVisit}>
                      {shownCheckpoint.visited ? t('map.logVisitWithPhoto') : t('map.logVisit')}
                    </button>
                  )}
                  {shownCheckpoint.visited && (
                    <button className="btn btn-outline-danger" onClick={handleDeleteVisit}>
                      {t('map.deleteVisit')}
                    </button>
                  )}
                </div>
              </>
            ) : (
              <div className="alert alert-warning">{getCheckpointReadOnlyMessage(t, shownCheckpoint, timeInfo)}</div>
            )}
          </div>
        </div>
      )}

      {!selectedCheckpoint && showScrollTop && (
        <button
          type="button"
          className="checkpoint-list-scroll-top"
          onClick={handleScrollTop}
          aria-label={t('checkpointsList.scrollToTop')}
          title={t('checkpointsList.scrollToTop')}
        >
          <span aria-hidden="true">↑</span>
        </button>
      )}
    </>
  );
}

export default CheckpointsList;
