"use strict";

const calibrationDate = document.querySelector(".mg [data-cal-date]");
if (calibrationDate) {
    const form = calibrationDate.form;
    const hint = form.querySelector("[data-due]");
    const initial = hint.textContent;
    function previewDueDate() {
        const months = Number(form.querySelector("[data-interval]").value);
        const result = form.elements.result?.value;
        const date = calibrationDate.valueAsDate;
        hint.classList.toggle("mg-alert", result === "failed");
        if (result === "failed") {
            hint.textContent = "Beim Speichern wird das Messmittel gesperrt. Bitte betroffene Prüfpläne prüfen.";
        } else if (date && calibrationDate.validity.valid && Number.isInteger(months) && months >= 1 && months <= 120) {
            const day = date.getUTCDate();
            date.setUTCMonth(date.getUTCMonth() + months + 1, 0);
            date.setUTCDate(Math.min(day, date.getUTCDate()));
            hint.textContent = (result === "" ? "Bei bestandener Kalibrierung · " : "") +
                "Nächster Termin am " + date.toLocaleDateString("de-DE", {dateStyle:"medium", timeZone:"UTC"}) +
                " · Intervall " + months + (months === 1 ? " Monat" : " Monate");
        } else {
            hint.textContent = initial;
        }
    }
    form.addEventListener("input", previewDueDate);
    previewDueDate();
}

document.querySelectorAll(".mg [data-certificate]").forEach(form => {
    form.addEventListener("submit", async event => {
        event.preventDefault();
        const error = form.querySelector("[role=alert]");
        const button = form.querySelector("button");
        const file = form.querySelector("input[type=file]").files[0];
        if (!file || file.size > 8 * 1024 * 1024) {
            error.textContent = "Bitte eine PDF-Datei bis 8 MB wählen.";
            return;
        }
        button.disabled = true;
        error.textContent = "PDF wird übertragen …";
        try {
            const response = await fetch(form.action, {method: "POST", body: new FormData(form),
                headers: {"Accept": "application/json"}});
            if (response.status === 413) {
                error.textContent = "Das Uploadlimit des Servers ist kleiner als die Datei. Die Kalibrierung bleibt gespeichert.";
            } else if (response.status === 409) {
                error.textContent = "Der Eintrag hat sich geändert. Bitte neu laden.";
            } else if (!response.ok || response.redirected) {
                error.textContent = "PDF nicht gespeichert. Bitte Datei und Anmeldung prüfen.";
            } else {
                location.reload();
            }
        } catch {
            error.textContent = "Verbindung unterbrochen. Bitte neu laden und Eintrag prüfen.";
        } finally {
            button.disabled = false;
        }
    });
});

const filters = document.getElementById("mg-filters");
if (filters) {
    const button = document.querySelector(".mg-toggle");
    const small = window.matchMedia("(max-width:760px)");
    function toggle(open) {
        filters.hidden = !open;
        button.setAttribute("aria-expanded", String(open));
        button.textContent = open ? "Filter ausblenden" : "Weitere Filter";
    }
    function layout() {
        button.hidden = !small.matches;
        toggle(!small.matches || Boolean(filters.querySelector("option[selected]")));
    }
    button.addEventListener("click", () => toggle(filters.hidden));
    small.addEventListener("change", layout);
    layout();
}
