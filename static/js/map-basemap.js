// Only attach the external layer after an explicit choice on this map.
window.enableBasemapControl = function (map) {
  'use strict';
  const control = document.getElementById('map-basemap');
  const button = control.querySelector('button');
  const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: map.getMaxZoom(),
    // The tile service requires a Referer. Send just the origin, including on staff pages.
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });

  button.addEventListener('click', () => {
    const show = !map.hasLayer(tiles);
    if (show) tiles.addTo(map);
    else tiles.remove();
    button.setAttribute('aria-pressed', String(show));
  });
  control.hidden = false;
};
