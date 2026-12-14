(() => {
    const button = document.querySelector("[data-preview-url]");
    const dialog = document.getElementById("stamp-preview");
    if (!button || !dialog?.showModal) return;

    const form = button.form;
    const keep = form.elements.keep_markers;
    const error = form.querySelector('[role="alert"]');
    const image = dialog.querySelector("img");
    const zoom = dialog.querySelector("[data-preview-zoom]");
    const label = button.textContent;
    let pending;

    function reset() {
        pending?.abort();
        button.hidden = !keep.checked;
        error.hidden = true;
    }
    form.addEventListener("change", reset);
    window.addEventListener("pageshow", reset);
    reset();

    zoom.addEventListener("click", () => {
        const native = image.classList.toggle("is-native");
        zoom.textContent = native ? "Ganze Zeichnung" : "Originalgröße";
    });
    dialog.addEventListener("close", () => {
        image.classList.remove("is-native");
        zoom.textContent = "Originalgröße";
        URL.revokeObjectURL(image.src);
        image.removeAttribute("src");
    });

    button.addEventListener("click", async () => {
        if (!form.reportValidity() || !keep.checked) return;
        error.hidden = true;
        button.disabled = true;
        button.textContent = "Vorschau wird erstellt …";
        pending = new AbortController();
        try {
            const response = await fetch(button.dataset.previewUrl, {
                method: "POST", body: new FormData(form), signal: pending.signal
            });
            if (response.status === 409) throw new Error("Der Bericht wurde geändert. Bitte neu laden.");
            const type = response.headers.get("Content-Type") || "";
            if (type.includes("application/json")) throw new Error((await response.json()).error);
            if (!response.ok || !type.startsWith("image/png")) throw new Error("Vorschau nicht verfügbar. Bitte Datei und Anmeldung prüfen.");
            const blob = await response.blob();
            if (pending.signal.aborted) return;
            image.src = URL.createObjectURL(blob);
            dialog.showModal();
            image.parentElement.scrollTo(0, 0);
        } catch (reason) {
            if (reason.name === "AbortError") return;
            error.textContent = reason.message + " Die Zeichnung wurde nicht ersetzt.";
            error.hidden = false;
        } finally {
            pending = null;
            button.disabled = false;
            button.textContent = label;
        }
    });
})();
