// Spotlight pick mode (D44) for templates/includes/spotlight_pick.html: pick up to data-max items as chips.
// The choices are the ones the server rendered in the fallback (checkboxes or a <select>), searched here; nothing is
// fetched. Those inputs stay the only thing the form submits: picking checks a box or selects an option, removing a
// chip unchecks it, so the URL is the same with or without JavaScript.
// Combobox with a listbox popup (WAI-ARIA APG), as in spotlight.js: focus stays in the input, the highlighted
// option is aria-activedescendant / aria-selected. Enter adds the highlighted option, or the best match if none is.
// Names come from outside data sources, so everything is built with DOM methods, never HTML strings.
(function () {
  'use strict';
  const pickers = [...document.querySelectorAll('[data-pick]')];
  if (!pickers.length) return;

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    node.append(...children);
    return node;
  }
  // Case- and accent-insensitive, one character out per character in (like web.search.fold), so a match position
  // in the folded text marks the same letters in the original.
  const fold = (s) => [...s].map((ch) => (ch.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()[0] || ch)).join('');
  // [rank, start] of q in text, or null. Rank 0: at the start; 1: at a word start; 2: elsewhere (web.search.match).
  function match(text, q) {
    const hay = fold(text);
    if (hay.startsWith(q)) return [0, 0];
    let first = null;
    for (let i = hay.indexOf(q); i !== -1; i = hay.indexOf(q, i + 1)) {
      if (!/[\p{L}\p{N}]/u.test(hay[i - 1])) return [1, i];
      if (first === null) first = [2, i];
    }
    return first;
  }

  // "/" focuses the first picker on the page, unless the person is typing somewhere else (as spotlight.js does).
  document.addEventListener('keydown', (e) => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
    const input = pickers.map((p) => p.querySelector('.ae-spot-input')).find((i) => i && i.offsetParent !== null);
    if (!input) return;
    e.preventDefault();
    input.focus();
  });

  pickers.forEach((root, n) => init(root, n));

  function init(root, n) {
    const fallback = root.querySelector('.site-pick-fallback');
    const ui = root.querySelector('.site-pick-js');
    const input = ui.querySelector('.ae-spot-input');
    const panel = ui.querySelector('.ae-spot-panel');
    const list = ui.querySelector('.ae-spot-list');
    const none = ui.querySelector('.ae-spot-none');
    const chips = ui.querySelector('.site-pick-chips');
    const status = ui.querySelector('[data-pick-status]');
    const select = fallback.querySelector('select');
    const max = Number(root.dataset.max) || 1;
    const noun = root.dataset.noun;
    const nouns = root.dataset.nouns;

    // Every choice the server sent: its value, label, caption and the element the form submits.
    const choices = select
      ? [...select.options].filter((o) => o.value).map((o) => ({
        value: o.value, label: o.text, el: o,
        caption: o.dataset.caption || (o.parentElement.tagName === 'OPTGROUP' ? o.parentElement.label : ''),
      }))
      : [...fallback.querySelectorAll('input[type=checkbox]')].map((box) => ({
        value: box.value, label: box.parentElement.textContent.trim(), el: box, caption: box.dataset.caption || '',
      }));
    const isPicked = (c) => (select ? c.el.selected : c.el.checked);
    const picked = () => choices.filter(isPicked);

    let options = [];   // [{li, choice}] in the open list
    let active = -1;

    fallback.hidden = true;
    ui.hidden = false;
    renderChips();

    function say(text) {
      // Cleared first, so the same message twice is still read out.
      status.textContent = '';
      window.setTimeout(() => { status.textContent = text; }, 50);
    }
    function setOpen(open) {
      panel.hidden = !open;
      ui.classList.toggle('is-open', open);
      input.setAttribute('aria-expanded', String(open));
      if (!open) setActive(-1);
    }
    function setActive(i) {
      active = i;
      options.forEach((o, k) => o.li.setAttribute('aria-selected', String(k === i)));
      if (i >= 0) {
        input.setAttribute('aria-activedescendant', options[i].li.id);
        options[i].li.scrollIntoView({ block: 'nearest' });
      } else {
        input.removeAttribute('aria-activedescendant');
      }
    }

    function renderChips() {
      const chosen = picked();
      chips.replaceChildren(...chosen.map((c) => {
        const remove = h('button', { type: 'button', class: 'ae-chip-x', 'aria-label': `Remove ${c.label}` }, closeIcon());
        remove.addEventListener('click', () => { unpick(c); input.focus(); });
        return h('li', { class: 'ae-chip' }, h('b', {}, c.label), remove);
      }));
      chips.hidden = !chosen.length;
    }
    function closeIcon() {  // SVG needs its namespace, so not h()
      const ns = 'http://www.w3.org/2000/svg';
      const svg = document.createElementNS(ns, 'svg');
      svg.setAttribute('class', 'ae-icon ae-icon--sm');
      svg.setAttribute('viewBox', '0 0 24 24');
      svg.setAttribute('aria-hidden', 'true');
      const path = document.createElementNS(ns, 'path');
      path.setAttribute('d', 'M18 6 6 18M6 6l12 12');
      svg.append(path);
      return svg;
    }

    function pick(c) {
      if (isPicked(c)) { say(`${c.label} is already chosen.`); return; }
      if (select) {
        c.el.selected = true;       // one choice: picking replaces the last one
      } else {
        if (picked().length >= max) { say(`Up to ${max} ${nouns}. Remove one to add another.`); return; }
        c.el.checked = true;
        if (root.dataset.ordered !== undefined) toEnd(c);
      }
      renderChips();
      input.value = '';
      setOpen(false);
      const count = picked().length;
      say(select ? `${c.label} chosen.` : `${c.label} added. ${count} of ${max} ${nouns}.`);
    }
    // A-05 compares in the order picked: move the box, and so what the form submits and the chips, to the end.
    function toEnd(c) {
      const label = c.el.parentElement;
      label.parentElement.append(label);
      choices.splice(choices.indexOf(c), 1);
      choices.push(c);
    }
    function unpick(c) {
      if (select) select.value = ''; else c.el.checked = false;
      renderChips();
      say(`${c.label} removed.`);
    }

    function nameNode(label, start, len) {
      if (start === null) return h('span', { class: 'ae-spot-name' }, label);
      return h('span', { class: 'ae-spot-name' }, label.slice(0, start),
        h('span', { class: 'ae-match' }, label.slice(start, start + len)), label.slice(start + len));
    }
    function render() {
      const q = fold(input.value.trim());
      if (!q) { list.replaceChildren(); options = []; setOpen(false); return; }
      const hits = choices.map((c, k) => ({ c, k, m: match(c.label, q) })).filter((x) => x.m)
        .sort((a, b) => a.m[0] - b.m[0] || a.k - b.k);  // rank, then the server's order
      options = hits.map(({ c, m }, k) => {
        const li = h('li', { class: 'ae-spot-opt', role: 'option', id: `pick-${n}-opt-${k}`, 'aria-selected': 'false' },
          h('span', { class: 'ae-spot-text' }, nameNode(c.label, m[1], q.length),
            h('span', { class: 'ae-caption' }, isPicked(c) ? 'Already chosen' : c.caption)));
        li.addEventListener('mousedown', (e) => e.preventDefault());  // keep focus in the input
        li.addEventListener('click', () => pick(c));
        return { li, choice: c };
      });
      list.replaceChildren(...options.map((o) => o.li));
      list.hidden = !options.length;
      none.hidden = options.length > 0;
      if (!options.length) none.replaceChildren(h('p', {}, `No ${noun} matches “${input.value.trim()}”.`));
      setOpen(true);
      setActive(-1);
    }

    input.addEventListener('input', render);
    input.addEventListener('focus', () => { if (input.value.trim()) render(); });
    input.addEventListener('keydown', (e) => {
      const open = !panel.hidden;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!open) { render(); return; }
        if (!options.length) return;
        const step = e.key === 'ArrowDown' ? 1 : -1;
        setActive(active < 0 ? (step > 0 ? 0 : options.length - 1) : (active + step + options.length) % options.length);
      } else if (e.key === 'Enter') {
        // With text typed, Enter picks (never submits the form); with an empty field it runs the form as usual.
        if (!input.value.trim()) return;
        e.preventDefault();
        const target = active >= 0 ? options[active] : options[0];
        if (target) pick(target.choice);
      } else if (e.key === 'Escape') {
        if (open) { e.preventDefault(); setOpen(false); } else if (input.value) { e.preventDefault(); input.value = ''; }
      } else if (e.key === 'Backspace' && !input.value && picked().length) {
        unpick(picked()[picked().length - 1]);  // like deleting the last chip
      }
    });
    ui.addEventListener('focusout', (e) => { if (!ui.contains(e.relatedTarget)) setOpen(false); });
  }
})();
