/*
 * Runs before the first paint, so a dark page never flashes white. It sets the <html> classes from the saved
 * appearance (src/lib/appearance.ts): dark, solid, still. A file, not inline: the security policy allows
 * only the site's own scripts.
 */
(function () {
  var root = document.documentElement;
  var slug = document.currentScript.getAttribute('data-slug');
  function mq(q) {
    try {
      return window.matchMedia(q).matches;
    } catch (e) {
      return false;
    }
  }
  var a = {};
  try {
    a = JSON.parse(window.localStorage.getItem(slug + '-appearance') || '{}') || {};
  } catch (e) {
    a = {};
  }
  if (a.theme === 'dark' || (a.theme !== 'light' && mq('(prefers-color-scheme: dark)'))) root.classList.add('dark');
  if (a.reduceTransparency === true || mq('(prefers-reduced-transparency: reduce)')) root.classList.add('solid');
  if (a.reduceMotion === true || mq('(prefers-reduced-motion: reduce)')) root.classList.add('still');
})();
