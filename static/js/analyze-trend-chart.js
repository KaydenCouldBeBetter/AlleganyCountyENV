// A-04 trend chart (templates/analyze/trends.html), Chart.js 4.6.1 core only (D80). Reads one json_script block,
// trend-chart-data, built by web.analyze_views.trends:
//   {unit, label, by: 'month' | 'year', points: [[x, mean, period 'a' | 'b' | '', provisional 0 | 1]],
//    line: [[x0, y0], [x1, y1]] | null}
// x is the year as a number with months as twelfths (2021.5 = July 2021), as analysis.trend uses for its slope, so the
// line is the one the trend tile describes. Colors come from the design-system tokens (--chart-*); this file sets
// none. Without JavaScript, or if Chart.js fails to load, the figure stays hidden and the table is the page; with
// them, the Chart/Table buttons switch between the two.
(function () {
  'use strict';
  const figure = document.getElementById('trend-chart');
  const source = document.getElementById('trend-chart-data');
  if (!figure || !source || !window.Chart) return;

  const data = JSON.parse(source.textContent);
  const css = getComputedStyle(document.documentElement);
  const token = (name) => css.getPropertyValue(name).trim();
  const color = {
    series: token('--chart-series-1'), line: token('--chart-standard'), grid: token('--chart-grid'),
    axis: token('--chart-axis'), surface: token('--surface'), provisional: token('--warning-mark'),
  };
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const when = (x) => {
    const year = Math.floor(x + 1e-9);
    return data.by === 'month' ? `${MONTHS[Math.round((x - year) * 12)]} ${year}` : String(year);
  };

  const points = data.points.map(([x, y, period, provisional]) => ({ x, y, period, provisional: provisional === 1 }));
  const xs = points.map((p) => p.x);
  const min = Math.min(...xs), max = Math.max(...xs);
  const datasets = [{
    label: data.label, data: points, parsing: false, order: 1, kind: 'means',
    borderColor: color.series, borderWidth: 1.5, showLine: true,
    pointRadius: points.length > 60 ? 2 : 4, pointHoverRadius: 6,
    pointBackgroundColor: (c) => (c.raw && c.raw.provisional ? color.surface : color.series),
    pointBorderColor: (c) => (c.raw && c.raw.provisional ? color.provisional : color.series),
    pointBorderWidth: (c) => (c.raw && c.raw.provisional ? 2 : 1),
  }];
  if (data.line) {
    datasets.push({ label: 'Trend', data: data.line.map(([x, y]) => ({ x, y })), parsing: false, order: 2,
      kind: 'line', borderColor: color.line, borderWidth: 2, borderDash: [6, 4], pointRadius: 0 });
  }
  // One tick a year, or every few years when they would crowd: about one label per 70 px of the figure's width (the
  // figure is still hidden, so its container is measured).
  const years = Math.floor(max) - Math.ceil(min) + 1;
  const room = Math.max(3, Math.floor(figure.parentElement.clientWidth / 70));
  const step = [1, 2, 5, 10].find((s) => years / s <= room) || 20;

  new window.Chart(figure.querySelector('canvas'), {
    type: 'line',
    data: { datasets },
    options: {
      responsive: true, maintainAspectRatio: false, animation: reducedMotion ? false : { duration: 300 },
      interaction: { mode: 'nearest', intersect: false, axis: 'x' },
      scales: {
        x: {
          type: 'linear', min: data.by === 'year' ? min - 0.5 : min, max: data.by === 'year' ? max + 0.5 : max,
          afterBuildTicks: (axis) => {
            axis.ticks = [];
            for (let y = Math.ceil(min); y <= max; y += step) axis.ticks.push({ value: y });
          },
          ticks: { color: color.axis, autoSkip: false, maxRotation: 0, callback: (v) => String(Math.round(v)) },
          grid: { color: color.grid },
        },
        y: { title: { display: true, text: data.label, color: color.axis }, ticks: { color: color.axis },
          grid: { color: color.grid } },
      },
      plugins: {
        legend: { display: false },   // the HTML legend above says it in words
        tooltip: {
          filter: (item) => item.dataset.kind === 'means',
          callbacks: {
            title: (items) => when(items[0].raw.x),
            label: (item) => {
              const p = item.raw;
              const words = [`${p.y.toLocaleString('en-US', { maximumFractionDigits: 3 })} ${data.unit}`];
              if (p.period) words.push(`period ${p.period.toUpperCase()}`);
              if (p.provisional) words.push('uses provisional readings');
              return words.join(' · ');
            },
          },
        },
      },
    },
  });
  // --- Chart / Table toggle (as on the site pages): the table stays in the page, one button away -------------------
  const plot = document.getElementById('trend-plot');
  const table = document.getElementById('trend-table');
  const buttons = figure.querySelectorAll('.ae-seg button');
  function show(view) {
    plot.hidden = view !== 'chart';
    if (table) table.hidden = view !== 'table';
    for (const b of buttons) b.setAttribute('aria-pressed', String(b.dataset.view === view));
  }
  for (const b of buttons) b.addEventListener('click', () => show(b.dataset.view));
  figure.hidden = false;
  show('chart');
})();
