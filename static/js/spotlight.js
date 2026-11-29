// Spotlight (D44; design-system Spotlight README) for templates/includes/spotlight.html. One per page.
//   search mode: combobox with a listbox popup (WAI-ARIA APG). Results from /search/?q= (web/search.py).
//                Focus stays in the input; the highlighted option is aria-activedescendant / aria-selected.
//                Enter on an option opens it; Enter with none highlighted submits the form (/towns/?q=).
//   filter mode: narrows the town table's rows live (same rule as the server: web.search.towns_matching).
// Without JS the form is a plain GET form, so every path here is an enhancement.
// Results are built with DOM methods, never HTML strings: names come from outside data sources.
(function () {
  'use strict';
  const form = document.querySelector('form[data-spotlight]');
  if (!form) return;
  const input = form.querySelector('#spot-q');
  const clearButton = form.querySelector('.ae-spot-clear');

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    node.append(...children);
    return node;
  }
  // Case- and accent-insensitive, like web.search.fold (used here only for "contains", never for positions).
  const fold = (s) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

  // "/" anywhere focuses the field, unless the person is typing somewhere else.
  document.addEventListener('keydown', (e) => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
    e.preventDefault();
    input.focus();
    input.select();
  });

  const syncClear = () => { clearButton.hidden = !input.value; };
  clearButton.addEventListener('click', () => {
    input.value = '';
    syncClear();
    input.dispatchEvent(new Event('input'));
    input.focus();
  });
  input.addEventListener('input', syncClear);

  if (form.dataset.spotlight === 'filter') initFilter(); else initSearch();

  // --- filter mode ----------------------------------------------------------------------------------------
  function initFilter() {
    const rows = [...document.querySelectorAll('tr[data-search]')];
    const meta = document.getElementById('town-table-meta');
    const none = document.getElementById('town-table-none');
    const noneQuery = none && none.querySelector('[data-none-query]');
    const total = Number(meta.dataset.total);

    function withQuery(href, q) {
      const url = new URL(href, window.location.href);
      if (q) url.searchParams.set('q', q); else url.searchParams.delete('q');
      return url.pathname + url.search + url.hash;
    }
    function apply() {
      const q = input.value.trim();
      const fq = fold(q);
      let shown = 0;
      for (const tr of rows) {
        const keep = !fq || fold(tr.dataset.search).split('\n').some((name) => name.includes(fq));
        tr.hidden = !keep;
        if (keep) shown += 1;
      }
      meta.textContent = `${fq ? `${shown} of ${total} towns match "${q}"` : `${total} towns`} · ${meta.dataset.sorted || 'sorted by name'}`;
      if (none) { none.hidden = shown > 0; noneQuery.textContent = q; }
      window.history.replaceState(null, '', withQuery(window.location.href, q));
      document.querySelectorAll('nav.ae-seg a, a[data-keep-q]').forEach((a) => { a.href = withQuery(a.href, q); });
    }
    input.addEventListener('input', apply);
    form.addEventListener('submit', (e) => { e.preventDefault(); apply(); });  // already applied; no reload
  }

  // --- search mode ----------------------------------------------------------------------------------------
  function initSearch() {
    const panel = form.querySelector('.ae-spot-panel');
    const list = panel.querySelector('#spot-list');
    const none = panel.querySelector('.ae-spot-none');
    const allTowns = panel.querySelector('[data-all-towns]');
    const searchUrl = form.dataset.searchUrl;
    let options = [];     // the option <li>s, in order
    let active = -1;      // index of the highlighted option
    let latest = 0;       // number of the newest request; older answers are dropped
    let timer = null;

    const icon = (kind) => {
      const t = form.querySelector(`template[data-spot-icon="${kind}"]`) || form.querySelector('template[data-spot-icon="town"]');
      return t.content.firstElementChild.cloneNode(true);
    };

    function setOpen(open) {
      panel.hidden = !open;
      form.classList.toggle('is-open', open);
      input.setAttribute('aria-expanded', String(open));
      if (!open) setActive(-1);
    }
    function setActive(i) {
      active = i;
      options.forEach((li, k) => li.setAttribute('aria-selected', String(k === i)));
      if (i >= 0) {
        input.setAttribute('aria-activedescendant', options[i].id);
        options[i].scrollIntoView({ block: 'nearest' });
      } else {
        input.removeAttribute('aria-activedescendant');
      }
      // The map (county-map.js) outlines a highlighted town or a highlighted site's town.
      document.dispatchEvent(new CustomEvent('spotlight:highlight', { detail: { fips: i >= 0 ? options[i].dataset.fips : null } }));
    }
    const go = (li) => { window.location.href = li.dataset.url; };

    function nameNode(name, span) {
      if (!span) return h('span', { class: 'ae-spot-name' }, name);
      return h('span', { class: 'ae-spot-name' }, name.slice(0, span[0]),
        h('span', { class: 'ae-match' }, name.slice(span[0], span[1])), name.slice(span[1]));
    }
    function option(result, n) {
      const li = h('li', { class: 'ae-spot-opt', role: 'option', id: `spot-opt-${n}`, 'aria-selected': 'false',
        'data-url': result.url, 'data-fips': result.fips },
      h('span', { class: 'ae-spot-ico' }, icon(result.kind === 'town' ? 'town' : result.type)),
      h('span', { class: 'ae-spot-text' }, nameNode(result.name, result.match), h('span', { class: 'ae-caption' }, result.caption)));
      li.addEventListener('mousedown', (e) => e.preventDefault());  // keep focus in the input
      li.addEventListener('click', () => go(li));
      return li;
    }
    function render(data) {
      const items = [];
      options = [];
      const groups = [['Towns', data.towns, data.town_total], ['Monitoring sites', data.sites, data.site_total]];
      for (const [title, results, totalForGroup] of groups) {
        if (!results.length) continue;
        items.push(h('li', { class: `ae-spot-group${items.length ? ' is-sep' : ''}`, role: 'presentation' }, `${title} · ${totalForGroup}`));
        for (const r of results) { const li = option(r, options.length); options.push(li); items.push(li); }
      }
      list.replaceChildren(...items);
      list.hidden = !options.length;
      allTowns.textContent = `All ${data.all_towns} towns`;
      none.hidden = options.length > 0;
      if (!options.length) {
        none.replaceChildren(h('p', {}, `No town or site matches “${data.query}”. Check the spelling, or `,
          h('a', { href: allTowns.getAttribute('href') }, `browse all ${data.all_towns} towns`), '.'));
      }
      setOpen(true);
      setActive(-1);
    }
    async function update() {
      const q = input.value.trim();
      const mine = ++latest;
      if (!q) { list.replaceChildren(); options = []; setOpen(false); return; }
      let data;
      try {
        const response = await fetch(`${searchUrl}?q=${encodeURIComponent(q)}`, { headers: { Accept: 'application/json' } });
        if (!response.ok) return;
        data = await response.json();
      } catch {
        return;  // the form still works without the panel
      }
      if (mine === latest) render(data);
    }

    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(update, 120); });
    input.addEventListener('focus', () => { if (input.value.trim() && list.childElementCount + (none.hidden ? 0 : 1)) setOpen(true); });
    input.addEventListener('keydown', (e) => {
      const open = !panel.hidden;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!open) { if (input.value.trim()) update(); return; }
        if (!options.length) return;
        const step = e.key === 'ArrowDown' ? 1 : -1;
        setActive(active < 0 ? (step > 0 ? 0 : options.length - 1) : (active + step + options.length) % options.length);
      } else if (e.key === 'Enter' && open && active >= 0) {
        e.preventDefault();
        go(options[active]);
      } else if (e.key === 'Escape') {
        if (open) { e.preventDefault(); setOpen(false); } else if (input.value) { e.preventDefault(); clearButton.click(); }
      }
    });
    // Close when focus leaves the whole component (clicking an option keeps focus: mousedown is prevented).
    form.addEventListener('focusout', (e) => { if (!form.contains(e.relatedTarget)) setOpen(false); });
  }
})();
