(() => {
    const form = document.querySelector(".qm-drawing-form");
    if (!form) return;
    const input = form.elements.drawing;
    const preview = form.querySelector("[data-preview-url]");
    const dialog = document.getElementById("stamp-preview");
    const error = form.querySelector('[role="alert"]');
    const status = form.querySelector('[role="status"]');
    const limit = 800 * 1024;
    const maxSide = 1600;
    let cached, busy = false;

    function reset() {
        error.hidden = status.hidden = true;
        if (preview) preview.hidden = form.elements.keep_markers.value !== "yes";
    }
    form.addEventListener("change", reset);
    input.addEventListener("change", () => { cached = null; });
    window.addEventListener("pageshow", reset);
    reset();

    document.querySelectorAll("[data-open-drawing]").forEach(button => {
        button.addEventListener("click", () => {
            const panel = document.getElementById(button.dataset.openDrawing);
            panel.querySelector("form").reset();
            cached = null;
            reset();
            panel.showModal();
        });
    });
    document.querySelectorAll("[data-close-drawing]").forEach(button =>
        button.addEventListener("click", () => button.closest("dialog").close()));
    document.getElementById("dr-replace")?.addEventListener("cancel", e => {
        if (busy) e.preventDefault();
    });
    const remove = document.querySelector("#dr-remove form");
    remove?.addEventListener("change", () => {
        remove.querySelector('[type="submit"]').textContent =
            remove.elements.remove_scope.value === "all" ? "Löschung prüfen" : "Zeichnung entfernen";
    });
    remove?.addEventListener("reset", () => {
        remove.querySelector('[type="submit"]').textContent = "Zeichnung entfernen";
    });
    if (dialog) {
        const image = dialog.querySelector("img");
        const zoom = dialog.querySelector("[data-preview-zoom]");
        zoom.addEventListener("click", () => {
            zoom.textContent = image.classList.toggle("is-native") ? "Ganze Zeichnung" : "Originalgröße";
        });
        dialog.addEventListener("close", () => {
            image.classList.remove("is-native");
            zoom.textContent = "Originalgröße";
            URL.revokeObjectURL(image.src);
            image.removeAttribute("src");
        });
        preview.addEventListener("click", () => send(true));
    }

    function progress(text) {
        status.textContent = text;
        status.hidden = false;
    }

    async function renderPdf(file, canvas) {
        const url = new URL(form.dataset.pdfModule, document.baseURI);
        const pdf = await import(url.href);
        pdf.GlobalWorkerOptions.workerSrc = new URL("pdf.worker.min.js", url).href;
        const task = pdf.getDocument({
            data: new Uint8Array(await file.arrayBuffer()),
            standardFontDataUrl: new URL("standard_fonts/", url).href,
            wasmUrl: new URL("wasm/", url).href,
            isEvalSupported: false, stopAtErrors: true
        });
        try {
            const doc = await task.promise;
            const page = await doc.getPage(1);
            const view = page.getViewport({scale: 1});
            const viewport = page.getViewport({scale: maxSide / Math.max(view.width, view.height)});
            canvas.width = Math.min(maxSide, Math.ceil(viewport.width));
            canvas.height = Math.min(maxSide, Math.ceil(viewport.height));
            await page.render({canvas, canvasContext: canvas.getContext("2d"), viewport, background: "#fff"}).promise;
        } finally {
            await task.destroy();
        }
    }

    async function renderImage(file, canvas) {
        const image = new Image();
        const url = URL.createObjectURL(file);
        try {
            image.src = url;
            await image.decode();
            const scale = Math.min(1, maxSide / Math.max(image.naturalWidth, image.naturalHeight));
            canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
            canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
            const ctx = canvas.getContext("2d");
            ctx.fillStyle = "#fff";
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.imageSmoothingQuality = "high";
            ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
        } finally {
            URL.revokeObjectURL(url);
        }
    }

    async function prepare(file, budget) {
        if (!file.size || file.size > 50 * 1024 * 1024)
            throw new Error("Bitte eine nicht leere Datei bis 50 MB auswählen.");
        if (cached?.file === file && cached.blob.size <= budget) return cached.blob;
        if (file.size <= budget) return file;
        progress("Zeichnung wird im Browser verkleinert …");
        const canvas = document.createElement("canvas");
        try {
            if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) {
                await renderPdf(file, canvas);
            } else if (/(image\/(jpeg|png|webp))$/i.test(file.type) || /\.(jpe?g|png|webp)$/i.test(file.name)) {
                await renderImage(file, canvas);
            } else {
                throw new Error();
            }
        } catch (reason) {
            if (reason.name === "PasswordException") throw new Error("Bitte ein PDF ohne Passwort auswählen.");
            throw new Error("Die Datei konnte im Browser nicht verkleinert werden. Bitte eine lesbare PDF- oder Bilddatei auswählen und den Browser aktualisieren.");
        }
        // Try lossless linework first. For dense scans, reduce dimensions
        // before resorting to heavy JPEG compression.
        const originalSide = Math.max(canvas.width, canvas.height);
        for (const side of new Set([originalSide, 1360, 1120, 960])) {
            if (side > originalSide) continue;
            const layer = side === originalSide ? canvas : document.createElement("canvas");
            if (layer !== canvas) {
                layer.width = Math.max(1, Math.round(canvas.width * side / originalSide));
                layer.height = Math.max(1, Math.round(canvas.height * side / originalSide));
                const ctx = layer.getContext("2d");
                ctx.imageSmoothingQuality = "high";
                ctx.drawImage(canvas, 0, 0, layer.width, layer.height);
            }
            const qualities = layer === canvas ? [null, 0.95, 0.88, 0.78, 0.65] : [0.85, 0.70, 0.55, 0.42];
            for (const quality of qualities) {
                const type = quality === null ? "image/png" : "image/jpeg";
                const blob = await new Promise(resolve => layer.toBlob(resolve, type, quality));
                if (blob && blob.size <= budget) {
                    cached = {file, blob};
                    return blob;
                }
            }
        }
        throw new Error("Die Datei ist auch nach der Verkleinerung zu groß. Bitte die erste Seite separat exportieren.");
    }

    async function send(isPreview) {
        if (busy || !form.reportValidity()) return;
        busy = true;
        reset();
        const file = input.files[0];
        const data = new FormData(form);
        const controls = form.querySelectorAll("button, input:not([type=hidden])");
        controls.forEach(control => control.disabled = true);
        try {
            for (const budget of [limit, 380 * 1024]) {
                const blob = await prepare(file, budget);
                if (blob !== file) {
                    data.set("original_name", file.name);
                    data.set("drawing", blob, blob.type === "image/png" ? "seite.png" : "seite.jpg");
                }
                progress((isPreview ? "Vorschau wird erstellt" : "Zeichnung wird gespeichert") +
                         " · " + Math.ceil(blob.size / 1024) + " KB");
                const response = await fetch(isPreview ? preview.dataset.previewUrl : form.action, {
                    method: "POST", body: data, headers: {Accept: "application/json"}
                });
                if (response.status === 413 && budget === limit) continue;
                if (response.status === 413) throw new Error("Der Server lehnt auch die verkleinerte Datei ab. Bitte das Upload-Limit von nginx prüfen.");
                if (response.status === 409) throw new Error("Der Bericht wurde geändert. Bitte neu laden.");
                if (response.redirected || response.status === 403) throw new Error("Bitte Anmeldung und Berechtigung prüfen.");
                const type = response.headers.get("Content-Type") || "";
                if (type.includes("application/json")) {
                    const result = await response.json();
                    if (result.error) throw new Error(result.error);
                    if (response.ok && result.saved && !isPreview) {
                        const url = new URL(location.href);
                        url.hash = "masspruefung";
                        history.replaceState(null, "", url);
                        location.reload();
                        return;
                    }
                }
                if (!isPreview || !response.ok || !type.startsWith("image/png"))
                    throw new Error("Anfrage fehlgeschlagen. Bitte Bericht neu laden und erneut versuchen.");
                const image = dialog.querySelector("img");
                image.src = URL.createObjectURL(await response.blob());
                dialog.showModal();
                image.parentElement.scrollTo(0, 0);
                return;
            }
        } catch (reason) {
            error.textContent = reason instanceof TypeError ?
                "Verbindung unterbrochen. Bitte vor einem neuen Versuch den Bericht prüfen." : reason.message;
            error.hidden = false;
        } finally {
            status.hidden = true;
            busy = false;
            controls.forEach(control => control.disabled = false);
        }
    }
    form.addEventListener("submit", event => {
        event.preventDefault();
        send(false);
    });
})();
