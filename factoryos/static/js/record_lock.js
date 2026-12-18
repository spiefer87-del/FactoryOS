(() => {
  const {nonce, project} = document.currentScript.dataset;
  const panel = document.querySelector('#record-content');
  const controls = document.querySelector('#record-actions');
  const status = document.querySelector('#record-status');
  const original = status.textContent;
  let active = !!nonce, pending = false;
  const personalTime = form => project === '1' &&
    ['time_start', 'time_stop'].includes(form.elements.namedItem('op')?.value);
  function freeze() {
    active = false;
    if (project === '1') {
      panel.querySelectorAll('form').forEach(form => {
        if (!personalTime(form)) {
          form.querySelectorAll('input,button,select,textarea').forEach(el => el.disabled = true);
        }
      });
    } else panel.disabled = true;
  }
  panel.addEventListener('submit', event => {
    if (!active && !personalTime(event.target)) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  if (!active) { freeze(); return; }
  // Also covers programmatically constructed FormData for inline editors.
  panel.addEventListener('formdata', event => {
    if (event.target.method === 'post' && !personalTime(event.target) &&
        new URL(event.target.action || location.href, location.href).origin === location.origin)
      event.formData.set('_lease', nonce);
  }, true);
  panel.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (!active || !link || event.defaultPrevented || event.ctrlKey || event.shiftKey || event.metaKey ||
        link.textContent.trim() !== 'Abbrechen' || link.target || link.origin !== location.origin) return;
    event.preventDefault();
    // End the lease before returning to the list via an ordinary cancel link.
    const data = new FormData(controls);
    data.set('op', 'end');
    fetch(controls.getAttribute('action'), {method: 'POST', body: data, redirect: 'manual', keepalive: true})
      .finally(() => location.assign(link.href));
  });
  controls.addEventListener('submit', event => {
    if (!confirm('Bearbeitung beenden? Ungespeicherte Eingaben gehen verloren.')) event.preventDefault();
  });
  async function renew() {
    if (!active || pending || document.hidden) return;
    pending = true;
    const data = new FormData(controls);
    data.set('op', 'renew');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const result = await fetch(controls.getAttribute('action'), {
        method: 'POST', body: data, signal: controller.signal, credentials: 'same-origin'
      });
      if (result.status === 204) status.textContent = original;
      else if (result.redirected || [400, 401, 403, 404, 409].includes(result.status)) {
        freeze();
        controls.style.display = 'none';
        document.querySelector('#record-retry').style.display = '';
        status.textContent = 'Sperre abgelaufen. Eingaben sichern und erneut öffnen.';
      } else throw new Error();
    } catch {
      status.textContent = 'Verbindung unterbrochen. Bitte Eingaben sichern. Die Sperre wird erneut geprüft.';
    } finally { clearTimeout(timeout); pending = false; }
  }
  setInterval(renew, 45000);
  document.addEventListener('visibilitychange', renew);
  window.addEventListener('pageshow', event => { if (event.persisted) renew(); });
})();
