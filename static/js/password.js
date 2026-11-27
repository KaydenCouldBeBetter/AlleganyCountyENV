// Show / Hide for password fields (G-02, later G-03, G-06, G-08). The button starts hidden, so without JS the field
// is a plain password input. aria-pressed says whether the password is showing; the field goes back to hidden
// before the form is sent, so a browser never stores it as ordinary text.
(function () {
  'use strict';
  document.querySelectorAll('.site-password-toggle[aria-controls]').forEach(function (button) {
    var input = document.getElementById(button.getAttribute('aria-controls'));
    if (!input) return;

    function setShown(shown) {
      input.type = shown ? 'text' : 'password';
      button.setAttribute('aria-pressed', shown ? 'true' : 'false');
      button.setAttribute('aria-label', shown ? 'Hide password' : 'Show password');
      button.textContent = shown ? 'Hide' : 'Show';
    }

    button.hidden = false;
    button.addEventListener('click', function () { setShown(input.type === 'password'); });
    if (input.form) input.form.addEventListener('submit', function () { setShown(false); });
  });
})();
