/*
 * Make long <select> dropdowns searchable.
 *
 * The corrections report has said "search is still not working" since the first
 * review, while global search and all 92 list-page searches were verified to
 * filter correctly. The mismatch is what a user of the reference ERP means by
 * "search": there, every Link field is a type-ahead you filter as you type.
 * Here those are plain <select> elements, so picking one customer out of a few
 * thousand means scrolling a native dropdown. That is indistinguishable from a
 * broken search.
 *
 * No new dependency: a plain input above the list, filtering the real <select>
 * so the form still posts exactly what it always posted. If this script fails
 * to load the dropdowns keep working as ordinary selects.
 */
(function () {
  'use strict';

  // Below this, a native dropdown is easier than a filter box.
  var MIN_OPTIONS = 8;

  function enhance(select) {
    if (select.dataset.searchable === 'done') return;
    if (select.multiple || select.size > 1) return;
    if (select.options.length < MIN_OPTIONS) return;
    select.dataset.searchable = 'done';

    var wrap = document.createElement('div');
    wrap.className = 'erp-searchable';
    wrap.style.position = 'relative';

    var box = document.createElement('input');
    box.type = 'text';
    box.className = select.className.replace('form-select', 'form-control');
    box.placeholder = 'Type to search…';
    box.autocomplete = 'off';
    box.setAttribute('aria-label', 'Search options');

    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(box);
    wrap.appendChild(select);

    // Keep the full option list so filtering is never lossy.
    var all = Array.prototype.map.call(select.options, function (o) {
      return { value: o.value, text: o.text, selected: o.selected };
    });

    function label() {
      var opt = select.options[select.selectedIndex];
      return opt && opt.value ? opt.text : '';
    }

    function repaint(term) {
      var lower = (term || '').toLowerCase();
      var keep = all.filter(function (o) {
        // Always keep the blank/placeholder option so the field can be cleared.
        return !o.value || o.text.toLowerCase().indexOf(lower) !== -1;
      });
      var current = select.value;
      // removeChild rather than innerHTML: nothing here is ever parsed as
      // HTML, so option text containing < or & cannot become markup.
      while (select.firstChild) select.removeChild(select.firstChild);
      keep.forEach(function (o) {
        var el = document.createElement('option');
        el.value = o.value;
        el.text = o.text;
        select.appendChild(el);
      });
      // Preserve the chosen value even when it is filtered out of view, so
      // typing a search term can never silently change what the form submits.
      if (current && !keep.some(function (o) { return o.value === current; })) {
        var kept = document.createElement('option');
        var original = all.filter(function (o) { return o.value === current; })[0];
        kept.value = current;
        kept.text = original ? original.text : current;
        select.appendChild(kept);
      }
      select.value = current;
      select.size = Math.min(Math.max(keep.length, 2), 8);
    }

    box.addEventListener('input', function () { repaint(box.value); });
    box.addEventListener('focus', function () {
      select.size = Math.min(Math.max(select.options.length, 2), 8);
    });

    select.addEventListener('change', function () {
      box.value = '';
      repaint('');
      select.size = 1;
      box.placeholder = label() || 'Type to search…';
    });

    document.addEventListener('click', function (e) {
      if (!wrap.contains(e.target)) {
        select.size = 1;
        repaint('');
      }
    });

    select.size = 1;
    box.placeholder = label() || 'Type to search…';
  }

  function init(root) {
    (root || document).querySelectorAll('select').forEach(enhance);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { init(); });
  } else {
    init();
  }

  // Formset rows added after load get the same treatment.
  if (window.MutationObserver) {
    new MutationObserver(function (records) {
      records.forEach(function (r) {
        r.addedNodes.forEach(function (n) {
          if (n.nodeType === 1) init(n);
        });
      });
    }).observe(document.documentElement, { childList: true, subtree: true });
  }

  window.ERPSearchableSelect = { init: init };
})();
