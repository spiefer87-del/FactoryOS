(() => {
  'use strict';
  document.querySelectorAll('[data-order-search]').forEach(input=>input.addEventListener('input',()=>{
    const select=input.closest('form').querySelector('[name="order_id"]');
    [...select.options].forEach(option=>option.hidden=!!option.value&&!option.text.toLocaleLowerCase().includes(input.value.toLocaleLowerCase()));
  }));
  document.getElementById('planning-filter')?.addEventListener('input',event=>{
    const term=event.target.value.toLocaleLowerCase();
    document.querySelectorAll('.planning-lane').forEach(lane=>{
      const content=[lane.querySelector('header').textContent,...[...lane.querySelectorAll('.planning-entry')].map(e=>e.textContent)].join(' ').toLocaleLowerCase();
      lane.hidden=!content.includes(term);
    });
  });
  document.querySelectorAll('form[data-confirm]').forEach(form=>form.addEventListener('submit',event=>{
    if(!confirm(form.dataset.confirm))event.preventDefault();
  }));
  // Check Berlin wall time independently of the device's timezone. The server
  // still validates every value with zoneinfo, including non-JS submissions.
  function setupAvailability() {
    let berlin;
    try {
      berlin = new Intl.DateTimeFormat('en-GB', {
        timeZone: 'Europe/Berlin', hourCycle: 'h23', hour: '2-digit', minute: '2-digit'
      });
    } catch {
      return;
    }
    function occurrences(value) {
      // For the supported years Berlin uses UTC+1 or UTC+2. Compare both
      // candidate instants to the entered time, never to the current date.
      const wall = Date.parse(value + 'Z');
      if (!Number.isFinite(wall)) return 1;
      const clock = value.slice(11, 16);
      return [2, 1].filter(hours => berlin.format(wall - hours * 3600000) === clock).length;
    }
    document.querySelectorAll('form[data-availability]').forEach(form => {
      const field = form.elements.available_from;
      const choices = form.querySelectorAll('input[name=available_from_fold]');
      const prompt = form.querySelector('.planning-fold');
      const gap = form.querySelector('[data-clock-gap]');
      let previous = field.defaultValue;
      function update() {
        const value = field.value;
        const count = value ? occurrences(value) : 1;
        if (count !== 2 || Date.parse(value + 'Z') !== Date.parse(previous + 'Z')) {
          choices.forEach(choice => { choice.checked = false; });
        }
        previous = value;
        prompt.hidden = prompt.disabled = count !== 2;
        gap.hidden = count !== 0;
        field.setCustomValidity(count === 0 ? gap.textContent : '');
      }
      field.addEventListener('input', update);
      field.addEventListener('change', update);
      update();
    });
  }
  setupAvailability();

  let dragged=null;let sourceMachine=null;
  document.querySelectorAll('.planning-queue').forEach(queue=>{
    queue.addEventListener('dragstart',event=>{
      const item=event.target.closest('.planning-entry[draggable="true"]');
      if(!item||event.target.closest('input,select,textarea,button,a')){event.preventDefault();return;}
      dragged=item;sourceMachine=queue.dataset.machineId;item.classList.add('dragging');event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',item.dataset.entryId);
    });
    queue.addEventListener('dragover',event=>{if(dragged)event.preventDefault();});
    queue.addEventListener('drop',event=>{
      if(!dragged)return;event.preventDefault();
      if(sourceMachine!==queue.dataset.machineId){
        const form=document.getElementById('planning-drag-transfer');
        form.querySelector('[name="machine_id"]').value=sourceMachine;
        form.querySelector('[name="entry_id"]').value=dragged.dataset.entryId;
        form.querySelector('[name="target_machine_id"]').value=queue.dataset.machineId;
        form.requestSubmit?form.requestSubmit():form.submit();return;
      }
      const target=event.target.closest('.planning-entry');
      if(target&&target!==dragged){
        const below=event.clientY>target.getBoundingClientRect().top+target.offsetHeight/2;
        queue.insertBefore(dragged,below?target.nextSibling:target);
        const form=queue.closest('.planning-lane').querySelector('.planning-reorder');
        form.querySelector('[name="ordered_ids"]').value=JSON.stringify([...queue.querySelectorAll('.planning-entry')].map(e=>Number(e.dataset.entryId)));
        form.requestSubmit?form.requestSubmit():form.submit();
      }
    });
    queue.addEventListener('dragend',()=>{dragged?.classList.remove('dragging');dragged=null;});
  });
})();
