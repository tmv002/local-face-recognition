// Administrator-only local gallery management. Images are uploaded for embedding
// extraction and are not retained or displayed by this panel.
class LfrGallery extends HTMLElement {
  set hass(value) {
    this._hass = value;
    this._lang = value && value.language ? value.language : navigator.language;
    if (this.isConnected && !this._loaded) {
      this._loaded = true;
      this.load();
    }
  }

  connectedCallback() {
    if (!this.shadowRoot) {
      this._build();
    }
    if (this._hass && !this._loaded) {
      this._loaded = true;
      this.load();
    }
  }

  disconnectedCallback() {
    this._test?.destroy();
    this._test = null;
    if (this.shadowRoot) {
      this.shadowRoot.querySelector('#archive').hidden=true;
      this.shadowRoot.querySelector('#archive').replaceChildren();
      this.shadowRoot.querySelector('#test').hidden=true;
      this.shadowRoot.querySelector('main').hidden=false;
    }
    this._loaded = false;
  }

  t(en, ru) {
    return (this._lang || navigator.language || "en").startsWith("ru") ? ru : en;
  }

  async showHistory(root) {
    const t=this.t.bind(this);
    const node=(parent,tag,text='')=>{
      const e=document.createElement(tag);
      e.textContent=text;
      parent.append(e);
      return e;
    };
    const view=document.createElement('section');
    root.replaceChildren(view);
    const heading=node(view,'h1',t('Scan history','Журнал сканирований'));
    const hint=t('Enable history in the integration options.','Включите журнал в настройках интеграции.');
    const unavailable=t('History unavailable','Журнал недоступен');
    let sources;
    try {sources=await this.call('history_sources')} catch {node(view,'p',unavailable);return}
    if(!sources.length) {node(view,'p',hint);return}
    const bar=node(view,'div');
    bar.className='row';
    const select=node(bar,'select');
    select.setAttribute('aria-label',heading.textContent);
    for (const s of sources) select.add(new Option(s.source,s.entry_id));
    const refresh=node(bar,'button',t('Latest','Последние'));
    const info=node(view,'p');
    const photo=node(view,'div');
    const rows=node(view,'div');
    const older=node(view,'button',t('Older','Ранее'));
    let epoch=0, imageEpoch=0;
    const fetchRows=async before=>{
      const turn=++epoch, entry_id=select.value;
      ++imageEpoch;
      photo.replaceChildren();
      rows.replaceChildren();
      older.hidden=true;
      info.textContent='…';
      try {
        const result=await this.call('history',{entry_id,...(before?{before}:{})});
        if(turn!==epoch||!view.isConnected) return;
        info.textContent=t('Photos','Снимки')+' · '+(result.photo_bytes/1048576).toFixed(2)+' MiB · '+
          t('Archive errors','Ошибки архива')+' '+result.errors;
        if(!result.rows.length) node(rows,'p',t('No records','Нет записей'));
        const groups=new Map();
        for(const record of result.rows) {
          let container=rows;
          if(record.series_id && record.series_options?.frame_count>1) {
            if(!groups.has(record.series_id)) {
              const details=node(rows,'details');
              node(details,'summary',t('Series','Серия')+' '+record.series_id.slice(0,8)+' · '+
                new Date(record.observed_at).toLocaleString()+' · '+record.trigger);
              groups.set(record.series_id,details);
            }
            container=groups.get(record.series_id);
          }
          const card=node(container,'article');
          if(container!==rows) node(card,'div',t('Frame ','Кадр ')+record.frame_number+
            t(' · per-frame decision',' · решение по кадру'));
          card.className='card';
          node(card,'strong',new Date(record.observed_at).toLocaleString()+' · '+record.status);
          node(card,'div',record.trigger+' · '+record.elapsed_ms+' ms · '+t('Faces ','Лиц ')+record.faces_count+
            ' · '+t('Threshold ','Порог ')+(record.settings.threshold??'—')+' · '+t('Margin ','Отрыв ')+record.settings.margin);
          const fmt=v=>v==null?'—':v.toFixed(4);
          record.faces.forEach((face,i)=>{
            const person=this._data?.people?.find(p=>p.person_id===face.person_id);
            node(card,'div',[(i+1)+'. '+(person?.name||face.category),face.category,
              'Top 1 '+fmt(face.first),'Top 2 '+fmt(face.second),'Δ '+fmt(face.gap),face.reason].filter(Boolean).join(' · '));
          });
          if(record.reason || record.photo_error) node(card,'div',record.reason||record.photo_error);
          if(record.photo) node(card,'button',t('Show frame','Показать кадр')).onclick=async()=>{
            const id=++imageEpoch;
            photo.replaceChildren();
            try {
              const data=await this.call('history',{entry_id,uid:record.correlation_id});
              if(id!==imageEpoch||!view.isConnected) return;
              if(!data.jpeg) throw Error();
              node(photo,'button',t('Close','Закрыть')).onclick=()=>photo.replaceChildren();
              const img=node(photo,'img');
              img.style.cssText='display:block;width:100%;margin-top:10px';
              img.alt=record.status+' '+record.observed_at;
              img.src='data:image/jpeg;base64,'+data.jpeg;
              photo.scrollIntoView({block:'start'});
            } catch {if(id===imageEpoch) node(photo,'p',t('Frame unavailable','Кадр недоступен'))}
          };
        }
        older.hidden=result.rows.length<25;
        older.onclick=()=>fetchRows(result.rows.at(-1).seq);
      } catch {if(turn===epoch) info.textContent=unavailable}
    };
    refresh.onclick=select.onchange=()=>fetchRows();
    await fetchRows();
  }

