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
    this._loaded = false;
  }

  t(en, ru) {
    return (this._lang || navigator.language || "en").startsWith("ru") ? ru : en;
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
      </main>`;
    const find = (selector) => root.querySelector(selector);
    const lang = () => this._lang || navigator.language || "en";
    const ru = () => lang().startsWith("ru");
    const setText = () => {
      find("#title").textContent = ru() ? "Галерея LFR" : "LFR Gallery";
      find("#intro").textContent = ru()
        ? "Управление людьми и эталонами. Фотографии не сохраняются: вычисляется только локальный вектор. Обязательны права администратора."
        : "Manage people and references. Photographs are not retained; only a local embedding is computed. Administrator access is required.";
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
