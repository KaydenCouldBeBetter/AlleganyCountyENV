// Phone menu for the site header (templates/includes/header.html, G-01).
// The button names its panel with aria-controls; the panel starts hidden, so without JS it stays closed
// and the footer still links every page.
(function () {
  'use strict';
  var button = document.querySelector('.ae-menu-btn[aria-controls]');
  if (!button) return;
  var panel = document.getElementById(button.getAttribute('aria-controls'));
  if (!panel) return;

  function setOpen(open) {
    button.setAttribute('aria-expanded', open ? 'true' : 'false');
    panel.hidden = !open;
  }

  button.addEventListener('click', function () {
    setOpen(button.getAttribute('aria-expanded') !== 'true');
  });

  // Escape closes the menu and puts focus back on the button.
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && button.getAttribute('aria-expanded') === 'true') {
      setOpen(false);
      button.focus();
    }
  });
})();

// Account menu (header.html, signed in): a <details> that opens and closes by itself, with or without JS.
// This only adds what people expect of a menu: Escape closes it (focus back on its button) and so does a click
// anywhere outside it.
(function () {
  'use strict';
  var menu = document.querySelector('details.site-account');
  if (!menu) return;
  var summary = menu.querySelector('summary');

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && menu.open) {
      menu.open = false;
      summary.focus();
    }
  });
  document.addEventListener('click', function (event) {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
})();
