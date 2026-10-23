/* Dani site shell: mobile menu and cookie notice. */
(function () {
  var burger = document.querySelector('.hd__burger');
  var drawer = document.getElementById('menu-celular');
  function setMenu(open) {
    drawer.hidden = !open;
    burger.setAttribute('aria-expanded', open ? 'true' : 'false');
    document.body.classList.toggle('menu-open', open);
  }
  if (burger && drawer) {
    burger.addEventListener('click', function () { setMenu(true); });
    drawer.querySelector('.drawer__close').addEventListener('click', function () { setMenu(false); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') setMenu(false); });
  }

  // Cookie notice: same behavior as the old CookieYes setup (shows once, remembers the choice for 365 days).
  var box = document.querySelector('.cky');
  if (!box || /(?:^|; )cookieyes-consent=/.test(document.cookie)) return;
  box.hidden = false;
  function choose(value) {
    document.cookie = 'cookieyes-consent=consent:' + value + '; max-age=' + 365 * 86400 + '; path=/; SameSite=Lax';
    (window.dataLayer = window.dataLayer || []).push({ event: 'cookie_consent_' + value });
    box.hidden = true;
  }
  box.querySelector('.cky__ok').addEventListener('click', function () { choose('yes'); });
  box.querySelector('.cky__no').addEventListener('click', function () { choose('no'); });
})();
