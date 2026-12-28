import React from 'react';

import { APP_NAME } from '../utils/brand';

import './AuthBrand.css';

// Logo and app name above the login / password screens, matching the black
// brand top bar inside the app.
function AuthBrand() {
  return (
    <div className="auth-brand">
      <img src="/logo192.png" alt="" width="72" height="72" className="auth-brand-logo" />
      <div className="auth-brand-name">{APP_NAME}</div>
    </div>
  );
}

export default AuthBrand;
