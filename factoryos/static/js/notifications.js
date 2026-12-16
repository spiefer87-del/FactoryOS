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
