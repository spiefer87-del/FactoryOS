// Scoped request helper: protect marker edits and show server errors.
async function qmFetch(url, options = {}) {
    const root = document.querySelector(".qm-plan");
    const headers = new Headers(options.headers || {});
    if (root) {
        const lease = document.querySelector("script[data-nonce][data-project]")?.dataset.nonce;
        if (lease && root.dataset.markerBase) headers.set("X-Record-Lease", lease);
        headers.set("X-Access-CSRF", root.dataset.csrf);
        headers.set("X-QM-Revision", root.dataset.revision);
    }
    const response = await fetch(url, {...options, headers});
    if (!response.ok) {
        let message = response.status === 409 ? "Der Prüfplan wurde geändert oder ist gesperrt. Bitte neu laden." : "Speichern fehlgeschlagen. Bitte Angaben und Berechtigung prüfen (Fehler " + response.status + ").";
        if (root?.dataset.markerBase) {
            if (response.status === 409) message = "Der Maßbericht wurde zwischenzeitlich geändert. Bitte neu laden.";
            if (response.status === 400 && response.headers.get("Content-Type")?.includes("application/json")) {
                const details = await response.json();
                if (details.error) message = details.error;
            }
        }
        if (response.status === 422 && response.headers.get("Content-Type")?.includes("application/json")) {
            message = (await response.json()).error || message;
        }
        alert(message);
        throw new Error(message);
    }
    const revision = response.headers.get("X-QM-Revision");
    if (revision && root) {
        root.dataset.revision = revision;
        root.querySelectorAll('input[name="revision_token"]').forEach(input => input.value = revision);
    }
    return response;
}

let isDragging = false
let hasMoved = false
let pressTimer = null
let longPressTriggered = false

