/** iPhone or iPad. iPads pretend to be Macs, but Macs have no touch screen. */
export function isIos() {
  return /iPhone|iPad|iPod/.test(navigator.userAgent)
    || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
}

/** Opened from the home screen icon, not in a browser tab. */
export function isInstalledApp() {
  return navigator.standalone === true || Boolean(window.matchMedia?.('(display-mode: standalone)')?.matches);
}
