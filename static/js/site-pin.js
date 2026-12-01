// S-08 location map (templates/admin/core/site/change_form.html), Leaflet 1.9.4. With latitude and longitude fields,
// clicking the map or dragging the pin fills them and typing in them moves the pin; the fields are the non-drag way
// (WCAG 2.5.7). Without them (the site-pin-point block) the pin only shows where the site is.
// json_script blocks: site-pin-towns (GeoJSON towns; property name), site-pin-point ([lat, lon], view only).
(function () {
  'use strict';
  const box = document.getElementById('site-pin');
  if (!box || !window.L) return;

  const read = (id) => {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  };
  const lat = document.getElementById('id_latitude');
  const lon = document.getElementById('id_longitude');
  const fixed = read('site-pin-point');
  const editable = Boolean(lat && lon);
  if (!editable && !fixed) return;

  // Into the Location section, above the coordinates.
  const row = (editable ? lat : document.querySelector('.field-latitude_text'))?.closest('.form-row');
  if (!row) return;
  row.parentNode.insertBefore(box, row);
  box.hidden = false;

  const map = L.map('site-pin-map', { scrollWheelZoom: false });
  map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
  L.control.scale({ imperial: false }).addTo(map);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    // OSM's tile policy requires a Referer; send the origin only (as county-map.js does).
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  const towns = L.geoJSON(read('site-pin-towns'), { interactive: false, style: { className: 'site-pin-town' } }).addTo(map);

  const typed = () => {
    if (!editable) return fixed;
    if (lat.value.trim() === '' || lon.value.trim() === '') return null;
    const point = [Number(lat.value), Number(lon.value)];
    return Number.isFinite(point[0]) && Number.isFinite(point[1])
      && Math.abs(point[0]) <= 90 && Math.abs(point[1]) <= 180 ? point : null;
  };

  let marker = null;
  const place = (point) => {
    if (!point) {
      if (marker) { marker.remove(); marker = null; }
      return;
    }
    if (!marker) {
      marker = L.marker(point, { draggable: editable, keyboard: false, alt: 'Site location' }).addTo(map);
      marker.on('dragend', () => fill(marker.getLatLng()));
    } else {
      marker.setLatLng(point);
    }
  };
  function fill(at) {
    const wrapped = at.wrap();
    lat.value = wrapped.lat.toFixed(6);
    lon.value = wrapped.lng.toFixed(6);
    place([wrapped.lat, wrapped.lng]);
  }

  const start = typed();
  if (start) map.setView(start, 13);
  else if (towns.getBounds().isValid()) map.fitBounds(towns.getBounds());
  else map.setView([42.26, -78.03], 10);  // Allegany County
  place(start);

  if (editable) {
    map.on('click', (e) => fill(e.latlng));
    for (const input of [lat, lon]) {
      input.addEventListener('input', () => {
        const point = typed();
        place(point);
        if (point && !map.getBounds().contains(point)) map.panTo(point);
      });
    }
  }
})();
