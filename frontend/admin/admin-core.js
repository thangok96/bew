/* ==========================================================================
   PIANO MIỀN BẮC CMS — ADMIN CORE FRAMEWORK
   Auth, CSRF API Client, RBAC, Router, Global Search, Dark Mode,
   Unsaved Changes Guard, Media Picker, WYSIWYG Editor, Drag-Drop, Modals
   ========================================================================== */
(function () {
  "use strict";

  const state = {
    user: null,
    csrfToken: "",
    needsSetup: false,
    route: "dashboard",
    routeParams: {},
    dirty: false,
    darkMode: localStorage.getItem("pmb_adm_dark") === "1",
    sidebarCollapsed: localStorage.getItem("pmb_adm_col") === "1",
    views: {},
    caches: { collections: null, brands: null },
  };

  if (state.darkMode) document.documentElement.classList.add("adm-dark");

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtVnd(val) {
    const n = Number(val) || 0;
    if (n <= 0) return "Liên hệ";
    return n.toLocaleString("en-US") + "₫";
  }

  function fmtNum(val) {
    return (Number(val) || 0).toLocaleString("vi-VN");
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    return String(iso).replace("T", " ").slice(0, 16);
  }

  function fmtBytes(bytes) {
    const b = Number(bytes) || 0;
    if (b < 1024) return b + " B";
    if (b < 1048576) return (b / 1024).toFixed(1) + " KB";
    return (b / 1048576).toFixed(2) + " MB";
  }

  function can(perm) {
    if (!state.user) return false;
    const perms = state.user.permissions || [];
    return perms.includes("*") || perms.includes(perm);
  }

  function setDirty(isDirty) {
    state.dirty = Boolean(isDirty);
    const pill = document.getElementById("admSavePill");
    if (!pill) return;
    pill.className = "adm-save-pill" + (state.dirty ? " is-dirty" : "");
    pill.textContent = state.dirty ? "Có thay đổi chưa lưu" : "";
  }

  function setSaveStatus(mode, text) {
    const pill = document.getElementById("admSavePill");
    if (!pill) return;
    if (mode === "saving") {
      pill.className = "adm-save-pill is-saving";
      pill.textContent = text || "Đang lưu...";
    } else if (mode === "saved") {
      state.dirty = false;
      pill.className = "adm-save-pill is-saved";
      pill.textContent = text || "Đã lưu";
      setTimeout(() => {
        if (!state.dirty && pill.classList.contains("is-saved")) {
          pill.className = "adm-save-pill";
          pill.textContent = "";
        }
      }, 2400);
    } else {
      setDirty(mode === "dirty");
    }
  }

  window.addEventListener("beforeunload", function (e) {
    if (state.dirty) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  function toast(msg, type) {
    const host = document.getElementById("admToastHost");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "adm-toast" + (type === "ok" ? " adm-toast--ok" : type === "err" ? " adm-toast--err" : "");
    el.textContent = msg;
    host.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async function api(url, opts) {
    const o = Object.assign({ credentials: "same-origin", headers: {} }, opts || {});
    const method = (o.method || "GET").toUpperCase();
    if (method !== "GET" && method !== "HEAD" && state.csrfToken) {
      o.headers["X-CSRF-Token"] = state.csrfToken;
    }
    if (o.json !== undefined) {
      o.headers["Content-Type"] = "application/json";
      o.body = JSON.stringify(o.json);
      delete o.json;
    }
    const resp = await fetch(url, o);
    const ct = resp.headers.get("content-type") || "";
    const data = ct.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      if (resp.status === 401 && !url.includes("/auth/")) {
        state.user = null;
        renderAuthScreen("login");
      }
      const msg = (data && data.detail) ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : ("Lỗi HTTP " + resp.status);
      throw new Error(msg);
    }
    return data;
  }

  // -------------------------------------------------------------------------
  // MODAL & CONFIRM DIALOG
  // -------------------------------------------------------------------------
  function closeModal() {
    const bd = document.getElementById("admModalBackdrop");
    const host = document.getElementById("admModalHost");
    if (bd) bd.hidden = true;
    if (host) { host.hidden = true; host.innerHTML = ""; }
  }

  function openModal({ title, bodyHtml, footerHtml, wide, onMount }) {
    const bd = document.getElementById("admModalBackdrop");
    const host = document.getElementById("admModalHost");
    bd.hidden = false;
    host.hidden = false;
    host.innerHTML =
      `<div class="adm-modal${wide ? " adm-modal--wide" : ""}" role="dialog" aria-modal="true">
        <div class="adm-modal-head">
          <strong style="font-size:15px;">${esc(title)}</strong>
          <button type="button" class="adm-btn adm-btn--ghost adm-btn--sm" data-close-modal>&times;</button>
        </div>
        <div class="adm-modal-body">${bodyHtml}</div>
        ${footerHtml ? `<div class="adm-modal-foot">${footerHtml}</div>` : ""}
      </div>`;
    host.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", closeModal));
    bd.onclick = closeModal;
    if (onMount) onMount(host.querySelector(".adm-modal"));
  }

  function confirmDialog({ title, message, confirmText, danger }) {
    return new Promise((resolve) => {
      openModal({
        title: title || "Xác nhận thao tác",
        bodyHtml: `<p style="margin:0;line-height:1.6;">${esc(message)}</p>`,
        footerHtml:
          `<button type="button" class="adm-btn" id="admCfmCancel">Hủy</button>
           <button type="button" class="adm-btn ${danger ? "adm-btn--danger" : "adm-btn--primary"}" id="admCfmOk">${esc(confirmText || "Xác nhận")}</button>`,
        onMount: (m) => {
          m.querySelector("#admCfmCancel").onclick = () => { closeModal(); resolve(false); };
          m.querySelector("#admCfmOk").onclick = () => { closeModal(); resolve(true); };
        },
      });
    });
  }

  // -------------------------------------------------------------------------
  // REUSABLE MEDIA PICKER MODAL (Select from Library or Upload Directly)
  // -------------------------------------------------------------------------
  function openMediaPicker({ mediaType = "image", onSelect }) {
    let q = "";
    let page = 1;
    openModal({
      title: mediaType === "video" ? "Chọn hoặc tải lên Video" : "Thư viện hình ảnh — Chọn hoặc tải lên",
      wide: true,
      bodyHtml: `
        <div style="display:flex;gap:10px;margin-bottom:12px;flex-wrap:wrap;align-items:center;">
          <input id="mpSearch" class="adm-input" style="max-width:280px;" placeholder="Tìm tên file, alt text..." />
          <label class="adm-btn adm-btn--primary">
            + Tải file lên máy chủ
            <input id="mpUploadInput" type="file" multiple accept="${mediaType === "video" ? "video/mp4,video/webm" : "image/jpeg,image/png,image/webp,image/gif"}" style="display:none;" />
          </label>
          <span id="mpStatus" style="font-size:12px;color:var(--adm-muted);"></span>
        </div>
        <div id="mpGrid" class="adm-media-grid" style="min-height:240px;">Đang tải...</div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:14px;">
          <button type="button" class="adm-btn adm-btn--sm" id="mpPrev">&larr; Trước</button>
          <span id="mpPageInfo" style="font-size:12px;color:var(--adm-muted);"></span>
          <button type="button" class="adm-btn adm-btn--sm" id="mpNext">Sau &rarr;</button>
        </div>`,
      footerHtml: `<button type="button" class="adm-btn" data-close-modal>Đóng</button>`,
      onMount: (m) => {
        const grid = m.querySelector("#mpGrid");
        const st = m.querySelector("#mpStatus");
        const pInfo = m.querySelector("#mpPageInfo");
        async function load() {
          grid.innerHTML = '<div class="adm-empty">Đang tải thư viện...</div>';
          try {
            const res = await api(`/api/admin/media?media_type=${encodeURIComponent(mediaType)}&q=${encodeURIComponent(q)}&page=${page}&limit=24`);
            pInfo.textContent = `Trang ${res.page} / ${res.total_pages} (${res.total} tệp)`;
            if (!res.items.length) {
              grid.innerHTML = '<div class="adm-empty" style="grid-column:1/-1;">Chưa có tệp nào phù hợp. Hãy tải file mới lên!</div>';
              return;
            }
            grid.innerHTML = res.items.map((it) => `
              <div class="adm-media-tile" data-url="${esc(it.url)}">
                <div class="adm-media-tile__thumb">
                  ${it.media_type === "video"
                    ? `<video src="${esc(it.url)}" style="width:100%;height:100%;object-fit:cover;"></video>`
                    : `<img src="${esc(it.url)}" alt="${esc(it.alt_text || it.filename)}" loading="lazy" />`}
                </div>
                <div class="adm-media-tile__meta">
                  <div class="adm-media-tile__name" title="${esc(it.filename)}">${esc(it.filename)}</div>
                  <div style="color:var(--adm-muted);">${it.width ? `${it.width}×${it.height}` : fmtBytes(it.size_bytes)}</div>
                </div>
              </div>
            `).join("");
            grid.querySelectorAll(".adm-media-tile").forEach((tile) => {
              tile.onclick = () => {
                const url = tile.getAttribute("data-url");
                closeModal();
                if (onSelect) onSelect(url);
              };
            });
          } catch (e) {
            grid.innerHTML = `<div class="adm-empty">${esc(e.message)}</div>`;
          }
        }
        let timer = null;
        m.querySelector("#mpSearch").oninput = (e) => {
          clearTimeout(timer);
          q = e.target.value;
          page = 1;
          timer = setTimeout(load, 260);
        };
        m.querySelector("#mpPrev").onclick = () => { if (page > 1) { page--; load(); } };
        m.querySelector("#mpNext").onclick = () => { page++; load(); };
        m.querySelector("#mpUploadInput").onchange = async (e) => {
          const files = e.target.files;
          if (!files || !files.length) return;
          st.textContent = "Đang tải lên...";
          const fd = new FormData();
          for (const f of files) fd.append("files", f);
          fd.append("folder", mediaType === "video" ? "videos" : "uploads");
          try {
            const up = await api("/api/admin/media/upload", { method: "POST", body: fd });
            toast(`Đã tải lên ${up.items.length} tệp thành công.`, "ok");
            if (up.items.length === 1 && onSelect) {
              closeModal();
              onSelect(up.items[0].url);
            } else {
              st.textContent = "";
              page = 1;
              load();
            }
          } catch (err) {
            st.textContent = "";
            toast(err.message, "err");
          }
        };
        load();
      },
    });
  }

  // -------------------------------------------------------------------------
  // REUSABLE WYSIWYG RICH TEXT EDITOR (WordPress-style, Zero External CDN)
  // -------------------------------------------------------------------------
  function mountWysiwyg(container, initialHtml, onChange) {
    let htmlMode = false;
    container.innerHTML = `
      <div class="adm-wysiwyg">
        <div class="adm-wysiwyg-bar">
          <button type="button" data-cmd="formatBlock" data-val="H2" title="Tiêu đề H2">H2</button>
          <button type="button" data-cmd="formatBlock" data-val="H3" title="Tiêu đề H3">H3</button>
          <button type="button" data-cmd="formatBlock" data-val="P" title="Đoạn văn">P</button>
          <button type="button" data-cmd="bold" title="In đậm"><b>B</b></button>
          <button type="button" data-cmd="italic" title="In nghiêng"><i>I</i></button>
          <button type="button" data-cmd="underline" title="Gạch chân"><u>U</u></button>
          <button type="button" data-cmd="insertUnorderedList" title="Danh sách chấm">&bull; List</button>
          <button type="button" data-cmd="insertOrderedList" title="Danh sách số">1. List</button>
          <button type="button" data-act="link" title="Chèn liên kết">Link</button>
          <button type="button" data-act="image" title="Chèn ảnh từ Thư viện">Chèn ảnh</button>
          <button type="button" data-act="video" title="Chèn video YouTube">YouTube</button>
          <button type="button" data-act="table" title="Chèn bảng">Bảng</button>
          <button type="button" data-act="toggleHtml" style="margin-left:auto;">HTML</button>
        </div>
        <div class="adm-wysiwyg-area" contenteditable="true"></div>
        <textarea class="adm-textarea" style="display:none;border:0;min-height:240px;font-family:monospace;font-size:12px;"></textarea>
      </div>`;
    const area = container.querySelector(".adm-wysiwyg-area");
    const rawTa = container.querySelector("textarea");
    area.innerHTML = initialHtml || "";
    rawTa.value = initialHtml || "";

    function emit() {
      const val = htmlMode ? rawTa.value : area.innerHTML;
      if (onChange) onChange(val);
    }
    area.addEventListener("input", emit);
    rawTa.addEventListener("input", emit);

    container.querySelectorAll(".adm-wysiwyg-bar button").forEach((btn) => {
      btn.onclick = () => {
        const cmd = btn.getAttribute("data-cmd");
        const val = btn.getAttribute("data-val");
        const act = btn.getAttribute("data-act");
        if (cmd) {
          area.focus();
          document.execCommand(cmd, false, val || null);
          emit();
        } else if (act === "link") {
          const url = prompt("Nhập đường dẫn liên kết (URL):", "https://");
          if (url) { area.focus(); document.execCommand("createLink", false, url); emit(); }
        } else if (act === "image") {
          openMediaPicker({
            mediaType: "image",
            onSelect: (url) => {
              area.focus();
              document.execCommand("insertHTML", false, `<p><img src="${esc(url)}" alt="" /></p>`);
              emit();
            },
          });
        } else if (act === "video") {
          const yt = prompt("Nhập URL hoặc ID video YouTube:");
          if (yt) {
            const m = yt.match(/(?:youtu\.be\/|youtube\.com\/(?:watch\?v=|embed\/|shorts\/))([A-Za-z0-9_-]{11})/);
            const id = m ? m[1] : yt.trim();
            area.focus();
            document.execCommand("insertHTML", false, `<p><iframe width="640" height="360" src="https://www.youtube.com/embed/${esc(id)}" frameborder="0" allowfullscreen></iframe></p>`);
            emit();
          }
        } else if (act === "table") {
          area.focus();
          document.execCommand("insertHTML", false, `<table><thead><tr><th>Thông số</th><th>Chi tiết</th></tr></thead><tbody><tr><td>Mục 1</td><td>Giá trị</td></tr><tr><td>Mục 2</td><td>Giá trị</td></tr></tbody></table><p></p>`);
          emit();
        } else if (act === "toggleHtml") {
          htmlMode = !htmlMode;
          if (htmlMode) {
            rawTa.value = area.innerHTML;
            area.style.display = "none";
            rawTa.style.display = "block";
            btn.style.background = "var(--adm-brand)";
            btn.style.color = "#fff";
          } else {
            area.innerHTML = rawTa.value;
            rawTa.style.display = "none";
            area.style.display = "block";
            btn.style.background = "";
            btn.style.color = "";
          }
          emit();
        }
      };
    });

    return {
      getValue: () => (htmlMode ? rawTa.value : area.innerHTML),
      setValue: (v) => { area.innerHTML = v || ""; rawTa.value = v || ""; },
    };
  }

  // -------------------------------------------------------------------------
  // NAVIGATION MENU STRUCTURE (§4 — All 5 Required Groups)
  // -------------------------------------------------------------------------
  const NAV_GROUPS = [
    {
      label: "TỔNG QUAN",
      items: [
        { key: "dashboard", label: "Dashboard", perm: "dashboard.view" },
        { key: "reports", label: "Báo cáo", perm: "reports.view" },
      ],
    },
    {
      label: "BÁN HÀNG",
      items: [
        { key: "orders", label: "Đơn hàng", perm: "orders.view" },
        { key: "customers", label: "Khách hàng", perm: "customers.view" },
        { key: "inquiries", label: "Yêu cầu tư vấn", perm: "inquiries.manage" },
      ],
    },
    {
      label: "SẢN PHẨM",
      items: [
        { key: "products", label: "Tất cả sản phẩm", perm: "products.view" },
        { key: "product-new", label: "Thêm sản phẩm", perm: "products.create" },
        { key: "pricing", label: "Quản lý giá bán", perm: "pricing.edit" },
        { key: "collections", label: "Danh mục", perm: "collections.manage" },
        { key: "brands", label: "Thương hiệu", perm: "brands.manage" },
        { key: "inventory", label: "Tồn kho & Biến thể", perm: "products.view" },
        { key: "attributes", label: "Thuộc tính sản phẩm", perm: "products.view" },
        { key: "bulk", label: "Sửa hàng loạt & Excel", perm: "products.bulk" },
      ],
    },
    {
      label: "MARKETING",
      items: [
        { key: "promotions", label: "Khuyến mãi & Mã giảm giá", perm: "promotions.manage" },
      ],
    },
    {
      label: "WEBSITE",
      items: [
        { key: "visual-editor", label: "Chỉnh sửa trực quan", perm: "website.edit" },
        { key: "menus", label: "Header & Menu", perm: "menus.manage" },
        { key: "banners", label: "Banner & Slider", perm: "banners.manage" },
        { key: "media", label: "Hình ảnh & Media", perm: "media.manage" },
        { key: "media/global", label: "Quản lý toàn bộ hình ảnh", perm: "media.manage" },
        { key: "videos", label: "Video Shopping", perm: "videos.manage" },
        { key: "showrooms", label: "Showroom", perm: "showrooms.manage" },
        { key: "articles", label: "Bài viết (Tin tức)", perm: "articles.manage" },
        { key: "pages", label: "Trang nội dung", perm: "pages.manage" },
        { key: "theme", label: "Giao diện & Theme", perm: "theme.manage" },
        { key: "seo", label: "SEO & Redirect 301", perm: "seo.manage" },
      ],
    },
    {
      label: "HỆ THỐNG",
      items: [
        { key: "settings", label: "Thông tin shop & Cấu hình", perm: "settings.manage" },
        { key: "users", label: "Tài khoản & Phân quyền", perm: "users.manage" },
        { key: "audit", label: "Nhật ký & Phiên bản", perm: "audit.view" },
        { key: "backup", label: "Sao lưu & Khôi phục", perm: "backup.manage" },
      ],
    },
  ];

  function getRouteLabel(key) {
    for (const g of NAV_GROUPS) {
      for (const it of g.items) {
        if (it.key === key) return `${g.label} / ${it.label}`;
      }
    }
    if (key === "product-edit") return "SẢN PHẨM / Chỉnh sửa sản phẩm";
    if (key === "article-edit") return "WEBSITE / Soạn thảo bài viết";
    if (key === "page-edit") return "WEBSITE / Chỉnh sửa trang nội dung";
    if (key === "media/global") return "WEBSITE / Quản lý toàn bộ hình ảnh";
    return key;
  }

  // -------------------------------------------------------------------------
  // AUTH SCREENS (Login + First-Run Setup)
  // -------------------------------------------------------------------------
  function renderAuthScreen(mode) {
    const root = document.getElementById("adminRoot");
    if (mode === "setup") {
      root.innerHTML = `
        <div class="adm-auth-wrap">
          <div class="adm-auth-card">
            <div class="adm-auth-brand">
              <img src="/assets/images/logo.png" alt="Piano Miền Bắc" />
              <h1>Thiết Lập Tài Khoản Owner</h1>
              <p>Quy trình khởi tạo lần đầu — sẽ tự khóa ngay sau khi tạo Owner.</p>
            </div>
            <form id="admSetupForm">
              <div class="adm-field"><label class="adm-label">Tên đăng nhập Owner *</label><input name="username" class="adm-input" required minlength="3" placeholder="admin" /></div>
              <div class="adm-field"><label class="adm-label">Họ tên hiển thị</label><input name="full_name" class="adm-input" value="Chủ sở hữu Piano Miền Bắc" /></div>
              <div class="adm-field"><label class="adm-label">Email</label><input type="email" name="email" class="adm-input" placeholder="owner@pianomienbac.vn" /></div>
              <div class="adm-field"><label class="adm-label">Mật khẩu *</label><input type="password" name="password" class="adm-input" required minlength="4" /></div>
              <div id="admAuthErr" style="color:var(--adm-danger);font-size:12.5px;margin-bottom:12px;"></div>
              <button type="submit" class="adm-btn adm-btn--primary" style="width:100%;height:38px;">Khởi tạo tài khoản Owner &amp; Vào quản trị</button>
            </form>
          </div>
        </div>`;
      document.getElementById("admSetupForm").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const err = document.getElementById("admAuthErr");
        err.textContent = "";
        try {
          await api("/api/admin/auth/setup", {
            method: "POST",
            json: {
              username: fd.get("username"),
              password: fd.get("password"),
              full_name: fd.get("full_name"),
              email: fd.get("email"),
            },
          });
          window.location.href = "/admin";
        } catch (ex) {
          err.textContent = ex.message;
        }
      };
      return;
    }

    root.innerHTML = `
      <div class="adm-auth-wrap">
        <div class="adm-auth-card">
          <div class="adm-auth-brand">
            <img src="/assets/images/logo.png" alt="Piano Miền Bắc" />
            <h1>Hệ Thống Quản Trị CMS</h1>
            <p>Đăng nhập hệ thống quản trị website &amp; bán hàng</p>
          </div>
          <form id="admLoginForm">
            <div class="adm-field">
              <label class="adm-label" for="admUser">Tên đăng nhập</label>
              <input id="admUser" name="username" class="adm-input" required autocomplete="username" autofocus />
            </div>
            <div class="adm-field">
              <label class="adm-label" for="admPass">Mật khẩu</label>
              <input id="admPass" type="password" name="password" class="adm-input" required autocomplete="current-password" />
            </div>
            <label style="display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--adm-muted);margin-bottom:14px;cursor:pointer;">
              <input type="checkbox" name="remember" value="1" /> Duy trì đăng nhập 7 ngày trên thiết bị này
            </label>
            <div id="admAuthErr" style="color:var(--adm-danger);font-size:12.5px;margin-bottom:12px;"></div>
            <button type="submit" class="adm-btn adm-btn--primary" style="width:100%;height:38px;">Đăng nhập quản trị</button>
          </form>
          <div style="margin-top:18px;padding-top:14px;border-top:1px solid var(--adm-border);text-align:center;font-size:12.5px;">
            <a href="/" style="color:var(--adm-muted);">&larr; Quay lại website Piano Miền Bắc</a>
          </div>
        </div>
      </div>`;
    document.getElementById("admLoginForm").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const err = document.getElementById("admAuthErr");
      err.textContent = "";
      try {
        await api("/api/admin/auth/login", {
          method: "POST",
          json: {
            username: fd.get("username"),
            password: fd.get("password"),
            remember: Boolean(fd.get("remember")),
          },
        });
        window.location.href = "/admin";
      } catch (ex) {
        err.textContent = ex.message;
      }
    };
  }

  // -------------------------------------------------------------------------
  // SHELL RENDERER & ROUTING
  // -------------------------------------------------------------------------
  function renderShell() {
    const root = document.getElementById("adminRoot");
    const navHtml = NAV_GROUPS.map((g) => {
      const visible = g.items.filter((it) => can(it.perm));
      if (!visible.length) return "";
      return `<div class="adm-nav-group">
        <div class="adm-nav-group-label">${esc(g.label)}</div>
        ${visible.map((it) => `
          <button type="button" class="adm-nav-btn" data-nav="${it.key}" title="${esc(it.label)}">
            <span class="adm-nav-dot" style="width:6px;height:6px;border-radius:50%;background:currentColor;opacity:.65;flex-shrink:0;"></span>
            <span class="adm-nav-text">${esc(it.label)}</span>
          </button>
        `).join("")}
      </div>`;
    }).join("");

    root.innerHTML = `
      <div id="admShell" class="adm-shell${state.sidebarCollapsed ? " is-collapsed" : ""}">
        <aside class="adm-sidebar" aria-label="Menu quản trị">
          <div class="adm-sidebar-head">
            <img src="/assets/images/logo-white.png" alt="Piano Miền Bắc" />
            <div>
              <div class="adm-brand-sub">CMS Admin</div>
            </div>
          </div>
          <nav class="adm-nav">${navHtml}</nav>
        </aside>
        <div class="adm-main-col">
          <header class="adm-topbar">
            <div class="adm-topbar-left">
              <button type="button" id="admToggleSidebar" class="adm-btn adm-btn--icon" title="Thu gọn / Mở rộng menu">&#9776;</button>
              <div id="admBreadcrumb" class="adm-breadcrumb"></div>
            </div>
            <div class="adm-global-search">
              <span class="adm-search-ico">&#128269;</span>
              <input id="admGlobalSearchInput" type="search" placeholder="Tìm sản phẩm, SKU, đơn hàng, bài viết..." autocomplete="off" />
              <span class="adm-search-kbd">Ctrl K</span>
              <div id="admGlobalSearchDrop" class="adm-search-dropdown" hidden></div>
            </div>
            <div class="adm-topbar-right">
              <span id="admSavePill" class="adm-save-pill"></span>
              ${can("products.create") ? `<button type="button" class="adm-btn adm-btn--primary adm-btn--sm" id="admQuickAddProd">+ Sản phẩm</button>` : ""}
              <a href="/" target="_blank" class="adm-btn adm-btn--sm" title="Mở website khách hàng">Xem web &nearr;</a>
              <button type="button" id="admToggleTheme" class="adm-btn adm-btn--icon" title="Chuyển Light / Dark Mode">${state.darkMode ? "&#9728;" : "&#9790;"}</button>
              <button type="button" id="admProfileBtn" class="adm-btn adm-btn--sm" title="Tài khoản">${esc(state.user.username)} (${esc(state.user.role_code)})</button>
            </div>
          </header>
          <main id="admContent" class="adm-content"></main>
        </div>
      </div>`;

    document.getElementById("admToggleSidebar").onclick = () => {
      const sh = document.getElementById("admShell");
      if (window.innerWidth <= 860) {
        sh.classList.toggle("is-mobile-open");
      } else {
        state.sidebarCollapsed = !state.sidebarCollapsed;
        sh.classList.toggle("is-collapsed", state.sidebarCollapsed);
        localStorage.setItem("pmb_adm_col", state.sidebarCollapsed ? "1" : "0");
      }
    };

    document.getElementById("admToggleTheme").onclick = (e) => {
      state.darkMode = !state.darkMode;
      document.documentElement.classList.toggle("adm-dark", state.darkMode);
      localStorage.setItem("pmb_adm_dark", state.darkMode ? "1" : "0");
      e.currentTarget.innerHTML = state.darkMode ? "&#9728;" : "&#9790;";
    };

    const qAdd = document.getElementById("admQuickAddProd");
    if (qAdd) qAdd.onclick = () => navigate("product-new");

    document.getElementById("admProfileBtn").onclick = openProfileModal;

    root.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.onclick = () => {
        const sh = document.getElementById("admShell");
        sh.classList.remove("is-mobile-open");
        navigate(btn.getAttribute("data-nav"));
      };
    });

    wireGlobalSearch();
    wireShortcuts();
  }

  function openProfileModal() {
    openModal({
      title: `Tài khoản: ${state.user.full_name || state.user.username}`,
      bodyHtml: `
        <div style="margin-bottom:16px;padding:12px;background:var(--adm-surface-2);border:1px solid var(--adm-border);font-size:13px;">
          <div><strong>Tên đăng nhập:</strong> ${esc(state.user.username)}</div>
          <div><strong>Vai trò:</strong> ${esc(state.user.role_name)}</div>
          <div><strong>Email:</strong> ${esc(state.user.email || "—")}</div>
        </div>
        <h4 style="margin:0 0 10px;">Đổi mật khẩu</h4>
        <form id="admChPassForm">
          <div class="adm-field"><label class="adm-label">Mật khẩu hiện tại *</label><input type="password" name="cur" class="adm-input" required /></div>
          <div class="adm-field"><label class="adm-label">Mật khẩu mới *</label><input type="password" name="nw" class="adm-input" required minlength="4" /></div>
          <button type="submit" class="adm-btn adm-btn--primary">Cập nhật mật khẩu</button>
        </form>`,
      footerHtml: `
        <button type="button" class="adm-btn adm-btn--danger" id="admLogoutBtn">Đăng xuất</button>
        <button type="button" class="adm-btn" data-close-modal>Đóng</button>`,
      onMount: (m) => {
        m.querySelector("#admLogoutBtn").onclick = async () => {
          try { await api("/api/admin/auth/logout", { method: "POST" }); } catch (_) {}
          window.location.href = "/admin/login";
        };
        m.querySelector("#admChPassForm").onsubmit = async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target);
          try {
            await api("/api/admin/auth/change-password", {
              method: "POST",
              json: { current_password: fd.get("cur"), new_password: fd.get("nw") },
            });
            toast("Đã đổi mật khẩu thành công!", "ok");
            closeModal();
          } catch (err) {
            toast(err.message, "err");
          }
        };
      },
    });
  }

  function wireGlobalSearch() {
    const inp = document.getElementById("admGlobalSearchInput");
    const drop = document.getElementById("admGlobalSearchDrop");
    if (!inp || !drop) return;
    let timer = null;
    inp.oninput = () => {
      clearTimeout(timer);
      const q = inp.value.trim();
      if (!q) { drop.hidden = true; return; }
      timer = setTimeout(async () => {
        try {
          const res = await api(`/api/admin/search?q=${encodeURIComponent(q)}`);
          let html = "";
          if (res.products.length) {
            html += `<div class="adm-search-sec">Sản phẩm (${res.products.length})</div>`;
            html += res.products.map((p) => `<div class="adm-search-hit" data-go="product-edit" data-id="${p.id}"><span>${esc(p.title)} <small style="color:var(--adm-muted)">${esc(p.sku)}</small></span><strong>${fmtVnd(p.price_vnd)}</strong></div>`).join("");
          }
          if (res.orders.length) {
            html += `<div class="adm-search-sec">Đơn hàng (${res.orders.length})</div>`;
            html += res.orders.map((o) => `<div class="adm-search-hit" data-go="orders" data-id="${o.id}"><span>${esc(o.order_code)} — ${esc(o.customer_name)}</span><strong>${fmtVnd(o.total_vnd)}</strong></div>`).join("");
          }
          if (res.collections.length) {
            html += `<div class="adm-search-sec">Danh mục</div>`;
            html += res.collections.map((c) => `<div class="adm-search-hit" data-go="collections" data-id="${c.id}"><span>${esc(c.title)}</span><small>${esc(c.handle)}</small></div>`).join("");
          }
          if (res.articles.length) {
            html += `<div class="adm-search-sec">Bài viết</div>`;
            html += res.articles.map((a) => `<div class="adm-search-hit" data-go="article-edit" data-id="${a.id}"><span>${esc(a.title)}</span><small>${esc(a.category)}</small></div>`).join("");
          }
          if (!html) html = `<div style="padding:14px;text-align:center;color:var(--adm-muted);">Không tìm thấy kết quả cho "${esc(q)}"</div>`;
          drop.innerHTML = html;
          drop.hidden = false;
          drop.querySelectorAll(".adm-search-hit").forEach((el) => {
            el.onclick = () => {
              drop.hidden = true;
              inp.value = "";
              navigate(el.getAttribute("data-go"), { id: Number(el.getAttribute("data-id")) });
            };
          });
        } catch (_) {}
      }, 220);
    };
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".adm-global-search")) drop.hidden = true;
    });
  }

  function wireShortcuts() {
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        const inp = document.getElementById("admGlobalSearchInput");
        if (inp) { inp.focus(); inp.select(); }
      }
      if (e.key === "Escape") closeModal();
    });
  }

  async function navigate(route, params) {
    if (state.dirty) {
      const ok = await confirmDialog({
        title: "Thay đổi chưa được lưu",
        message: "Bạn có thay đổi chưa lưu trên trang hiện tại. Bạn có chắc muốn rời đi không?",
        confirmText: "Rời trang",
        danger: true,
      });
      if (!ok) return;
      setDirty(false);
    }
    state.route = route || "dashboard";
    state.routeParams = params || {};

    const hash = route + (params && params.id ? "/" + params.id : "");
    if (route === "media/global") {
      if (window.location.pathname !== "/admin/media/global") {
        history.replaceState(null, "", "/admin/media/global");
      }
    } else if (window.location.pathname !== "/admin" || window.location.hash !== "#" + hash) {
      history.replaceState(null, "", "/admin#" + hash);
    }

    document.querySelectorAll("[data-nav]").forEach((b) => {
      const k = b.getAttribute("data-nav");
      const active = k === route || (route === "product-edit" && k === "products") || (route === "article-edit" && k === "articles") || (route === "page-edit" && k === "pages");
      b.classList.toggle("is-active", active);
    });

    const bc = document.getElementById("admBreadcrumb");
    if (bc) {
      const parts = getRouteLabel(route).split(" / ");
      bc.innerHTML = parts.length > 1
        ? `<span>${esc(parts[0])}</span> <span>/</span> <strong>${esc(parts[1])}</strong>`
        : `<strong>${esc(parts[0])}</strong>`;
    }

    const content = document.getElementById("admContent");
    content.classList.toggle("is-fullbleed", route === "visual-editor");
    content.innerHTML = '<div class="adm-empty">Đang tải dữ liệu...</div>';

    const handler = state.views[route];
    if (typeof handler === "function") {
      try {
        await handler(content, state.routeParams);
      } catch (err) {
        content.innerHTML = `<div class="adm-card"><div class="adm-card-body"><strong style="color:var(--adm-danger);">Lỗi tải module:</strong> ${esc(err.message)}</div></div>`;
      }
    } else {
      content.innerHTML = `<div class="adm-empty">Module "${esc(route)}" đang cập nhật.</div>`;
    }
  }

  function registerView(key, fn) {
    state.views[key] = fn;
  }

  async function boot() {
    const path = window.location.pathname;
    try {
      const st = await api("/api/admin/auth/status");
      state.needsSetup = st.needs_setup;
      if (st.needs_setup || path === "/admin/setup") {
        renderAuthScreen("setup");
        return;
      }
      if (!st.authenticated || path === "/admin/login") {
        renderAuthScreen("login");
        return;
      }
      state.user = st.user;
      state.csrfToken = st.csrf_token || "";
      renderShell();

      // Determine initial route from hash or subpath
      let initRoute = "dashboard";
      let initParams = {};
      if (window.location.hash && window.location.hash.length > 1) {
        const segs = window.location.hash.slice(1).split("/");
        initRoute = segs[0] || "dashboard";
        if (segs[1]) initParams.id = Number(segs[1]) || segs[1];
      } else if (path.startsWith("/admin/") && path.length > 7) {
        const cleanSub = path.slice(7).replace(/\/+$/, "");
        const seg = cleanSub.split("/")[0];
        if (state.views[cleanSub]) initRoute = cleanSub;
        else if (state.views[seg]) initRoute = seg;
      }
      await navigate(initRoute, initParams);
    } catch (err) {
      document.getElementById("adminRoot").innerHTML = `<div class="adm-auth-wrap"><div class="adm-auth-card"><h2>Lỗi kết nối CMS</h2><p>${esc(err.message)}</p></div></div>`;
    }
  }

  window.PMBAdmin = {
    state,
    esc,
    fmtVnd,
    fmtNum,
    fmtDate,
    fmtBytes,
    can,
    api,
    toast,
    setDirty,
    setSaveStatus,
    openModal,
    closeModal,
    confirmDialog,
    openMediaPicker,
    mountWysiwyg,
    navigate,
    registerView,
    boot,
  };
})();
