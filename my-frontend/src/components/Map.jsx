import L from 'leaflet';
import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import 'leaflet/dist/leaflet.css';
import './Map.css';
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

// These images are also listed in src/serviceWorker.js, for use offline.
const checkpointShadowUrl = 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png';
const MARKER_ICON_BASE = 'https://raw.githubusercontent.com/pointhi/leaflet-color-markers/master/img';
const FAVOURITES_ONLY_STORAGE_KEY = 'mapFavouritesOnly';

// Visited checkpoints are done, so they stay green even when favourite;
// favourites still to visit stand out in gold.
export const getCheckpointIconUrl = (checkpoint) => {
  if (checkpoint.visited) return `${MARKER_ICON_BASE}/marker-icon-green.png`;
  if (checkpoint.is_favourite) return `${MARKER_ICON_BASE}/marker-icon-gold.png`;
  return `${MARKER_ICON_BASE}/marker-icon-blue.png`;
};

const createMapIcon = (iconUrl, {
  iconSize = [25, 41],
  iconAnchor = [12, 41],
  popupAnchor = [1, -34],
  shadowSize = [41, 41],
} = {}) => L.icon({
  iconUrl,
  iconSize,
  iconAnchor,
  popupAnchor,
  shadowUrl: checkpointShadowUrl,
  shadowSize,
});

const toFiniteCoordinate = (value) => {
  if (value === null || value === undefined) return null;
  if (typeof value === 'string' && value.trim() === '') return null;

  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};

const formatCoordinateDisplay = (value) => {
  const coordinate = toFiniteCoordinate(value);
  return coordinate === null || coordinate === undefined ? '—' : coordinate.toFixed(6);
};

const getRaceMarkers = (activeRace, t) => {
  const markers = [];
  const finishLatitude = toFiniteCoordinate(activeRace?.finish_latitude);
  const finishLongitude = toFiniteCoordinate(activeRace?.finish_longitude);
  const finishDescription = activeRace?.finish_description?.trim() || '';
  const finishLabel = t('map.finishMarker');

  if (finishLatitude !== null && finishLongitude !== null) {
    markers.push({
      id: 'finish',
      type: 'race-marker',
      latitude: finishLatitude,
      longitude: finishLongitude,
      title: finishLabel,
      description: finishDescription,
      iconUrl: '/map-finish-marker.svg',
      iconOptions: {
        iconSize: [32, 52],
        iconAnchor: [16, 52],
        popupAnchor: [1, -42],
        shadowSize: [48, 48],
      },
    });
  }

  const bivak1Latitude = toFiniteCoordinate(activeRace?.bivak_1_latitude);
  const bivak1Longitude = toFiniteCoordinate(activeRace?.bivak_1_longitude);
  if (bivak1Latitude !== null && bivak1Longitude !== null) {
    const bivak1Title = activeRace?.bivak_1_name?.trim() || t('map.bivakMarkerFallback', { index: 1 });
    markers.push({
      id: 'bivak-1',
      type: 'race-marker',
      latitude: bivak1Latitude,
      longitude: bivak1Longitude,
      title: bivak1Title,
      description: '',
      iconUrl: '/map-bivak-marker.svg',
    });
  }

  const bivak2Latitude = toFiniteCoordinate(activeRace?.bivak_2_latitude);
  const bivak2Longitude = toFiniteCoordinate(activeRace?.bivak_2_longitude);
  if (bivak2Latitude !== null && bivak2Longitude !== null) {
    const bivak2Title = activeRace?.bivak_2_name?.trim() || t('map.bivakMarkerFallback', { index: 2 });
    markers.push({
      id: 'bivak-2',
      type: 'race-marker',
      latitude: bivak2Latitude,
      longitude: bivak2Longitude,
      title: bivak2Title,
      description: '',
      iconUrl: '/map-bivak-marker.svg',
    });
  }

  return markers;
};

const getMapUploadErrorMessage = (t, err) => {
  if (err?.status === 413) return t('map.uploadTooLarge');

  if (err?.status === 400) {
    const backendMessage = String(err?.message || '').toLowerCase();
    if (backendMessage.includes('invalid image') || backendMessage.includes('extension')) {
      return t('map.invalidImageUpload');
    }
  }

  return t('map.visitLogFailed', { message: err?.message || t('map.unknownError') });
};

