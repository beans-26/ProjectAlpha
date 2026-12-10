/**
 * Run `fn` every `ms` milliseconds while the page is visible, and once straight away when the page
 * becomes visible again. While the page is hidden it does nothing, unless `hiddenMs` is given: then
 * it keeps running, but only every `hiddenMs` (for checks that must still alert, such as new orders).
 * A tab left open in the background then costs little. Returns a cleanup function for useEffect.
 */
export function pollWhileVisible(fn, ms, { hiddenMs = 0 } = {}) {
  const isVisible = () => typeof document === "undefined" || document.visibilityState === "visible";
  let lastRun = Date.now();
  const run = () => {
    lastRun = Date.now();
    fn();
  };
  const timer = setInterval(() => {
    if (isVisible()) run();
    else if (hiddenMs > 0 && Date.now() - lastRun >= hiddenMs) run();
  }, ms);
  const onVisibility = () => {
    if (isVisible()) run();
  };
  document.addEventListener("visibilitychange", onVisibility);
  return () => {
    clearInterval(timer);
    document.removeEventListener("visibilitychange", onVisibility);
  };
}
