import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import './Tasks.css';
import { useTime, formatDate, isContentShown, SHOW_START_RETRIES, SHOW_START_RETRY_MS } from '../contexts/TimeContext';
import { raceApi } from '../services/raceApi';
import { resizeImageWithExif } from '../utils/image';
import { logger } from '../utils/logger';
import { needsConnection } from '../utils/network';
import { discardLog, submitLog } from '../utils/offlineLogs';
import { useItemsWithPending } from '../utils/useOfflineLogs';

import FilePickerButton from './FilePickerButton';
import SafeDescription from './SafeDescription';
import StatusBadge from './StatusBadge';
import Toast from './Toast';

const getTaskUploadErrorMessage = (t, err) => {
  if (err?.status === 413) return t('tasks.uploadTooLarge');

  if (err?.status === 400) {
    const backendMessage = String(err?.message || '').toLowerCase();
    if (backendMessage.includes('invalid image') || backendMessage.includes('extension')) {
      return t('tasks.invalidImageUpload');
    }
  }

  return t('tasks.logFailed', { message: err?.message || t('tasks.unknownError') });
};

const getStatusTone = ({ completed, pending }) => {
  if (pending) return 'bg-warning text-dark';
  return completed ? 'bg-success' : 'bg-secondary';
};

const getStatusLabel = (t, { completed, pending }) => {
  if (pending) return t('offline.waitingToSend');
  return completed ? t('tasks.completed') : t('tasks.notCompleted');
};

