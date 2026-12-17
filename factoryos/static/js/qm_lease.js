(() => {
    const form = document.querySelector('[data-qm-lease]');
    if (!form) return;
    const root = form.closest('.qm-plan');
    const status = root.querySelector('[data-qm-owner]');
    const label = status.textContent;
    let pending = false, lost = false;
    async function renew() {
        if (document.hidden || pending || lost) return;
        pending = true;
        const body = new FormData(form);
        body.set('action', 'renew');
        try {
            // The release button is named "action" and may shadow form.action.
            const result = await fetch(form.getAttribute('action'), {method: 'POST', credentials: 'same-origin', body});
            if (result.status === 204) {
                status.textContent = label;
            } else if (result.redirected || [400, 401, 403, 409].includes(result.status)) {
                lost = true;
                status.textContent = 'Bearbeitung beendet. Bitte Eingaben kopieren und den Prüfplan neu öffnen.';
                root.querySelectorAll('form[method="post" i] button').forEach(button => button.disabled = true);
                root.addEventListener('submit', event => {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                }, true);
                const link = document.createElement('a');
                link.href = location.href;
                link.textContent = 'Neu öffnen';
                link.addEventListener('click', event => {event.preventDefault(); location.reload();});
                status.after(link);
            } else {
                throw Error();
            }
        } catch {
            status.textContent = 'Verbindung unterbrochen. Sperre wird erneut geprüft. Bitte Eingaben sichern.';
        } finally {
            pending = false;
        }
    }
    setInterval(renew, 45000);
    document.addEventListener('visibilitychange', renew);
    window.addEventListener('pageshow', event => {if (event.persisted) renew();});
})();
