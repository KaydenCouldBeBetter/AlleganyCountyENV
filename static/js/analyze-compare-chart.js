// A-05 bar chart (templates/analyze/compare.html), Chart.js 4.6.1 core only (D80). Reads one json_script block,
// compare-chart-data, built by web.analyze_views.compare_table: {label, towns: [names, as picked], values: [...],
// whole: values are counts, so the axis has no fractions}.
// Colors come from the design-system tokens (--chart-*); this file sets none. Without JavaScript, or if Chart.js fails
// to load, the figure stays hidden and the table is the page; with them, the Chart/Table buttons switch between the two.
(function () {
  'use strict';
  const figure = document.getElementById('compare-chart');
  const source = document.getElementById('compare-chart-data');
  if (!figure || !source || !window.Chart) return;

  const data = JSON.parse(source.textContent);
  const css = getComputedStyle(document.documentElement);
  const token = (name) => css.getPropertyValue(name).trim();
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  new window.Chart(figure.querySelector('canvas'), {
    type: 'bar',
    data: { labels: data.towns, datasets: [{ label: data.label, data: data.values,
      backgroundColor: token('--chart-series-1'), maxBarThickness: 72 }] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: reducedMotion ? false : { duration: 300 },
      scales: {
        x: { ticks: { color: token('--chart-axis') }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { color: token('--chart-axis'), ...(data.whole ? { precision: 0 } : {}) }, grid: { color: token('--chart-grid') } },
      },
      plugins: {
        legend: { display: false },   // the heading says what the bars are
        tooltip: { callbacks: { label: (item) => item.raw.toLocaleString('en-US', { maximumFractionDigits: 4 }) } },
      },
    },
  });
  // --- Chart / Table toggle, as on A-04 --------------------------------------------------------------------------
  const plot = document.getElementById('compare-plot');
  const table = document.getElementById('compare-table');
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
