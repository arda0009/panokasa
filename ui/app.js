(() => {
  "use strict";

  const ICONS = {
    code: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>',
    url: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
    sensitive: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
    text: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M17 6.1H3"/><path d="M21 12.1H3"/><path d="M15.1 18H3"/></svg>',
    pin: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>',
    copy: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>',
    del: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18M6 6l12 12"/></svg>',
  };

  const state = {
    items: [],
    selectedId: null,
    category: "all",
    query: "",
    settings: { hotkey: "Alt+S", auto_paste: true },
    paused: false,
    recordingHotkey: false,
    revealedCache: {},
    transformedText: null,
    editMode: false,
    lastKnownLatestId: null,
  };

  const els = {
    search: document.getElementById("pk-search"),
    countChip: document.getElementById("pk-count-chip"),
    newBtn: document.getElementById("pk-new-btn"),
    pauseBtn: document.getElementById("pk-pause-btn"),
    liveDot: document.getElementById("pk-live-dot"),
    clearBtn: document.getElementById("pk-clear-btn"),
    settingsBtn: document.getElementById("pk-settings-btn"),
    hotkeyBadge: document.getElementById("pk-hotkey-badge"),
    cats: document.getElementById("pk-cats"),
    list: document.getElementById("pk-list"),
    emptyPreview: document.getElementById("pk-empty-preview"),
    inspector: document.getElementById("pk-inspector"),
    insKind: document.getElementById("pk-ins-kind"),
    insApp: document.getElementById("pk-ins-app"),
    insTime: document.getElementById("pk-ins-time"),
    revealBtn: document.getElementById("pk-reveal-btn"),
    editBtn: document.getElementById("pk-edit-btn"),
    pinBtn: document.getElementById("pk-pin-btn"),
    delBtn: document.getElementById("pk-del-btn"),
    insBody: document.getElementById("pk-ins-body"),
    transforms: document.getElementById("pk-transforms"),
    trReset: document.getElementById("pk-tr-reset"),
    saveEditBtn: document.getElementById("pk-save-edit-btn"),
    copyOnlyBtn: document.getElementById("pk-copy-only-btn"),
    pasteBtn: document.getElementById("pk-paste-btn"),
    addModal: document.getElementById("pk-add-modal"),
    closeAdd: document.getElementById("pk-close-add"),
    newText: document.getElementById("pk-new-text"),
    saveNew: document.getElementById("pk-save-new"),
    modal: document.getElementById("pk-settings-modal"),
    closeSettings: document.getElementById("pk-close-settings"),
    hotkeyInput: document.getElementById("pk-hotkey-input"),
    recordHotkey: document.getElementById("pk-record-hotkey"),
    hotkeyMsg: document.getElementById("pk-hotkey-msg"),
    optHideSens: document.getElementById("opt-hide-sensitive"),
    optIgnoreSens: document.getElementById("opt-ignore-sensitive"),
    optEnableOcr: document.getElementById("opt-enable-ocr"),
    optAutoPaste: document.getElementById("opt-auto-paste"),
    optAutostart: document.getElementById("opt-autostart"),
  };

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (m) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[m]));
  }

  function relativeTime(ts) {
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - ts));
    if (diff < 60) return "şimdi";
    if (diff < 3600) return `${Math.floor(diff / 60)}d`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}s`;
    return `${Math.floor(diff / 86400)}g`;
  }

  function thumbFor(item) {
    if (item.kind === "image" && item.image_url) return `<img src="${item.image_url}" alt="" />`;
    if (item.kind === "color") return `<span class="pk-color-swatch" style="background:${escapeHtml(item.display_content)}"></span>`;
    return ICONS[item.kind] || ICONS.text;
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    return res.json();
  }

  function flashButton(btn, label) {
    const orig = btn.innerHTML;
    btn.textContent = label;
    setTimeout(() => { btn.innerHTML = orig; }, 900);
  }

  async function loadClips(silent = false) {
    const qs = new URLSearchParams({ q: state.query, cat: state.category });
    const data = await api(`/api/clips?${qs.toString()}`);
    const latestId = data.items?.[0]?.id || null;

    if (silent && (state.editMode || (latestId === state.lastKnownLatestId && data.items.length === state.items.length))) {
      return;
    }

    state.lastKnownLatestId = latestId;
    state.items = data.items || [];
    state.paused = Boolean(data.paused);
    state.settings = data.settings || state.settings;

    els.countChip.textContent = `${data.stats?.total || state.items.length}`;
    els.hotkeyBadge.textContent = state.settings.hotkey || "Alt+S";
    els.liveDot.classList.toggle("paused", state.paused);
    els.pauseBtn.title = state.paused ? "İzleme Duraklatıldı (Devam Et)" : "Nöbette (Duraklat)";

    if (!state.items.some((it) => it.id === state.selectedId)) {
      state.selectedId = state.items[0]?.id ?? null;
      state.transformedText = null;
      state.editMode = false;
    }

    renderList();
    renderInspector();
  }

  function renderList() {
    if (!state.items.length) {
      els.list.innerHTML = `<div style="padding:24px;text-align:center;color:#596477;font-size:0.78rem;">Boş</div>`;
      return;
    }

    els.list.innerHTML = state.items.map((it) => {
      const sel = it.id === state.selectedId ? "selected" : "";
      const mono = it.kind === "code" || it.kind === "color" || it.kind === "sensitive" ? "mono" : "";
      const title = (it.preview || it.display_content || "").replace(/\s+/g, " ").trim() || it.meta || "Kayıt";
      return `
        <div class="pk-item ${sel}" data-id="${it.id}">
          <div class="pk-thumb">${thumbFor(it)}</div>
          <div class="pk-item-main">
            <div class="pk-item-title ${mono}">${escapeHtml(title)}</div>
            <div class="pk-item-meta">
              ${it.is_pinned ? '<span class="pk-pin-dot"></span>' : ""}
              <span>${escapeHtml(it.source_app || "Sistem")}</span>
              <span>·</span>
              <span>${relativeTime(it.updated_at)}</span>
              ${it.copy_count > 1 ? `<span>· ${it.copy_count}×</span>` : ""}
            </div>
          </div>
          <div class="pk-row-actions">
            <button class="pk-row-act ${it.is_pinned ? "pinned" : ""}" data-row-pin="${it.id}" title="Sabitle">${ICONS.pin}</button>
            <button class="pk-row-act" data-row-copy="${it.id}" title="Kopyala">${ICONS.copy}</button>
            <button class="pk-row-act" data-row-del="${it.id}" title="Sil">${ICONS.del}</button>
          </div>
        </div>
      `;
    }).join("");
  }

  function getActiveTextForItem(item) {
    if (state.transformedText !== null) return state.transformedText;
    if (state.revealedCache[item.id] !== undefined) return state.revealedCache[item.id];
    return item.display_content || "";
  }

  function renderInspector() {
    const item = state.items.find((it) => it.id === state.selectedId);
    if (!item) {
      els.emptyPreview.classList.remove("hidden");
      els.inspector.classList.add("hidden");
      return;
    }

    els.emptyPreview.classList.add("hidden");
    els.inspector.classList.remove("hidden");

    els.insKind.textContent = (item.meta || item.kind || "TEXT").toUpperCase();
    els.insApp.textContent = item.source_app || "";
    els.insTime.textContent = relativeTime(item.updated_at);
    els.pinBtn.classList.toggle("pinned", Boolean(item.is_pinned));
    els.editBtn.classList.toggle("active", state.editMode);
    els.editBtn.classList.toggle("hidden", item.kind === "image");

    const isMaskedNow = Boolean(item.masked && state.revealedCache[item.id] === undefined);
    els.revealBtn.classList.toggle("hidden", !item.masked);

    els.trReset.classList.toggle("hidden", state.transformedText === null);
    els.transforms.classList.toggle("hidden", item.kind === "image" || isMaskedNow || state.editMode);
    els.saveEditBtn.classList.toggle("hidden", !state.editMode);

    if (item.kind === "image") {
      els.insBody.innerHTML = `
        <div class="pk-img-view">
          <img src="${item.image_url}" alt="" />
          ${item.ocr_text ? `<div class="pk-ocr-box">${escapeHtml(item.ocr_text)}</div>` : ""}
        </div>
      `;
      return;
    }

    const txt = getActiveTextForItem(item);
    if (state.editMode) {
      els.insBody.innerHTML = `<textarea id="pk-edit-textarea" class="pk-edit-area">${escapeHtml(txt)}</textarea>`;
      document.getElementById("pk-edit-textarea")?.focus();
      return;
    }

    if (item.kind === "color") {
      els.insBody.innerHTML = `
        <div class="pk-color-hero">
          <div class="pk-color-big" style="background:${escapeHtml(txt)}"></div>
          <code class="pk-code-view">${escapeHtml(txt)}</code>
        </div>
      `;
    } else if (item.kind === "code" || item.kind === "sensitive") {
      els.insBody.innerHTML = `<pre class="pk-code-view">${escapeHtml(txt)}</pre>`;
    } else {
      els.insBody.innerHTML = `<p class="pk-text-view">${escapeHtml(txt)}</p>`;
    }
  }

  async function doCopyOrPaste(paste = false, overrideId = null) {
    const id = overrideId ?? state.selectedId;
    if (!id) return;
    const payload = { id };
    if (overrideId === null && state.transformedText !== null) payload.override_text = state.transformedText;
    const endpoint = paste && state.settings.auto_paste ? "/api/paste" : "/api/copy";
    const res = await api(endpoint, { method: "POST", body: JSON.stringify(payload) });
    if (res.ok && !paste && overrideId === null) {
      flashButton(els.copyOnlyBtn, "Kopyalandı");
    }
  }

  async function runTransform(action) {
    const item = state.items.find((it) => it.id === state.selectedId);
    if (!item || item.kind === "image") return;
    const base = state.revealedCache[item.id] !== undefined ? state.revealedCache[item.id] : item.display_content;
    const res = await api("/api/transform", {
      method: "POST",
      body: JSON.stringify({ text: state.transformedText ?? base, action }),
    });
    if (res.ok) {
      state.transformedText = res.result;
      renderInspector();
    }
  }

  function openSettings() {
    els.hotkeyInput.value = state.settings.hotkey || "Alt+S";
    els.hotkeyMsg.textContent = "";
    els.hotkeyMsg.className = "pk-hk-msg";
    els.optHideSens.checked = Boolean(state.settings.hide_sensitive);
    els.optIgnoreSens.checked = Boolean(state.settings.ignore_sensitive);
    els.optEnableOcr.checked = Boolean(state.settings.enable_ocr);
    els.optAutoPaste.checked = Boolean(state.settings.auto_paste);
    els.optAutostart.checked = Boolean(state.settings.autostart);
    els.modal.classList.remove("hidden");
  }

  async function saveSettingUpdates(updates) {
    const res = await api("/api/settings", { method: "POST", body: JSON.stringify(updates) });
    if (!res.ok) {
      els.hotkeyMsg.textContent = res.error || "Kaydedilemedi.";
      els.hotkeyMsg.className = "pk-hk-msg err";
      return false;
    }
    state.settings = res.settings;
    els.hotkeyBadge.textContent = state.settings.hotkey;
    els.hotkeyInput.value = state.settings.hotkey;
    els.hotkeyMsg.textContent = updates.hotkey ? `Aktif: ${state.settings.hotkey}` : "Kaydedildi";
    els.hotkeyMsg.className = "pk-hk-msg";
    await loadClips();
    return true;
  }

  // Events
  els.search.addEventListener("input", () => {
    state.query = els.search.value;
    loadClips();
  });

  els.cats.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cat]");
    if (!btn) return;
    state.category = btn.dataset.cat;
    els.cats.querySelectorAll(".pk-rail-btn").forEach((b) => b.classList.toggle("active", b === btn));
    loadClips();
  });

  els.list.addEventListener("click", async (e) => {
    const pinId = e.target.closest("[data-row-pin]")?.dataset.rowPin;
    if (pinId) {
      e.stopPropagation();
      await api("/api/pin", { method: "POST", body: JSON.stringify({ id: Number(pinId) }) });
      await loadClips();
      return;
    }
    const copyId = e.target.closest("[data-row-copy]")?.dataset.rowCopy;
    if (copyId) {
      e.stopPropagation();
      await doCopyOrPaste(false, Number(copyId));
      return;
    }
    const delId = e.target.closest("[data-row-del]")?.dataset.rowDel;
    if (delId) {
      e.stopPropagation();
      await api("/api/delete", { method: "POST", body: JSON.stringify({ id: Number(delId) }) });
      await loadClips();
      return;
    }

    const row = e.target.closest("[data-id]");
    if (!row) return;
    state.selectedId = Number(row.dataset.id);
    state.transformedText = null;
    state.editMode = false;
    renderList();
    renderInspector();
  });

  els.list.addEventListener("dblclick", (e) => {
    if (e.target.closest("[data-id]") && !e.target.closest(".pk-row-actions")) {
      doCopyOrPaste(true);
    }
  });

  els.revealBtn.addEventListener("click", async () => {
    const item = state.items.find((it) => it.id === state.selectedId);
    if (!item) return;
    if (state.revealedCache[item.id] !== undefined) {
      delete state.revealedCache[item.id];
    } else {
      const res = await api("/api/reveal", { method: "POST", body: JSON.stringify({ id: item.id }) });
      if (res.ok) state.revealedCache[item.id] = res.content;
    }
    state.transformedText = null;
    renderInspector();
  });

  els.editBtn.addEventListener("click", async () => {
    const item = state.items.find((it) => it.id === state.selectedId);
    if (!item || item.kind === "image") return;
    if (item.masked && state.revealedCache[item.id] === undefined) {
      const res = await api("/api/reveal", { method: "POST", body: JSON.stringify({ id: item.id }) });
      if (res.ok) state.revealedCache[item.id] = res.content;
    }
    state.editMode = !state.editMode;
    renderInspector();
  });

  els.saveEditBtn.addEventListener("click", async () => {
    const ta = document.getElementById("pk-edit-textarea");
    if (!ta || !state.selectedId) return;
    const res = await api("/api/update", {
      method: "POST",
      body: JSON.stringify({ id: state.selectedId, content: ta.value }),
    });
    if (res.ok) {
      state.editMode = false;
      state.transformedText = null;
      delete state.revealedCache[state.selectedId];
      await loadClips();
    }
  });

  els.pinBtn.addEventListener("click", async () => {
    if (!state.selectedId) return;
    await api("/api/pin", { method: "POST", body: JSON.stringify({ id: state.selectedId }) });
    await loadClips();
  });

  els.delBtn.addEventListener("click", async () => {
    if (!state.selectedId) return;
    await api("/api/delete", { method: "POST", body: JSON.stringify({ id: state.selectedId }) });
    await loadClips();
  });

  els.clearBtn.addEventListener("click", async () => {
    await api("/api/clear", { method: "POST", body: "{}" });
    await loadClips();
  });

  els.pauseBtn.addEventListener("click", async () => {
    await api("/api/pause", { method: "POST", body: "{}" });
    await loadClips();
  });

  els.transforms.addEventListener("click", (e) => {
    if (e.target === els.trReset) {
      state.transformedText = null;
      renderInspector();
      return;
    }
    const btn = e.target.closest("[data-tr]");
    if (btn) runTransform(btn.dataset.tr);
  });

  els.copyOnlyBtn.addEventListener("click", () => doCopyOrPaste(false));
  els.pasteBtn.addEventListener("click", () => doCopyOrPaste(true));

  // Add new custom snippet
  els.newBtn.addEventListener("click", () => {
    els.newText.value = "";
    els.addModal.classList.remove("hidden");
    els.newText.focus();
  });
  els.closeAdd.addEventListener("click", () => els.addModal.classList.add("hidden"));
  els.saveNew.addEventListener("click", async () => {
    const content = els.newText.value;
    if (!content.trim()) return;
    const res = await api("/api/add", {
      method: "POST",
      body: JSON.stringify({ content, is_pinned: true }),
    });
    if (res.ok) {
      state.selectedId = res.id;
      els.addModal.classList.add("hidden");
      await loadClips();
    }
  });

  // Settings & Live Hotkey Recorder
  els.settingsBtn.addEventListener("click", openSettings);
  els.closeSettings.addEventListener("click", () => {
    state.recordingHotkey = false;
    els.recordHotkey.classList.remove("recording");
    els.recordHotkey.textContent = "Kısayolu Değiştir";
    els.modal.classList.add("hidden");
  });

  els.recordHotkey.addEventListener("click", () => {
    state.recordingHotkey = !state.recordingHotkey;
    els.recordHotkey.classList.toggle("recording", state.recordingHotkey);
    els.recordHotkey.textContent = state.recordingHotkey ? "Tuşlara Bas..." : "Kısayolu Değiştir";
  });

  els.modal.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-hk]");
    if (chip) saveSettingUpdates({ hotkey: chip.dataset.hk });
  });

  [
    [els.optHideSens, "hide_sensitive"],
    [els.optIgnoreSens, "ignore_sensitive"],
    [els.optEnableOcr, "enable_ocr"],
    [els.optAutoPaste, "auto_paste"],
    [els.optAutostart, "autostart"],
  ].forEach(([checkbox, key]) => {
    checkbox.addEventListener("change", () => saveSettingUpdates({ [key]: checkbox.checked }));
  });

  document.addEventListener("keydown", async (e) => {
    if (state.recordingHotkey) {
      e.preventDefault();
      if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) return;
      const mods = [];
      if (e.ctrlKey) mods.push("Ctrl");
      if (e.altKey) mods.push("Alt");
      if (e.shiftKey) mods.push("Shift");
      if (!mods.length) {
        els.hotkeyMsg.textContent = "Alt / Ctrl / Shift + bir tuşa bas.";
        els.hotkeyMsg.className = "pk-hk-msg err";
        return;
      }
      const keyName = e.key === " " ? "Space" : e.key.length === 1 ? e.key.toUpperCase() : e.key;
      state.recordingHotkey = false;
      els.recordHotkey.classList.remove("recording");
      els.recordHotkey.textContent = "Kısayolu Değiştir";
      await saveSettingUpdates({ hotkey: `${mods.join("+")}+${keyName}` });
      return;
    }

    if (!els.addModal.classList.contains("hidden")) {
      if (e.key === "Escape") els.closeAdd.click();
      return;
    }
    if (!els.modal.classList.contains("hidden")) {
      if (e.key === "Escape") els.closeSettings.click();
      return;
    }

    if (e.key === "/" && document.activeElement !== els.search && !state.editMode) {
      e.preventDefault();
      els.search.focus();
      return;
    }
    if (e.key === "Escape" && state.query) {
      state.query = "";
      els.search.value = "";
      loadClips();
      return;
    }

    if (!state.items.length || state.editMode) return;
    const idx = state.items.findIndex((it) => it.id === state.selectedId);

    if (e.key === "ArrowDown") {
      e.preventDefault();
      const next = state.items[Math.min(state.items.length - 1, idx + 1)];
      if (next) {
        state.selectedId = next.id;
        state.transformedText = null;
        renderList();
        renderInspector();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const prev = state.items[Math.max(0, idx - 1)];
      if (prev) {
        state.selectedId = prev.id;
        state.transformedText = null;
        renderList();
        renderInspector();
      }
    } else if (e.key === "Enter") {
      e.preventDefault();
      doCopyOrPaste(!e.ctrlKey);
    } else if (e.ctrlKey && e.key.toLowerCase() === "p") {
      e.preventDefault();
      els.pinBtn.click();
    } else if (e.key === "Delete" && document.activeElement !== els.search) {
      e.preventDefault();
      els.delBtn.click();
    }
  });

  loadClips();
  setInterval(() => loadClips(true), 1200);
})();
