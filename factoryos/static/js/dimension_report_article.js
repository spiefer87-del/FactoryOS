(() => {
    const article = document.getElementById("report-article");
    const tool = document.getElementById("report-tool");
    const hint = document.getElementById("report-tool-hint");
    if (!article || !tool || !hint) return;

    const articleTools = new Map(Array.from(article.options, option => [
        option.value, new Set((option.dataset.tools || "").split(",").filter(Boolean)),
    ]));
    const empty = tool.options[0];
    const options = Array.from(tool.options).slice(1);

    function showSuggestions(selectedTool) {
        const suggestedIds = articleTools.get(article.value);
        const suggested = document.createElement("optgroup");
        suggested.label = "Zum Artikel zugeordnet";
        const others = document.createElement("optgroup");
        others.label = "Weitere Werkzeuge";
        for (const option of options) {
            (suggestedIds?.has(option.value) ? suggested : others).append(option);
        }
        tool.replaceChildren(empty);
        if (suggested.children.length) tool.append(suggested);
        if (others.children.length) tool.append(others);
        tool.value = selectedTool;
        hint.textContent = suggested.children.length
            ? "Zugeordnete Werkzeuge stehen oben in der Liste."
            : article.value
                ? "Diesem Artikel ist im Stamm kein Werkzeug zugeordnet."
                : "Zugeordnete Werkzeuge werden nach Artikelauswahl vorgeschlagen.";
    }

    showSuggestions(tool.value);
    article.addEventListener("change", () => showSuggestions(""));
    if (typeof TomSelect !== "undefined") {
        new TomSelect(article, {create: false, maxItems: 1});
    }
})();
