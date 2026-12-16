"use strict";

const master = document.querySelector(".mg [data-master]");
if (master) {
    const fields = master.elements;
    const group = fields.group_code;
    const selected = () => group.selectedOptions[0].dataset;
    const name = fields.namedItem("name");
    let lastSuggestion = "";
    function updateGroup(changed) {
        const {kind, variant, version} = selected();
        fields.group_version.value = version || "";
        fields.gauge_type.readOnly = Boolean(kind);
        fields.gauge_type.required = group.value === "custom";
        fields.variant.disabled = Boolean(kind);
        if (kind) {
            fields.gauge_type.value = kind;
            fields.variant.value = variant;
            if (changed && !name.readOnly && (!name.value || name.value === lastSuggestion)) {
                name.value = kind;
                lastSuggestion = kind;
            }
        }
        master.querySelectorAll("[data-suggest]").forEach(button => {
            const months = selected()[button.dataset.suggest];
            button.hidden = !months;
            button.textContent = months ? "Vorschlag übernehmen · " + months + (months === "1" ? " Monat" : " Monate") : "";
        });
    }
    group.addEventListener("change", () => updateGroup(true));
    updateGroup(!name.value);
    const previous = fields.assign_previous;
    let filled = null;
    previous?.addEventListener("change", () => {
        if (filled && filled.value === previous.dataset.previous) filled.value = "";
        filled = null;
        if (previous.value) {
            const target = fields[previous.value + "_interval"];
            if (!target.value) {
                target.value = previous.dataset.previous;
                filled = target;
            }
        }
    });
    master.querySelectorAll("[data-schedule]").forEach(box => {
        const input = box.querySelector("[data-interval]");
        const remove = box.querySelector(".mg-remove");
        const refresh = () => {
            if (filled === input) filled = null;
            if (remove) {
                remove.hidden = Boolean(input.value);
                if (remove.hidden) remove.querySelector("input").checked = false;
            }
        };
        input.addEventListener("input", refresh);
        refresh();
        box.querySelector("[data-suggest]").addEventListener("click", () => {
            input.value = selected()[box.querySelector("[data-suggest]").dataset.suggest];
            input.dispatchEvent(new Event("input", {bubbles:true}));
        });
    });
}

document.querySelectorAll(".mg [data-cal-date]").forEach(calibrationDate => {
    const form = calibrationDate.form;
    const box = calibrationDate.closest("[data-schedule]") || form;
    const hint = box.querySelector("[data-due]");
    const initial = hint.textContent;
    function previewDueDate() {
        const check = form.querySelector("[data-check]")?.selectedOptions[0];
        if (check) calibrationDate.min = check.dataset.last || "";
        const months = Number(check ? check.dataset.months : box.querySelector("[data-interval]").value);
        const result = form.elements.result?.value;
        const date = calibrationDate.valueAsDate;
        hint.classList.toggle("mg-alert", result === "failed");
        if (result === "failed") {
            hint.textContent = "Beim Speichern wird das Messmittel gesperrt. Bitte betroffene Prüfpläne prüfen.";
        } else if (date && calibrationDate.validity.valid && Number.isInteger(months) && months >= 1 && months <= 120) {
            const day = date.getUTCDate();
            date.setUTCMonth(date.getUTCMonth() + months + 1, 0);
            date.setUTCDate(Math.min(day, date.getUTCDate()));
            hint.textContent = (result === "" ? "Bei bestandener Prüfung · " : "") +
                "Nächster Termin am " + date.toLocaleDateString("de-DE", {dateStyle:"medium", timeZone:"UTC"});
        } else {
            hint.textContent = initial;
        }
    }
    form.addEventListener("input", previewDueDate);
    form.addEventListener("change", previewDueDate);
    previewDueDate();
});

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