  _build() {
    const root = this.attachShadow({mode: "open"});
    root.innerHTML = `
      <style>
        :host{display:block;height:100%;overflow:auto;color:var(--primary-text-color,#123)}
        main{max-width:920px;margin:auto;padding:24px;font:16px/1.5 system-ui}
        h1{font-size:26px;margin:.4em 0} h2{font-size:20px;margin:24px 0 8px}
        small{letter-spacing:.13em;color:var(--primary-color,#047)}
        .card{border:1px solid var(--divider-color,#bbb);border-radius:12px;padding:14px;margin:12px 0}
        .row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:6px 0}
        button,select,input,label{font:inherit;color:inherit;background:transparent}
        button,label.file{padding:8px 12px;border:1px solid var(--divider-color,#aaa);border-radius:10px;cursor:pointer}
        button.primary{background:#075c68;border-color:#075c68;color:#fff}
        button.danger{border-color:#a33;color:#a33}
        input[type=text]{padding:8px 10px;border:1px solid var(--divider-color,#aaa);border-radius:10px}
        .muted{opacity:.72;font-size:14px} .error{color:#a33;white-space:pre-wrap}
        ul{padding-left:20px} li{margin:4px 0}
      </style>
      <nav class="row" style="max-width:920px;margin:12px auto;padding:0 24px">
        <button id="normal">Gallery</button><button class="primary" id="check">Recognition test</button>
        <button id="journal">History</button>
      </nav>
      <main>
        <small>LOCAL FACE RECOGNITION</small>
        <h1 id="title"></h1>
        <p id="intro" class="muted"></p>
        <output id="status" aria-live="polite"></output>
        <div class="card">
          <h2 id="create-title"></h2>
          <div class="row">
            <input id="name" type="text" maxlength="80">
            <select id="category"></select>
            <button id="create" class="primary"></button>
          </div>
          <p id="threshold-note" class="muted"></p>
        </div>
        <div id="people"></div>
      </main><main id="test" hidden></main><main id="archive" hidden></main>`;
    const find = (selector) => root.querySelector(selector);
    const hideArchive=()=>{
      find('#archive').hidden=true;
      find('#archive').replaceChildren();
    };
    find('#journal').onclick=()=>{
      find('#normal').click();
      find('main').hidden=true;
      find('#archive').hidden=false;
      this.showHistory(find('#archive'));
    };
    find('#check').onclick=()=>{
      hideArchive();
      find('main').hidden=true;
      find('#test').hidden=false;
      this._test ??= new RecognitionTest(this,find('#test'));
    };
    find('#normal').onclick=()=>{
      hideArchive();
      if(this._test?.running) this._test.paused=true;
      find('main').hidden=false;
      find('#test').hidden=true;
      this._test?.progress();
    };
    const lang = () => this._lang || navigator.language || "en";
    const ru = () => lang().startsWith("ru");
    const setText = () => {
      find('#journal').textContent=this.t('History','Журнал');
      find('#normal').textContent=this.t('Gallery','Галерея');
      find('#check').textContent=this.t('Recognition test','Проверка распознавания');
      find("#title").textContent = ru() ? "Галерея LFR" : "LFR Gallery";
      find("#intro").textContent = ru()
        ? "Управление людьми и эталонами. Эталонные фотографии не сохраняются: вычисляется только локальный вектор. Обязательны права администратора."
        : "Manage people and references. Reference photos are not retained; only a local embedding is computed. Administrator access is required.";
      find("#create-title").textContent = ru() ? "Новый человек" : "New person";
      find("#name").placeholder = ru() ? "Отображаемое имя" : "Display name";
      find("#create").textContent = ru() ? "Создать" : "Create";
      find("#threshold-note").textContent = ru()
        ? "Порог и отступ похожести задаются в параметрах интеграции и являются экспериментальными для прототипа."
        : "Similarity threshold and margin are configured in integration options and remain experimental for the prototype.";
      const category = find("#category");
      const current = category.value || "known";
      category.replaceChildren();
      for (const [value, label] of [["known", ru() ? "Знакомый (Known)" : "Known"],
                                    ["well_known", ru() ? "Хорошо знакомый (Well Known)" : "Well Known"]]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        category.append(option);
      }
      category.value = current;
    };
    root.host._setText = setText;
    find("#create").onclick = async () => {
      const name = find("#name").value.trim();
      if (!name) return this.show(this.t("Enter a display name", "Укажите имя"), true);
      try {
        await this.call("create_person", {name, category_id: find("#category").value});
        find("#name").value = "";
        await this.load();
      } catch (error) {
        this.show(this.message(error), true);
      }
    };
    this._root = root;
    setText();
  }

