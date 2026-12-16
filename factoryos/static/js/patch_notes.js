(() => {
    "use strict";
    const link = document.getElementById("fos-version-link");
    if (!link) return;
    const user = String(window.FactoryOSPreferences.userId);
    const version = link.querySelector(".fos-version").textContent.trim().slice(1);
    const channel = "BroadcastChannel" in window ? new BroadcastChannel("factoryos-patch-notes") : null;

    function clearDot() {
        link.querySelector(".fos-unread")?.remove();
        link.setAttribute("aria-label", "FactoryOS Version " + version + " · Patch Notes");
    }

    channel?.addEventListener("message", event => {
        if (event.data?.account === user && event.data?.version === version) clearDot();
    });

    function watch(notes, dialog) {
        const form = notes.querySelector("[data-read-release]");
        if (!form) {
            clearDot();
            return;
        }
        const status = notes.querySelector(".fos-read-status");
        const button = form.querySelector("button");
        let observer;
        let reachedEnd = false;
        let pending = false;
        function stop() {
            observer?.disconnect();
            document.removeEventListener("visibilitychange", visible);
        }
        async function markRead() {
            if (pending) return;
            pending = true;
            stop();
            button.disabled = true;
            try {
                const response = await fetch(form.action, {
                    method: "POST", body: new FormData(form),
                    headers: {"Accept": "application/json"}, credentials: "same-origin"
                });
                const result = await response.json();
                if (!response.ok || result.read !== version) {
                    status.textContent = result.error || "Bitte die Seite neu laden.";
                    return;
                }
                clearDot();
                form.remove();
                status.textContent = "";
                channel?.postMessage({account: user, version});
            } catch {
                status.textContent = "Lesestand nicht gespeichert. Bitte erneut versuchen.";
            } finally {
                pending = false;
                button.disabled = false;
                button.hidden = false;
            }
        }
        function visible() {
            if (reachedEnd && !document.hidden && (!dialog || dialog.open)) markRead();
        }
        form.addEventListener("submit", event => {
            event.preventDefault();
            markRead();
        });
        if (!("IntersectionObserver" in window)) return;
        button.hidden = true;
        observer = new IntersectionObserver(entries => {
            reachedEnd = entries[entries.length - 1].isIntersecting;
            visible();
        });
        observer.observe(notes.querySelector(".fos-read-end"));
        document.addEventListener("visibilitychange", visible);
        dialog?.addEventListener("close", stop, {once:true});
    }

    const page = document.querySelector(".fos-release-page .fos-releases");
    if (page) {
        watch(page);
        return;
    }
    if (!window.HTMLDialogElement || !HTMLDialogElement.prototype.showModal) return;
    link.setAttribute("aria-haspopup", "dialog");
    link.addEventListener("click", async event => {
        if (event.button !== 0 || event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
        event.preventDefault();
        const dialog = document.createElement("dialog");
        dialog.className = "fos-release-dialog";
        dialog.setAttribute("aria-labelledby", "fos-patch-title");
        dialog.innerHTML = '<header><h2 id="fos-patch-title">Patch Notes</h2>' +
            '<button type="button" class="fos-release-close" aria-label="Schließen" autofocus>×</button></header>' +
            '<div class="fos-release-scroll" tabindex="0">Update wird geladen …</div>';
        document.body.append(dialog);
        const area = dialog.querySelector(".fos-release-scroll");
        dialog.querySelector("button").addEventListener("click", () => dialog.close());
        dialog.addEventListener("close", () => dialog.remove(), {once:true});
        dialog.showModal();
        try {
            const response = await fetch(link.href + "?dialog=1", {cache:"no-store"});
            if (!response.ok || response.redirected) throw new Error();
            const fragment = document.createElement("template");
            fragment.innerHTML = await response.text();
            if (!dialog.open) return;
            const notes = fragment.content.querySelector(".fos-releases");
            if (!notes || notes.dataset.account !== user || notes.dataset.release !== version) {
                area.textContent = "Die Anmeldung oder die Version hat sich geändert. Bitte die Seite neu laden.";
                return;
            }
            area.replaceChildren(notes);
            watch(notes, dialog);
        } catch {
            area.textContent = "Patch Notes konnten nicht geladen werden. Bitte erneut öffnen.";
        }
    });
})();
