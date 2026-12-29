import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';

import { isInstalledApp, isIos } from '../utils/platform';

const DISMISSED_KEY = 'installHintDismissed';

/**
 * iPhones keep the data of Safari and of the home screen icon apart, so
 * racers should switch to the icon before they log in and save checkpoints.
 */
function InstallHint({ className, linkClassName = 'btn btn-link btn-sm', onResize }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [shown, setShown] = useState(() => isIos() && !isInstalledApp() && !localStorage.getItem(DISMISSED_KEY));

  useEffect(() => { onResize?.(); }, [shown, onResize]);

  if (!shown) return null;

  const dismiss = () => {
    localStorage.setItem(DISMISSED_KEY, 'true');
    setShown(false);
  };

  return (
    <div className={className} role="status">
      <span>{t('help.hint')}</span>
      <button type="button" className={linkClassName} onClick={() => navigate('/help')}>{t('help.hintLink')}</button>
      <button type="button" className={linkClassName} onClick={dismiss}>{t('help.hintClose')}</button>
    </div>
  );
}

export default InstallHint;