  message(error) {
    return (error && (error.message || error.code)) || String(error);
  }

  show(message, error = false) {
    if (!this._root) return;
    const output = this._root.querySelector("#status");
    output.textContent = message || "";
    output.className = error ? "error" : "muted";
  }

  async call(command, data = {}) {
    if (!this._hass || !this._hass.callWS) throw new Error("Home Assistant connection unavailable");
    return await this._hass.callWS({type: "local_face_recognition/gallery/" + command, ...data});
  }

  async load() {
    if (!this._root) this._build();
    try {
      const data = await this.call("list");
      this._data = data;
      this.render();
      this.show(this.t("Gallery loaded", "Галерея загружена"));
    } catch (error) {
      this.show(this.message(error), true);
    }
  }

  render() {
    if (!this._root) return;
    this._setText?.();
    const people = this._root.querySelector("#people");
    people.replaceChildren();
    const data = this._data || {people: []};
    const runtime = data.runtime || {};
    const heading = document.createElement("h2");
    heading.textContent = this.t("People", "Люди") +
      (runtime.available ? "" : ` — ${runtime.reason || "runtime unavailable"}`);
    people.append(heading);
    if (!data.people.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = this.t("No people yet. Create one above.", "Пока нет людей. Создайте первого выше.");
      people.append(empty);
      return;
    }
    for (const person of data.people) {
      const card = document.createElement("div");
      card.className = "card";
      const title = document.createElement("h3");
      title.textContent = `${person.name} — ${person.category_name}` +
        (person.enabled ? "" : this.t(" (disabled)", " (отключён)"));
      card.append(title);
      const info = document.createElement("p");
      info.className = "muted";
      info.textContent = this.t(
        `${person.references.length} reference(s)`,
        `Эталонов: ${person.references.length}`);
      card.append(info);

      const row = document.createElement("div");
      row.className = "row";
      const toggle = document.createElement("button");
      toggle.textContent = person.enabled
        ? this.t("Disable", "Отключить") : this.t("Enable", "Включить");
      toggle.onclick = async () => {
        try {
          await this.call("update_person", {person_id: person.person_id, enabled: !person.enabled});
          await this.load();
        } catch (error) { this.show(this.message(error), true); }
      };
      row.append(toggle);

      const upload = document.createElement("input");
      upload.type = "file";
      upload.accept = "image/jpeg,image/png";
      upload.hidden = true;
      upload.onchange = async () => {
        const file = upload.files && upload.files[0];
        if (!file) return;
        if (file.size > 8 * 1024 * 1024 || !["image/jpeg", "image/png"].includes(file.type)) {
          this.show(this.t("Use JPEG/PNG up to 8 MiB", "Нужен JPEG/PNG до 8 МиБ"), true);
          upload.value = "";
          return;
        }
        try {
          this.show(this.t("Extracting local embedding…", "Вычисление локального вектора…"));
          const dataUrl = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = () => reject(new Error("read failed"));
            reader.readAsDataURL(file);
          });
          const base64 = String(dataUrl).split(",", 2)[1];
          await this.call("add_reference", {person_id: person.person_id, image_base64: base64});
          await this.load();
          this.show(this.t("Reference added", "Эталон добавлен"));
        } catch (error) { this.show(this.message(error), true); }
        upload.value = "";
      };
      const uploadLabel = document.createElement("label");
      uploadLabel.className = "file";
      uploadLabel.textContent = this.t("Add reference photo", "Добавить фото эталона");
      uploadLabel.onclick = (event) => { event.preventDefault(); upload.click(); };
      row.append(upload, uploadLabel);