function Map({ topOffset = 56, bottomOffset = 0 }) {
  const { t } = useTranslation();
  const getViewportHeight = () => {
    if (typeof window === 'undefined') return 0;
    return Math.round(window.visualViewport?.height ?? window.innerHeight);
  };

  const [viewportHeight, setViewportHeight] = useState(getViewportHeight);
  const mapRef = useRef(null);
  const mapInstance = useRef(null);
  const userMarkerRef = useRef(null);
  const currentLocationControlRef = useRef(null);
  const geoWatchIdRef = useRef(null);
  const userLocationRef = useRef(null); // Store latest user position for checkpoint logging
  const markersRef = useRef({}); // Track markers by checkpoint ID
  const raceMarkersRef = useRef({});
  const hasAutoCenteredRef = useRef(false);
  const allowAutoCenterRef = useRef(true);
  const [loadedCheckpoints, setCheckpoints] = useState([]);
  const [selectedCheckpoint, setSelectedCheckpoint] = useState(null);
  const [selectedRaceMarker, setSelectedRaceMarker] = useState(null);
  const [selectedImage, setSelectedImage] = useState(null);
  const [imagePreview, setImagePreview] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [toast, setToast] = useState(null);
  const [checkpointError, setCheckpointError] = useState(false);
  const [favouritesOnly, setFavouritesOnly] = useState(() => localStorage.getItem(FAVOURITES_ONLY_STORAGE_KEY) === 'true');
  const { activeRace, timeInfo, selectedLanguage } = useTime();
  const API_KEY = import.meta.env.VITE_MAPY_API_KEY;
  const apiUrl = import.meta.env.VITE_API_URL;
  const mapHeight = Math.max(0, viewportHeight - topOffset - bottomOffset);

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;
    let resizeTimeoutId = null;

    const updateViewportHeight = () => {
      if (resizeTimeoutId) {
        window.clearTimeout(resizeTimeoutId);
      }

      // Debounce bursty iOS viewport resize events during pinch/zoom.
      resizeTimeoutId = window.setTimeout(() => {
        setViewportHeight(getViewportHeight());
      }, 120);
    };

    setViewportHeight(getViewportHeight());
    window.addEventListener('resize', updateViewportHeight);
    window.addEventListener('orientationchange', updateViewportHeight);
    window.visualViewport?.addEventListener('resize', updateViewportHeight);

    return () => {
      if (resizeTimeoutId) {
        window.clearTimeout(resizeTimeoutId);
      }
      window.removeEventListener('resize', updateViewportHeight);
      window.removeEventListener('orientationchange', updateViewportHeight);
      window.visualViewport?.removeEventListener('resize', updateViewportHeight);
    };
  }, []);

  // Get active race and team from TimeContext
  const activeRaceId = activeRace?.race_id ?? activeRace?.id ?? null;
  const activeTeamId = activeRace?.team_id ?? null;
  const showCheckpoints = isContentShown(timeInfo);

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

  // Fetch checkpoints when activeRaceId changes (use raceApi proxy)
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
      logger.info('RACE', 'Fetching checkpoints for map', { raceId: activeRaceId, teamId: activeTeamId, language: selectedLanguage });
      setCheckpointError(false);

      raceApi
        .getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage)
        .then((data) => {
          if (cancelled) return;
          logger.success('RACE', 'Checkpoints loaded for map', { count: data?.length || 0 });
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
          logger.error('RACE', 'Failed to fetch checkpoints', err.message);
          setCheckpointError(true);
          setToast({
            message: t('map.checkpointsLoadFailed'),
            type: 'error',
            duration: 0 // Don't auto-dismiss
          });
        });
    };

    fetchCheckpoints();
    return () => {
      cancelled = true;
      clearTimeout(retryTimer);
    };
  }, [activeRaceId, activeTeamId, selectedLanguage, showCheckpoints, t]);

  useEffect(() => {
    if (!mapRef.current || mapInstance.current) return;

    logger.info('COMPONENT', 'Initializing map');
    mapInstance.current = L.map(mapRef.current).setView([49.8729317, 14.8981184], 16);

    // Stop auto-centering once the user manually moves/zooms the map.
    mapInstance.current.on('dragstart zoomstart', () => {
      allowAutoCenterRef.current = false;
    });

    L.tileLayer(`https://api.mapy.com/v1/maptiles/basic/256/{z}/{x}/{y}?apikey=${API_KEY}`, {
      minZoom: 0,
      maxZoom: 19,
      attribution: '<a href="https://api.mapy.com/copyright" target="_blank">&copy; Seznam.cz a.s. a další</a>',
    }).addTo(mapInstance.current);

    // LogoControl and geolocation code...
    const LogoControl = L.Control.extend({
      options: { position: 'bottomleft' },
      onAdd: function () {
        const container = L.DomUtil.create('div');
        const link = L.DomUtil.create('a', '', container);
        link.setAttribute('href', 'http://mapy.com/');
        link.setAttribute('target', '_blank');
        link.innerHTML = '<img src="https://api.mapy.com/img/api/logo.svg" />';
        L.DomEvent.disableClickPropagation(link);
        return container;
      },
    });
    new LogoControl().addTo(mapInstance.current);

    const updateUserPosition = (latitude, longitude, accuracy) => {
      // Store latest position for immediate use in checkpoint logging (no geolocation delay)
      userLocationRef.current = { latitude, longitude, accuracy, timestamp: Date.now() };

      // create or update a small blue circle marker
      if (userMarkerRef.current) {
        userMarkerRef.current.setLatLng([latitude, longitude]);
      } else {
        userMarkerRef.current = L.circleMarker([latitude, longitude], {
          radius: 8,
          color: '#3030FF',       // blue border
          weight: 2,
          fillColor: '#1E90FF',   // blue fill
          fillOpacity: 0.9,
          interactive: false
        }).addTo(mapInstance.current);
      }
    };

    const centerOnUserLocation = ({ forceAcquire = false } = {}) => {
      if (userLocationRef.current && !forceAcquire) {
        mapInstance.current.setView(
          [userLocationRef.current.latitude, userLocationRef.current.longitude],
          Math.max(mapInstance.current.getZoom(), 16)
        );
        return;
      }

      if (!navigator.geolocation) {
        setToast({
          message: t('map.currentLocationUnavailable'),
          type: 'error',
          duration: 3500,
        });
        return;
      }

      navigator.geolocation.getCurrentPosition(
        (position) => {
          const { latitude, longitude, accuracy } = position.coords;
          updateUserPosition(latitude, longitude, accuracy);
          mapInstance.current.setView([latitude, longitude], Math.max(mapInstance.current.getZoom(), 16));
        },
        () => {
          setToast({
            message: t('map.currentLocationUnavailable'),
            type: 'error',
            duration: 3500,
          });
        },
        {
          enableHighAccuracy: true,
          timeout: 8000,
          maximumAge: 3000,
        }
      );
    };

    const CurrentLocationControl = L.Control.extend({
      options: { position: 'bottomright' },
      onAdd: function () {
        const container = L.DomUtil.create('div', 'leaflet-bar leaflet-control map-current-location-control');
        const button = L.DomUtil.create('button', 'map-current-location-button', container);
        button.type = 'button';
        button.title = t('map.goToCurrentLocation');
        button.setAttribute('aria-label', t('map.goToCurrentLocation'));
        const icon = L.DomUtil.create('img', 'map-current-location-icon', button);
        icon.src = '/map-current-location.svg';
        icon.alt = '';
        icon.setAttribute('aria-hidden', 'true');

        L.DomEvent.disableClickPropagation(container);
        L.DomEvent.on(button, 'click', (event) => {
          L.DomEvent.stop(event);
          centerOnUserLocation();
        });

        return container;
      },
    });

    currentLocationControlRef.current = new CurrentLocationControl();
    currentLocationControlRef.current.addTo(mapInstance.current);

    // show a blue dot for current position and keep it updated
    if (navigator.geolocation) {
      const onPos = (position) => {
        const { latitude, longitude, accuracy } = position.coords;
        logger.info('GEOLOCATION', 'Position update', { lat: latitude.toFixed(4), lng: longitude.toFixed(4) });

        updateUserPosition(latitude, longitude, accuracy);
        // Center only once automatically. Do not override user's later pan/zoom.
        if (!hasAutoCenteredRef.current && allowAutoCenterRef.current) {
          mapInstance.current.setView([latitude, longitude], mapInstance.current.getZoom());
          hasAutoCenteredRef.current = true;
        }
      };

      const onErr = (error) => {
        logger.warn('GEOLOCATION', 'Geolocation error', error.message);
      };

      // get initial position with relaxed accuracy for faster initial acquisition
      logger.info('GEOLOCATION', 'Starting continuous location monitoring');
      navigator.geolocation.getCurrentPosition(onPos, onErr, {
        enableHighAccuracy: false,  // Use standard accuracy for faster initial position
        timeout: 5000
      });
      // watch for updates continuously with relaxed settings
      geoWatchIdRef.current = navigator.geolocation.watchPosition(onPos, onErr, {
        enableHighAccuracy: true,   // High accuracy for continuous updates
        maximumAge: 3000,           // Accept cached position up to 3 seconds old
        timeout: 8000,
      });
    }

    return () => {
      // clear geolocation watch and remove user marker
      try {
        if (geoWatchIdRef.current && navigator.geolocation && navigator.geolocation.clearWatch) {
          navigator.geolocation.clearWatch(geoWatchIdRef.current);
          geoWatchIdRef.current = null;
        }
      } catch { /* ignore */ }
      if (userMarkerRef.current && mapInstance.current) {
        mapInstance.current.removeLayer(userMarkerRef.current);
        userMarkerRef.current = null;
      }
      if (currentLocationControlRef.current && mapInstance.current) {
        mapInstance.current.removeControl(currentLocationControlRef.current);
        currentLocationControlRef.current = null;
      }
      if (mapInstance.current) {
        mapInstance.current.remove();
        mapInstance.current = null;
      }
    };
  }, [API_KEY, t]);

  useEffect(() => {
    if (!mapInstance.current) return;

    const rafId = window.requestAnimationFrame(() => {
      mapInstance.current?.invalidateSize(false);
    });

    return () => window.cancelAnimationFrame(rafId);
  }, [mapHeight]);

  const loggingAllowed = timeInfo.state === 'LOGGING';
  const favouriteCount = checkpoints.filter(cp => cp.is_favourite).length;

  const toggleFavouritesOnly = () => {
    setFavouritesOnly(prev => {
      localStorage.setItem(FAVOURITES_ONLY_STORAGE_KEY, String(!prev));
      return !prev;
    });
  };

  // Update checkpoint markers efficiently by diffing changes
  useEffect(() => {
    if (!mapInstance.current) return;

    // If checkpoints shouldn't be shown, remove all markers
    if (!showCheckpoints) {
      Object.values(markersRef.current).forEach(marker => {
        if (mapInstance.current.hasLayer(marker)) {
          mapInstance.current.removeLayer(marker);
        }
      });
      return;
    }

    const visibleCheckpoints = favouritesOnly ? checkpoints.filter(cp => cp.is_favourite) : checkpoints;

    // Build a set of current checkpoint IDs
    const currentIds = new Set(visibleCheckpoints.map(cp => cp.id));
    const existingIds = new Set(Object.keys(markersRef.current).map(k => parseInt(k, 10)));

    // Remove markers for deleted checkpoints
    for (const id of existingIds) {
      if (!currentIds.has(id)) {
        const marker = markersRef.current[id];
        if (mapInstance.current.hasLayer(marker)) {
          mapInstance.current.removeLayer(marker);
        }
        delete markersRef.current[id];
      }
    }

    // Add or update markers for current checkpoints
    visibleCheckpoints.forEach(cp => {
      if (markersRef.current[cp.id]) {
        // Marker exists - just update its icon if visited/favourite status changed
        const currentIcon = markersRef.current[cp.id].options.icon;
        const iconUrl = getCheckpointIconUrl(cp);
        const newIcon = currentIcon.options.iconUrl !== iconUrl
          ? createMapIcon(iconUrl)
          : currentIcon;
        markersRef.current[cp.id].setIcon(newIcon);
      } else {
        // New marker - create it
        const iconUrl = getCheckpointIconUrl(cp);

        const marker = L.marker([cp.latitude, cp.longitude], {
          title: cp.title,
          icon: createMapIcon(iconUrl),
        }).addTo(mapInstance.current);

        // Open full-screen overlay on marker click
        marker.on('click', () => {
          setSelectedCheckpoint(cp);
        });

        markersRef.current[cp.id] = marker;
      }
    });
  }, [checkpoints, showCheckpoints, favouritesOnly]);

  useEffect(() => {
    if (!mapInstance.current) return;

    Object.values(raceMarkersRef.current).forEach(marker => {
      if (mapInstance.current.hasLayer(marker)) {
        mapInstance.current.removeLayer(marker);
      }
    });
    raceMarkersRef.current = {};

    if (!showCheckpoints) {
      return;
    }

    getRaceMarkers(activeRace, t).forEach(markerData => {
      const marker = L.marker([markerData.latitude, markerData.longitude], {
        title: markerData.title,
        icon: createMapIcon(markerData.iconUrl, markerData.iconOptions),
      });

      marker.on('click', () => {
        setSelectedRaceMarker(markerData);
      });
      marker.addTo(mapInstance.current);

      raceMarkersRef.current[markerData.id] = marker;
    });
  }, [activeRace, showCheckpoints, t]);

  // Keep selected checkpoint details in sync with latest data (visited state, images, etc.)
  useEffect(() => {
    if (!selectedCheckpoint) return;
    const updated = checkpoints.find(cp => cp.id === selectedCheckpoint.id);
    if (updated) {
      setSelectedCheckpoint(updated);
    }
  }, [checkpoints, selectedCheckpoint]);

  const handleImageSelect = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const { resizedFile, previewDataUrl } = await resizeImageWithExif(file);
      setSelectedImage(resizedFile);
      setImagePreview(previewDataUrl);
    } catch (err) {
      logger.error('IMAGE', 'Failed to process image', err?.message || err);
      setToast({ message: t('map.imageProcessFailed'), type: 'error', duration: 5000 });
    }
  };

  const handleLogVisit = async () => {
    if (!selectedCheckpoint) return;
    logger.info('RACE', 'Logging checkpoint visit', { checkpointId: selectedCheckpoint.id, hasImage: !!selectedImage });
    setIsUploading(true);
    try {
      // Use continuously monitored location (already being tracked, no delay)
      let userLatitude = null;
      let userLongitude = null;

      if (userLocationRef.current) {
        userLatitude = userLocationRef.current.latitude;
        userLongitude = userLocationRef.current.longitude;
        const age = Date.now() - userLocationRef.current.timestamp;
        logger.info('GEOLOCATION', 'Using cached user position for checkpoint log', {
          lat: userLatitude.toFixed(4),
          lng: userLongitude.toFixed(4),
          ageMs: age
        });
      } else {
        logger.warn('GEOLOCATION', 'No cached position available yet, location tracking may not have started');
      }

      const outcome = await submitLog({
        kind: 'checkpoint',
        raceId: activeRaceId,
        teamId: activeTeamId,
        itemId: selectedCheckpoint.id,
        title: selectedCheckpoint.title,
        position: userLatitude !== null ? { latitude: userLatitude, longitude: userLongitude } : null,
        image: selectedImage,
      });
      if (outcome === 'saved') {
        setToast({ message: t('offline.savedInPhone'), type: 'info', duration: 5000 });
        handleCloseOverlay();
        return;
      }
      const data = await raceApi.getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage);
      logger.success('RACE', 'Checkpoint visit logged successfully');
      setCheckpoints(data);
      setSelectedCheckpoint(null);
      setSelectedImage(null);
      setImagePreview(null);
      setToast({
        message: t('map.visitLogged'),
        type: 'success',
        duration: 3000
      });
    } catch (err) {
      logger.error('RACE', 'Failed to log checkpoint visit', err.message);
      setToast({
        message: getMapUploadErrorMessage(t, err),
        type: 'error',
        duration: 5000
      });
    } finally {
      setIsUploading(false);
    }
  };

  const handleDeleteVisit = async () => {
    if (!selectedCheckpoint) return;
    logger.info('RACE', 'Deleting checkpoint visit', { checkpointId: selectedCheckpoint.id });
    try {
      if (selectedCheckpoint.pending) {
        // Not sent yet: just drop it from the phone, unless it's leaving now.
        const outcome = await discardLog({ kind: 'checkpoint', raceId: activeRaceId, teamId: activeTeamId, itemId: selectedCheckpoint.id });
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
      const data = await raceApi.getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage);
      logger.success('RACE', 'Checkpoint visit deleted successfully');
      setCheckpoints(data);
      setSelectedCheckpoint(null);
    } catch (err) {
      logger.error('RACE', 'Failed to delete checkpoint visit', err.message);
      setToast({
        message: needsConnection(err) ? t('offline.needsConnection') : t('map.visitDeleteFailed', { message: err.message || t('map.unknownError') }),
        type: 'error',
        duration: 5000
      });
    }
  };

  const handleRetryCheckpoints = () => {
    if (!activeRaceId || !activeTeamId) return;
    logger.info('RACE', 'Retrying checkpoint fetch', { raceId: activeRaceId, teamId: activeTeamId });
    setToast(null);
    setCheckpointError(false);

    raceApi
      .getCheckpointsStatus(activeRaceId, activeTeamId, selectedLanguage)
      .then((data) => {
        logger.success('RACE', 'Checkpoints loaded after retry', { count: data?.length || 0 });
        setCheckpoints(data);
        setCheckpointError(false);
        setToast({
          message: t('map.checkpointsLoaded'),
          type: 'success',
          duration: 3000
        });
      })
      .catch((err) => {
        logger.error('RACE', 'Retry failed for checkpoints', err.message);
        setCheckpointError(true);
        setToast({
          message: t('map.checkpointsLoadFailed'),
          type: 'error',
          duration: 0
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
    setSelectedRaceMarker(null);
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

  const selectedMapPoint = selectedCheckpoint || selectedRaceMarker;
  const isCheckpointSelected = Boolean(selectedCheckpoint);

  const selectedCheckpointNavigationTarget = selectedMapPoint
    ? getNavigationTarget({
        latitude: selectedMapPoint.latitude,
        longitude: selectedMapPoint.longitude,
        title: selectedMapPoint.title,
      })
    : null;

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

      {/* Retry button for checkpoint errors */}
      {checkpointError && (
        <div
          className="map-checkpoint-error"
          style={{ top: `${topOffset + 10}px` }}
        >
            <span className="map-checkpoint-error-text">⚠ {t('map.checkpointsLoadFailed')}</span>
          <button
            className="btn btn-sm btn-primary"
            onClick={handleRetryCheckpoints}
          >
              {t('map.retry')}
          </button>
        </div>
      )}

      {/* Loading overlay during upload */}
      {isUploading && (
        <div className="map-loading-overlay">
          <div className="map-loading-dialog">
            <div className="spinner-border text-primary mb-3 map-loading-spinner" role="status">
              <span className="visually-hidden">{t('map.loading')}</span>
            </div>
            <div className="map-loading-text">{t('map.uploading')}</div>
          </div>
        </div>
      )}

      {/* Hidden phases: say why the map is empty and when that changes */}
      {!showCheckpoints && (timeInfo.state === 'BEFORE_SHOW' || timeInfo.state === 'AFTER_SHOW') && (
        <div className="map-hidden-notice" role="status">
          <div>{t('map.checkpointsNotShown')}</div>
          <div className="map-hidden-notice-time">
            {timeInfo.state === 'BEFORE_SHOW'
              ? t('map.checkpointsShowAt', { time: formatDate(timeInfo.startShow) })
              : t('map.checkpointsEndedAt', { time: formatDate(timeInfo.endShow) })}
          </div>
        </div>
      )}

      {showCheckpoints && checkpoints.length > 0 && (
        <button
          type="button"
          className={`map-favourites-filter ${favouritesOnly ? 'is-active' : ''}`}
          style={{ top: `${topOffset + 10}px` }}
          onClick={toggleFavouritesOnly}
          aria-pressed={favouritesOnly}
          title={t('map.favouritesOnlyHelp')}
        >
          <span aria-hidden="true">{favouritesOnly ? '★' : '☆'}</span>{' '}
          {t('map.favouritesOnly', { count: favouriteCount })}
        </button>
      )}

      {showCheckpoints && favouritesOnly && checkpoints.length > 0 && favouriteCount === 0 && (
        <div className="map-hidden-notice" role="status">
          {t('map.noFavourites')}
        </div>
      )}

      <StatusBadge
        topOffset={topOffset}
        isShown={showCheckpoints}
        loggingAllowed={loggingAllowed}
        timeInfo={timeInfo}
        itemName={t('map.checkpoints')}
      />

      {/* Full-screen marker overlay */}
      {selectedMapPoint && (
        <div
          className="map-point-overlay"
          style={{ top: topOffset }}
        >
          <div className="container">
            <div className="d-flex justify-content-between align-items-start gap-2 mb-3">
              <div className="d-flex align-items-center gap-1">
                {isCheckpointSelected && showCheckpoints && (
                  <FavouriteButton
                    raceId={activeRaceId}
                    checkpoint={selectedCheckpoint}
                    setCheckpoints={setCheckpoints}
                    onError={handleFavouriteError}
                    size="lg"
                  />
                )}
                <h3 className="mb-0">{selectedMapPoint.title}</h3>
              </div>
              <button
                className="btn btn-sm btn-outline-secondary flex-shrink-0 text-nowrap"
                onClick={handleCloseOverlay}
              >
                ✕ {t('map.close')}
              </button>
            </div>

            <div className="mb-3">
              <div><strong>{t('map.descriptionLabel')}:</strong></div>
              {selectedMapPoint.description?.trim()
                ? <SafeDescription html={selectedMapPoint.description} className="mb-2" />
                : <p className="mb-2">{t('map.noDescription')}</p>}
              <CoordinateActions
                point={selectedMapPoint}
                label={t('map.coordinatesLabel')}
                coordinatesText={`${formatCoordinateDisplay(selectedMapPoint.latitude)}, ${formatCoordinateDisplay(selectedMapPoint.longitude)}`}
                canNavigate={Boolean(selectedCheckpointNavigationTarget)}
                onCopy={handleCopyCoordinates}
              >
                <details className="coordinate-actions-help">
                  <summary>{t('map.navigationHelpToggle')}</summary>
                  <div className="map-navigation-hint-row">
                    <strong>{t('map.navigate')}:</strong>{' '}
                    {t('map.navigateHelp')}
                  </div>
                  <div>
                    <strong>{t('map.copyCoordinates')}:</strong>{' '}
                    {t('map.copyCoordinatesHelp')}
                  </div>
                </details>
              </CoordinateActions>
            </div>

            {isCheckpointSelected && (
              <div className="mb-3">
                {selectedCheckpoint.pending ? (
                  <span className="badge bg-warning text-dark">{t('offline.waitingToSend')}</span>
                ) : (
                  <span className={`badge ${selectedCheckpoint.visited ? 'bg-success' : 'bg-secondary'}`}>
                    {selectedCheckpoint.visited ? `✓ ${t('map.visited')}` : t('map.notVisited')}
                  </span>
                )}
              </div>
            )}

            {isCheckpointSelected && selectedCheckpoint.visited && selectedCheckpoint.image_filename && (
              <div className="mb-3">
                <label className="form-label">{t('map.visitPhotoLabel')}</label>
                <div>
                  <img
                    src={`${apiUrl}/static/images/${selectedCheckpoint.image_filename}`}
                    alt={t('map.visitPhotoAlt')}
                    className="map-visit-photo"
                  />
                </div>
              </div>
            )}

            {!showCheckpoints && (
              <div className="alert alert-warning">
                {t('map.checkpointsNotShown')}
                {timeInfo.state === 'BEFORE_SHOW' && (
                  <div>{t('map.checkpointsShowAt', { time: formatDate(timeInfo.startShow) })}</div>
                )}
                {timeInfo.state === 'AFTER_SHOW' && (
                  <div>{t('map.checkpointsEndedAt', { time: formatDate(timeInfo.endShow) })}</div>
                )}
              </div>
            )}

            {showCheckpoints && isCheckpointSelected && (
              <div>
                {loggingAllowed && !selectedCheckpoint.visited && (
                  <>
                    <div className="mb-3">
                      <label className="form-label">{t('map.attachPhoto')}</label>
                      <FilePickerButton accept="image/*" onChange={handleImageSelect} fileName={selectedImage?.name} />
                      {imagePreview && (
                        <div className="mt-2">
                          <img
                            src={imagePreview}
                            alt="Preview"
                            className="map-image-preview"
                          />
                        </div>
                      )}
                    </div>
                    <div className="overlay-action-bar">
                      <button
                        className="btn btn-primary btn-lg"
                        onClick={handleLogVisit}
                      >
                        {selectedImage ? t('map.logVisitWithPhoto') : t('map.logVisit')}
                      </button>
                    </div>
                  </>
                )}
                {loggingAllowed && selectedCheckpoint.visited && (
                  <div className="overlay-action-bar">
                    <button
                      className="btn btn-danger btn-lg"
                      onClick={handleDeleteVisit}
                    >
                      {t('map.deleteVisit')}
                    </button>
                  </div>
                )}
                {!loggingAllowed && (
                  <div className="alert alert-info">
                    {getCheckpointReadOnlyMessage(t, selectedCheckpoint, timeInfo)}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="map-container-frame" style={{ top: `${topOffset}px`, height: `${mapHeight}px` }}>
        <div
          ref={mapRef}
          className="map-canvas"
        />
      </div>
    </>
  );
}

export default Map;