document.addEventListener("DOMContentLoaded", function(){
    // Keep the original text input as the only submitted value and as a no-JS fallback.
    const units = [
        ["mm", "Millimeter"], ["µm", "Mikrometer"], ["cm", "Zentimeter"],
        ["m", "Meter"], ["in", "Zoll"], ["mil", "Tausendstel Zoll"],
        ["ft", "Fuß"], ["°", "Grad"], ["mm²", "Quadratmillimeter"],
        ["mm³", "Kubikmillimeter"], ["%", "Prozent"]
    ];

    function addUnitMenu(container) {
        const input = container.querySelector("input[data-qm-unit]");
        if (!input) return;
        const menu = document.createElement("select");
        menu.id = input.id + "-menu";
        input.labels[0].htmlFor = menu.id;
        input.setAttribute("aria-label", "Eigene Einheit");
        input.placeholder = "Eigene Einheit eingeben";
        for (const [symbol, label] of units) {
            menu.add(new Option(symbol + " · " + label, symbol));
        }
        menu.add(new Option("Eigene Einheit …", ""));
        input.before(menu);
        let custom = "";
        function render() {
            input.type = menu.value ? "hidden" : "text";
            input.required = !menu.value;
            input.value = menu.value || custom;
        }
        function restore() {
            menu.value = units.some(([symbol]) => symbol === input.value) ? input.value : "";
            custom = menu.value ? "" : input.value;
            render();
        }
        menu.addEventListener("change", () => {
            if (input.type === "text") custom = input.value;
            render();
            if (!menu.value) input.focus({preventScroll: true});
        });
        input.form.addEventListener("reset", () => {
            input.type = "text";
            input.value = initial;
            restore();
        });
        const initial = input.value;
        restore();
    }
    document.querySelectorAll(".qm-plan input[data-qm-unit]").forEach(input => addUnitMenu(input.parentElement));

    const markerBase = document.querySelector(".qm-plan")?.dataset.markerBase;
    const placement = markerBase && document.getElementById("report-placement");
    const markerUrl = operation => `${markerBase || "/quality/inspection-plans"}/${operation}`;
    const zoomKey = index => markerBase ? `qm_zoom_state_${markerBase}_${index}` : `qm_zoom_state_${index}`;

    const autoOpenKey = markerBase ? "qm_report_auto_open_modal" : "qm_auto_open_modal";

    // ======================================
    // BROWSER SCROLL RESTORE DEAKTIVIEREN
    // ======================================

    if ("scrollRestoration" in history) {
        history.scrollRestoration = "manual"
    }

    // ======================================
    // AUTO MODAL STATUS LADEN
    // ======================================

    const autoBoxes = document.querySelectorAll("#autoOpenModal, [data-auto-marker]");
    autoBoxes.forEach(box => {
        try { box.checked = localStorage.getItem(autoOpenKey) !== "false"; } catch {}
        box.addEventListener("change", () => {
            autoBoxes.forEach(other => other.checked = box.checked);
            try { localStorage.setItem(autoOpenKey, box.checked); } catch {}
        });
    });

    let activeMarker = null
    let offsetX = 0
    let offsetY = 0

    // ======================================
    // ZOOM STATE HELPER
    // ======================================

    function saveZoomState(
        storageKey,
        area,
        zoom,
        extra = {}
    ){

        const existing =
            JSON.parse(
                localStorage.getItem(storageKey)
                || "{}"
            )

        localStorage.setItem(
            storageKey,
            JSON.stringify({

                ...existing,

                zoom: zoom,

                scrollLeft: area.scrollLeft,

                scrollTop: area.scrollTop,

                ...extra
            })
        )
    }

    /* ================= IMAGE DRAG DISABLE ================= */

    document.querySelectorAll(".drawing-img").forEach(img => {

        img.addEventListener("dragstart", e => e.preventDefault())

    })

    /* ================= HELPER ================= */
    function refreshMarkerNumbers(){

        // ======================================
        // MARKER
        // ======================================
    
        document.querySelectorAll('.qm-dimension-legacy').forEach(section => {
            section.querySelectorAll('.characteristic-row').forEach((row,index) => {
                row.querySelector('.char-number').textContent=index+1;
                const marker=section.querySelector(`.marker[data-id="${row.dataset.id}"] .marker-number`);
                if(marker) marker.textContent=index+1;
                const option = placement?.querySelector(`option[value="${row.dataset.id}"]`);
                if (option) option.textContent = `Nr. ${index + 1}` + (option.dataset.name ? " · " + option.dataset.name : "");
                const editor = document.getElementById(`measurement-${row.dataset.id}`)?.closest("details");
                if(editor) editor.querySelector("summary").textContent = `Prüfmaß ${index + 1} bearbeiten`;
            });
        });
    
        // ======================================
        // TABELLE
        // ======================================
    
    }

    function appendMarker(wrapper, data){
        const stage = wrapper.querySelector(".drawing-stage");

        const marker = document.createElement("div");
        marker.className = "marker";
        marker.dataset.id = data.id;
        marker.dataset.status = "draft";
        marker.dataset.rotation = "0";
        marker.style.left = data.pos_x + "px";
        marker.style.top = data.pos_y + "px";
        marker.style.transform = "translate(-50%, -50%) rotate(0deg)";
        marker.innerHTML = '<div class="marker-circle"><span class="marker-number"></span></div><div class="marker-arrow"></div>';
        marker.querySelector(".marker-number").textContent = data.number;
        stage.appendChild(marker);
        initializeMarker(marker);
    }

    function showSavedMarker(wrapper, data){
        const section = wrapper.closest(".qm-module");
        const area = wrapper.closest(".qm-drawing-area");
        const drawingTop = area.getBoundingClientRect().top;
        appendMarker(wrapper, data);

        const row = section.querySelector(".qm-dimension-legacy tbody").insertRow();
        row.className = "characteristic-row";
        row.dataset.id = data.id;
        row.insertCell().className = "char-number";
        row.cells[0].textContent = data.number;
        for (const value of [data.name, data.target_value, data.tolerance_minus, data.tolerance_plus, data.unit]) {
            row.insertCell().textContent = value ?? "";
        }
        if (markerBase) {
            row.insertCell().textContent = "–";
            row.insertCell().textContent = "Offen";
        } else {
            row.insertCell().textContent = data.instrument || "–";
        }
        const addForm = section.querySelector("[data-qm-add-measurement]");
        addForm.insertAdjacentHTML("beforebegin", data.measurement_editor);
        addUnitMenu(addForm.previousElementSibling);

        const readiness = document.querySelector("[data-qm-readiness]");
        if (readiness) {
            readiness.querySelector("summary").textContent = `Noch ${data.readiness.length} Hinweise vor der Prüfung/Freigabe`;
            const messages = data.readiness.map(message => {
                const item = document.createElement("li");
                item.textContent = message;
                return item;
            });
            readiness.querySelector("ul").replaceChildren(...messages);
            readiness.hidden = messages.length === 0;
        }

        const history = document.querySelector("[data-qm-history]");
        if (history) {
            const fragment = document.createElement("template");
            fragment.innerHTML = data.history;
            history.querySelector("ol").replaceWith(fragment.content.querySelector("ol"));
        }

        // If the readiness box above changes height, keep the drawing in view.
        const shift = area.getBoundingClientRect().top - drawingTop;
        if (shift) window.scrollBy({top: shift, behavior: "instant"});
    }

    function getPixelCoordinates(wrapper, clientX, clientY){

        const img = wrapper.querySelector(".drawing-img")
        const rect = img.getBoundingClientRect()

        const scaleX = img.naturalWidth / rect.width
        const scaleY = img.naturalHeight / rect.height

        const x = (clientX - rect.left) * scaleX
        const y = (clientY - rect.top) * scaleY

        return { x, y }
    }

    // ======================================
    // MARKER EVENTS
    // ======================================

    function initializeMarker(marker){

        // ======================================
        // EVENT BUBBLING STOPPEN
        // ======================================
    
        marker.addEventListener("click", function(e){
    
            e.stopPropagation()
    
        })
    
        marker.addEventListener("mousedown", function(e){
    
            e.stopPropagation()
    
        })
    
        

        // ======================================
        // DRAG START
        // ======================================

        marker.addEventListener("mousedown", function(e){

            // ======================================
            // LINKSKLICK = DRAG
            // ======================================
        
            if(e.button === 0){
        
                if(marker.dataset.status !== "draft"){
                    return
                }
        
                activeMarker = marker
        
                isDragging = true
                hasMoved = false
        
                const wrapper =
                    marker.closest(".drawing-wrapper")
        
                const img =
                    wrapper.querySelector(".drawing-img")
        
                const rect =
                    img.getBoundingClientRect()
        
                const scaleX =
                    img.naturalWidth / rect.width
        
                const scaleY =
                    img.naturalHeight / rect.height
        
                const markerX =
                    parseFloat(marker.style.left)
        
                const markerY =
                    parseFloat(marker.style.top)
        
                offsetX =
                    (e.clientX - rect.left) * scaleX
                    - markerX
        
                offsetY =
                    (e.clientY - rect.top) * scaleY
                    - markerY
        
                document.body.style.userSelect = "none"
        
                e.stopPropagation()
            }
        
            // ======================================
            // RECHTSKLICK = DELETE TIMER
            // ======================================
        
            if(e.button === 2){
        
                if(marker.dataset.status !== "draft"){
                    return
                }
        
                e.preventDefault()
        
                longPressTriggered = false
        
                pressTimer = setTimeout(() => {
        
                    longPressTriggered = true
        
                    if(!confirm(
                        "Marker und Merkmal löschen?"
                    )) return
        
                    qmFetch(
                        markerUrl("delete_characteristic_marker"),
                        {
                            method:"POST",
                            headers:{
                                "Content-Type":"application/json"
                            },
                            body:JSON.stringify({
                                id: marker.dataset.id
                            })
                        }
                    )
                    .then(() => {

                        // ======================================
                        // TABELLENZEILE ENTFERNEN
                        // ======================================
                    
                        const row = document.querySelector(
                            `.characteristic-row[data-id="${marker.dataset.id}"]`
                        )
                    
                        if(row){
                            row.remove()
                        }
                    
                        // ======================================
                        // MARKER ENTFERNEN
                        // ======================================
                    
                        marker.remove()
                        document.getElementById(`measurement-${marker.dataset.id}`)?.closest("details").remove()
                    
                        // ======================================
                        // NUMMERN AKTUALISIEREN
                        // ======================================
                    
                        refreshMarkerNumbers()
                    })
        
                }, 700)
            }
        })

        // ======================================
        // CONTEXT MENU
        // ======================================

        marker.addEventListener("contextmenu", function(e){

            e.preventDefault()

        })

        // ======================================
        // DOUBLE CLICK
        // ======================================

        marker.addEventListener("dblclick", function(e){

            e.stopPropagation()

            const id = marker.dataset.id

            const row = document.querySelector(
                `.characteristic-row[data-id="${id}"]`
            )

            if(row){

                row.scrollIntoView({
                    behavior:"smooth",
                    block:"center"
                })

                row.classList.add("table-warning")

                setTimeout(() => {

                    row.classList.remove("table-warning")

                }, 2000)
            }
        })

       
        
        // ======================================
        // ROTATE
        // ======================================

        marker.addEventListener("mouseup", function(e){

            if(e.button !== 2) return

            clearTimeout(pressTimer)

            if(longPressTriggered) return

            let rotation =
                parseFloat(
                    marker.dataset.rotation || 0
                )

            const previousRotation = rotation
            rotation += 15

            if(rotation >= 360){
                rotation = 0
            }

            marker.dataset.rotation = rotation

            marker.style.setProperty(
                "--rotation",
                rotation + "deg"
            )

            marker.style.transform =
                `translate(-50%, -50%) rotate(${rotation}deg)`

            qmFetch(
                markerUrl("rotate_characteristic_marker"),
                {
                    method:"POST",
                    headers:{
                        "Content-Type":"application/json"
                    },
                    body:JSON.stringify({
                        id: marker.dataset.id,
                        rotation: rotation
                    })
                }
            ).catch(() => {
                if (!markerBase) return;
                marker.dataset.rotation = previousRotation;
                marker.style.setProperty("--rotation", previousRotation + "deg");
                marker.style.transform = `translate(-50%, -50%) rotate(${previousRotation}deg)`;
            })
        })
    }

    /* ================= CLICK ================= */

    document.querySelectorAll(".drawing-wrapper").forEach(wrapper => {

        wrapper.addEventListener("click", function(e){

            if(e.target.closest(".marker")){
                return
            }
        
            if(isDragging) return

            if(hasMoved){
                hasMoved = false
                return
            }

            const img = wrapper.querySelector(".drawing-img")

            if(!img || img.dataset.status !== "draft" || (markerBase && e.target !== img)){
                return
            }

            const coords = getPixelCoordinates(
                wrapper,
                e.clientX,
                e.clientY
            )

            const autoOpen =
                document.querySelector("#autoOpenModal, [data-auto-marker]")

            // ==========================================
            // POPUP MODUS
            // ==========================================
            const area =
                wrapper.closest(".qm-drawing-area")
            
            if(area){
            
                const allAreas =
                    document.querySelectorAll(
                        ".qm-drawing-area"
                    )
            
                const areaIndex =
                    Array.from(allAreas)
                    .indexOf(area)
            
                const storageKey =
                    zoomKey(areaIndex)
            
                const existing =
                    JSON.parse(
                        localStorage.getItem(storageKey)
                        || "{}"
                    )
            
                saveZoomState(
                    storageKey,
                    area,
                    existing.zoom || 1,
                    {
            
                        markerX: coords.x,
                        markerY: coords.y,
            
                        viewportOffsetX:
                            e.clientX
                            - area.getBoundingClientRect().left,
            
                        viewportOffsetY:
                            e.clientY
                            - area.getBoundingClientRect().top
                    }
                )
            }
            
            // Maßberichte: use the existing result, without adding another row or editor.
            if (placement?.disabled) return;
            if (placement?.value) {
                const option = placement.selectedOptions[0];
                placement.disabled = true;
                qmFetch(markerUrl("place_existing_marker"), {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify({id: option.value, x: coords.x, y: coords.y})
                })
                .then(response => response.json())
                .then(data => {
                    appendMarker(wrapper, data);
                    placement.value = "";
                    option.remove();
                    const status = placement.closest("[data-placement-box]").querySelector("[role=status]");
                    status.textContent = `Stempel Nr. ${data.number} gesetzt. ` + (placement.options.length > 1
                        ? "Für den nächsten Stempel bitte ein Prüfmaß auswählen."
                        : "Alle Prüfmaße sind zugeordnet.");
                })
                .catch(error => console.error(error))
                .finally(() => { placement.disabled = false; });
                return;
            }

            if(autoOpen && autoOpen.checked){

                characteristicForm.reset();
                document.getElementById("posX").value =
                    coords.x

                document.getElementById("posY").value =
                    coords.y

                document.getElementById("sectionID").value =
                    img.dataset.section

                const modal = document.getElementById("characteristicModal");
                modal.style.display = "flex";
                modal.scrollTop = 0;
            }

            // ==========================================
            // QUICK MARKER MODE
            // ==========================================

            else{

                qmFetch(markerUrl("add_point"),{
                    method:"POST",
                    headers:{
                        "Content-Type":"application/json"
                    },
                    body:JSON.stringify({
                        section_id: img.dataset.section,
                        pos_x: coords.x,
                        pos_y: coords.y
                    })
                })
                .then(response => response.json())
                .then(data => showSavedMarker(wrapper, data))
                .catch(error => console.error(error))
            }
        })
    })

    /* ================= DRAG MOVE ================= */

    document.addEventListener("mousemove", function(e){
    
        if(!activeMarker) return
    
        hasMoved = true
    
        const wrapper =
            activeMarker.closest(".drawing-wrapper")
    
        const img =
            wrapper.querySelector(".drawing-img")
    
        const rect =
            img.getBoundingClientRect()
    
        const scaleX =
            img.naturalWidth / rect.width
    
        const scaleY =
            img.naturalHeight / rect.height
    
        let x =
            (e.clientX - rect.left) * scaleX
            - offsetX
    
        let y =
            (e.clientY - rect.top) * scaleY
            - offsetY
    
        x = Math.max(
            0,
            Math.min(img.naturalWidth, x)
        )
    
        y = Math.max(
            0,
            Math.min(img.naturalHeight, y)
        )
    
        activeMarker.style.left = x + "px"
        activeMarker.style.top = y + "px"
    })
    
    /* ================= DRAG END ================= */

    document.addEventListener("mouseup", function(){

        if(!activeMarker) return

        const x =
            parseFloat(activeMarker.style.left)

        const y =
            parseFloat(activeMarker.style.top)

        const movedMarker = activeMarker
        qmFetch(
            markerUrl("update_characteristic_position"),
            {
                method:"POST",
                headers:{
                    "Content-Type":"application/json"
                },
                body:JSON.stringify({
                    id: activeMarker.dataset.id,
                    x: x,
                    y: y
                })
            }
        ).catch(() => {
            if (markerBase) window.location.reload();
        })

        activeMarker = null

        document.body.style.userSelect = ""

        setTimeout(() => {

            isDragging = false
            hasMoved = false

        }, 50)
    })

    // ======================================
    // BESTEHENDE MARKER INITIALISIEREN
    // ======================================

    document.querySelectorAll(".marker").forEach(marker => {

        initializeMarker(marker)

    })

    /* ================= ZOOM ================= */

    document.querySelectorAll(".qm-drawing-area")
    .forEach((area, index) => {

        const stage =
            area.querySelector(".drawing-stage")

        if(!stage) return

        const storageKey = zoomKey(index)

        let zoom = 1

        const savedState =
            localStorage.getItem(storageKey)

        if(savedState){

            try{

                const parsed =
                    JSON.parse(savedState)

                zoom = parsed.zoom || 1

                stage.style.transform =
                    `scale(${zoom})`

                const img =
                    stage.querySelector(".drawing-img")

                function restoreScroll(){

                    setTimeout(() => {

                        const maxLeft =
                            area.scrollWidth
                            - area.clientWidth

                        const maxTop =
                            area.scrollHeight
                            - area.clientHeight

                        const markerScreenX =
                            (parsed.markerX || 0)
                            * zoom

                        const markerScreenY =
                            (parsed.markerY || 0)
                            * zoom

                        const viewportOffsetX =
                            parsed.viewportOffsetX || 0

                        const viewportOffsetY =
                            parsed.viewportOffsetY || 0

                        let targetLeft =
                            markerScreenX
                            - viewportOffsetX

                        let targetTop =
                            markerScreenY
                            - viewportOffsetY

                        targetLeft = Math.max(
                            0,
                            Math.min(targetLeft, maxLeft)
                        )

                        targetTop = Math.max(
                            0,
                            Math.min(targetTop, maxTop)
                        )

                        area.scrollLeft = targetLeft
                        area.scrollTop = targetTop

                    }, 120)
                }

                if(img.complete){

                    restoreScroll()

                }else{

                    img.onload = restoreScroll
                }

            }catch(err){

                console.log(err)
            }
        }

        function applyZoom(){

            stage.style.transform =
                `scale(${zoom})`

            saveZoomState(
                storageKey,
                area,
                zoom
            )
        }

        const section =
            area.closest(".qm-section")

        const zoomInBtn =
            section.querySelector(".zoom-in")

        const zoomOutBtn =
            section.querySelector(".zoom-out")

        const resetBtn =
            section.querySelector(".zoom-reset")

        zoomInBtn?.addEventListener("click", () => {

            zoom += 0.2

            if(zoom > 4){
                zoom = 4
            }

            applyZoom()
        })

        zoomOutBtn?.addEventListener("click", () => {

            zoom -= 0.2

            if(zoom < 0.4){
                zoom = 0.4
            }

            applyZoom()
        })

        resetBtn?.addEventListener("click", () => {

            zoom = 1

            stage.style.transform =
                `scale(${zoom})`

            area.scrollLeft = 0
            area.scrollTop = 0

            saveZoomState(
                storageKey,
                area,
                zoom
            )
        })

        area.addEventListener("scroll", () => {

            saveZoomState(
                storageKey,
                area,
                zoom
            )
        })
    })
    /* ================= MODAL AJAX SUBMIT ================= */
    
    const characteristicForm =
        document.getElementById("characteristicForm")
    
    if(characteristicForm){
    
        characteristicForm.addEventListener(
            "submit",
            function(e){
    
                e.preventDefault()
    
                const payload = {

                    name:
                        characteristicForm.querySelector(
                            '[name="name"]'
                        ).value,
                
                    target_value:
                        characteristicForm.querySelector(
                            '[name="target_value"]'
                        ).value,
                
                    tolerance_minus:
                        characteristicForm.querySelector(
                            '[name="tolerance_minus"]'
                        ).value,
                
                    tolerance_plus:
                        characteristicForm.querySelector(
                            '[name="tolerance_plus"]'
                        ).value,
                
                    unit:
                        characteristicForm.querySelector(
                            '[name="unit"]'
                        ).value,
                
                    pos_x:
                        characteristicForm.querySelector(
                            '[name="pos_x"]'
                        ).value,
                
                    pos_y:
                        characteristicForm.querySelector(
                            '[name="pos_y"]'
                        ).value,
                
                    section_id:
                        characteristicForm.querySelector(
                            '[name="section_id"]'
                        ).value
                }
                
                if (!markerBase) payload.gauge_id = characteristicForm.elements.namedItem("gauge_id")?.value || "";
                qmFetch(characteristicForm.action, {
                
                    method:"POST",
                
                    headers:{
                        "Content-Type":"application/json"
                    },
                
                    body: JSON.stringify(payload)
                })
                .then(response => response.json())
                .then(data => {
                    const drawing = document.querySelector(`.drawing-img[data-section="${data.section_id}"]`);
                    showSavedMarker(drawing.closest(".drawing-wrapper"), data);
                    document.getElementById("characteristicModal").style.display = "none";
                })
                .catch(error => console.error(error))
            }
        )
    }
    
})
