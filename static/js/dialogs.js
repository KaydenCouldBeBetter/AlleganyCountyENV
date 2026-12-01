// Links that open a <dialog> on the same page (A-06 Save and Delete). data-dialog names the dialog's id; without
// JavaScript, or without <dialog>, the link goes to the page that asks the same thing. showModal() keeps focus inside
// and Escape closes it; Cancel and × close it through method="dialog". Focus returns to the link.
(function () {
  'use strict';
  for (const link of document.querySelectorAll('[data-dialog]')) {
    const dialog = document.getElementById(link.dataset.dialog);
    if (!dialog || typeof dialog.showModal !== 'function') continue;
    link.addEventListener('click', (e) => {
      e.preventDefault();
      dialog.showModal();
    });
    dialog.addEventListener('close', () => link.focus());
  }
})();