function Tasks({ topOffset = 56 }) {
  const { t } = useTranslation();
  const { activeRace, timeInfo, selectedLanguage } = useTime();
  const [loadedTasks, setTasks] = useState([]);
  const [selectedTask, setSelectedTask] = useState(null);
  const [selectedImage, setSelectedImage] = useState(null);
  const [imagePreview, setImagePreview] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [toast, setToast] = useState(null);
  const [taskError, setTaskError] = useState(false);
  const [showScrollTop, setShowScrollTop] = useState(false);

  const apiUrl = import.meta.env.VITE_API_URL;
  const activeRaceId = activeRace?.race_id ?? activeRace?.id ?? null;
  const activeTeamId = activeRace?.team_id ?? null;
  const showTasks = isContentShown(timeInfo);

  // Fetch tasks with status
  useEffect(() => {
    if (!activeRaceId || !activeTeamId) return undefined;
    // The API refuses tasks outside the showing window: fetch only while
    // they're shown, and again when showing starts.
    if (!showTasks) {
      setTasks([]);
      return undefined;
    }
    let cancelled = false;
    let retryTimer = null;
    let retriesLeft = SHOW_START_RETRIES;

    const fetchTasks = () => {
      logger.info('RACE', 'Fetching tasks', { raceId: activeRaceId, teamId: activeTeamId, language: selectedLanguage });
      setTaskError(false);

      raceApi
        .getTasksStatus(activeRaceId, activeTeamId, selectedLanguage)
        .then((data) => {
          if (cancelled) return;
          logger.success('RACE', 'Tasks loaded', { count: data?.length || 0 });
          setTasks(data);
          setTaskError(false);
        })
        .catch((err) => {
          if (cancelled) return;
          if (err.status === 403 && retriesLeft > 0) {
            retriesLeft -= 1;
            retryTimer = setTimeout(fetchTasks, SHOW_START_RETRY_MS);
            return;
          }
          logger.error('RACE', 'Failed to fetch tasks', err.message);
          setTaskError(true);
          setToast({
            message: t('tasks.loadFailed'),
            type: 'error',
            duration: 0
          });
        });
    };

    fetchTasks();
    return () => {
      cancelled = true;
      clearTimeout(retryTimer);
    };
  }, [activeRaceId, activeTeamId, selectedLanguage, showTasks, t]);

  const loggingAllowed = timeInfo.state === 'LOGGING';

  const tasks = useItemsWithPending({
    items: loadedTasks,
    setItems: setTasks,
    kind: 'task',
    doneField: 'completed',
    raceId: activeRaceId,
    teamId: activeTeamId,
    reload: () => {
      raceApi.getTasksStatus(activeRaceId, activeTeamId, selectedLanguage).then(setTasks).catch(() => undefined);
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
        message: t('tasks.imageProcessFailed'),
        type: 'error',
        duration: 5000
      });
    }
  };

  const refreshTasks = async () => {
    try {
      const data = await raceApi.getTasksStatus(activeRaceId, activeTeamId, selectedLanguage);
      logger.success('RACE', 'Tasks refreshed', { count: data?.length || 0 });
      setTasks(data);
      setTaskError(false);
    } catch (err) {
      logger.error('RACE', 'Failed to refresh tasks', err.message);
      setToast({
        message: t('tasks.refreshFailed', { message: err.message || t('tasks.unknownError') }),
        type: 'error',
        duration: 5000
      });
      throw err; // Re-throw to handle in caller
    }
  };

  const handleLogTask = async () => {
    if (!selectedTask) return;
    logger.info('RACE', 'Logging task', { taskId: selectedTask.id, hasImage: !!selectedImage });
    setIsUploading(true);
    try {
      const outcome = await submitLog({
        kind: 'task',
        raceId: activeRaceId,
        teamId: activeTeamId,
        itemId: selectedTask.id,
        title: selectedTask.title,
        image: selectedImage,
      });
      if (outcome === 'saved') {
        setToast({ message: t('offline.savedInPhone'), type: 'info', duration: 5000 });
        handleCloseOverlay();
        return;
      }
      await refreshTasks();
      logger.success('RACE', 'Task logged successfully', { taskId: selectedTask.id });
      setToast({
        message: t('tasks.completedSuccess'),
        type: 'success',
        duration: 3000
      });
      handleCloseOverlay();
    } catch (err) {
      logger.error('RACE', 'Failed to log task', err.message);
      setToast({
        message: getTaskUploadErrorMessage(t, err),
        type: 'error',
        duration: 5000
      });
    } finally {
      setIsUploading(false);
    }
  };

  const handleDeleteTask = async () => {
    if (!selectedTask) return;
    logger.info('RACE', 'Deleting task completion', { taskId: selectedTask.id });
    try {
      if (selectedTask.pending) {
        // Not sent yet: just drop it from the phone, unless it's leaving now.
        const outcome = await discardLog({ kind: 'task', raceId: activeRaceId, teamId: activeTeamId, itemId: selectedTask.id });
        if (outcome === 'sending') {
          setToast({ message: t('offline.beingSent'), type: 'warning', duration: 5000 });
          return;
        }
        if (outcome === 'removed') {
          setToast({ message: t('tasks.deleteSuccess'), type: 'success', duration: 3000 });
          handleCloseOverlay();
          return;
        }
      }
      await raceApi.deleteTaskCompletion(activeRaceId, { task_id: selectedTask.id, team_id: activeTeamId });
      await refreshTasks();
      logger.success('RACE', 'Task completion deleted', { taskId: selectedTask.id });
      setToast({
        message: t('tasks.deleteSuccess'),
        type: 'success',
        duration: 3000
      });
      handleCloseOverlay();
    } catch (err) {
      logger.error('RACE', 'Failed to delete task completion', err.message);
      setToast({
        message: needsConnection(err) ? t('offline.needsConnection') : t('tasks.deleteFailed', { message: err.message || t('tasks.unknownError') }),
        type: 'error',
        duration: 5000
      });
    }
  };

  const handleRetryTasks = () => {
    if (!activeRaceId || !activeTeamId) return;
    logger.info('RACE', 'Retrying task fetch', { raceId: activeRaceId, teamId: activeTeamId });
    setToast(null);
    setTaskError(false);

    raceApi
      .getTasksStatus(activeRaceId, activeTeamId, selectedLanguage)
      .then((data) => {
        logger.success('RACE', 'Tasks loaded after retry', { count: data?.length || 0 });
        setTasks(data);
        setTaskError(false);
        setToast({
          message: t('tasks.loadedSuccess'),
          type: 'success',
          duration: 3000
        });
      })
      .catch((err) => {
        logger.error('RACE', 'Retry failed for tasks', err.message);
        setTaskError(true);
        setToast({
          message: t('tasks.loadFailed'),
          type: 'error',
          duration: 0
        });
      });
  };

  const handleCloseOverlay = () => {
    setSelectedTask(null);
    setSelectedImage(null);
    setImagePreview(null);
  };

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

  // Tasks still to do first; completed ones sink to the bottom.
  const sortedTasks = [...tasks].sort((a, b) => Number(a.completed) - Number(b.completed));
  const completedCount = tasks.filter(task => task.completed).length;

  return (
    <>
      {/* Toast notification */}
      {toast && (
        <Toast
          message={toast.message}
          type={toast.type}
          duration={toast.duration}
          onClose={() => setToast(null)}
        />
      )}

      {/* Retry button for task errors */}
      {taskError && (
        <div
          className="tasks-error-banner"
          style={{ top: `${topOffset + 10}px` }}
        >
            <span className="tasks-error-text">⚠ {t('tasks.loadFailedShort')}</span>
          <button
            className="btn btn-sm btn-primary"
            onClick={handleRetryTasks}
          >
              {t('tasks.retry')}
          </button>
        </div>
      )}

      {isUploading && (
        <div className="tasks-loading-overlay">
          <div className="tasks-loading-dialog">
            <div className="spinner-border text-primary mb-3 tasks-loading-spinner" role="status">
              <span className="visually-hidden">{t('tasks.loading')}</span>
            </div>
            <div className="tasks-loading-text">{t('tasks.uploading')}</div>
          </div>
        </div>
      )}

      <StatusBadge
        topOffset={topOffset}
        isShown={showTasks}
        loggingAllowed={loggingAllowed}
        timeInfo={timeInfo}
        itemName={t('tasks.title')}
      />

      <div className="container mt-4">
        <div className="d-flex justify-content-between align-items-center mb-3">
          <h3 className="mb-0">{t('tasks.title')}</h3>
        </div>
        {showTasks && tasks.length > 0 && (
          <p className="text-muted small mb-2">
            {t('tasks.progress', { completed: completedCount, total: tasks.length })}
          </p>
        )}

        {!showTasks && (
          <div className="alert alert-warning">
            {t('tasks.notShown')}
            {timeInfo.state === 'BEFORE_SHOW' && (
              <div>{t('tasks.showAt', { time: formatDate(timeInfo.startShow) })}</div>
            )}
            {timeInfo.state === 'AFTER_SHOW' && (
              <div>{t('tasks.endedAt', { time: formatDate(timeInfo.endShow) })}</div>
            )}
          </div>
        )}

        {showTasks && (
          <div className="row g-3">
            {sortedTasks.map((task) => (
              <div className="col-12 col-md-6 col-lg-4" key={task.id}>
                <div
                  className={`card h-100 tasks-card ${task.completed ? 'tasks-card-completed' : ''}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => setSelectedTask(task)}
                  onKeyDown={(e) => {
                    if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
                      e.preventDefault();
                      setSelectedTask(task);
                    }
                  }}
                >
                  <span className="tasks-card-chevron" aria-hidden="true">›</span>
                  <div className="card-body pe-4">
                    <div className="d-flex justify-content-between align-items-start mb-2">
                      <h5 className="card-title mb-0">{task.title}</h5>
                      <span className={`badge ${getStatusTone(task)}`}>
                        {getStatusLabel(t, task)}
                      </span>
                    </div>
                    {task.description && <SafeDescription html={task.description} className="card-text text-muted small" />}
                    <div className="d-flex justify-content-between align-items-center mt-2">
                      <span className="badge bg-primary">{t('tasks.points', { count: task.numOfPoints })}</span>
                      {task.completed && task.image_filename && (
                        <span className="text-muted small">{t('tasks.photoAttached')}</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))}
            {tasks.length === 0 && (
              <div className="col-12">
                <div className="alert alert-info">{t('tasks.noneAvailable')}</div>
              </div>
            )}
          </div>
        )}
      </div>

      {selectedTask && (
        <div className="tasks-overlay" style={{ top: topOffset }}>
          <div className="container">
            <div className="d-flex justify-content-between align-items-start gap-2 mb-3">
              <h3 className="mb-0">{selectedTask.title}</h3>
              <button className="btn btn-sm btn-outline-secondary flex-shrink-0 text-nowrap" onClick={handleCloseOverlay}>
                ✕ {t('tasks.close')}
              </button>
            </div>

            {selectedTask.description && (
              <SafeDescription html={selectedTask.description} className="mb-3" />
            )}

            <div className="mb-3">
              <span className={`badge ${getStatusTone(selectedTask)}`}>
                {selectedTask.completed && !selectedTask.pending ? '✓ ' : ''}{getStatusLabel(t, selectedTask)}
              </span>
              <span className="badge bg-primary ms-2">{t('tasks.points', { count: selectedTask.numOfPoints })}</span>
            </div>

            {selectedTask.completed && selectedTask.image_filename && (
              <div className="mb-3">
                <label className="form-label">{t('tasks.completionPhotoLabel')}</label>
                <div>
                  <img
                    src={`${apiUrl}/static/images/${selectedTask.image_filename}`}
                    alt={t('tasks.completionPhotoAlt')}
                    className="tasks-completion-photo"
                  />
                </div>
              </div>
            )}

            {imagePreview && (
              <div className="mb-3">
                <label className="form-label">{t('tasks.previewLabel')}</label>
                <div>
                  <img
                    src={imagePreview}
                    alt={t('tasks.previewAlt')}
                    className="tasks-image-preview"
                  />
                </div>
              </div>
            )}

            {!selectedTask.pending && (
              <div className="mb-4">
                <label className="form-label">{t('tasks.uploadPhoto')}</label>
                <FilePickerButton accept="image/*" onChange={handleImageSelect} fileName={selectedImage?.name} />
                <div className="form-text">{t('tasks.imageHelp')}</div>
              </div>
            )}

            {!loggingAllowed && (
              <div className="alert alert-warning">
                {timeInfo.state === 'SHOW_ONLY'
                  ? t('tasks.loggingNotOpen', { time: formatDate(timeInfo.startLogging) })
                  : t('tasks.loggingClosed')}
              </div>
            )}

            <div className="overlay-action-bar">
              {!selectedTask.pending && (
                <button
                  className="btn btn-primary btn-lg"
                  onClick={handleLogTask}
                  disabled={!loggingAllowed}
                >
                  {selectedTask.completed ? t('tasks.reupload') : t('tasks.markCompleted')}
                </button>
              )}
              {selectedTask.completed && (
                <button
                  className="btn btn-outline-danger"
                  onClick={handleDeleteTask}
                  disabled={!loggingAllowed}
                >
                  {t('tasks.deleteCompletion')}
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {!selectedTask && showScrollTop && (
        <button
          type="button"
          className="tasks-scroll-top"
          onClick={handleScrollTop}
          aria-label={t('tasks.scrollToTop')}
          title={t('tasks.scrollToTop')}
        >
          <span aria-hidden="true">↑</span>
        </button>
      )}
    </>
  );
}

export default Tasks;