      const remove = document.createElement("button");
      remove.className = "danger";
      remove.textContent = this.t("Delete person", "Удалить человека");
      remove.onclick = async () => {
        try {
          await this.call("delete_person", {person_id: person.person_id});
          await this.load();
        } catch (error) { this.show(this.message(error), true); }
      };
      row.append(remove);
      card.append(row);

      if (person.references.length) {
        const list = document.createElement("ul");
        for (const reference of person.references) {
          const item = document.createElement("li");
          const text = document.createElement("span");
          text.textContent = `${reference.created_at} — ${reference.reference_id.slice(0, 8)}`;
          const button = document.createElement("button");
          button.className = "danger";
          button.style.marginLeft = "8px";
          button.textContent = this.t("Remove", "Удалить");
          button.onclick = async () => {
            try {
              await this.call("remove_reference", {
                person_id: person.person_id, reference_id: reference.reference_id,
              });
              await this.load();
            } catch (error) { this.show(this.message(error), true); }
          };
          item.append(text, button);
          list.append(item);
        }
        card.append(list);
      }
      people.append(card);
    }
  }
}
if (!customElements.get("lfr-gallery")) customElements.define("lfr-gallery", LfrGallery);

class RecognitionTest {
  constructor(host, root) {
    this.host = host;
    this.root = root;
    this.urls = [];
    this.rows = [];
    this.files = [];
    this.page = 0;
    this.t = host.t.bind(host);
    const t = this.t, $ = this.get = id => root.querySelector('#'+id);
    root.innerHTML = `
      <style>
        #test fieldset{border:0;padding:0;margin:0;min-width:0}
        #test button:disabled{opacity:.5;cursor:default}
        #test select,#test input{padding:6px;border:1px solid #888;border-radius:6px;max-width:100%}
        #test input[type=number]{width:5em}
        #test option{color:CanvasText;background:Canvas}
        #test progress{width:100%;accent-color:#078982}
        #cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:10px}
        #cards article{overflow-wrap:anywhere;margin:0}
        #cards img{display:block;width:100%;image-orientation:from-image}
        #cards b{position:absolute;box-sizing:border-box;border:3px solid}
        #cards i{font:700 14px system-ui;padding:1px 4px;color:white;background:#111}
      </style>
      <h1>${t('Recognition test','Проверка распознавания')}</h1>
      <p>${t('Start sends each image to this Home Assistant server for temporary processing. On the demo this is clo-app01. No enrollment or automation events.',
      'После нажатия «Начать» снимки по одному отправятся на сервер Home Assistant (в демо — clo-app01). Фото не сохраняются, эталоны не меняются, автоматизации не запускаются.')}</p>
      <fieldset id="setup">
      <div class="row">
        <button id="pick">${t('Choose photos','Выбрать фото')}</button>
        <button id="dir">${t('Choose folder','Выбрать папку')}</button>
        <input hidden multiple type="file" id="photos" accept="image/jpeg,image/png">
        <input hidden multiple type="file" id="folder" webkitdirectory>
        <button id="snapshot">${t('Camera frame','Кадр с камеры')}</button>
        <span class="muted">JPEG / PNG · Ctrl+V · 8 MiB · 12 MP</span>
      </div>
      <div class="row"><select id="source" aria-label="Source"></select>
        <label>${t('Threshold','Порог')} <input type="number" id="cut" min="0.000001" max="1" step="any" required></label>
        <label>${t('Margin','Отрыв')} <input type="number" id="gap" min="0" max="1" step="any" required></label>
        <select id="side" aria-label="YuNet"><option value="640">YuNet 640</option><option value="1280">YuNet 1280</option></select>
        <label><input id="roi" type="checkbox">${t('Configured ROI','Использовать зону камеры')}</label>
      </div></fieldset>
      <div class="row">
        <button class="primary" id="start">${t('Start','Начать')}</button>
        <button id="pause"></button><button id="stop">${t('Cancel','Отменить')}</button>
        <button id="clear">${t('Clear','Очистить')}</button><button id="csv">CSV</button>
      </div>
      <progress id="bar" value="0" max="1"></progress>
      <div id="progress" role="status"></div><div id="notice" class="error"></div>
      <p id="stats"></p>
      <div class="row">
        <select id="kind"></select><select id="person"></select>
        <label>${t('Similarity','Сходство')} <input type="number" id="low" placeholder="0" step=".01"> — <input type="number" id="high" placeholder="1" step=".01"></label>
        <select id="order"></select>
      </div>
      <div class="row"><button id="prev">←</button><span id="pages"></span><button id="next">→</button></div>
      <div id="cards"></div>`;
    this.labels = {all:t('All results','Все результаты'), known:'Known', well_known:'Well Known',
      unknown:t('Unknown','Неизвестный'), nofaces:t('No faces','Нет лиц'), error:t('Error','Ошибка')};
    for (const [key,label] of Object.entries(this.labels)) $('kind').add(new Option(label,key));
    $('person').add(new Option(t('All people','Все люди'),''));
    for (const label of [t('Selection order','По выбору'),t('Filename','По имени файла'),
      t('Similarity ↓','Сходство ↓'),t('Similarity ↑','Сходство ↑')]) $('order').add(new Option(label));
    for (const id of ['kind','person','low','high','order']) $(id).onchange = () => {this.page=0;this.render()};
    $('prev').onclick = () => {this.page--;this.render()};
    $('next').onclick = () => {this.page++;this.render()};
    $('pick').onclick = () => $('photos').click();
    $('dir').hidden = !('webkitdirectory' in $('folder'));
    $('dir').onclick = () => $('folder').click();
    for (const id of ['photos','folder']) $(id).onchange = () => {
      this.select([...$(id).files].filter(f=>/\.(jpe?g|png)$/i.test(f.name)));
      $(id).value='';
    };
    this.paste = e => {
      if (!root.hidden && !this.running) {
        const files=[...e.clipboardData.files].filter(f=>['image/jpeg','image/png'].includes(f.type));
        if(files.length) this.select(files);
      }
    };
    document.addEventListener('paste',this.paste);
    $('snapshot').onclick = () => this.select([null]);
    $('start').onclick = () => this.run();
    $('clear').onclick = () => this.select([]);
    $('pause').onclick = () => {this.paused=!this.paused;this.progress()};
    $('stop').onclick = () => {this.stop=true;this.progress()};
    $('csv').onclick = () => this.export();
    this.progress();
    this.sources();
  }

