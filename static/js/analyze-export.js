// A-07: the Export CSV link opens the confirmation <dialog> (templates/analyze/_export_dialog.html) instead of the
// confirmation page it links to without JavaScript. showModal() keeps focus inside and Escape closes it; Cancel and ×
// close it through method="dialog". After Download the file arrives and the dialog closes.
(function () {
  'use strict';
  const dialog = document.getElementById('export-dialog');
  const open = document.querySelector('[data-export-open]');
  if (!dialog || !open || typeof dialog.showModal !== 'function') return;
  open.addEventListener('click', (e) => {
    e.preventDefault();
    dialog.showModal();
  });
  dialog.addEventListener('close', () => open.focus());
  dialog.querySelector('form').addEventListener('submit', (e) => {
    if (e.submitter && e.submitter.getAttribute('formmethod') === 'dialog') return;
    window.setTimeout(() => dialog.close(), 0);  // the download starts; the page stays as it was
  });
})();
