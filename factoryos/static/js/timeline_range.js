(() => {
  'use strict';
  const form = document.getElementById('timeline-range-form');
  if (!form) return;
  const select = form.elements.zeitraum;
  const fields = document.getElementById('timeline-custom-fields');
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
    // The links refer to the displayed range, never to an unsubmitted draft.
    const pending = select.value !== initial || (custom && values() !== original);
    steps.forEach(link => {
      if (pending && link.hasAttribute('href')) {
        link.dataset.url = link.getAttribute('href');
        link.removeAttribute('href');
        link.setAttribute('aria-disabled', 'true');
        link.title = 'Bitte zuerst den Zeitraum anzeigen';
      } else if (!pending && link.dataset.url) {
        link.href = link.dataset.url;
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
      fields.querySelector('input').focus();
      return;
    }
    if (form.requestSubmit) form.requestSubmit();
    else form.submit();
  });
})();
