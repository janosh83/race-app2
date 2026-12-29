import React from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';

import { useTime } from '../../contexts/TimeContext';
import { APP_NAME, SUPPORT_EMAIL } from '../../utils/brand';
import { isInstalledApp, isIos } from '../../utils/platform';
import LanguageSwitcher from '../LanguageSwitcher';

import '../Layouts/BrandNavbar.css';
import './HelpPage.css';

const SECTIONS = ['before', 'log', 'offline', 'results', 'location', 'login'];

function HelpSection({ id, defaultOpen = false }) {
  const { t } = useTranslation();
  const { title, steps, note } = t(`help.sections.${id}`, { returnObjects: true });
  return (
    <details className="help-section" open={defaultOpen}>
      <summary>{title}</summary>
      <div className="help-section-body">
        <ol>{steps.map(step => <li key={step}>{step}</li>)}</ol>
        {note && <p className="help-section-note">{note}</p>}
      </div>
    </details>
  );
}

// Help for racers. Works without logging in and without a connection.
function HelpPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { activeRace } = useTime();

  // The phone in hand comes first, opened unless the app is installed already.
  const install = isIos() ? ['iphone', 'android'] : ['android', 'iphone'];
  const email = activeRace?.contact_email || SUPPORT_EMAIL;
  const note = activeRace?.contact_note;

  const handleBack = () => {
    // Opened directly (a link, a reload in a new tab): nothing to go back to.
    if (window.history.state?.idx > 0) navigate(-1);
    else navigate('/');
  };

  return (
    <>
      <nav className="navbar navbar-dark brand-navbar">
        <div className="container-fluid">
          <span className="navbar-brand brand-navbar-brand">
            <img src="/logo192.png" alt="" width="28" height="28" className="brand-navbar-logo" />
            {APP_NAME}
          </span>
          <LanguageSwitcher variant="dark" />
        </div>
      </nav>
      <main className="container help-page py-3">
        <div className="d-flex justify-content-between align-items-center mb-3">
          <h1 className="h3 mb-0">{t('help.title')}</h1>
          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={handleBack}>
            ← {t('help.back')}
          </button>
        </div>
        <HelpSection id={install[0]} defaultOpen={!isInstalledApp()} />
        <HelpSection id={install[1]} />
        {SECTIONS.map(id => <HelpSection key={id} id={id} />)}
        <h2 className="h5 mt-4">{t('help.contact')}</h2>
        {email && <p className="mb-1"><a href={`mailto:${email}`}>{email}</a></p>}
        {note && <p>{note}</p>}
        {!email && !note && <p>{t('help.contactEmpty')}</p>}
      </main>
    </>
  );
}

export default HelpPage;