  async sources() {
    const $=this.get;
    try {
      const list=await this.host.call('test_sources');
      if (!list.length) throw Error();
      for (const s of list) $('source').add(new Option(s.source,s.entry_id));
      $('source').onchange=()=>{
        const s=list[$('source').selectedIndex];
        $('cut').value=s.threshold;
        $('gap').value=s.margin;
        $('side').value=s.side;
      };
      $('source').onchange();
      this.progress();
    } catch {
      $('notice').textContent=this.t('No ready native source. Reopen the panel.','Нет готового источника native. Откройте панель заново.');
    }
  }

  release() {
    this.urls.forEach(url=>URL.revokeObjectURL(url));
    this.urls=[];
  }

  destroy() {
    document.removeEventListener('paste',this.paste);
    this.stop=true;
    this.dead=true;
    this.release();
    this.files=[];
    this.rows=[];
    this.root.replaceChildren();
  }

  select(files) {
    if (this.running) return;
    const $=this.get;
    this.files=files;
    this.rows=[];
    this.people=new Map();
    this.page=0;
    this.elapsed=0;
    this.stop=false;
    $('person').length=1;
    $('kind').selectedIndex=0;
    $('low').value=$('high').value='';
    if ($('source').value) $('notice').textContent='';
    this.render();
    this.progress();
  }

