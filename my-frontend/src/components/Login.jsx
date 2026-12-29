import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { useTime } from '../contexts/TimeContext';
import { authApi } from '../services/authApi';
import { logger } from '../utils/logger';

import AuthBrand from './AuthBrand';
import InstallHint from './InstallHint';
import LanguageSwitcher from './LanguageSwitcher';

function Login() {
    const { t, i18n } = useTranslation();
    const [email, setEmail] = useState('');
    const [password, setPassword] = useState('');
    const [error, setError] = useState('');
    const { syncSignedRaces } = useTime();

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError('');
        logger.info('AUTH', 'Login attempt', { email });
        try {
            const data = await authApi.login(email, password);
            if (data.access_token) {
                logger.success('AUTH', 'Login successful', { email, hasRaces: !!data.signed_races?.length });
                localStorage.setItem('accessToken', data.access_token);
                localStorage.removeItem('refreshToken');
                localStorage.setItem('user', JSON.stringify(data.user));

                // Set language from user's preferred_language if available
                if (data.user?.preferred_language) {
                    i18n.changeLanguage(data.user.preferred_language);
                    logger.info('SETTINGS', 'Language set from user preference', { language: data.user.preferred_language });
                }

                // Fresh selection for this login: auto-selects the race only if
                // exactly one is currently in its time window.
                syncSignedRaces(data.signed_races || [], { resetSelection: true });

                // Notify app about auth change. App's /login route then redirects
                // (PostLoginRedirect): to the selected race's map, or to race
                // selection. Navigating here as well would race with that redirect.
                window.dispatchEvent(new Event('auth-update'));
            } else {
                logger.error('AUTH', 'Login failed', data.msg || 'Unknown error');
                setError(data.msg || t('auth.login.failed'));
            }
        } catch (err) {
            logger.error('AUTH', 'Login error', err.message);
            // The API's messages aren't translated: pick ours by status.
            if (err.status === 401) {
                setError(t('auth.login.invalidCredentials'));
            } else if (!err.status) {
                setError(t('auth.login.networkError')); // fetch itself failed
            } else {
                setError(t('auth.login.failed'));
            }
        }
    };

    return (
        <div className="container d-flex flex-column align-items-center justify-content-center min-vh-100 py-4 px-3">
            <AuthBrand />
            <InstallHint className="alert alert-info install-hint-card" />
            <div className="card p-4 shadow" style={{ maxWidth: '400px', width: '100%' }}>
                <div className="d-flex justify-content-between align-items-center mb-4">
                    <h2 className="mb-0">{t('auth.login.title')}</h2>
                    <LanguageSwitcher />
                </div>
                <form onSubmit={handleSubmit}>
                    <div className="mb-3">
                        <label htmlFor="email" className="form-label">{t('auth.login.emailLabel')}</label>
                        <input
                            type="email"
                            className="form-control"
                            id="email"
                            autoComplete="email"
                            placeholder={t('auth.login.emailPlaceholder')}
                            value={email}
                            onChange={e => setEmail(e.target.value)}
                            required
                        />
                    </div>
                    <div className="mb-3">
                        <label htmlFor="password" className="form-label">{t('auth.login.passwordLabel')}</label>
                        <input
                            type="password"
                            className="form-control"
                            id="password"
                            autoComplete="current-password"
                            placeholder={t('auth.login.passwordPlaceholder')}
                            value={password}
                            onChange={e => setPassword(e.target.value)}
                            required
                        />
                    </div>
                    {error && <div className="alert alert-danger">{error}</div>}
                    <button type="submit" className="btn btn-primary w-100">{t('auth.login.submit')}</button>
                    <div className="text-center mt-3">
                        <a href="/forgot-password" className="text-decoration-none">
                            {t('auth.login.forgotLink')}
                        </a>
                    </div>
                    <div className="text-center mt-2">
                        <Link to="/help" className="text-decoration-none">{t('help.title')}</Link>
                    </div>
                </form>
            </div>
        </div>
    );
}

export default Login;