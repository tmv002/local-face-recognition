// Local-only diagnostic selection. No upload, persistence or detection.
class LfrPreview extends HTMLElement {
  set hass(value) { this.lang = value.language; }
  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({mode:"open"});
    const ru = (this.lang || navigator.language).startsWith("ru");
    const t = (en,rus) => ru ? rus : en;
    root.innerHTML = `
      <style>
        :host{display:block;height:100%;overflow:auto;color:var(--primary-text-color,#123)}
        main{max-width:820px;margin:auto;padding:24px;font:16px/1.5 system-ui}
        h1{font-size:26px;margin:.4em 0} small{letter-spacing:.13em;color:var(--primary-color,#047)}
        button,label{display:inline-block;padding:12px 17px;margin:5px 5px 5px 0;border-radius:12px;
          border:1px solid var(--divider-color,#aaa);cursor:pointer;color:inherit;background:transparent;font:inherit}
        label,button[aria-pressed=true]{background:#075c68;color:white}
        canvas{display:block;max-width:100%;max-height:52vh;margin:16px auto;border-radius:10px;touch-action:none}
        canvas[hidden]{display:none}output{display:block;margin:12px 0}input{max-width:100%}
      </style>
      <main><small>LOCAL FACE RECOGNITION · 0.1</small>
      <h1>${t("Frame preview","Предпросмотр кадра")}</h1>
      <p>${t("Choose a test image. Drag around a face or another region, then select a crop below. Selection is manual. Images stay in this browser.","Выберите тестовый снимок. Обведите лицо или другую область и выберите фрагмент ниже. Выделение ручное. Снимки остаются в браузере.")}</p>
      <label>${t("Choose image","Выбрать снимок")}<input hidden type=file accept="image/jpeg,image/png"></label>
      <button id="clear">${t("Clear","Очистить")}</button>
      <output aria-live="polite">JPEG / PNG · 8 MiB · 12 MP</output>
      <canvas hidden id="source"></canvas><div></div><canvas hidden id="crop"></canvas></main>`;
    const find = s => root.querySelector(s);
    const src=find("#source"), dst=find("#crop"), input=find("input"), out=find("output");
    let image, start, selected, regions=[], generation=0;
    const clear=()=>{
      generation++;
      image?.close();
      image=start=selected=null;
      regions=[];
      find("div").replaceChildren();
      input.value="";
      for (const c of [src,dst]) { c.width=c.height=1; c.hidden=true; }
      out.textContent="JPEG / PNG · 8 MiB · 12 MP";
    };
    this.reset=clear;
    find("#clear").onclick=clear;
    function draw(box) {
      const ctx=src.getContext("2d");
      ctx.drawImage(image,0,0,src.width,src.height);
      ctx.strokeStyle="#00ffce"; ctx.lineWidth=3;
      if(box) ctx.strokeRect(box.x*src.width/image.width,box.y*src.height/image.height,
        box.w*src.width/image.width,box.h*src.height/image.height);
    }
    function show(i) {
      const b=selected=regions[i];
      draw(b);
      const scale=Math.min(1,960/b.w,650/b.h);
      dst.width=Math.max(1,Math.round(b.w*scale));
      dst.height=Math.max(1,Math.round(b.h*scale));
      dst.getContext("2d").drawImage(image,b.x,b.y,b.w,b.h,0,0,dst.width,dst.height);
      dst.hidden=false;
      out.textContent=`(${b.x}, ${b.y}) – (${b.x+b.w}, ${b.y+b.h}) · ${b.w} × ${b.h} → ${dst.width} × ${dst.height} · ${Math.round(scale*100)}%`;
      [...find("div").children].forEach((el,n)=>el.setAttribute("aria-pressed",String(i===n)));
    }
    function add(b){
      if(regions.length>=12){out.textContent=t("Clear to start again","Очистите для нового выбора");return;}
      const i=regions.push(b)-1;
      const button=document.createElement("button");
      button.textContent=i?t("Crop ","Область ")+i:t("Full frame","Весь кадр");
      button.onclick=()=>show(i);
      find("div").append(button); show(i);
    }
    input.onchange=async()=>{
      const f=input.files[0];
      clear();
      if(!f)return;
      const id=generation;
      try {
        if(f.size>8388608 || !["image/png","image/jpeg"].includes(f.type))throw Error();
        const bitmap=await createImageBitmap(f,{imageOrientation:"from-image"});
        if(id!==generation){bitmap.close();return;}
        if(bitmap.width*bitmap.height>12000000){bitmap.close();throw Error();}
        image=bitmap;
        src.width=Math.min(1200,image.width);
        src.height=Math.max(1,Math.round(src.width*image.height/image.width));
        src.hidden=false;
        add({x:0,y:0,w:image.width,h:image.height});
      } catch {if(id===generation)out.textContent=t("Invalid or oversized image","Ошибка формата или размера");}
    };
    const point=e=>{
      const r=src.getBoundingClientRect();
      return [Math.round(Math.min(1,Math.max(0,(e.clientX-r.left)/r.width))*image.width),
              Math.round(Math.min(1,Math.max(0,(e.clientY-r.top)/r.height))*image.height)];
    };
    function box(e){
      const [x,y]=point(e), [a,b]=start;
      return {x:Math.min(x,a),y:Math.min(y,b),w:Math.abs(x-a),h:Math.abs(y-b)};
    }
    src.onpointerdown=e=>{if(e.isPrimary){src.setPointerCapture(e.pointerId);start=point(e);}};
    src.onpointermove=e=>{if(start&&e.isPrimary)draw(box(e));};
    src.onpointercancel=()=>{start=null;if(image)draw(selected);};
    src.onpointerup=e=>{
      if(!start||!e.isPrimary)return;
      const b=box(e); start=null;
      if(b.w&&b.h&&regions.length<12)add(b);else draw(selected);
    };
  }
  disconnectedCallback(){this.reset?.();}
}
if(!customElements.get("lfr-preview"))customElements.define("lfr-preview",LfrPreview);
