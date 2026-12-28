import React from 'react';

// Warns that Stripe runs in test mode (STRIPE_MODE=test on the backend), so
// nobody mistakes test payments for real ones.
function StripeTestModeBanner({ message, className = '' }) {
  return (
    <div className={`alert alert-warning mb-0 ${className}`.trim()} role="status" data-testid="stripe-test-mode-banner">
      <span className="badge text-bg-warning border border-dark me-2">TEST</span>
      {message}
    </div>
  );
}

export default StripeTestModeBanner;
