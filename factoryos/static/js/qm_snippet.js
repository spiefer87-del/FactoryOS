(() => {
    const clone = obj => JSON.parse(JSON.stringify(obj));
    const blank = () => ({crop:[0,0,1,1],items:[]});
    const clamp = x => Math.max(0, Math.min(1,x));
    const distance = (a,b) => Math.hypot(a[0]-b[0], a[1]-b[1]);

    document.querySelectorAll('.qs-cut').forEach(root => {
        const get = name => root.querySelector('[data-'+name+']');
        const image = root.querySelector('img');
        const preview = root.querySelector('.cut-view');
        const dialog = root.querySelector('.cut-editor');
        const board = root.querySelector('.cut-board');
        const fieldDialog = root.querySelector('.cut-fields');
        const numbers = new Map([...root.querySelectorAll('[data-point]')].map(e=>[Number(e.dataset.point), Number(e.dataset.number)]));
        const initial = JSON.parse(root.dataset.state) || blank();
        let state = clone(initial), tool = 'select', chosen = -1, history = [], drag = null, pending = null, busy = false;

        // Shared original-image geometry for the full-image editor and cropped preview.
        function draw(canvas, data, full=false) {
            if (!image.naturalWidth) return;
            const crop = full ? [0,0,1,1] : data.crop;
            const w = image.naturalWidth, h = image.naturalHeight;
            const sw = w*(crop[2]-crop[0]), sh = h*(crop[3]-crop[1]);
            const ratio = Math.min(1500/sw, 1200/sh);
            canvas.width = Math.max(1,Math.round(sw*ratio));
            canvas.height = Math.max(1,Math.round(sh*ratio));
            const ctx = canvas.getContext('2d');
            ctx.fillStyle = '#fff';
            ctx.fillRect(0,0,canvas.width,canvas.height);
            ctx.drawImage(image,w*crop[0],h*crop[1],sw,sh,0,0,canvas.width,canvas.height);
            const px = (x,y) => [(x-crop[0])*w*ratio,(y-crop[1])*h*ratio];
            const radius = Math.max(9, Math.max(canvas.width,canvas.height)*.019);
            let nextNumber = Math.max(0,...numbers.values());
            data.items.forEach((shape,i)=>{
                const [x,y]=px(...shape.p.slice(0,2)), [u,v]=px(...shape.p.slice(2));
                ctx.save();
                ctx.strokeStyle = ctx.fillStyle = shape.color;
                ctx.lineWidth = Math.max(2,radius*.16);
                ctx.lineCap = 'round';
                if(shape.kind==='circle'){
                    ctx.beginPath();
                    ctx.ellipse((x+u)/2,(y+v)/2,Math.abs(x-u)/2,Math.abs(y-v)/2,0,0,2*Math.PI);
                    ctx.stroke();
                } else if(shape.kind==='arrow'){
                    const a=Math.atan2(v-y,u-x);
                    ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();
                    ctx.beginPath();ctx.moveTo(u,v);
                    ctx.lineTo(u-radius*Math.cos(a-.43),v-radius*Math.sin(a-.43));
                    ctx.lineTo(u-radius*Math.cos(a+.43),v-radius*Math.sin(a+.43));ctx.closePath();ctx.fill();
                } else {
                    const number=shape.id==='new'?++nextNumber:numbers.get(shape.id);
                    if(number===undefined){ctx.restore();return;}
                    ctx.save();ctx.translate(x,y);ctx.rotate(shape.angle*Math.PI/180);
                    ctx.beginPath();ctx.moveTo(radius*2,0);ctx.lineTo(radius*.55,-radius*.72);ctx.lineTo(radius*.55,radius*.72);ctx.closePath();ctx.fill();
                    ctx.restore();
                    ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);
                    ctx.save();ctx.fillStyle='#fff';ctx.fill();ctx.restore();ctx.stroke();
                    ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold '+Math.round(radius)+'px sans-serif';ctx.fillText(String(number),x,y);
                }
                if(full && i===chosen){
                    ctx.strokeStyle='#1683e6';ctx.setLineDash([6,5]);
                    const r=shape.kind==='marker'?radius*2.3:8;
                    ctx.strokeRect(Math.min(x,u)-r,Math.min(y,v)-r,Math.abs(x-u)+2*r,Math.abs(y-v)+2*r);
                }
                ctx.restore();
            });
            if(full){
                const [x,y]=px(...data.crop.slice(0,2)), [u,v]=px(...data.crop.slice(2));
                ctx.fillStyle='#10182855';
                ctx.fillRect(0,0,canvas.width,y);ctx.fillRect(0,v,canvas.width,canvas.height-v);
                ctx.fillRect(0,y,x,v-y);ctx.fillRect(u,y,canvas.width-u,v-y);
                ctx.strokeStyle='#2563eb';ctx.setLineDash([8,5]);ctx.strokeRect(x,y,u-x,v-y);ctx.setLineDash([]);
            }
        }
        function ready(){
            draw(preview,initial);
            if(initial.items.length || initial.crop.some((v,i)=>v!==blank().crop[i])){
                preview.hidden=false;image.hidden=true;
            }
            if(dialog) get('edit').disabled=false;
        }
        if(image.complete && image.naturalWidth) ready();
        else image.addEventListener('load',ready,{once:true});
        if(!dialog) return;
        const table=root.closest('.qm-section').querySelector('.qm-table-scroll tbody');
        if(table) new MutationObserver(()=>{
            numbers.clear();
            get('target').replaceChildren(new Option('Neues Prüfmaß','new'));
            table.querySelectorAll('.characteristic-row').forEach(row=>{
                const id=Number(row.dataset.id), number=Number(row.querySelector('.char-number').textContent);
                numbers.set(id,number);
                get('target').add(new Option('Nr. '+number+' · '+(row.cells[1]?.textContent||''),id));
            });
            initial.items=initial.items.filter(item=>item.kind!=='marker'||numbers.has(item.id));
            ready();
        }).observe(table,{childList:true,subtree:true,characterData:true});

        function redraw(){
            draw(board,state,true);
            get('remove').disabled=chosen<0;
            get('rotate').disabled=chosen<0 || state.items[chosen]?.kind!=='marker';
            get('undo').disabled=!history.length;
        }
        function remember(){
            history.push(clone(state));if(history.length>60) history.shift();
        }
        function switchTool(value){
            tool=value;chosen=-1;
            dialog.querySelectorAll('[data-tool]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tool===tool)));
            get('target').hidden=tool!=='marker';
            get('help').textContent=({select:'Markierung anklicken und ziehen.',marker:'Prüfmaß auswählen und Position antippen.',circle:'Oval mit gedrückter Maustaste oder Finger aufziehen.',arrow:'Vom Pfeilanfang zur Spitze ziehen.',crop:'Neuen Ausschnitt auf dem Original aufziehen.'})[tool];
            redraw();
        }
        get('edit').onclick=()=>{
            state=clone(initial);history=[];chosen=-1;pending=null;
            get('desc').value=root.querySelector('p').textContent;
            dialog.showModal();switchTool('select');
        };
        get('close').onclick=()=>{if(!busy)dialog.close();};
        dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
        dialog.querySelectorAll('[data-tool]').forEach(b=>b.onclick=()=>switchTool(b.dataset.tool));
        get('undo').onclick=()=>{if(history.length){state=history.pop();chosen=-1;redraw();}};
        get('reset').onclick=()=>{remember();state.crop=blank().crop;redraw();};
        get('rotate').onclick=()=>{if(state.items[chosen]?.kind==='marker'){remember();state.items[chosen].angle=(state.items[chosen].angle+45)%360;redraw();}};
        get('remove').onclick=()=>{if(chosen>=0){remember();state.items.splice(chosen,1);chosen=-1;redraw();}};
        get('color').onchange=()=>{if(chosen>=0){remember();state.items[chosen].color=get('color').value;redraw();}};
        const historyReplace=()=>window.history.replaceState(null,'','#'+root.id);
        const position=e=>{const b=board.getBoundingClientRect();return [clamp((e.clientX-b.left)/b.width),clamp((e.clientY-b.top)/b.height)];};
        function hit(p){
            const r=board.getBoundingClientRect(), x=p[0]*r.width,y=p[1]*r.height;
            return state.items.findLastIndex(s=>{
                const [a,b,c,d]=s.p, X=a*r.width,Y=b*r.height,U=c*r.width,V=d*r.height;
                if(s.kind==='marker')return Math.hypot(X-x,Y-y)<25;
                if(s.kind==='arrow'){
                    const dx=U-X,dy=V-Y,t=clamp(((x-X)*dx+(y-Y)*dy)/(dx*dx+dy*dy||1));
                    return Math.hypot(x-X-dx*t,y-Y-dy*t)<14;
                }
                return x>=Math.min(X,U)-8&&x<=Math.max(X,U)+8&&y>=Math.min(Y,V)-8&&y<=Math.max(Y,V)+8;
            });
        }
        function addMarker(p){
            if(state.items.length>=150)return alert('Maximal 150 Markierungen je Ausschnitt.');
            let s={kind:'marker',color:get('color').value,p:[...p,...p],angle:0,id:get('target').value==='new'?'new':Number(get('target').value)};
            const auto=root.closest('.qm-section').querySelector('[data-auto-marker]');
            if(s.id==='new'&&auto?.checked){
                pending=s;fieldDialog.querySelector('form').reset();fieldDialog.returnValue='';fieldDialog.showModal();
            }else{remember();state.items.push(s);chosen=state.items.length-1;redraw();}
        }
        fieldDialog.addEventListener('close',()=>{
            if(fieldDialog.returnValue==='ok'&&pending){
                pending.fields=Object.fromEntries(new FormData(fieldDialog.querySelector('form')));
                remember();state.items.push(pending);chosen=state.items.length-1;redraw();
            }
            pending=null;
        });
        board.addEventListener('pointerdown',e=>{
            if(busy||drag||e.button!==0)return;
            e.preventDefault();
            const p=position(e);
            if(tool==='marker'){addMarker(p);return;}
            if(tool==='select'){
                chosen=hit(p);redraw();
                if(chosen<0)return;
                remember();drag={start:p,original:[...state.items[chosen].p],id:e.pointerId};
            }else{
                if(tool!=='crop'&&state.items.length>=150)return alert('Maximal 150 Markierungen je Ausschnitt.');
                remember();drag={start:p,id:e.pointerId};
                if(tool!=='crop'){state.items.push({kind:tool,color:get('color').value,p:[...p,...p]});chosen=state.items.length-1;}
            }
            board.setPointerCapture(e.pointerId);
        });
        board.addEventListener('pointermove',e=>{
            if(!drag||drag.id!==e.pointerId)return;
            const p=position(e),[a,b]=drag.start;
            if(tool==='crop')state.crop=[Math.min(a,p[0]),Math.min(b,p[1]),Math.max(a,p[0]),Math.max(b,p[1])];
            else if(tool==='select'){
                const [x,y,u,v]=drag.original;
                const dx=Math.max(-Math.min(x,u),Math.min(1-Math.max(x,u),p[0]-a));
                const dy=Math.max(-Math.min(y,v),Math.min(1-Math.max(y,v),p[1]-b));
                state.items[chosen].p=[x+dx,y+dy,u+dx,v+dy];
            }else state.items[chosen].p=[a,b,...p];
            redraw();
        });
        function finish(e,cancel=false){
            if(!drag||e.pointerId!==drag.id)return;
            if(cancel || (tool==='crop'&&(state.crop[2]-state.crop[0]<.02||state.crop[3]-state.crop[1]<.02)) ||
               (tool!=='select'&&tool!=='crop'&&distance(drag.start,position(e))<.007)){
                state=history.pop();chosen=-1;
            }else if(tool==='crop'&&distance(drag.start,position(e))<.007){state=history.pop();chosen=-1;}
            drag=null;redraw();
        }
        board.addEventListener('pointerup',e=>finish(e));
        board.addEventListener('pointercancel',e=>finish(e,true));
        get('save').onclick=async()=>{
            if(busy||drag)return;
            busy=true;get('save').disabled=true;
            try {
                await qmFetch(root.dataset.url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...state,description:get('desc').value})});
                // Reload the measurement table and revision token together, preserving the section.
                dialog.close();
                historyReplace();
                location.reload();
            }catch(err){
                get('help').textContent='Speichern fehlgeschlagen. Eingaben bleiben im Editor erhalten.';
            }finally{busy=false;get('save').disabled=false;}
        };
    });
})();
