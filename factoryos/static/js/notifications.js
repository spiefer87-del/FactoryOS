(() => {
    const bell = document.getElementById("nt-bell");
    if (!bell) return;
    const picker = document.querySelector(".nt-picker");
    if (picker) {
        picker.querySelector("select").addEventListener("change", () => {
            document.querySelector(".nt-edit button").disabled = true;
            picker.submit();
        });
        picker.querySelector("button").hidden = true;
    }
    let pending = false;
    async function refresh() {
        if (document.hidden || pending) return;
        pending = true;
        try {
            const response = await fetch(bell.dataset.countUrl, {cache:"no-store",redirect:"error"});
            if (!response.ok) return;
            const {count} = await response.json();
            const badge = bell.querySelector("span");
            if (!Number.isInteger(count)) return;
            if (document.getElementById("nt-refresh") && Number(badge.dataset.count ?? badge.textContent) !== count)
                document.getElementById("nt-refresh").hidden = false;
            badge.dataset.count = count;
            badge.hidden = count===0;
            badge.textContent = count>99 ? "99+" : String(count);
            bell.setAttribute("aria-label", "Benachrichtigungen · "+count+" ungelesen");
        } catch { /* Offline or expired login. Keep the last known state. */ }
        finally { pending = false; }
    }
    setInterval(refresh, 45000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
})();

(() => {
    const people = document.getElementById("nt-people");
    if (people) {
        const add = document.getElementById("nt-add");
        const rows = () => [...people.querySelectorAll(".nt-person")];
        function sync() {
            const all = rows();
            const selected = new Set(all.map(row => row.querySelector("select").value).filter(Boolean));
            all.forEach((row, i) => {
                const select = row.querySelector("select");
                select.setAttribute("aria-label", "Empfänger " + (i + 1));
                for (const option of select.options)
                    option.disabled = option.value !== select.value && selected.has(option.value);
                row.querySelector("button").hidden = all.length < 2;
            });
            add.hidden = all.length >= Math.min(20, people.querySelector("select").options.length - 1);
        }
        add.addEventListener("click", () => {
            const row = rows()[0].cloneNode(true);
            const select = row.querySelector("select");
            select.value = "";
            add.before(row);
            sync();
            select.focus();
        });
        people.addEventListener("change", sync);
        people.addEventListener("click", event => {
            const row = event.target.closest(".nt-person");
            if (row && event.target.closest("button") && rows().length > 1) {
                row.remove();
                sync();
            }
        });
        sync();
    }
    const input = document.querySelector(".nt-letter input[type=file]");
    if (input) input.addEventListener("change", () => {
        const bytes = Array.from(input.files).reduce((sum, file) => sum + file.size, 0);
        input.setCustomValidity(input.files.length > 3 || bytes > 8388608 ?
            "Bitte maximal drei Dateien mit zusammen höchstens 8 MB auswählen." : "");
        input.reportValidity();
    });
})();

(() => {
    const group = document.getElementById("nt-recipients");
    if (!group) return;
    const search = group.querySelector("input[type=text]");
    const status = group.querySelector("p[aria-live]");
    const labels = [...group.querySelectorAll("label")];
    function refreshMembers() {
        const term = search.value.trim().toLocaleLowerCase("de");
        let matches = 0;
        const names = [];
        for (const label of labels) {
            const name = label.textContent.trim();
            label.hidden = !name.toLocaleLowerCase("de").includes(term);
            if (!label.hidden) matches++;
            if (label.querySelector("input").checked) names.push(name);
        }
        status.textContent = (term && !matches ? "Keine Treffer. " : "") +
            (names.length ? names.length + " ausgewählt · " + names.join(", ") : "Niemand ausgewählt");
    }
    search.hidden = labels.length < 5;
    status.hidden = !labels.length;
    search.addEventListener("input", refreshMembers);
    group.addEventListener("change", refreshMembers);
    refreshMembers();
})();
