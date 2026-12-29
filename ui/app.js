(() => {
  "use strict";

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
    lastKnownLatestId: null,
  };

  const els = {
    search: document.getElementById("pk-search"),
    countChip: document.getElementById("pk-count-chip"),
    pauseBtn: document.getElementById("pk-pause-btn"),
    liveDot: document.getElementById("pk-live-dot"),
    pauseLabel: document.getElementById("pk-pause-label"),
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
    pinBtn: document.getElementById("pk-pin-btn"),
    delBtn: document.getElementById("pk-del-btn"),
    insBody: document.getElementById("pk-ins-body"),
    transforms: document.getElementById("pk-transforms"),
    trReset: document.getElementById("pk-tr-reset"),
    insStats: document.getElementById("pk-ins-stats"),
    copyOnlyBtn: document.getElementById("pk-copy-only-btn"),
    pasteBtn: document.getElementById("pk-paste-btn"),
    toastLine: document.getElementById("pk-toast-line"),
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

  function toast(msg) {
    els.toastLine.textContent = msg;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (m) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[m]));
  }

  function relativeTime(ts) {
    const diff = Math.max(0, Math.floor(Date.now() / 1000 - ts));
    if (diff < 60) return "az önce";
    if (diff < 3600) return `${Math.floor(diff / 60)} dk`;
    if (diff < 86400) return `${Math.floor(diff / 3600)} sa`;
    return `${Math.floor(diff / 86400)} gün`;
  }

  function thumbFor(item) {
    if (item.kind === "image" && item.image_url) {
      return `<img src="${item.image_url}" alt="" />`;
    }
    if (item.kind === "color") {
      return `<span class="pk-color-swatch" style="background:${escapeHtml(item.display_content)}"></span>`;
    }
    const icons = { code: "&lt;/&gt;", url: "🔗", sensitive: "🛡", text: "📝" };
    return icons[item.kind] || "📋";
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    return res.json();
  }

  async function loadClips(silent = false) {
    const qs = new URLSearchParams({ q: state.query, cat: state.category });
    const data = await api(`/api/clips?${qs.toString()}`);
    const latestId = data.items?.[0]?.id || null;

    if (silent && latestId === state.lastKnownLatestId && data.items.length === state.items.length) {
      return;
    }

    state.lastKnownLatestId = latestId;
    state.items = data.items || [];
    state.paused = Boolean(data.paused);
    state.settings = data.settings || state.settings;

    els.countChip.textContent = `${data.stats?.total || state.items.length} öğe`;
    els.hotkeyBadge.textContent = state.settings.hotkey || "Alt+S";
    els.liveDot.classList.toggle("paused", state.paused);
    els.pauseLabel.textContent = state.paused ? "Duraklatıldı" : "Nöbette";

    if (!state.items.some((it) => it.id === state.selectedId)) {
      state.selectedId = state.items[0]?.id ?? null;
      state.transformedText = null;
    }

    renderList();
    renderInspector();
  }

  function renderList() {
    if (!state.items.length) {
      els.list.innerHTML = `<div style="padding:20px;text-align:center;color:#64748b;font-size:0.82rem;">Eşleşen kayıt yok.</div>`;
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
              ${it.is_pinned ? '<span class="pk-pin-mark">📌</span>' : ""}
              <span>${escapeHtml(it.source_app || "Sistem")}</span>
              <span>•</span>
              <span>${relativeTime(it.updated_at)}</span>
              ${it.copy_count > 1 ? `<span>• ${it.copy_count}×</span>` : ""}
            </div>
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
    els.insApp.textContent = item.source_app || "Pano";
    els.insTime.textContent = relativeTime(item.updated_at);
    els.pinBtn.classList.toggle("pinned", Boolean(item.is_pinned));
    els.pinBtn.textContent = item.is_pinned ? "📌 Sabitli" : "📌 Sabitle";

    const isMaskedNow = Boolean(item.masked && state.revealedCache[item.id] === undefined);
    els.revealBtn.classList.toggle("hidden", !item.masked);
    els.revealBtn.textContent = isMaskedNow ? "👁 Göster" : "🙈 Gizle";

    els.trReset.classList.toggle("hidden", state.transformedText === null);
    els.transforms.classList.toggle("hidden", item.kind === "image" || isMaskedNow);

    if (item.kind === "image") {
      els.insBody.innerHTML = `
        <div class="pk-img-view">
          <img src="${item.image_url}" alt="Ekran görüntüsü" />
          <div class="pk-ocr-box">
            <strong>WINDOWS OCR (GÖRSEL İÇİ METİN)</strong>
            <div>${item.ocr_text ? escapeHtml(item.ocr_text) : "Metin algılanmadı veya işleniyor..."}</div>
          </div>
        </div>
      `;
      els.insStats.textContent = item.meta || "PNG Görsel";
      return;
    }

    const txt = getActiveTextForItem(item);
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

    const lines = txt ? txt.split(/\r?\n/).length : 0;
    els.insStats.textContent = `${txt.length} karakter • ${lines} satır`;
  }

  async function doCopyOrPaste(paste = false) {
    const item = state.items.find((it) => it.id === state.selectedId);
    if (!item) return;
    const payload = { id: item.id };
    if (state.transformedText !== null) payload.override_text = state.transformedText;
    const endpoint = paste && state.settings.auto_paste ? "/api/paste" : "/api/copy";
    const res = await api(endpoint, { method: "POST", body: JSON.stringify(payload) });
    if (res.ok) {
      toast(res.pasted ? "Yapıştırıldı!" : "Panoya kopyalandı!");
    } else {
      toast("Pano işlemi başarısız.");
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
      toast(`Dönüştürüldü: ${action}`);
    } else {
      toast(res.result || "Dönüştürme başarısız.");
    }
  }

  function openSettings() {
    els.hotkeyInput.value = state.settings.hotkey || "Alt+S";
    els.hotkeyMsg.textContent = "";
    els.hotkeyMsg.className = "pk-hotkey-msg";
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
      els.hotkeyMsg.textContent = res.error || "Ayar kaydedilemedi.";
      els.hotkeyMsg.className = "pk-hotkey-msg err";
      return false;
    }
    state.settings = res.settings;
    els.hotkeyBadge.textContent = state.settings.hotkey;
    els.hotkeyInput.value = state.settings.hotkey;
    els.hotkeyMsg.textContent = updates.hotkey ? `Kısayol güncellendi: ${state.settings.hotkey}` : "Ayar kaydedildi.";
    els.hotkeyMsg.className = "pk-hotkey-msg";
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
    els.cats.querySelectorAll(".pk-cat").forEach((b) => b.classList.toggle("active", b === btn));
    loadClips();
  });

  els.list.addEventListener("click", (e) => {
    const row = e.target.closest("[data-id]");
    if (!row) return;
    state.selectedId = Number(row.dataset.id);
    state.transformedText = null;
    renderList();
    renderInspector();
  });

  els.list.addEventListener("dblclick", (e) => {
    if (e.target.closest("[data-id]")) doCopyOrPaste(true);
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

  els.pinBtn.addEventListener("click", async () => {
    if (!state.selectedId) return;
    await api("/api/pin", { method: "POST", body: JSON.stringify({ id: state.selectedId }) });
    await loadClips();
  });

  els.delBtn.addEventListener("click", async () => {
    if (!state.selectedId) return;
    await api("/api/delete", { method: "POST", body: JSON.stringify({ id: state.selectedId }) });
    toast("Kayıt silindi.");
    await loadClips();
  });

  els.clearBtn.addEventListener("click", async () => {
    const res = await api("/api/clear", { method: "POST", body: "{}" });
    toast(`${res.removed || 0} sabitlenmemiş kayıt temizlendi.`);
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

  // Settings & Live Hotkey Recorder
  els.settingsBtn.addEventListener("click", openSettings);
  els.closeSettings.addEventListener("click", () => {
    state.recordingHotkey = false;
    els.recordHotkey.classList.remove("recording");
    els.recordHotkey.textContent = "🎙 Tuşa Basarak Kaydet";
    els.modal.classList.add("hidden");
  });

  els.recordHotkey.addEventListener("click", () => {
    state.recordingHotkey = !state.recordingHotkey;
    els.recordHotkey.classList.toggle("recording", state.recordingHotkey);
    els.recordHotkey.textContent = state.recordingHotkey ? "Tuş bekleniyor... (Örn: Alt+S)" : "🎙 Tuşa Basarak Kaydet";
    if (state.recordingHotkey) {
      els.hotkeyMsg.textContent = "İstediğin yardımcı tuşa (Alt/Ctrl/Shift) + bir harfe bas.";
      els.hotkeyMsg.className = "pk-hotkey-msg";
    }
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

  // Global Keyboard Navigation & Hotkey Capture
  document.addEventListener("keydown", async (e) => {
    if (state.recordingHotkey) {
      e.preventDefault();
      if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) return;
      const mods = [];
      if (e.ctrlKey) mods.push("Ctrl");
      if (e.altKey) mods.push("Alt");
      if (e.shiftKey) mods.push("Shift");
      if (!mods.length) {
        els.hotkeyMsg.textContent = "Lütfen Ctrl, Alt veya Shift ile birlikte bir tuşa bas.";
        els.hotkeyMsg.className = "pk-hotkey-msg err";
        return;
      }
      const keyName = e.key === " " ? "Space" : e.key.length === 1 ? e.key.toUpperCase() : e.key;
      const combo = `${mods.join("+")}+${keyName}`;
      state.recordingHotkey = false;
      els.recordHotkey.classList.remove("recording");
      els.recordHotkey.textContent = "🎙 Tuşa Basarak Kaydet";
      await saveSettingUpdates({ hotkey: combo });
      return;
    }

    if (!els.modal.classList.contains("hidden")) {
      if (e.key === "Escape") els.closeSettings.click();
      return;
    }

    if (!state.items.length) return;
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
    } else if (e.key === "Enter" && document.activeElement !== els.closeSettings) {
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

  // Init + live poll while open
  loadClips();
  setInterval(() => loadClips(true), 1200);
})();