  progress() {
    const $=this.get,t=this.t,n=this.rows.length,total=this.files.length;
    $('setup').disabled=!!this.running;
    $('start').disabled=!!this.running || !total || !$('source').value;
    $('clear').disabled=!!this.running;
    $('pause').disabled=$('stop').disabled=!this.running || !!this.stop;
    $('pause').textContent=this.paused?t('Resume','Продолжить'):t('Pause','Пауза');
    $('csv').disabled=!n;
    $('bar').value=total?n/total:0;
    const sec=Math.round((this.elapsed||0)/1000);
    const state=this.stop?t('Cancelled','Отменено'):this.paused?t('Paused','Пауза'):
      n===total && n?t('Finished','Готово'):this.files[0]===null?t('Camera','Камера'):t('Photos','Фото');
    $('progress').textContent=state+' · '+n+' / '+total+' · '+Math.floor($('bar').value*100)+'% · '+sec+' s'+
      (n && this.running && !this.stop?' · ETA '+Math.round(this.elapsed*(total-n)/n/1000)+' s':'');
  }

  async run() {
    const $=this.get;
    if(this.running || !$('cut').reportValidity() || !$('gap').reportValidity()) return;
    this.select(this.files);
    this.options={entry_id:$('source').value,threshold:+$('cut').value,margin:+$('gap').value,
      side:$('side').value,use_roi:$('roi').checked};
    this.running=true;
    this.paused=false;
    this.progress();
    const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
    let refresh=0;
    try {
      for(const file of this.files) {
        while(this.paused && !this.stop) await sleep(120);
        if(this.stop) break;
        const start=performance.now();
        let row={file,name:file?.name || 'camera',faces:[]};
        try {
          const data={...this.options};
          if(file) {
            if(!file.size || file.size>8388608) throw {code:'invalid_size'};
            data.image_base64=await new Promise((resolve,reject)=>{
              const reader=new FileReader();
              reader.onerror=()=>reject({code:'read_failed'});
              reader.onload=()=>resolve(reader.result.split(',')[1]);
              reader.readAsDataURL(file);
            });
          }
          for(let retry=0;!this.stop;retry++) {
            try {
              const result=await this.host.call('test',data);
              if(this.dead) return;
              if(result.preview) {
                row.file=new Blob([Uint8Array.from(atob(result.preview),c=>c.charCodeAt(0))]);
                delete result.preview;
              }
              Object.assign(row,result);
              break;
            } catch(e) {
              if(e.code!=='busy'||retry>=10) throw e;
              await sleep(500);
            }
          }
        } catch(e) {row.error=e?.code || 'test_failed'}
        if(this.stop || this.dead) break;
        this.elapsed+=performance.now()-start;
        this.rows.push(row);
        for(const f of row.faces) if(f.person_id) {
          if(!this.people.has(f.person_id)) $('person').add(new Option(f.name,f.person_id));
          this.people.set(f.person_id,f.name);
        }
        if(performance.now()>refresh) {
          this.progress();
          this.render();
          refresh=performance.now()+400;
        }
      }
    } finally {
      this.running=this.paused=false;
      if(!this.dead) {this.progress();this.render()}
    }
  }

