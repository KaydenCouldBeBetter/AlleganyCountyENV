// P-01 county map (templates/pages/home.html), Leaflet 1.9.4. Reads three json_script blocks:
//   map-towns   GeoJSON towns; properties name, fips, url
//   map-sites   GeoJSON sites; properties id, name, type, kind, url (the site's page), town, town_fips
//   map-layers  [{code, label, legend, group, count, on}] in panel order, only types that have sites
//   map-ring    optional GeoJSON geometry: the area an A-03 Proximity search covered
// Colors live in site.css (.site-town, .site-marker, Leaflet overrides); this file sets none.
// Popups are built with DOM methods, never HTML strings: names come from outside data sources.
(function () {
  'use strict';
  const el = document.getElementById('county-map');
  if (!el || !window.L) return;

  const read = (id) => JSON.parse(document.getElementById(id).textContent);
  const towns = read('map-towns');
  const sites = read('map-sites');
  const layers = read('map-layers');
  const layerByCode = Object.fromEntries(layers.map((l) => [l.code, l]));
  const townUrl = Object.fromEntries(towns.features.map((f) => [f.properties.fips, f.properties.url]));

  // --- small helpers -------------------------------------------------------------------------------------
  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    node.append(...children);
    return node;
  }
  const lowerFirst = (s) => s.charAt(0).toLowerCase() + s.slice(1);
  const countText = (n, layer) => `${n} ${lowerFirst(n === 1 ? layer.legend : layer.label)}`;
  // Marker shapes are defined once in templates/includes/map_marker.html and rendered into <template>s.
  const markerSvg = (code) => document.getElementById(`map-marker-${code}`).content.firstElementChild.cloneNode(true);

  // Sites per town and type, for the town popups.
  const sitesByTown = {};
  for (const f of sites.features) {
    const { town_fips: fips, type } = f.properties;
    const counts = sitesByTown[fips] || (sitesByTown[fips] = {});
    counts[type] = (counts[type] || 0) + 1;
  }

  // --- map, tiles and controls ---------------------------------------------------------------------------
  const map = L.map(el, { zoomControl: false, scrollWheelZoom: false });  // the page scrolls; zoom with buttons, +/-, pinch
  map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
  L.control.zoom({ position: 'topleft' }).addTo(map);
  L.control.scale({ position: 'bottomleft', imperial: false }).addTo(map);  // km, as on the Methods page
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    // OSM's tile policy requires a Referer; without one it serves an "Access blocked" image. Django's
    // SecurityMiddleware sends Referrer-Policy: same-origin, which strips it, so send the origin only
    // (never the page path or query) on tile requests. Everything else keeps same-origin.
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  // --- keyboard: focus moves into a popup opened from the keyboard and back out when it closes -------------
  let openedFrom = null;  // the town path or marker that opened the popup with the keyboard
  const popupOptions = { className: 'site-leaflet-popup', minWidth: 220, maxWidth: 300 };
  map.on('popupopen', (e) => {
    const popupEl = e.popup.getElement();
    // Leaflet's own Escape handling only runs while the map container itself has focus. Leaflet reuses a
    // popup's element when it reopens, so bind once per element.
    if (!popupEl.dataset.escapeBound) {
      popupEl.dataset.escapeBound = '1';
      popupEl.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') map.closePopup(); });
    }
    if (openedFrom) {
      const button = popupEl.querySelector('a.ae-btn');
      if (button) button.focus({ preventScroll: true });
    }
  });
  map.on('popupclose', () => {
    if (openedFrom) {
      const target = openedFrom;
      openedFrom = null;
      target.focus({ preventScroll: true });
    }
  });

  // --- towns ---------------------------------------------------------------------------------------------
  function townPopup(props) {
    const counts = sitesByTown[props.fips] || {};
    const monitoring = layers.filter((l) => l.group === 'monitoring' && counts[l.code])
      .map((l) => countText(counts[l.code], l));
    const dl = h('dl', { class: 'ae-dl' },
      h('dt', {}, 'Monitoring'), h('dd', {}, monitoring.length ? monitoring.join(', ') : 'No monitoring site'));
    for (const l of layers.filter((x) => x.group === 'pressure')) {
      dl.append(h('dt', {}, l.label), h('dd', { class: 'ae-tnum' }, String(counts[l.code] || 0)));
    }
    return h('div', { class: 'site-popup' }, h('h3', {}, `Town of ${props.name}`), dl,
      h('a', { class: 'ae-btn ae-btn--primary ae-btn--sm', href: props.url }, 'View town summary'));
  }

  const townLayer = L.geoJSON(towns, {
    style: { className: 'site-town', weight: 1.5, fill: true, fillOpacity: 0 },
    onEachFeature(feature, layer) {
      const props = feature.properties;
      layer.bindPopup(() => townPopup(props), popupOptions);
      layer.on('mouseover', () => layer.getElement().classList.add('is-hover'));
      layer.on('mouseout', () => layer.getElement().classList.remove('is-hover'));
      layer.on('popupopen', () => { layer.getElement().classList.add('is-selected'); layer.bringToFront(); });
      layer.on('popupclose', () => layer.getElement().classList.remove('is-selected'));
      layer.on('add', () => {
        const path = layer.getElement();
        path.setAttribute('tabindex', '0');
        path.setAttribute('role', 'button');
        path.setAttribute('aria-label', `Town of ${props.name}`);
        path.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            openedFrom = path;
            layer.openPopup(layer.getBounds().getCenter());
          }
        });
      });
    },
  }).addTo(map);

  // Spotlight (spotlight.js) highlights a town, or a site's town, before it is opened: outline it here.
  const townByFips = {};
  townLayer.eachLayer((layer) => { townByFips[layer.feature.properties.fips] = layer; });
  let spotTown = null;
  document.addEventListener('spotlight:highlight', (e) => {
    if (spotTown && spotTown.getElement()) spotTown.getElement().classList.remove('is-spot');
    spotTown = townByFips[e.detail.fips] || null;
    if (spotTown && spotTown.getElement()) {
      spotTown.getElement().classList.add('is-spot');
      spotTown.bringToFront();
    }
  });

  // --- sites, one layer group per site type ----------------------------------------------------------------
  // "View site" first, so a keyboard user lands on it; left out on the site's own page (P-06 draws its site).
  function sitePopup(props, layer) {
    const actions = h('div', { class: 'site-popup-actions' });
    if (props.url !== window.location.pathname) {
      actions.append(h('a', { class: 'ae-btn ae-btn--primary ae-btn--sm', href: props.url }, 'View site'));
    }
    actions.append(h('a', { class: 'ae-btn ae-btn--secondary ae-btn--sm', href: townUrl[props.town_fips] }, 'View town summary'));
    return h('div', { class: 'site-popup' }, h('h3', {}, props.name),
      h('dl', { class: 'ae-dl' },
        h('dt', {}, 'Type'), h('dd', {}, layer.legend),
        h('dt', {}, 'Town'), h('dd', {}, `Town of ${props.town}`)),
      actions);
  }

  const groups = Object.fromEntries(layers.map((l) => [l.code, L.layerGroup()]));
  for (const f of sites.features) {
    const props = f.properties;
    const layer = layerByCode[props.type];
    if (!layer) continue;
    const [lon, lat] = f.geometry.coordinates;
    // A 24 px target (WCAG 2.5.8) around the 20 px symbol of .site-marker svg in site.css; Leaflet centres the icon on
    // the point from this size.
    const icon = L.divIcon({ className: 'site-marker', html: markerSvg(props.type), iconSize: [24, 24] });
    const marker = L.marker([lat, lon], { icon, keyboard: true, riseOnHover: true });
    marker.bindPopup(() => sitePopup(props, layer), popupOptions);
    marker.on('add', () => {  // Leaflet builds a new element each time the layer is shown
      const m = marker.getElement();
      m.setAttribute('role', 'button');
      m.setAttribute('aria-label', `${props.name}, ${lowerFirst(layer.legend)}`);
      m.addEventListener('keydown', (e) => { if (e.key === 'Enter') openedFrom = m; });
    });
    groups[props.type].addLayer(marker);
  }
  for (const l of layers) if (l.on) groups[l.code].addTo(map);

  // --- legend: only visible layers, then the town boundary -------------------------------------------------
  const Legend = L.Control.extend({
    options: { position: 'topright' },
    onAdd() {
      this.box = h('div', { class: 'ae-map-legend' });
      L.DomEvent.disableClickPropagation(this.box);
      return this.box;
    },
  });
  const legend = el.dataset.legend === 'off' ? null : new Legend().addTo(map);  // P-03's small map has none
  const visibleCodes = () => layers.filter((l) => map.hasLayer(groups[l.code])).map((l) => l.code);
  function renderLegend() {
    if (!legend) return;
    const items = visibleCodes().map((code) => h('div', { class: 'ae-legend-item' }, markerSvg(code), layerByCode[code].legend));
    items.push(h('div', { class: 'ae-legend-item' }, markerSvg('town'), 'Town boundary'));
    legend.box.replaceChildren(h('h3', {}, 'Legend'), ...items);
  }

  // --- layer checkboxes: toggle instantly, keep ?layers= in the URL and in the Map/Table links ------------
  function withLayers(href) {
    const url = new URL(href, window.location.href);
    const codes = visibleCodes();
    if (codes.length === layers.length) url.searchParams.delete('layers');  // all on is the default
    else url.searchParams.set('layers', codes.join(','));
    return url.pathname + url.search + url.hash;
  }
  document.querySelectorAll('input[data-layer]').forEach((box) => {
    box.addEventListener('change', () => {
      const group = groups[box.dataset.layer];
      if (!group) return;
      if (box.checked) group.addTo(map); else map.removeLayer(group);
      renderLegend();
      window.history.replaceState(null, '', withLayers(window.location.href));
      document.querySelectorAll('nav.ae-seg a').forEach((a) => { a.href = withLayers(a.href); });
    });
  });

  renderLegend();
  // data-focus="<fips>" (P-03 town map, home ?town=): fit to that town and keep it outlined. Leaflet creates the
  // outline element only once the map has a view, so fit first, then mark it.
  const focus = townByFips[el.dataset.focus];
  if (focus) {
    map.fitBounds(focus.getBounds(), { padding: [24, 24] });
    focus.getElement().classList.add('is-focus');
    focus.bringToFront();
  } else if (towns.features.length) {
    map.fitBounds(townLayer.getBounds(), { padding: [8, 8] });
  } else {
    map.setView([42.25, -78.0], 10);
  }
  // map-ring (A-03 Proximity): the searched area, a circle around a site or a town grown by the radius, computed on
  // geography by the database. Drawn under the markers, never clickable, and the map fits it instead of the town.
  const ringData = document.getElementById('map-ring');
  if (ringData) {
    const ring = L.geoJSON(JSON.parse(ringData.textContent), { className: 'site-ring', interactive: false }).addTo(map);
    ring.bringToBack();
    map.fitBounds(ring.getBounds(), { padding: [16, 16] });
  }
})();
