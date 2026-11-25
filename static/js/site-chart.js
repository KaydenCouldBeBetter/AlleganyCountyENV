// P-04 / P-05 site chart (templates/sites/detail.html), Chart.js 4.6.1 core only (D80). Reads one json_script block,
// site-chart-data, built by web.sites.chart_data:
//   {daily, unit, label, min, max, points: [[x, value, sign, beyond, provisional]], standards: [{label, limit, from,
//    to}], band: [[x, p10, p90]]}
// x is days since 1970-01-01 (a fraction of a day for sampled readings), so the axis is a plain linear one.
// The legend is server-rendered HTML; colors come from the design-system tokens (--chart-*); this file sets none.
// Without JavaScript, or if Chart.js fails to load, the figure stays hidden and the table is the page.
(function () {
  'use strict';
  const figure = document.getElementById('site-chart');
  const source = document.getElementById('site-chart-data');
  const table = document.getElementById('site-table');
  if (!figure || !source || !table || !window.Chart) return;

  const data = JSON.parse(source.textContent);
  const css = getComputedStyle(document.documentElement);
  const token = (name) => css.getPropertyValue(name).trim();
  const color = {
    series: token('--chart-series-1'), standard: token('--chart-standard'), band: token('--chart-band'),
    bandEdge: token('--chart-band-edge'), grid: token('--chart-grid'), axis: token('--chart-axis'),
    surface: token('--surface'), provisional: token('--warning-mark'), danger: token('--danger'),
  };
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // --- dates on a linear axis ------------------------------------------------------------------------------
  const DAY = 86400000;
  const asDate = (x) => new Date(Math.round(x * DAY));               // read in UTC: x already holds local time
  const dayText = (x) => asDate(x).toISOString().slice(0, 10);
  const timeText = (x) => asDate(x).toISOString().slice(0, 16).replace('T', ' ');
  const monthText = (x) => asDate(x).toLocaleString('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' });

  // Ticks on the first of a month (or of a year), at most about 8 of them.
  function calendarTicks(min, max) {
    const from = asDate(min), to = asDate(max);
    const months = (to.getUTCFullYear() - from.getUTCFullYear()) * 12 + to.getUTCMonth() - from.getUTCMonth();
    const step = [1, 2, 3, 6, 12, 24, 36, 60].find((s) => months / s <= 8) || 120;
    const ticks = [];
    // From the first of the period's month (or January of its year); values before the period start are skipped,
    // so a period that begins on the 1st gets a tick there.
    const y = from.getUTCFullYear();
    let m = step >= 12 ? 0 : from.getUTCMonth();
    for (; ; m += step) {
      const value = Date.UTC(y, m, 1) / DAY;
      if (value > max) break;
      if (value >= min) ticks.push({ value });
    }
    return { ticks, yearly: step >= 12 };
  }

  // --- datasets ----------------------------------------------------------------------------------------------
  const point = (raw) => ({ x: raw[0], y: raw[1], sign: raw[2], beyond: raw[3] === 1, provisional: raw[4] === 1 });
  const readings = data.points.map(point);
  const marked = (p) => p.sign || p.beyond || p.provisional;
  const datasets = [];

  if (data.band.length) {                                             // p10 then p90, filled between (drawn underneath)
    const edge = { borderColor: color.bandEdge, borderWidth: 1, borderDash: [2, 2], pointRadius: 0, parsing: false,
      order: 3, kind: 'band' };
    datasets.push({ ...edge, label: 'p10', data: data.band.map((b) => ({ x: b[0], y: b[1] })), fill: false });
    datasets.push({ ...edge, label: 'p90', data: data.band.map((b) => ({ x: b[0], y: b[2] })), fill: '-1',
      backgroundColor: color.band });
  }
  for (const s of data.standards) {
    datasets.push({ label: s.label, data: [{ x: s.from, y: s.limit }, { x: s.to, y: s.limit }], kind: 'standard',
      borderColor: color.standard, borderWidth: 2, borderDash: [6, 4], pointRadius: 0, parsing: false, order: 2 });
  }
  datasets.push({
    label: data.label, data: readings, kind: 'readings', parsing: false, order: 1,
    showLine: data.daily, borderColor: color.series, borderWidth: data.daily ? 1.5 : 0,
    // Shape says what the value is (triangle: a bound, < down, > up); color says beyond the standard; hollow says
    // provisional. The legend names each in words.
    pointStyle: (c) => (c.raw && c.raw.sign ? 'triangle' : 'circle'),
    pointRotation: (c) => (c.raw && c.raw.sign === '<' ? 180 : 0),
    pointRadius: (c) => (!c.raw ? 0 : data.daily && !marked(c.raw) ? 0 : 5),
    pointHoverRadius: 7,
    pointBackgroundColor: (c) => (!c.raw ? color.series
      : c.raw.provisional ? color.surface : c.raw.beyond ? color.danger : color.series),
    pointBorderColor: (c) => (c.raw && c.raw.provisional ? color.provisional : color.surface),
    pointBorderWidth: (c) => (c.raw && c.raw.provisional ? 2 : 1.5),
  });

  // --- the chart ----------------------------------------------------------------------------------------------
  const canvas = figure.querySelector('canvas');
  const { ticks, yearly } = calendarTicks(data.min, data.max);
  new window.Chart(canvas, {
    type: 'line',
    data: { datasets },
    options: {
      responsive: true, maintainAspectRatio: false, animation: reducedMotion ? false : { duration: 300 },
      interaction: { mode: 'nearest', intersect: false, axis: 'x' },
      scales: {
        x: {
          type: 'linear', min: data.min, max: data.max,
          afterBuildTicks: (axis) => { axis.ticks = ticks; },
          ticks: { color: color.axis, autoSkip: false, maxRotation: 0, callback: (v) => (yearly ? asDate(v).getUTCFullYear() : monthText(v)) },
          grid: { color: color.grid },
        },
        y: {
          title: { display: true, text: data.label, color: color.axis },
          ticks: { color: color.axis }, grid: { color: color.grid },
        },
      },
      plugins: {
        legend: { display: false },                                    // the HTML legend above says it in words
        decimation: { enabled: data.daily, algorithm: 'min-max' },    // long daily series: thinned for drawing only
        tooltip: {
          filter: (item) => item.dataset.kind === 'readings',
          callbacks: {
            title: (items) => (data.daily ? dayText(items[0].raw.x) : timeText(items[0].raw.x)),
            label: (item) => {
              const p = item.raw;
              const words = [`${p.sign ? `${p.sign} ` : ''}${p.y.toLocaleString('en-US')} ${data.unit}`];
              if (p.beyond) words.push('beyond the standard');
              if (p.provisional) words.push('provisional');
              return words.join(' · ');
            },
          },
        },
      },
    },
  });

  // --- Chart / Table toggle -------------------------------------------------------------------------------------
  const plot = figure.querySelector('.ae-chart-plot');
  const buttons = figure.querySelectorAll('.ae-seg button');
  function show(view) {
    plot.hidden = view !== 'chart';
    table.hidden = view !== 'table';
    for (const b of buttons) b.setAttribute('aria-pressed', String(b.dataset.view === view));
  }
  for (const b of buttons) b.addEventListener('click', () => show(b.dataset.view));
  figure.hidden = false;
  show('chart');
})();
