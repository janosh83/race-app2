import React, { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { Outlet, useNavigate } from 'react-router-dom';

import { adminApi } from '../../services/adminApi';
import { APP_NAME } from '../../utils/brand';
import { logger } from '../../utils/logger';
import { logoutKeepingUnsentLogs } from '../../utils/logout';
import LanguageSwitcher from '../LanguageSwitcher';
import StripeTestModeBanner from '../StripeTestModeBanner';

import './BrandNavbar.css';

function AdminLayout() {
  const navigate = useNavigate();
  const { t } = useTranslation();
  const [navOpen, setNavOpen] = useState(false);
  const [stripeTestMode, setStripeTestMode] = useState(false);

  const user = React.useMemo(() => {
    try {
      const userData = JSON.parse(localStorage.getItem('user') || 'null');
      return userData;
    } catch {
      return null;
    }
  }, []);

  // Redirect non-admins
  useEffect(() => {
    if (user && user.is_administrator === false) {
      navigate('/race');
    }
  }, [user, navigate]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await adminApi.getStripeMode();
        if (!cancelled) setStripeTestMode(Boolean(data?.test_mode));
      } catch (err) {
        logger.error('ADMIN', 'Failed to load Stripe mode', err?.message);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Same logout as the race view: also ends the session on the server, so the
  // refresh cookie can't log the next person on this computer back in.
  const handleLogout = () => {
    logoutKeepingUnsentLogs(t);
  };

  const navigateTo = (path) => {
    navigate(path);
    setNavOpen(false);
  };

  return (
    <>
      <nav className="navbar navbar-expand-lg navbar-dark brand-navbar brand-navbar-admin" style={{ position: 'relative', zIndex: 1040 }}>
        <div className="container-fluid">
          <span className="navbar-brand brand-navbar-brand">
            <img src="/logo192.png" alt="" width="28" height="28" className="brand-navbar-logo" />
            {APP_NAME}
            <span className="brand-navbar-admin-label">{t('nav.admin')}</span>
          </span>
          <button
            className="navbar-toggler"
            type="button"
            aria-controls="adminNavbar"
            aria-expanded={navOpen ? 'true' : 'false'}
            aria-label="Toggle navigation"
            onClick={() => setNavOpen(o => !o)}
          >
            <span className="navbar-toggler-icon"></span>
          </button>
          <div id="adminNavbar" className={`collapse navbar-collapse ${navOpen ? 'show' : ''}`}>
            <ul className="navbar-nav ms-auto">
              <li className="nav-item d-flex align-items-center me-lg-2 py-1 py-lg-0">
                <LanguageSwitcher variant="dark" />
              </li>
              <li className="nav-item">
                <button className="nav-link btn btn-link" onClick={() => navigateTo('/race')}>{t('nav.backToRace')}</button>
              </li>
              <li className="nav-item">
                <button className="nav-link btn btn-link text-white" onClick={() => { setNavOpen(false); handleLogout(); }}>{t('nav.logout')}</button>
              </li>
            </ul>
          </div>
        </div>
      </nav>
      {stripeTestMode && (
        <StripeTestModeBanner message={t('stripeTestMode.admin')} className="rounded-0 py-2 text-center" />
      )}
      <div className="container mt-4">
        <Outlet />
      </div>
    </>
  );
}

export default AdminLayout;