  render() {
    const $=this.get,t=this.t;
    const faces=this.rows.flatMap(r=>r.faces);
    const counts=this.rows.filter(r=>!r.error && !r.faces.length).length;
    $('stats').textContent=[
      t('Images with faces','Фото с лицами')+' '+this.rows.filter(r=>r.faces.length).length,
      this.labels.nofaces+' '+counts,this.labels.error+' '+this.rows.filter(r=>r.error).length,
      t('Faces','Лиц')+' '+faces.length,this.labels.unknown+' '+faces.filter(f=>!f.person_id).length,
      ...Array.from(this.people,([id,name])=>name+' × '+faces.filter(f=>f.person_id===id).length)
    ].join(' · ');
    const kind=$('kind').value,person=$('person').value;
    const filtered=this.rows.filter(row=>{
      if(!row.faces.length) return !person && !$('low').value && !$('high').value &&
        (kind==='all'||kind===(row.error?'error':'nofaces'));
      return row.faces.some(f=>(kind==='all'||kind===f.category) && (!person||person===f.person_id) &&
        (!$('low').value||f.score>=+$('low').value) && (!$('high').value||f.score<=+$('high').value));
    });
    const order=$('order').selectedIndex;
    const score=r=>Math.max(-1,...r.faces.map(f=>f.score??-1));
    if(order===1) filtered.sort((a,b)=>a.name.localeCompare(b.name));
    if(order>=2) filtered.sort((a,b)=>(order===2?-1:1)*(score(a)-score(b)));
    this.filtered=filtered;
    const pages=Math.max(1,Math.ceil(filtered.length/6));
    this.page=Math.max(0,Math.min(pages-1,this.page));
    $('pages').textContent=(this.page+1)+' / '+pages+' · '+filtered.length;
    $('prev').disabled=!this.page;
    $('next').disabled=this.page+1>=pages;
    $('csv').disabled=!filtered.length;
    this.release();
    $('cards').replaceChildren();
    function add(parent,tag,text='') {
      const node=document.createElement(tag);
      node.textContent=text;
      parent.append(node);
      return node;
    }
    for(const r of filtered.slice(this.page*6,this.page*6+6)) {
      const card=add($('cards'),'article');
      card.className='card';
      add(card,'strong',r.name);
      if(r.error) {add(card,'div',this.labels.error+' · '+r.error);continue}
      const frame=add(card,'div');
      frame.style.position='relative';
      const url=URL.createObjectURL(r.file);
      this.urls.push(url);
      add(frame,'img').src=url;
      add(card,'div',r.width+' × '+r.height+' · '+r.ms+' ms · '+t('Threshold ','Порог ')+this.options.threshold+' · '+t('Faces ','Лиц ')+r.faces.length).className='muted';
      if(!r.faces.length) add(card,'div',this.labels.nofaces);
      if(r.reason) add(card,'div',r.reason);
      r.faces.forEach((f,i)=>{
        const color={known:'#2694ff',well_known:'#00c483',unknown:'#ff942b'}[f.category];
        const [x,y,x2,y2]=f.box;
        const box=add(frame,'b');
        Object.assign(box.style,{left:x/r.width*100+'%',top:y/r.height*100+'%',
          width:(x2-x)/r.width*100+'%',height:(y2-y)/r.height*100+'%',borderColor:color});
        add(box,'i',String(i+1));
        const line=add(card,'div',(i+1)+' · '+(f.name?f.name+' · ':'')+this.labels[f.category]+
          (f.score==null?'':' · '+f.score.toFixed(4)));
        line.style.borderLeft='5px solid '+color;
        line.style.paddingLeft='8px';
      });
    }
  }

  export() {
    const o=this.options;
    const lines=[['file','face','category','name','similarity','threshold','margin','side','roi','ms']];
    for(const r of this.filtered) (r.faces.length?r.faces:[{}]).forEach((f,i)=>
      lines.push([r.name,r.faces.length?i+1:'',f.category||r.error||'nofaces',f.name,f.score,
        o.threshold,o.margin,o.side,o.use_roi,r.ms]));
    const quote=v=>{
      const s=String(v??'').replace(/[\r\n\t]/g,' ');
      return '"'+(/^\s*[=+@-]/.test(s)?"'":"")+s.replaceAll('"','""')+'"';
    };
    const csv=lines.map(line=>line.map(quote).join(',')).join('\r\n');
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));
    a.download='lfr-test.csv';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
}
