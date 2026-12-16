(() => {
  'use strict';
  const live = document.getElementById('booking-live');
  if (!live) return;

  // Prepare the form before inserting it so the custom fields never flash.
  function prepare(root) {
    const form = root.querySelector('#timeline-range-form');
    const select = form.elements.zeitraum;
    const fields = form.querySelector('#timeline-custom-fields');
    const apply = form.querySelector('button[type="submit"]');
    const steps = form.querySelectorAll('.timeline-step[href]');
    const initial = select.querySelector('option[selected]').value;
    const values = () => Array.from(fields.elements, field => field.value).join('|');
    const original = values();

    function update() {
      const custom = select.value === 'custom';
      fields.hidden = fields.disabled = !custom;
      fields.querySelectorAll('input').forEach(input => input.required = custom);
      apply.hidden = !custom;
      const pending = select.value !== initial || (custom && values() !== original);
      steps.forEach(link => {
        if (pending && link.hasAttribute('href')) {
          link.dataset.url = link.getAttribute('href');
          link.removeAttribute('href');
          link.setAttribute('aria-disabled', 'true');
          link.title = 'Bitte zuerst den Zeitraum anzeigen';
        } else if (!pending && link.dataset.url) {
          link.setAttribute('href', link.dataset.url);
          link.removeAttribute('aria-disabled');
          link.title = link.getAttribute('aria-label');
        }
      });
    }
    update();
    fields.addEventListener('input', update);
    fields.addEventListener('change', update);
    select.addEventListener('change', () => {
      update();
      if (select.value === 'custom') {
        fields.querySelector('input').focus({preventScroll: true});
      } else if (form.requestSubmit) form.requestSubmit();
      else apply.click();
    });
  }

  prepare(live);
  if (!window.fetch || !window.AbortController || !history.pushState) return;

  const prev = '.timeline-step-prev';
  const next = '.timeline-step-next';
  let request = null;
  let queued = 0;

  function display(fresh) {
    const scroll = live.querySelector('.timeline-scroll');
    const left = scroll?.scrollLeft || 0;
    const top = scroll?.scrollTop || 0;
    const focus = [prev, next, '.timeline-now-link', '#zeitraum', '#timeline-heading-info summary',
                   '#timeline-legend summary', '#timeline-range-form button[type=submit]']
      .find(selector => live.querySelector(selector) === document.activeElement);
    for (const selector of ['#timeline-heading-info', '#timeline-legend', '#timeline-custom-fields details']) {
      const details = fresh.querySelector(selector);
      if (details && live.querySelector(selector)?.open) details.open = true;
    }
    prepare(fresh);
    // One synchronous swap. Never clear the page, follow the fragment or scroll
    // the outer document. The toolbar and machine controls use delegated events.
    live.replaceChildren(...fresh.childNodes);
    const track = live.querySelector('.timeline-scroll');
    if (track) {
      track.scrollLeft = left;
      track.scrollTop = top;
    }
    if (focus) live.querySelector(focus)?.focus({preventScroll: true});
    document.getElementById('timeline-announcement').textContent =
      live.querySelector('.timeline-window').textContent.trim();
  }

  async function load(url, returning = false) {
    const controller = new AbortController();
    request?.abort();
    request = controller;
    live.setAttribute('aria-busy', 'true');
    url.hash = '';
    try {
      const response = await fetch(url, {signal: controller.signal, cache: 'no-store', credentials: 'same-origin'});
      // A bad custom range returns the form with validation feedback (400).
      if (response.redirected || (!response.ok && response.status !== 400)) throw new Error();
      const template = document.createElement('template');
      template.innerHTML = await response.text();
      if (request !== controller) return;
      const fresh = template.content.querySelector('#booking-live');
      if (!fresh || fresh.dataset.account !== live.dataset.account) throw new Error();
      display(fresh);
      if (!returning && url.href !== location.href) history.pushState(null, '', url);
    } catch {
      if (request !== controller) return;
      queued = 0;
      const error = live.querySelector('[data-timeline-error]');
      error.textContent = 'Zeitraum konnte nicht geladen werden. Die bisherige Ansicht bleibt sichtbar. Bitte erneut versuchen oder die Seite neu laden.';
      error.hidden = false;
    } finally {
      if (request === controller) {
        request = null;
        live.removeAttribute('aria-busy');
        // Resolve repeated clicks against the updated links, not the old window.
        if (queued) {
          const direction = Math.sign(queued);
          const link = live.querySelector((direction < 0 ? prev : next) + '[href]');
          queued -= direction;
          if (link) load(new URL(link.href));
          else queued = 0;
        }
      }
    }
  }

  live.addEventListener('click', event => {
    const link = event.target.closest('.timeline-step[href], .timeline-now-link');
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey ||
        event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (request && link.matches('.timeline-step')) {
      queued += link.matches(prev) ? -1 : 1;
      return;
    }
    queued = 0;
    load(new URL(link.href));
  });
  live.addEventListener('submit', event => {
    if (event.target.id !== 'timeline-range-form') return;
    event.preventDefault();
    const url = new URL(event.target.action);
    url.search = new URLSearchParams(new FormData(event.target));
    queued = 0;
    load(url);
  });
  live.addEventListener('input', event => {
    if (request && event.target.closest('#timeline-range-form')) {
      queued = 0;
      request.abort();
      request = null;
      live.removeAttribute('aria-busy');
    }
  });
  window.addEventListener('popstate', () => {
    queued = 0;
    load(new URL(location.href), true);
  });
})();
