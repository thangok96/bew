/* ==========================================================================
   PIANO MIỀN BẮC CMS — WEBSITE, VISUAL EDITOR, MEDIA & CONTENT MODULES
   Visual Website Editor (3-Pane Live Preview), Theme Settings, Header & Menus,
   Banners & Sliders, Media Library (Transform/Usage/Replace), Video Shopping,
   Showrooms, Articles (1,308+), Static Pages, SEO & 301 Redirects
   ========================================================================== */
(function () {
  "use strict";
  const A = window.PMBAdmin;
  const { esc, fmtNum, fmtDate, fmtBytes, api, toast, navigate, openModal, closeModal, confirmDialog, openMediaPicker, mountWysiwyg, setDirty, setSaveStatus } = A;

  // -------------------------------------------------------------------------
  // 1. 3-PANE VISUAL WEBSITE EDITOR (§11 — Shopify Theme Editor Architecture)
  // -------------------------------------------------------------------------
  A.registerView("visual-editor", async (el) => {
    const [secRes, colRes, setRes] = await Promise.all([
      api("/api/admin/sections?page_key=home"),
      api("/api/admin/collections"),
      api("/api/admin/settings"),
    ]);

    let sections = (secRes.items || []).map((s) => ({
      id: s.id,
      section_key: s.section_key,
      section_type: s.section_type,
      title: s.title,
      sort_order: s.draft_sort_order != null ? s.draft_sort_order : s.sort_order,
      is_visible: s.draft_is_visible != null ? Boolean(s.draft_is_visible) : Boolean(s.is_visible),
      settings: s.draft_settings ? JSON.parse(JSON.stringify(s.draft_settings)) : JSON.parse(JSON.stringify(s.settings || {})),
    }));
    let siteSettings = { ...(setRes.settings || {}) };
    let selectedMode = "section"; // section | header | footer
    let selectedSecId = sections[0] ? sections[0].id : null;
    let viewport = "desktop"; // desktop | tablet | mobile
    const undoStack = [JSON.stringify(sections)];
    const redoStack = [];

    function pushHistory() {
      const snap = JSON.stringify(sections);
      if (undoStack[undoStack.length - 1] !== snap) {
        undoStack.push(snap);
        if (undoStack.length > 30) undoStack.shift();
        redoStack.length = 0;
      }
      setDirty(true);
    }

    function reloadIframe() {
      const fr = el.querySelector("#veIframe");
      if (fr) fr.src = `/?preview_draft=1&editor=1&_t=${Date.now()}`;
    }

    async function saveDraftAndPreview() {
      setSaveStatus("saving", "Đang lưu nháp...");
      const payload = sections.map((s, idx) => ({
        id: s.id, title: s.title, sort_order: idx + 1, is_visible: s.is_visible, settings: s.settings,
      }));
      await api("/api/admin/sections/save", { method: "POST", json: { items: payload, publish_immediately: false } });
      setSaveStatus("saved", "Đã lưu bản nháp");
      reloadIframe();
    }

    el.innerHTML = `
      <div class="adm-ve-shell">
        <div class="adm-ve-left">
          <div class="adm-ve-pane-head">
            <span>Cấu trúc Trang chủ</span>
            <button type="button" class="adm-btn adm-btn--sm adm-btn--primary" id="veAddSec">+ Section</button>
          </div>
          <div style="padding:8px 10px;border-bottom:1px solid var(--adm-border);display:flex;gap:6px;">
            <button type="button" class="adm-btn adm-btn--sm" id="vePickHeader" style="flex:1;">Header &amp; Logo</button>
            <button type="button" class="adm-btn adm-btn--sm" id="vePickFooter" style="flex:1;">Footer</button>
          </div>
          <div id="veSecList" style="flex:1;overflow-y:auto;"></div>
          <div style="padding:10px;border-top:1px solid var(--adm-border);display:flex;flex-direction:column;gap:6px;">
            <button type="button" class="adm-btn adm-btn--sm" id="veGoBanners">Quản lý chi tiết Hero Slider &rarr;</button>
            <button type="button" class="adm-btn adm-btn--sm" id="veGoTheme">Chỉnh Màu sắc / Font chữ &rarr;</button>
            <button type="button" class="adm-btn adm-btn--sm" id="veResetDef" style="color:var(--adm-danger);">Khôi phục mặc định</button>
          </div>
        </div>

        <div class="adm-ve-center">
          <div class="adm-ve-toolbar">
            <div style="display:flex;gap:6px;">
              <button type="button" class="adm-btn adm-btn--sm ve-vp is-active" data-vp="desktop">Desktop</button>
              <button type="button" class="adm-btn adm-btn--sm ve-vp" data-vp="tablet">Tablet</button>
              <button type="button" class="adm-btn adm-btn--sm ve-vp" data-vp="mobile">Mobile</button>
              <span style="font-size:12px;color:var(--adm-muted);align-self:center;margin-left:6px;">Click trực tiếp lên thành phần trong preview để chỉnh sửa</span>
            </div>
            <div style="display:flex;gap:6px;">
              <button type="button" class="adm-btn adm-btn--sm" id="veUndo" title="Hoàn tác">&#8630; Undo</button>
              <button type="button" class="adm-btn adm-btn--sm" id="veRedo" title="Làm lại">&#8631; Redo</button>
              <button type="button" class="adm-btn adm-btn--sm" id="veSaveDraft">Lưu nháp &amp; Xem trước</button>
              <button type="button" class="adm-btn adm-btn--sm adm-btn--primary" id="vePublish">Xuất bản ngay</button>
            </div>
          </div>
          <div class="adm-ve-viewport-wrap">
            <iframe id="veIframe" class="adm-ve-iframe" src="/?preview_draft=1&editor=1" title="Xem trước trực tiếp website Piano Miền Bắc"></iframe>
          </div>
        </div>

        <div class="adm-ve-right">
          <div class="adm-ve-pane-head"><span id="veInspTitle">Thuộc tính mục đang chọn</span></div>
          <div id="veInspector" style="padding:14px;flex:1;overflow-y:auto;"></div>
        </div>
      </div>`;

    function renderSecList() {
      const box = el.querySelector("#veSecList");
      box.innerHTML = sections.map((s, idx) => `
        <div class="adm-ve-sec-item${selectedMode==="section" && selectedSecId===s.id ? " is-active" : ""}${!s.is_visible ? " is-hidden-sec" : ""}" draggable="true" data-sid="${s.id}" data-idx="${idx}">
          <span class="adm-drag-handle">&#9776;</span>
          <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(s.title)}</span>
          <button type="button" class="adm-btn adm-btn--ghost adm-btn--sm ve-vis" data-sid="${s.id}" title="${s.is_visible?"Ẩn section":"Hiện section"}">${s.is_visible ? "&#128065;" : "&#8856;"}</button>
          <button type="button" class="adm-btn adm-btn--ghost adm-btn--sm ve-dup" data-sid="${s.id}" title="Nhân bản">&#10697;</button>
        </div>`).join("");

      let dragIdx = null;
      box.querySelectorAll(".adm-ve-sec-item").forEach((row) => {
        const sid = Number(row.getAttribute("data-sid"));
        row.onclick = (e) => {
          if (e.target.closest("button")) return;
          selectedMode = "section";
          selectedSecId = sid;
          renderSecList();
          renderInspector();
          const sObj = sections.find((x) => x.id === sid);
          const fr = el.querySelector("#veIframe");
          if (fr && fr.contentWindow && sObj) {
            fr.contentWindow.postMessage({ type: "pmb-editor-highlight", sectionKey: sObj.section_key }, "*");
          }
        };
        row.ondragstart = () => { dragIdx = Number(row.getAttribute("data-idx")); };
        row.ondragover = (e) => e.preventDefault();
        row.ondrop = async (e) => {
          e.preventDefault();
          const dropIdx = Number(row.getAttribute("data-idx"));
          if (dragIdx == null || dragIdx === dropIdx) return;
          const [moved] = sections.splice(dragIdx, 1);
          sections.splice(dropIdx, 0, moved);
          pushHistory();
          renderSecList();
          await saveDraftAndPreview();
        };
      });
      box.querySelectorAll(".ve-vis").forEach((b) => {
        b.onclick = async () => {
          const s = sections.find((x) => x.id === Number(b.getAttribute("data-sid")));
          if (!s) return;
          s.is_visible = !s.is_visible;
          pushHistory();
          renderSecList();
          await saveDraftAndPreview();
        };
      });
      box.querySelectorAll(".ve-dup").forEach((b) => {
        b.onclick = async () => {
          await api(`/api/admin/sections/${b.getAttribute("data-sid")}/duplicate`, { method: "POST" });
          toast("Đã nhân bản section.", "ok");
          navigate("visual-editor");
        };
      });
    }

    function renderInspector() {
      const insp = el.querySelector("#veInspector");
      const titleEl = el.querySelector("#veInspTitle");

      if (selectedMode === "header" || selectedMode === "footer") {
        titleEl.textContent = selectedMode === "header" ? "Header, Logo & Thương hiệu" : "Footer & Thông tin doanh nghiệp";
        insp.innerHTML = `
          <div class="adm-field"><label class="adm-label">Tên thương hiệu</label><input id="veBizName" class="adm-input" value="${esc(siteSettings.business_name || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Dòng phụ (Tagline / Năm thành lập)</label><input id="veTagline" class="adm-input" value="${esc(siteSettings.tagline || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Logo chính (Header)</label>
            <div style="display:flex;gap:6px;"><input id="veLogo" class="adm-input" value="${esc(siteSettings.logo_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="vePickLogo">Chọn ảnh</button></div>
          </div>
          <div class="adm-field"><label class="adm-label">Hotline chính (tự đồng bộ toàn web)</label><input id="veHotline" class="adm-input" value="${esc(siteSettings.hotline || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Email liên hệ</label><input id="veEmail" class="adm-input" value="${esc(siteSettings.email || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Bản quyền Footer</label><input id="veCopy" class="adm-input" value="${esc(siteSettings.copyright || "")}" /></div>
          <label style="display:flex;align-items:center;gap:8px;margin-bottom:12px;"><input type="checkbox" id="veFloat" ${siteSettings.floating_contact_enabled!==false?"checked":""} /> Hiển thị thanh nút liên hệ nổi bên phải</label>
          <button type="button" class="adm-btn adm-btn--primary" style="width:100%;" id="veSaveSiteSet">Lưu &amp; Cập nhật Preview</button>
          <button type="button" class="adm-btn" style="width:100%;margin-top:8px;" id="veGoMenus">Mở trình chỉnh sửa Menu chi tiết &rarr;</button>`;
        insp.querySelector("#vePickLogo").onclick = () => openMediaPicker({ onSelect: (u) => { insp.querySelector("#veLogo").value = u; } });
        insp.querySelector("#veGoMenus").onclick = () => navigate("menus");
        insp.querySelector("#veSaveSiteSet").onclick = async () => {
          const patch = {
            business_name: insp.querySelector("#veBizName").value,
            tagline: insp.querySelector("#veTagline").value,
            logo_url: insp.querySelector("#veLogo").value,
            hotline: insp.querySelector("#veHotline").value,
            email: insp.querySelector("#veEmail").value,
            copyright: insp.querySelector("#veCopy").value,
            floating_contact_enabled: insp.querySelector("#veFloat").checked,
          };
          await api("/api/admin/settings", { method: "PATCH", json: patch });
          Object.assign(siteSettings, patch);
          toast("Đã cập nhật Header/Footer & đồng bộ toàn website!", "ok");
          reloadIframe();
        };
        return;
      }

      const sec = sections.find((x) => x.id === selectedSecId);
      if (!sec) { insp.innerHTML = '<div class="adm-empty">Chọn một section bên trái hoặc click trực tiếp trên website preview.</div>'; return; }
      titleEl.textContent = sec.title;
      const cfg = sec.settings || {};

      let specificHtml = "";
      if (sec.section_type === "hero_slider") {
        specificHtml = `
          <div class="adm-field"><label class="adm-label">Chiều cao Hero Banner (px, 460–760)</label><input type="number" class="adm-input ve-cfg" data-k="height" min="460" max="760" value="${cfg.height || 636}" /></div>
          <div class="adm-field"><label class="adm-label">Thời gian chuyển slide (ms)</label><input type="number" class="adm-input ve-cfg" data-k="autoplay_ms" min="2000" max="15000" step="500" value="${cfg.autoplay_ms || 6000}" /></div>
          <button type="button" class="adm-btn adm-btn--dark" style="width:100%;margin-bottom:10px;" id="veEditSlides">Chỉnh sửa từng Slide ảnh &amp; nội dung &rarr;</button>`;
      } else if (sec.section_type === "product_row") {
        specificHtml = `
          <div class="adm-field"><label class="adm-label">Nhãn nhỏ phía trên (Eyebrow)</label><input class="adm-input ve-cfg" data-k="eyebrow" value="${esc(cfg.eyebrow || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Tiêu đề Section</label><input class="adm-input ve-cfg" data-k="heading" value="${esc(cfg.heading || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Nguồn danh mục sản phẩm</label>
            <select class="adm-select ve-cfg" data-k="collection_handle">
              ${(colRes.items || []).map((c) => `<option value="${esc(c.handle)}" ${cfg.collection_handle===c.handle?"selected":""}>${esc(c.title)} (${c.product_count})</option>`).join("")}
            </select>
          </div>
          <div class="adm-field"><label class="adm-label">Số sản phẩm hiển thị (4 / 8 / 12)</label><input type="number" class="adm-input ve-cfg" data-k="limit" min="2" max="16" value="${cfg.limit || 8}" /></div>
          <div class="adm-field"><label class="adm-label">Nội dung nút “Xem tất cả”</label><input class="adm-input ve-cfg" data-k="cta_text" value="${esc(cfg.cta_text || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Liên kết nút</label><input class="adm-input ve-cfg" data-k="cta_href" value="${esc(cfg.cta_href || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Màu nền section</label><select class="adm-select ve-cfg" data-k="surface"><option value="white" ${cfg.surface!=="surface"?"selected":""}>Trắng (#FFFFFF)</option><option value="surface" ${cfg.surface==="surface"?"selected":""}>Xám nhạt (#F5F5F5)</option></select></div>`;
      } else if (sec.section_type === "category_showcase") {
        const tiles = cfg.tiles || [];
        specificHtml = `
          <div class="adm-field"><label class="adm-label">Tiêu đề khu vực danh mục</label><input class="adm-input ve-cfg" data-k="heading" value="${esc(cfg.heading || "")}" /></div>
          <div style="font-size:12px;font-weight:700;margin-bottom:8px;">Các ô danh mục nổi bật (${tiles.length})</div>
          ${tiles.map((t, i) => `
            <div style="padding:8px;border:1px solid var(--adm-border);margin-bottom:8px;background:var(--adm-surface-2);">
              <input class="adm-input ve-tile" data-i="${i}" data-f="title" value="${esc(t.title)}" style="margin-bottom:5px;height:28px;" placeholder="Tên danh mục" />
              <input class="adm-input ve-tile" data-i="${i}" data-f="href" value="${esc(t.href)}" style="margin-bottom:5px;height:28px;" placeholder="Liên kết" />
              <div style="display:flex;gap:5px;"><input class="adm-input ve-tile" data-i="${i}" data-f="image" value="${esc(t.image)}" style="height:28px;" /><button type="button" class="adm-btn adm-btn--sm ve-tile-pick" data-i="${i}">Ảnh</button></div>
            </div>`).join("")}`;
      } else if (sec.section_type === "rich_banner") {
        specificHtml = `
          <div class="adm-field"><label class="adm-label">Nhãn nhỏ</label><input class="adm-input ve-cfg" data-k="eyebrow" value="${esc(cfg.eyebrow || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Tiêu đề</label><input class="adm-input ve-cfg" data-k="heading" value="${esc(cfg.heading || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Nội dung</label><textarea class="adm-textarea ve-cfg" data-k="body">${esc(cfg.body || "")}</textarea></div>
          <div class="adm-field"><label class="adm-label">Nội dung nút CTA</label><input class="adm-input ve-cfg" data-k="cta_text" value="${esc(cfg.cta_text || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Liên kết CTA</label><input class="adm-input ve-cfg" data-k="cta_href" value="${esc(cfg.cta_href || "")}" /></div>
          <div class="adm-grid-2">
            <div class="adm-field"><label class="adm-label">Màu nền</label><input type="color" class="adm-input ve-cfg" data-k="bg_color" value="${cfg.bg_color || "#191919"}" /></div>
            <div class="adm-field"><label class="adm-label">Màu chữ</label><input type="color" class="adm-input ve-cfg" data-k="text_color" value="${cfg.text_color || "#FFFFFF"}" /></div>
          </div>`;
      } else {
        specificHtml = `
          <div class="adm-field"><label class="adm-label">Nhãn nhỏ (Eyebrow)</label><input class="adm-input ve-cfg" data-k="eyebrow" value="${esc(cfg.eyebrow || "")}" /></div>
          <div class="adm-field"><label class="adm-label">Tiêu đề hiển thị</label><input class="adm-input ve-cfg" data-k="heading" value="${esc(cfg.heading || sec.title)}" /></div>
          <div class="adm-field"><label class="adm-label">Nền section</label><select class="adm-select ve-cfg" data-k="surface"><option value="white" ${cfg.surface!=="surface"?"selected":""}>Trắng</option><option value="surface" ${cfg.surface==="surface"?"selected":""}>Xám nhạt</option></select></div>`;
      }

      insp.innerHTML = `
        <div class="adm-field"><label class="adm-label">Tên mục trong danh sách</label><input id="veSecTitle" class="adm-input" value="${esc(sec.title)}" /></div>
        <label style="display:flex;align-items:center;gap:8px;margin-bottom:14px;"><input type="checkbox" id="veSecVis" ${sec.is_visible?"checked":""} /> Hiển thị section này</label>
        ${specificHtml}
        <div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--adm-border);display:flex;gap:8px;">
          <button type="button" class="adm-btn adm-btn--primary" style="flex:1;" id="veApplyPreview">Cập nhật Preview</button>
          <button type="button" class="adm-btn adm-btn--danger" id="veDelSec">Xóa</button>
        </div>`;

      const editSl = insp.querySelector("#veEditSlides"); if (editSl) editSl.onclick = () => navigate("banners");
      insp.querySelector("#veSecTitle").oninput = (e) => { sec.title = e.target.value; pushHistory(); renderSecList(); };
      insp.querySelector("#veSecVis").onchange = (e) => { sec.is_visible = e.target.checked; pushHistory(); renderSecList(); };
      insp.querySelectorAll(".ve-cfg").forEach((inp) => {
        inp.oninput = inp.onchange = () => {
          const k = inp.getAttribute("data-k");
          sec.settings[k] = inp.type === "number" ? (parseInt(inp.value, 10) || 0) : inp.value;
          pushHistory();
        };
      });
      insp.querySelectorAll(".ve-tile").forEach((inp) => {
        inp.oninput = () => {
          const i = Number(inp.getAttribute("data-i"));
          const f = inp.getAttribute("data-f");
          sec.settings.tiles[i][f] = inp.value;
          pushHistory();
        };
      });
      insp.querySelectorAll(".ve-tile-pick").forEach((b) => {
        b.onclick = () => openMediaPicker({ onSelect: (u) => { sec.settings.tiles[Number(b.getAttribute("data-i"))].image = u; pushHistory(); renderInspector(); } });
      });
      insp.querySelector("#veApplyPreview").onclick = saveDraftAndPreview;
      insp.querySelector("#veDelSec").onclick = async () => {
        if (!await confirmDialog({ title: "Xóa section này?", message: `Xóa "${sec.title}" khỏi trang chủ?`, confirmText: "Xóa", danger: true })) return;
        await api(`/api/admin/sections/${sec.id}`, { method: "DELETE" });
        sections = sections.filter((x) => x.id !== sec.id);
        selectedSecId = sections[0] ? sections[0].id : null;
        renderSecList(); renderInspector(); reloadIframe();
      };
    }

    renderSecList();
    renderInspector();

    // Listen to click-to-edit events directly from the live website preview iframe!
    const onIframeMsg = (e) => {
      if (!e.data || e.data.type !== "pmb-editor-select") return;
      if (e.data.area === "header" || e.data.area === "menu") {
        selectedMode = "header";
      } else if (e.data.area === "footer" || e.data.area === "settings") {
        selectedMode = "footer";
      } else if (e.data.sectionKey) {
        const found = sections.find((s) => s.section_key === e.data.sectionKey);
        if (found) { selectedMode = "section"; selectedSecId = found.id; }
      }
      renderSecList();
      renderInspector();
    };
    window.addEventListener("message", onIframeMsg);

    el.querySelector("#vePickHeader").onclick = () => { selectedMode = "header"; renderSecList(); renderInspector(); };
    el.querySelector("#vePickFooter").onclick = () => { selectedMode = "footer"; renderSecList(); renderInspector(); };
    el.querySelector("#veGoBanners").onclick = () => navigate("banners");
    el.querySelector("#veGoTheme").onclick = () => navigate("theme");

    el.querySelectorAll(".ve-vp").forEach((b) => {
      b.onclick = () => {
        viewport = b.getAttribute("data-vp");
        const fr = el.querySelector("#veIframe");
        fr.className = "adm-ve-iframe" + (viewport === "tablet" ? " is-tablet" : viewport === "mobile" ? " is-mobile" : "");
      };
    });

    el.querySelector("#veUndo").onclick = async () => {
      if (undoStack.length <= 1) { toast("Không còn thao tác để hoàn tác."); return; }
      redoStack.push(undoStack.pop());
      sections = JSON.parse(undoStack[undoStack.length - 1]);
      renderSecList(); renderInspector(); await saveDraftAndPreview();
    };
    el.querySelector("#veRedo").onclick = async () => {
      if (!redoStack.length) { toast("Không có thao tác để làm lại."); return; }
      const snap = redoStack.pop();
      undoStack.push(snap);
      sections = JSON.parse(snap);
      renderSecList(); renderInspector(); await saveDraftAndPreview();
    };
    el.querySelector("#veSaveDraft").onclick = async () => { await saveDraftAndPreview(); toast("Đã lưu bản nháp & làm mới preview.", "ok"); };
    el.querySelector("#vePublish").onclick = async () => {
      setSaveStatus("saving", "Đang xuất bản...");
      const payload = sections.map((s, idx) => ({ id: s.id, title: s.title, sort_order: idx + 1, is_visible: s.is_visible, settings: s.settings }));
      await api("/api/admin/sections/save", { method: "POST", json: { items: payload, publish_immediately: true } });
      setSaveStatus("saved", "Đã xuất bản!");
      setDirty(false);
      toast("Đã xuất bản giao diện mới lên website công khai!", "ok");
      reloadIframe();
    };
    el.querySelector("#veResetDef").onclick = async () => {
      if (!await confirmDialog({ title: "Khôi phục bố cục mặc định?", message: "Khôi phục toàn bộ section trang chủ về thiết kế Flagship ban đầu?", confirmText: "Khôi phục", danger: true })) return;
      await api("/api/admin/sections/reset-default", { method: "POST" });
      setDirty(false);
      toast("Đã khôi phục bố cục mặc định.", "ok");
      navigate("visual-editor");
    };
    el.querySelector("#veAddSec").onclick = () => {
      openModal({
        title: "Thêm Section mới vào Trang chủ",
        bodyHtml: `<form id="veAddForm">
          <div class="adm-field"><label class="adm-label">Loại section</label>
            <select name="section_type" class="adm-select">
              <option value="product_row">Hàng sản phẩm theo danh mục</option>
              <option value="rich_banner">Banner thông báo / Khuyến mãi tùy chỉnh</option>
              <option value="promo_grid">Lưới chương trình khuyến mãi</option>
              <option value="service_pillars">Cam kết dịch vụ</option>
              <option value="latest_blogs">Tin tức mới nhất</option>
            </select>
          </div>
          <div class="adm-field"><label class="adm-label">Tiêu đề section *</label><input name="title" class="adm-input" required value="Bộ Sưu Tập Đề Xuất" /></div>
        </form>`,
        footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="veAddConfirm">Thêm section</button>`,
        onMount: (m) => {
          m.querySelector("#veAddConfirm").onclick = async () => {
            const fd = new FormData(m.querySelector("#veAddForm"));
            const st = fd.get("section_type");
            const tt = String(fd.get("title") || "Section mới");
            const defaultCfg = st === "product_row" ? { heading: tt, eyebrow: "Tuyển chọn", collection_handle: "dan-piano-co", limit: 4 } : { heading: tt, eyebrow: "Piano Miền Bắc", body: "Nội dung giới thiệu nổi bật.", cta_text: "Khám phá ngay", cta_href: "/collections/all" };
            await api("/api/admin/sections", { method: "POST", json: { page_key: "home", section_type: st, title: tt, settings: defaultCfg } });
            closeModal();
            toast("Đã thêm section mới.", "ok");
            navigate("visual-editor");
          };
        },
      });
    };
  });

  // -------------------------------------------------------------------------
  // 2. THEME & DESIGN SYSTEM SETTINGS (§21)
  // -------------------------------------------------------------------------
  A.registerView("theme", async (el) => {
    const res = await api("/api/admin/theme");
    const s = { ...(res.active ? res.active.settings : res.defaults) };

    el.innerHTML = `
      <div class="adm-page-head">
        <div><h1 class="adm-page-title">Giao diện &amp; Design System</h1><div class="adm-page-sub">Tùy chỉnh màu thương hiệu, font chữ, lưới sản phẩm và lưu Preset — không cần chỉnh CSS</div></div>
        <div class="adm-page-actions">
          <button type="button" class="adm-btn" id="thReset">Khôi phục Theme Flagship mặc định</button>
          <button type="button" class="adm-btn adm-btn--primary" id="thSave">Lưu &amp; Áp dụng lên website</button>
        </div>
      </div>
      <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Bộ Preset giao diện đã lưu</h2></div><div class="adm-card-body" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
        ${(res.presets || []).map((pr) => `
          <div style="padding:10px 14px;border:1px solid ${pr.is_active?"var(--adm-brand)":"var(--adm-border)"};display:flex;align-items:center;gap:10px;">
            <strong>${esc(pr.label || pr.preset_name)}</strong>
            ${pr.is_active ? '<span class="adm-badge adm-badge--ok">Đang dùng</span>' : `<button type="button" class="adm-btn adm-btn--sm th-act" data-p="${esc(pr.preset_name)}">Kích hoạt</button>`}
          </div>`).join("")}
        <button type="button" class="adm-btn adm-btn--sm" id="thSavePreset">+ Lưu thành Preset mới</button>
      </div></div>

      <form id="thForm" class="adm-grid-2">
        <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Bảng màu thương hiệu</h3></div><div class="adm-card-body adm-grid-2">
          ${[
            ["brand_color", "Màu thương hiệu (Đỏ burgundy)"], ["brand_hover", "Màu hover nút"],
            ["bg_color", "Nền chính website"], ["surface_color", "Nền ảnh sản phẩm"],
            ["text_color", "Chữ chính"], ["muted_color", "Chữ phụ"],
            ["header_bg", "Nền Header trên"], ["nav_bg", "Nền thanh Menu"],
            ["nav_text", "Chữ thanh Menu"], ["footer_bg", "Nền Footer"],
            ["button_bg", "Màu nút CTA chính"], ["button_text", "Chữ nút CTA"],
          ].map(([k, lbl]) => `<div class="adm-field"><label class="adm-label">${lbl}</label><div style="display:flex;gap:6px;"><input type="color" name="${k}" value="${esc(s[k] || "#000000")}" style="width:44px;height:34px;border:1px solid var(--adm-border);padding:2px;" /><input class="adm-input" value="${esc(s[k] || "")}" readonly style="font-family:monospace;" /></div></div>`).join("")}
        </div></div>
        <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Typography, Bố cục &amp; Lưới sản phẩm</h3></div><div class="adm-card-body">
          <div class="adm-grid-2">
            <div class="adm-field"><label class="adm-label">Font Tiêu đề (Display)</label><select name="font_display" class="adm-select">${["Barlow", "Be Vietnam Pro", "Cormorant Garamond"].map((f) => `<option value="${f}" ${s.font_display===f?"selected":""}>${f}</option>`).join("")}</select></div>
            <div class="adm-field"><label class="adm-label">Font Nội dung (Body)</label><select name="font_body" class="adm-select">${["Be Vietnam Pro", "Barlow"].map((f) => `<option value="${f}" ${s.font_body===f?"selected":""}>${f}</option>`).join("")}</select></div>
            <div class="adm-field"><label class="adm-label">Cỡ chữ cơ bản (px)</label><input type="number" name="font_size_base" class="adm-input" min="13" max="18" value="${s.font_size_base || 15}" /></div>
            <div class="adm-field"><label class="adm-label">Bo góc nút &amp; khung (px)</label><input type="number" name="border_radius" class="adm-input" min="0" max="16" value="${s.border_radius || 0}" /></div>
            <div class="adm-field"><label class="adm-label">Độ rộng Container (px)</label><input type="number" name="container_width" class="adm-input" min="1140" max="1600" value="${s.container_width || 1440}" /></div>
            <div class="adm-field"><label class="adm-label">Khoảng cách Section (px)</label><input type="number" name="section_spacing" class="adm-input" min="28" max="120" value="${s.section_spacing || 72}" /></div>
            <div class="adm-field"><label class="adm-label">Số cột sản phẩm Desktop</label><select name="desktop_product_cols" class="adm-select">${[3,4,5].map((n) => `<option value="${n}" ${Number(s.desktop_product_cols)===n?"selected":""}>${n} cột</option>`).join("")}</select></div>
            <div class="adm-field"><label class="adm-label">Số cột sản phẩm Mobile</label><select name="mobile_product_cols" class="adm-select">${[1,2].map((n) => `<option value="${n}" ${Number(s.mobile_product_cols)===n?"selected":""}>${n} cột</option>`).join("")}</select></div>
            <div class="adm-field"><label class="adm-label">Chiều cao Hero Banner (px)</label><input type="number" name="hero_height" class="adm-input" min="440" max="760" value="${s.hero_height || 636}" /></div>
            <div class="adm-field"><label class="adm-label">Chiều cao Header (px)</label><input type="number" name="header_height" class="adm-input" min="90" max="180" value="${s.header_height || 142}" /></div>
          </div>
          <label style="display:flex;align-items:center;gap:8px;margin-top:8px;"><input type="checkbox" name="sticky_header" ${s.sticky_header!==false?"checked":""} /> Giữ Header cố định khi cuộn trang (Sticky Header)</label>
        </div></div>
      </form>`;

    function collect() {
      const f = el.querySelector("#thForm");
      const fd = new FormData(f);
      const out = { ...s };
      for (const [k, v] of fd.entries()) {
        out[k] = ["font_size_base","border_radius","container_width","section_spacing","desktop_product_cols","mobile_product_cols","hero_height","header_height"].includes(k) ? Number(v) : v;
      }
      out.sticky_header = f.querySelector("[name=sticky_header]").checked;
      return out;
    }
    el.querySelectorAll("input[type=color]").forEach((c) => { c.oninput = () => { c.nextElementSibling.value = c.value; setDirty(true); }; });
    el.querySelector("#thSave").onclick = async () => {
      await api("/api/admin/theme", { method: "POST", json: { settings: collect(), publish: true } });
      setDirty(false);
      toast("Đã áp dụng cấu hình giao diện lên toàn bộ website!", "ok");
    };
    el.querySelector("#thReset").onclick = async () => {
      if (!await confirmDialog({ title: "Khôi phục giao diện Flagship mặc định?", message: "Mọi tùy chỉnh màu sắc và bố cục sẽ trở về bảng thiết kế chuẩn Piano Miền Bắc.", confirmText: "Khôi phục", danger: true })) return;
      await api("/api/admin/theme/reset-default", { method: "POST" });
      setDirty(false);
      toast("Đã khôi phục Theme mặc định.", "ok");
      navigate("theme");
    };
    el.querySelectorAll(".th-act").forEach((b) => {
      b.onclick = async () => { await api(`/api/admin/theme/activate/${encodeURIComponent(b.getAttribute("data-p"))}`, { method: "POST" }); toast("Đã chuyển preset giao diện.", "ok"); navigate("theme"); };
    });
    el.querySelector("#thSavePreset").onclick = async () => {
      const name = prompt("Nhập tên Preset giao diện mới (VD: Tet 2027):");
      if (!name) return;
      await api("/api/admin/theme", { method: "POST", json: { settings: collect(), preset_name: name, label: name, publish: false } });
      toast("Đã lưu Preset giao diện mới.", "ok");
      navigate("theme");
    };
  });

  // -------------------------------------------------------------------------
  // 3. HEADER & MENU TREE EDITOR (§12 — Drag-Drop + Mega Menu + Link Warnings)
  // -------------------------------------------------------------------------
  A.registerView("menus", async (el) => {
    const [mRes, colRes, pgRes] = await Promise.all([api("/api/admin/menus"), api("/api/admin/collections"), api("/api/admin/pages")]);
    let menus = mRes.items || [];
    let activeCode = menus[0] ? menus[0].code : "main_header";

    function render() {
      const cur = menus.find((m) => m.code === activeCode) || menus[0];
      const items = cur ? (cur.items || []) : [];
      const warns = cur ? (cur.warnings || []) : [];

      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý Header &amp; Menu điều hướng</h1><div class="adm-page-sub">Kéo thả sắp xếp mục menu, cấu hình Mega Menu nhiều cấp và kiểm tra liên kết hỏng tự động</div></div>
          <div class="adm-page-actions">
            <button type="button" class="adm-btn" id="mnAddItem">+ Thêm mục menu</button>
            <button type="button" class="adm-btn adm-btn--primary" id="mnSave">Lưu &amp; Đồng bộ Menu</button>
          </div>
        </div>
        <div class="adm-tabs">
          ${menus.map((m) => `<button type="button" class="adm-tab${m.code===activeCode?" is-active":""}" data-code="${esc(m.code)}">${esc(m.name)}</button>`).join("")}
        </div>
        ${warns.length ? `<div class="adm-card" style="border-color:var(--adm-warn);background:var(--adm-warn-bg);"><div class="adm-card-body">
          <strong>Cảnh báo ${warns.length} liên kết cần kiểm tra:</strong>
          <ul style="margin:6px 0 0 18px;font-size:12.5px;">${warns.map((w) => `<li><strong>${esc(w.label)}</strong> (${esc(w.href)}): ${esc(w.reason)}</li>`).join("")}</ul>
        </div></div>` : ""}
        <div id="mnList">
          ${items.map((it, idx) => `
            <div class="adm-card" draggable="true" data-idx="${idx}">
              <div class="adm-card-head">
                <div style="display:flex;align-items:center;gap:8px;flex:1;flex-wrap:wrap;">
                  <span class="adm-drag-handle">&#9776;</span>
                  <input class="adm-input mn-f" data-i="${idx}" data-k="label" value="${esc(it.label || "")}" style="width:180px;font-weight:600;" placeholder="Tên menu" />
                  <input class="adm-input mn-f" data-i="${idx}" data-k="href" value="${esc(it.href || "")}" style="width:240px;" placeholder="/collections/..." list="mnQuickLinks" />
                  ${activeCode === "main_header" ? `<label style="font-size:12px;display:flex;align-items:center;gap:4px;"><input type="checkbox" class="mn-mega" data-i="${idx}" ${it.mega_menu!==false?"checked":""} /> Mega Menu</label>` : ""}
                </div>
                <div style="display:flex;gap:6px;">
                  ${activeCode === "main_header" ? `<button type="button" class="adm-btn adm-btn--sm mn-add-col" data-i="${idx}">+ Cột con</button>` : ""}
                  <button type="button" class="adm-btn adm-btn--sm mn-del" data-i="${idx}" style="color:var(--adm-danger);">Xóa</button>
                </div>
              </div>
              ${(it.columns || []).length ? `<div class="adm-card-body adm-grid-3">
                ${it.columns.map((col, ci) => `
                  <div style="border:1px solid var(--adm-border);padding:10px;background:var(--adm-surface-2);">
                    <div style="display:flex;gap:4px;margin-bottom:6px;">
                      <input class="adm-input mn-col-t" data-i="${idx}" data-ci="${ci}" value="${esc(col.title || "")}" style="height:28px;font-weight:600;" placeholder="Tiêu đề cột" />
                      <button type="button" class="adm-btn adm-btn--sm mn-del-col" data-i="${idx}" data-ci="${ci}" style="color:var(--adm-danger);">&times;</button>
                    </div>
                    <input class="adm-input mn-col-h" data-i="${idx}" data-ci="${ci}" value="${esc(col.href || "")}" style="height:26px;font-size:12px;margin-bottom:8px;" placeholder="Link tiêu đề cột" list="mnQuickLinks" />
                    ${(col.links || []).map((ln, li) => `
                      <div style="display:flex;gap:4px;margin-bottom:4px;">
                        <input class="adm-input mn-ln-l" data-i="${idx}" data-ci="${ci}" data-li="${li}" value="${esc(ln.label || "")}" style="height:26px;font-size:12px;" placeholder="Tên" />
                        <input class="adm-input mn-ln-h" data-i="${idx}" data-ci="${ci}" data-li="${li}" value="${esc(ln.href || "")}" style="height:26px;font-size:12px;" placeholder="/collections/..." list="mnQuickLinks" />
                        <button type="button" class="adm-btn adm-btn--sm mn-del-ln" data-i="${idx}" data-ci="${ci}" data-li="${li}">&times;</button>
                      </div>`).join("")}
                    <button type="button" class="adm-btn adm-btn--sm mn-add-ln" data-i="${idx}" data-ci="${ci}" style="margin-top:4px;width:100%;">+ Thêm liên kết</button>
                  </div>`).join("")}
              </div>` : ""}
            </div>`).join("")}
        </div>
        <datalist id="mnQuickLinks">
          ${(colRes.items || []).map((c) => `<option value="/collections/${esc(c.handle)}">${esc(c.title)}</option>`).join("")}
          ${(pgRes.items || []).map((pg) => `<option value="/pages/${esc(pg.slug)}">${esc(pg.title)}</option>`).join("")}
          <option value="/blogs/all">Tất cả bài viết</option>
          <option value="/pages/lienhe">Hệ thống Showroom &amp; Liên hệ</option>
        </datalist>`;

      el.querySelectorAll(".adm-tab").forEach((t) => { t.onclick = () => { activeCode = t.getAttribute("data-code"); render(); }; });
      el.querySelector("#mnAddItem").onclick = () => {
        items.push(activeCode === "main_header" ? { id: "menu-" + Date.now(), label: "Mục menu mới", href: "/collections/all", mega_menu: false, columns: [] } : { label: "Liên kết mới", href: "/" });
        setDirty(true); render();
      };
      el.querySelectorAll(".mn-f").forEach((inp) => { inp.oninput = () => { items[Number(inp.dataset.i)][inp.dataset.k] = inp.value; setDirty(true); }; });
      el.querySelectorAll(".mn-mega").forEach((chk) => { chk.onchange = () => { items[Number(chk.dataset.i)].mega_menu = chk.checked; setDirty(true); }; });
      el.querySelectorAll(".mn-del").forEach((b) => { b.onclick = () => { items.splice(Number(b.dataset.i), 1); setDirty(true); render(); }; });
      el.querySelectorAll(".mn-add-col").forEach((b) => { b.onclick = () => { const it = items[Number(b.dataset.i)]; it.columns = it.columns || []; it.columns.push({ title: "Nhóm mới", href: "/collections/all", links: [] }); setDirty(true); render(); }; });
      el.querySelectorAll(".mn-del-col").forEach((b) => { b.onclick = () => { items[Number(b.dataset.i)].columns.splice(Number(b.dataset.ci), 1); setDirty(true); render(); }; });
      el.querySelectorAll(".mn-col-t").forEach((inp) => { inp.oninput = () => { items[Number(inp.dataset.i)].columns[Number(inp.dataset.ci)].title = inp.value; setDirty(true); }; });
      el.querySelectorAll(".mn-col-h").forEach((inp) => { inp.oninput = () => { items[Number(inp.dataset.i)].columns[Number(inp.dataset.ci)].href = inp.value; setDirty(true); }; });
      el.querySelectorAll(".mn-add-ln").forEach((b) => { b.onclick = () => { items[Number(b.dataset.i)].columns[Number(b.dataset.ci)].links.push({ label: "Danh mục mới", href: "/collections/all" }); setDirty(true); render(); }; });
      el.querySelectorAll(".mn-del-ln").forEach((b) => { b.onclick = () => { items[Number(b.dataset.i)].columns[Number(b.dataset.ci)].links.splice(Number(b.dataset.li), 1); setDirty(true); render(); }; });
      el.querySelectorAll(".mn-ln-l").forEach((inp) => { inp.oninput = () => { items[Number(inp.dataset.i)].columns[Number(inp.dataset.ci)].links[Number(inp.dataset.li)].label = inp.value; setDirty(true); }; });
      el.querySelectorAll(".mn-ln-h").forEach((inp) => { inp.oninput = () => { items[Number(inp.dataset.i)].columns[Number(inp.dataset.ci)].links[Number(inp.dataset.li)].href = inp.value; setDirty(true); }; });

      // Drag-drop top menu cards
      let dIdx = null;
      el.querySelectorAll("#mnList > .adm-card").forEach((card) => {
        card.ondragstart = () => { dIdx = Number(card.dataset.idx); };
        card.ondragover = (e) => e.preventDefault();
        card.ondrop = (e) => {
          e.preventDefault();
          const tIdx = Number(card.dataset.idx);
          if (dIdx == null || dIdx === tIdx) return;
          const [mv] = items.splice(dIdx, 1);
          items.splice(tIdx, 0, mv);
          setDirty(true); render();
        };
      });

      el.querySelector("#mnSave").onclick = async () => {
        const res = await api(`/api/admin/menus/${encodeURIComponent(activeCode)}`, { method: "PUT", json: { items } });
        cur.warnings = res.warnings || [];
        setDirty(false);
        toast("Đã lưu & đồng bộ Menu lên website!", "ok");
        render();
      };
    }
    render();
  });

  // -------------------------------------------------------------------------
  // 4. BANNERS & HERO SLIDER MANAGER (§14)
  // -------------------------------------------------------------------------
  A.registerView("banners", async (el) => {
    async function render() {
      const res = await api("/api/admin/banners");
      const items = res.items || [];
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý Banner &amp; Hero Slider (${items.length})</h1><div class="adm-page-sub">Thay ảnh nền desktop/mobile hoặc video độc lập mà vẫn giữ nguyên chữ &amp; nút bấm CTA sắc nét</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="bnAdd">+ Thêm Slide mới</button>
        </div>
        <div id="bnList">
          ${items.map((b) => `
            <div class="adm-card" draggable="true" data-bid="${b.id}">
              <div class="adm-card-body" style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;">
                <span class="adm-drag-handle" title="Kéo thả sắp xếp">&#9776;</span>
                <img src="${esc(b.desktop_image || "/assets/images/no-image.png")}" style="width:170px;height:82px;object-fit:cover;border:1px solid var(--adm-border);" />
                <div style="flex:1;min-width:220px;">
                  <div style="display:flex;align-items:center;gap:8px;"><strong>${esc(b.title || "(Không tiêu đề)")}</strong> ${b.is_active ? '<span class="adm-badge adm-badge--ok">Đang bật</span>' : '<span class="adm-badge adm-badge--warn">Đã tắt</span>'}</div>
                  <div style="font-size:12.5px;color:var(--adm-muted);margin:3px 0;">${esc(b.subtitle || "")}</div>
                  <div style="font-size:12px;">CTA: <strong>${esc(b.cta_text)}</strong> → <code>${esc(b.cta_href)}</code></div>
                </div>
                <div style="display:flex;gap:6px;">
                  <button type="button" class="adm-btn adm-btn--sm bn-edit" data-id="${b.id}">Sửa</button>
                  <button type="button" class="adm-btn adm-btn--sm bn-dup" data-id="${b.id}">Nhân bản</button>
                  <button type="button" class="adm-btn adm-btn--sm bn-del" data-id="${b.id}" style="color:var(--adm-danger);">Xóa</button>
                </div>
              </div>
            </div>`).join("")}
        </div>`;

      const byId = Object.fromEntries(items.map((x) => [x.id, x]));
      function openBnModal(b) {
        const isE = Boolean(b);
        const c = b || { placement: "hero", title: "", subtitle: "", cta_text: "Khám phá ngay", cta_href: "/collections/all", desktop_image: "", mobile_image: "", video_url: "", text_color: "#FFFFFF", button_color: "#801C25", content_align: "left", autoplay_ms: 6000, start_at: "", end_at: "", sort_order: items.length + 1, is_active: true };
        openModal({
          title: isE ? `Chỉnh sửa Slide: ${c.title}` : "Thêm Slide Banner mới",
          wide: true,
          bodyHtml: `<form id="bnForm">
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Tiêu đề chính *</label><input name="title" class="adm-input" value="${esc(c.title)}" /></div>
              <div class="adm-field"><label class="adm-label">Tiêu đề phụ</label><input name="subtitle" class="adm-input" value="${esc(c.subtitle)}" /></div>
              <div class="adm-field"><label class="adm-label">Nội dung nút CTA</label><input name="cta_text" class="adm-input" value="${esc(c.cta_text)}" /></div>
              <div class="adm-field"><label class="adm-label">Liên kết nút CTA</label><input name="cta_href" class="adm-input" value="${esc(c.cta_href)}" /></div>
              <div class="adm-field"><label class="adm-label">Ảnh Desktop</label><div style="display:flex;gap:6px;"><input name="desktop_image" id="bnDImg" class="adm-input" value="${esc(c.desktop_image)}" /><button type="button" class="adm-btn adm-btn--sm" id="bnPickD">Chọn / Tải ảnh</button></div></div>
              <div class="adm-field"><label class="adm-label">Ảnh Mobile (tùy chọn)</label><div style="display:flex;gap:6px;"><input name="mobile_image" id="bnMImg" class="adm-input" value="${esc(c.mobile_image)}" /><button type="button" class="adm-btn adm-btn--sm" id="bnPickM">Chọn ảnh</button></div></div>
              <div class="adm-field"><label class="adm-label">Video nền Banner (MP4/WebM, tùy chọn)</label><div style="display:flex;gap:6px;"><input name="video_url" id="bnVid" class="adm-input" value="${esc(c.video_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="bnPickV">Chọn Video</button></div></div>
              <div class="adm-field"><label class="adm-label">Vị trí nội dung</label><select name="content_align" class="adm-select"><option value="left" ${c.content_align==="left"?"selected":""}>Căn trái</option><option value="center" ${c.content_align==="center"?"selected":""}>Căn giữa</option><option value="right" ${c.content_align==="right"?"selected":""}>Căn phải</option></select></div>
              <div class="adm-field"><label class="adm-label">Màu chữ</label><input type="color" name="text_color" value="${c.text_color || "#FFFFFF"}" /></div>
              <div class="adm-field"><label class="adm-label">Màu nút CTA</label><input type="color" name="button_color" value="${c.button_color || "#801C25"}" /></div>
              <div class="adm-field"><label class="adm-label">Lịch hiển thị từ (ISO, tùy chọn)</label><input type="datetime-local" name="start_at" class="adm-input" value="${esc((c.start_at || "").slice(0,16))}" /></div>
              <div class="adm-field"><label class="adm-label">Đến ngày (tùy chọn)</label><input type="datetime-local" name="end_at" class="adm-input" value="${esc((c.end_at || "").slice(0,16))}" /></div>
            </div>
            <label style="display:flex;align-items:center;gap:8px;"><input type="checkbox" name="is_active" ${c.is_active?"checked":""} /> Hiển thị slide này trên website</label>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="bnSave">Lưu &amp; Xuất bản</button>`,
          onMount: (m) => {
            m.querySelector("#bnPickD").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#bnDImg").value = u; } });
            m.querySelector("#bnPickM").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#bnMImg").value = u; } });
            m.querySelector("#bnPickV").onclick = () => openMediaPicker({ mediaType: "video", onSelect: (u) => { m.querySelector("#bnVid").value = u; } });
            m.querySelector("#bnSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#bnForm"));
              const payload = {
                placement: "hero", title: String(fd.get("title") || ""), subtitle: String(fd.get("subtitle") || ""),
                cta_text: String(fd.get("cta_text") || ""), cta_href: String(fd.get("cta_href") || ""),
                desktop_image: String(fd.get("desktop_image") || ""), mobile_image: String(fd.get("mobile_image") || ""),
                video_url: String(fd.get("video_url") || ""), content_align: String(fd.get("content_align") || "left"),
                text_color: String(fd.get("text_color") || "#FFFFFF"), button_color: String(fd.get("button_color") || "#801C25"),
                start_at: fd.get("start_at") ? String(fd.get("start_at")) : null,
                end_at: fd.get("end_at") ? String(fd.get("end_at")) : null,
                sort_order: c.sort_order, is_active: m.querySelector("[name=is_active]").checked,
              };
              if (isE) await api(`/api/admin/banners/${c.id}`, { method: "PATCH", json: payload });
              else await api("/api/admin/banners", { method: "POST", json: payload });
              toast("Đã lưu Banner & cập nhật trang chủ ngay!", "ok");
              closeModal(); render();
            };
          },
        });
      }
      el.querySelector("#bnAdd").onclick = () => openBnModal(null);
      el.querySelectorAll(".bn-edit").forEach((b) => { b.onclick = () => openBnModal(byId[Number(b.dataset.id)]); });
      el.querySelectorAll(".bn-dup").forEach((b) => { b.onclick = async () => { await api(`/api/admin/banners/${b.dataset.id}/duplicate`, { method: "POST" }); toast("Đã nhân bản slide.", "ok"); render(); }; });
      el.querySelectorAll(".bn-del").forEach((b) => {
        b.onclick = async () => {
          if (!await confirmDialog({ title: "Xóa slide banner?", message: "Slide sẽ bị xóa khỏi Hero Slider (có thể khôi phục trong Lịch sử phiên bản).", confirmText: "Xóa", danger: true })) return;
          await api(`/api/admin/banners/${b.dataset.id}`, { method: "DELETE" });
          toast("Đã xóa slide.", "ok"); render();
        };
      });

      let dragEl = null;
      const listEl = el.querySelector("#bnList");
      listEl.querySelectorAll(".adm-card").forEach((c) => {
        c.ondragstart = () => { dragEl = c; };
        c.ondragover = (e) => e.preventDefault();
        c.ondrop = async (e) => {
          e.preventDefault();
          if (!dragEl || dragEl === c) return;
          listEl.insertBefore(dragEl, c);
          const ids = Array.from(listEl.querySelectorAll(".adm-card")).map((x) => Number(x.dataset.bid));
          await api("/api/admin/banners/reorder", { method: "POST", json: { ids } });
          toast("Đã cập nhật thứ tự Slider.", "ok");
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 5. MEDIA LIBRARY (§13 — Upload, URL Import, Transform, Usage, Replace, Restore)
  // -------------------------------------------------------------------------
  A.registerView("media", async (el) => {
    let q = "", folder = "all", mediaType = "all", page = 1;
    async function render() {
      const res = await api(`/api/admin/media?q=${encodeURIComponent(q)}&folder=${folder}&media_type=${mediaType}&page=${page}&limit=36`);
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Thư viện hình ảnh &amp; Video (${fmtNum(res.total)})</h1><div class="adm-page-sub">Upload kéo thả, cắt/xoay/nén WebP, khôi phục ảnh gốc, xem vị trí đang dùng và thay thế toàn site</div></div>
          <div class="adm-page-actions">
            <button type="button" class="adm-btn" id="mdUrlBtn">+ Nhập từ URL</button>
            <label class="adm-btn adm-btn--primary">+ Tải file lên<input type="file" id="mdFileInp" multiple accept="image/*,video/mp4,video/webm" style="display:none;" /></label>
          </div>
        </div>
        <div id="mdDrop" class="adm-dropzone" style="margin-bottom:14px;">Kéo thả nhiều tệp ảnh (JPG, PNG, WebP, GIF) hoặc video (MP4, WebM) vào đây để tải lên nhanh</div>
        <div class="adm-card">
          <div class="adm-toolbar">
            <input id="mdQ" class="adm-input adm-input--inline" style="min-width:220px;" value="${esc(q)}" placeholder="Tìm tên tệp, alt text..." />
            <select id="mdFolder" class="adm-select adm-input--inline"><option value="all">Tất cả thư mục</option>${(res.folders || []).map((f) => `<option value="${esc(f)}" ${folder===f?"selected":""}>${esc(f)}</option>`).join("")}</select>
            <select id="mdType" class="adm-select adm-input--inline"><option value="all" ${mediaType==="all"?"selected":""}>Ảnh &amp; Video</option><option value="image" ${mediaType==="image"?"selected":""}>Chỉ hình ảnh</option><option value="video" ${mediaType==="video"?"selected":""}>Chỉ video</option></select>
          </div>
          <div class="adm-card-body">
            <div class="adm-media-grid">
              ${res.items.map((m) => `
                <div class="adm-media-tile md-open" data-id="${m.id}">
                  <div class="adm-media-tile__thumb">
                    ${m.media_type === "video" ? `<video src="${esc(m.url)}" style="width:100%;height:100%;object-fit:cover;"></video>` : `<img src="${esc(m.url)}" alt="${esc(m.alt_text)}" loading="lazy" />`}
                  </div>
                  <div class="adm-media-tile__meta">
                    <div class="adm-media-tile__name" title="${esc(m.filename)}">${esc(m.filename)}</div>
                    <div style="color:var(--adm-muted);">${m.width ? `${m.width}×${m.height} · ` : ""}${fmtBytes(m.size_bytes)}</div>
                  </div>
                </div>`).join("")}
            </div>
          </div>
          <div class="adm-pagination">
            <span>Trang ${res.page} / ${res.total_pages}</span>
            <div style="display:flex;gap:6px;"><button class="adm-btn adm-btn--sm" id="mdPrev" ${page<=1?"disabled":""}>&larr;</button><button class="adm-btn adm-btn--sm" id="mdNext" ${page>=res.total_pages?"disabled":""}>&rarr;</button></div>
          </div>
        </div>`;

      async function doUpload(files) {
        if (!files || !files.length) return;
        const fd = new FormData();
        for (const f of files) fd.append("files", f);
        fd.append("folder", "uploads");
        try {
          const r = await api("/api/admin/media/upload", { method: "POST", body: fd });
          toast(`Đã tải lên ${r.items.length} tệp thành công!`, "ok");
          page = 1; render();
        } catch (err) { toast(err.message, "err"); }
      }
      el.querySelector("#mdFileInp").onchange = (e) => doUpload(e.target.files);
      const dz = el.querySelector("#mdDrop");
      dz.onclick = () => el.querySelector("#mdFileInp").click();
      dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("is-over"); };
      dz.ondragleave = () => dz.classList.remove("is-over");
      dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("is-over"); doUpload(e.dataTransfer.files); };

      el.querySelector("#mdUrlBtn").onclick = async () => {
        const url = prompt("Nhập URL ảnh công khai hợp lệ (https://...):");
        if (!url) return;
        try {
          await api("/api/admin/media/import-url", { method: "POST", json: { url } });
          toast("Đã tải ảnh về thư viện nội bộ thành công!", "ok");
          render();
        } catch (err) { toast(err.message, "err"); }
      };

      let tmr = null;
      el.querySelector("#mdQ").oninput = (e) => { clearTimeout(tmr); q = e.target.value; page = 1; tmr = setTimeout(render, 260); };
      el.querySelector("#mdFolder").onchange = (e) => { folder = e.target.value; page = 1; render(); };
      el.querySelector("#mdType").onchange = (e) => { mediaType = e.target.value; page = 1; render(); };
      el.querySelector("#mdPrev").onclick = () => { if (page > 1) { page--; render(); } };
      el.querySelector("#mdNext").onclick = () => { page++; render(); };

      el.querySelectorAll(".md-open").forEach((tile) => {
        tile.onclick = async () => {
          const id = Number(tile.dataset.id);
          const info = await api(`/api/admin/media/${id}/usage`);
          const m = info.media;
          const usages = info.usages || [];
          openModal({
            title: `Chi tiết Media: ${m.filename}`,
            wide: true,
            bodyHtml: `
              <div class="adm-grid-2">
                <div>
                  <div style="background:var(--adm-surface-2);border:1px solid var(--adm-border);padding:12px;text-align:center;margin-bottom:12px;">
                    ${m.media_type === "video" ? `<video src="${esc(m.url)}" controls style="max-height:280px;width:100%;"></video>` : `<img src="${esc(m.url)}?t=${Date.now()}" style="max-height:280px;margin:0 auto;" />`}
                  </div>
                  <div style="font-size:12px;color:var(--adm-muted);margin-bottom:10px;">URL: <code>${esc(m.url)}</code> · ${m.width ? `${m.width}×${m.height}px` : ""} · ${fmtBytes(m.size_bytes)}</div>
                  <div class="adm-field"><label class="adm-label">Alt Text (SEO hình ảnh)</label><input id="mdAlt" class="adm-input" value="${esc(m.alt_text || "")}" /></div>
                  <div class="adm-field"><label class="adm-label">Thư mục</label><input id="mdFld" class="adm-input" value="${esc(m.folder || "")}" /></div>
                  <button type="button" class="adm-btn adm-btn--primary adm-btn--sm" id="mdSaveMeta">Lưu thông tin</button>
                </div>
                <div>
                  ${m.media_type === "image" ? `
                    <div style="padding:12px;border:1px solid var(--adm-border);margin-bottom:12px;">
                      <strong style="display:block;margin-bottom:8px;">Xử lý ảnh trực tiếp (Resize / Xoay / Nén / WebP)</strong>
                      <div class="adm-grid-2">
                        <div class="adm-field"><label class="adm-label">Chiều rộng mới (px)</label><input type="number" id="mdRW" class="adm-input" placeholder="${m.width || ""}" /></div>
                        <div class="adm-field"><label class="adm-label">Xoay ảnh</label><select id="mdRot" class="adm-select"><option value="0">Không xoay</option><option value="90">Xoay 90° phải</option><option value="180">Xoay 180°</option><option value="270">Xoay 90° trái</option></select></div>
                        <div class="adm-field"><label class="adm-label">Chất lượng nén (40-98)</label><input type="number" id="mdQual" class="adm-input" value="85" min="40" max="98" /></div>
                        <label style="display:flex;align-items:center;gap:6px;margin-top:22px;"><input type="checkbox" id="mdWebp" /> Chuyển sang WebP</label>
                      </div>
                      <div style="display:flex;gap:8px;">
                        <button type="button" class="adm-btn adm-btn--dark adm-btn--sm" id="mdTransform">Áp dụng xử lý</button>
                        ${m.original_backup_path ? `<button type="button" class="adm-btn adm-btn--sm" id="mdRestoreOrig">Khôi phục ảnh gốc</button>` : ""}
                      </div>
                    </div>` : ""}
                  <div style="padding:12px;border:1px solid var(--adm-border);">
                    <strong style="display:block;margin-bottom:6px;">Vị trí đang sử dụng (${usages.length})</strong>
                    ${usages.length ? `<ul style="margin:0 0 10px 16px;font-size:12px;max-height:110px;overflow-y:auto;">${usages.map((u) => `<li>[${esc(u.entity_type)}] ${esc(u.label)}</li>`).join("")}</ul>` : `<div style="font-size:12px;color:var(--adm-muted);margin-bottom:10px;">Tệp này chưa được gắn trực tiếp ở vị trí nào.</div>`}
                    <div style="display:flex;gap:6px;margin-bottom:8px;">
                      <input id="mdReplUrl" class="adm-input" placeholder="URL ảnh mới để thay thế toàn site..." style="height:28px;" />
                      <button type="button" class="adm-btn adm-btn--sm" id="mdReplPick">Chọn</button>
                      <button type="button" class="adm-btn adm-btn--sm adm-btn--primary" id="mdReplAll">Thay toàn bộ</button>
                    </div>
                    <button type="button" class="adm-btn adm-btn--danger adm-btn--sm" id="mdDelBtn">Xóa tệp này</button>
                  </div>
                </div>
              </div>`,
            footerHtml: `<button type="button" class="adm-btn" data-close-modal>Đóng</button>`,
            onMount: (md) => {
              md.querySelector("#mdSaveMeta").onclick = async () => {
                await api(`/api/admin/media/${id}`, { method: "PATCH", json: { alt_text: md.querySelector("#mdAlt").value, folder: md.querySelector("#mdFld").value } });
                toast("Đã cập nhật thông tin media.", "ok"); render();
              };
              const trBtn = md.querySelector("#mdTransform");
              if (trBtn) trBtn.onclick = async () => {
                await api(`/api/admin/media/${id}/transform`, {
                  method: "POST",
                  json: {
                    resize_width: md.querySelector("#mdRW").value ? Number(md.querySelector("#mdRW").value) : null,
                    rotate: Number(md.querySelector("#mdRot").value) || 0,
                    quality: Number(md.querySelector("#mdQual").value) || 85,
                    convert_webp: md.querySelector("#mdWebp").checked,
                  },
                });
                toast("Đã xử lý & cập nhật hình ảnh!", "ok"); closeModal(); render();
              };
              const rsBtn = md.querySelector("#mdRestoreOrig");
              if (rsBtn) rsBtn.onclick = async () => { await api(`/api/admin/media/${id}/restore-original`, { method: "POST" }); toast("Đã khôi phục ảnh gốc!", "ok"); closeModal(); render(); };
              md.querySelector("#mdReplPick").onclick = () => openMediaPicker({ onSelect: (u) => { md.querySelector("#mdReplUrl").value = u; } });
              md.querySelector("#mdReplAll").onclick = async () => {
                const nu = md.querySelector("#mdReplUrl").value.trim();
                if (!nu) return;
                const r = await api(`/api/admin/media/${id}/replace-all`, { method: "POST", json: { new_url: nu } });
                toast(`Đã thay thế tại ${r.replaced_count} vị trí trên website!`, "ok"); closeModal(); render();
              };
              md.querySelector("#mdDelBtn").onclick = async () => {
                const rep = md.querySelector("#mdReplUrl").value.trim();
                if (usages.length && !rep) {
                  if (!await confirmDialog({ title: "Tệp đang được sử dụng!", message: `Tệp đang dùng ở ${usages.length} vị trí. Bạn vẫn muốn buộc xóa không?`, confirmText: "Buộc xóa", danger: true })) return;
                }
                await api(`/api/admin/media/${id}?force=true&replace_with_url=${encodeURIComponent(rep)}`, { method: "DELETE" });
                toast("Đã xóa tệp media.", "ok"); closeModal(); render();
              };
            },
          });
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 6. VIDEO SHOPPING MANAGER (§15 — Local MP4/WebM + YouTube + Product Link)
  // -------------------------------------------------------------------------
  A.registerView("videos", async (el) => {
    async function render() {
      const res = await api("/api/admin/videos");
      const items = res.items || [];
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý Video Shopping (${items.length})</h1><div class="adm-page-sub">Hỗ trợ tải video MP4/WebM trực tiếp hoặc nhúng YouTube, gắn sản phẩm thật và phát thử ngay</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="vdAdd">+ Thêm Video</button>
        </div>
        <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><div class="adm-table-wrap">
          <table class="adm-table"><thead><tr><th></th><th>Video</th><th>Nguồn</th><th>Sản phẩm gắn kèm</th><th>Trạng thái</th><th style="text-align:right;">Thao tác</th></tr></thead>
          <tbody id="vdTbody">
            ${items.map((v) => `<tr draggable="true" data-vid="${v.id}">
              <td class="adm-drag-handle">&#9776;</td>
              <td><div style="display:flex;align-items:center;gap:10px;">
                <img src="${esc(v.thumbnail_url || "/assets/images/hero-piano-co.jpg")}" style="width:72px;height:44px;object-fit:cover;border:1px solid var(--adm-border);" />
                <div><strong>${esc(v.title)}</strong> ${v.is_featured ? '<span class="adm-badge adm-badge--info">Nổi bật</span>' : ""}<div style="font-size:11.5px;color:var(--adm-muted);">${esc(v.description || "")}</div></div>
              </div></td>
              <td><span class="adm-badge adm-badge--neutral">${esc(v.source_type)}</span></td>
              <td style="font-size:12.5px;">${v.product_title ? `${esc(v.product_title)}<br><small style="color:var(--adm-brand);">${fmtNum(v.product_price)}₫</small>` : '<span style="color:var(--adm-muted)">Video Showroom</span>'}</td>
              <td>${v.is_active ? '<span class="adm-badge adm-badge--ok">Hiện</span>' : '<span class="adm-badge adm-badge--warn">Ẩn</span>'}</td>
              <td style="text-align:right;white-space:nowrap;">
                <button type="button" class="adm-btn adm-btn--sm vd-edit" data-id="${v.id}">Sửa</button>
                <button type="button" class="adm-btn adm-btn--sm vd-del" data-id="${v.id}" style="color:var(--adm-danger);">Xóa</button>
              </td>
            </tr>`).join("")}
          </tbody></table>
        </div></div></div>`;

      const byId = Object.fromEntries(items.map((x) => [x.id, x]));
      function openVidModal(v) {
        const isE = Boolean(v);
        const c = v || { title: "", description: "", source_type: "youtube", video_url: "", youtube_id: "", thumbnail_url: "", related_product_id: null, is_featured: false, is_active: true, sort_order: items.length + 1 };
        openModal({
          title: isE ? `Chỉnh sửa Video: ${c.title}` : "Thêm Video Shopping mới",
          wide: true,
          bodyHtml: `<form id="vdForm">
            <div class="adm-field"><label class="adm-label">Tiêu đề Video *</label><input name="title" class="adm-input" required value="${esc(c.title)}" /></div>
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Loại nguồn video</label><select name="source_type" class="adm-select"><option value="youtube" ${c.source_type==="youtube"?"selected":""}>YouTube URL</option><option value="local" ${c.source_type==="local"?"selected":""}>Video MP4 / WebM nội bộ</option><option value="url" ${c.source_type==="url"?"selected":""}>URL video trực tiếp</option></select></div>
              <div class="adm-field"><label class="adm-label">Mô tả ngắn / Lượt xem</label><input name="description" class="adm-input" value="${esc(c.description || "")}" /></div>
            </div>
            <div class="adm-field"><label class="adm-label">URL Video (hoặc tải file MP4/WebM lên)</label><div style="display:flex;gap:6px;"><input name="video_url" id="vdUrl" class="adm-input" value="${esc(c.video_url || "")}" placeholder="https://www.youtube.com/watch?v=... hoặc /media/uploads/..." /><button type="button" class="adm-btn adm-btn--sm" id="vdPickLocal">Tải / Chọn MP4</button></div></div>
            <div class="adm-field"><label class="adm-label">Ảnh Thumbnail</label><div style="display:flex;gap:6px;"><input name="thumbnail_url" id="vdThumb" class="adm-input" value="${esc(c.thumbnail_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="vdPickThumb">Chọn ảnh</button></div></div>
            <div class="adm-field"><label class="adm-label">Gắn sản phẩm liên quan (tìm theo tên)</label>
              <div style="display:flex;gap:6px;"><input id="vdProdSearch" class="adm-input" placeholder="Gõ tên sản phẩm (VD: Yamaha U1H)..." value="${esc(c.product_title || "")}" /><input type="hidden" name="related_product_id" id="vdProdId" value="${c.related_product_id || ""}" /><button type="button" class="adm-btn adm-btn--sm" id="vdClearProd">Bỏ gắn</button></div>
              <div id="vdProdHits" style="margin-top:4px;border:1px solid var(--adm-border);display:none;max-height:140px;overflow-y:auto;"></div>
            </div>
            <div style="display:flex;gap:18px;margin-top:8px;">
              <label><input type="checkbox" name="is_featured" ${c.is_featured?"checked":""} /> Video nổi bật (phát đầu tiên)</label>
              <label><input type="checkbox" name="is_active" ${c.is_active?"checked":""} /> Hiển thị trên trang chủ</label>
            </div>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="vdSave">Lưu Video</button>`,
          onMount: (m) => {
            m.querySelector("#vdPickLocal").onclick = () => openMediaPicker({ mediaType: "video", onSelect: (u) => { m.querySelector("#vdUrl").value = u; m.querySelector("[name=source_type]").value = "local"; } });
            m.querySelector("#vdPickThumb").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#vdThumb").value = u; } });
            m.querySelector("#vdClearProd").onclick = () => { m.querySelector("#vdProdId").value = ""; m.querySelector("#vdProdSearch").value = ""; };
            let tmr = null;
            const hits = m.querySelector("#vdProdHits");
            m.querySelector("#vdProdSearch").oninput = (e) => {
              clearTimeout(tmr);
              const q = e.target.value.trim();
              if (!q) { hits.style.display = "none"; return; }
              tmr = setTimeout(async () => {
                const r = await api(`/api/admin/products?q=${encodeURIComponent(q)}&limit=6`);
                hits.innerHTML = r.items.map((p) => `<div class="adm-search-hit" data-id="${p.id}" data-t="${esc(p.title)}"><span>${esc(p.title)}</span><strong>${fmtNum(p.price_vnd)}₫</strong></div>`).join("");
                hits.style.display = r.items.length ? "block" : "none";
                hits.querySelectorAll(".adm-search-hit").forEach((h) => {
                  h.onclick = () => { m.querySelector("#vdProdId").value = h.dataset.id; m.querySelector("#vdProdSearch").value = h.dataset.t; hits.style.display = "none"; };
                });
              }, 220);
            };
            m.querySelector("#vdSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#vdForm"));
              const payload = {
                title: String(fd.get("title") || "").trim(), description: String(fd.get("description") || ""),
                source_type: String(fd.get("source_type") || "youtube"), video_url: String(fd.get("video_url") || ""),
                thumbnail_url: String(fd.get("thumbnail_url") || ""),
                related_product_id: fd.get("related_product_id") ? Number(fd.get("related_product_id")) : null,
                is_featured: m.querySelector("[name=is_featured]").checked, is_active: m.querySelector("[name=is_active]").checked,
                sort_order: c.sort_order,
              };
              if (isE) await api(`/api/admin/videos/${c.id}`, { method: "PATCH", json: payload });
              else await api("/api/admin/videos", { method: "POST", json: payload });
              toast("Đã lưu Video Shopping!", "ok"); closeModal(); render();
            };
          },
        });
      }
      el.querySelector("#vdAdd").onclick = () => openVidModal(null);
      el.querySelectorAll(".vd-edit").forEach((b) => { b.onclick = () => openVidModal(byId[Number(b.dataset.id)]); });
      el.querySelectorAll(".vd-del").forEach((b) => { b.onclick = async () => { if (!await confirmDialog({ title: "Xóa video?", message: "Xóa video này khỏi danh sách phát?", confirmText: "Xóa", danger: true })) return; await api(`/api/admin/videos/${b.dataset.id}`, { method: "DELETE" }); toast("Đã xóa video.", "ok"); render(); }; });

      let dRow = null;
      const tb = el.querySelector("#vdTbody");
      tb.querySelectorAll("tr").forEach((tr) => {
        tr.ondragstart = () => { dRow = tr; };
        tr.ondragover = (e) => e.preventDefault();
        tr.ondrop = async (e) => {
          e.preventDefault();
          if (!dRow || dRow === tr) return;
          tb.insertBefore(dRow, tr);
          const ids = Array.from(tb.querySelectorAll("tr")).map((x) => Number(x.dataset.vid));
          await api("/api/admin/videos/reorder", { method: "POST", json: { ids } });
          toast("Đã sắp xếp lại danh sách video.", "ok");
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 7. ARTICLES (1,308+) & STATIC PAGES WITH WYSIWYG (§16)
  // -------------------------------------------------------------------------
  A.registerView("articles", async (el) => {
    let q = "", category = "all", status = "all", page = 1;
    async function render() {
      const res = await api(`/api/admin/articles?q=${encodeURIComponent(q)}&category=${category}&status=${status}&page=${page}&limit=25`);
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý Bài viết &amp; Tin tức (${fmtNum(res.total)})</h1><div class="adm-page-sub">Toàn bộ bài viết được lưu trong SQLite — soạn thảo trực quan bằng trình WYSIWYG</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="artAdd">+ Viết bài mới</button>
        </div>
        <div class="adm-card">
          <div class="adm-toolbar">
            <input id="artQ" class="adm-input adm-input--inline" style="min-width:220px;" value="${esc(q)}" placeholder="Tìm tiêu đề, slug..." />
            <select id="artCat" class="adm-select adm-input--inline">
              <option value="all">Tất cả chuyên mục</option>
              <option value="news" ${category==="news"?"selected":""}>Tin tức &amp; Sự kiện</option>
              <option value="danh-sach-hang-moi-ve" ${category==="danh-sach-hang-moi-ve"?"selected":""}>Hàng mới về</option>
              <option value="khuyen-mai" ${category==="khuyen-mai"?"selected":""}>Khuyến mãi</option>
              <option value="y-kien-khach-hang" ${category==="y-kien-khach-hang"?"selected":""}>Ý kiến khách hàng</option>
              <option value="tuyen-dung-1" ${category==="tuyen-dung-1"?"selected":""}>Tuyển dụng</option>
            </select>
            <select id="artSt" class="adm-select adm-input--inline"><option value="all">Mọi trạng thái</option><option value="published" ${status==="published"?"selected":""}>Đã xuất bản</option><option value="draft" ${status==="draft"?"selected":""}>Bản nháp</option><option value="scheduled" ${status==="scheduled"?"selected":""}>Đặt lịch</option></select>
          </div>
          <div class="adm-table-wrap"><table class="adm-table">
            <thead><tr><th>Tiêu đề bài viết</th><th>Chuyên mục</th><th>Ngày đăng</th><th>Trạng thái</th><th style="text-align:right;">Thao tác</th></tr></thead>
            <tbody>
              ${res.items.map((a) => `<tr>
                <td><strong>${esc(a.title)}</strong><div style="font-size:11.5px;color:var(--adm-muted);">/blogs/${esc(a.category)}/${esc(a.slug)}</div></td>
                <td><span class="adm-badge adm-badge--neutral">${esc(a.category)}</span></td>
                <td style="font-size:12px;">${esc(a.published_at || fmtDate(a.updated_at))}</td>
                <td><span class="adm-badge ${a.status==="published"?"adm-badge--ok":a.status==="scheduled"?"adm-badge--info":"adm-badge--warn"}">${esc(a.status)}</span></td>
                <td style="text-align:right;white-space:nowrap;">
                  <a href="/blogs/${esc(a.category)}/${esc(a.slug)}" target="_blank" class="adm-btn adm-btn--sm">&nearr;</a>
                  <button type="button" class="adm-btn adm-btn--sm art-edit" data-id="${a.id}">Sửa</button>
                  <button type="button" class="adm-btn adm-btn--sm art-del" data-id="${a.id}" style="color:var(--adm-danger);">Xóa</button>
                </td>
              </tr>`).join("")}
            </tbody>
          </table></div>
          <div class="adm-pagination">
            <span>Trang ${res.page} / ${res.total_pages} (${fmtNum(res.total)} bài viết)</span>
            <div style="display:flex;gap:6px;"><button class="adm-btn adm-btn--sm" id="artPrev" ${page<=1?"disabled":""}>&larr;</button><button class="adm-btn adm-btn--sm" id="artNext" ${page>=res.total_pages?"disabled":""}>&rarr;</button></div>
          </div>
        </div>`;

      let tmr = null;
      el.querySelector("#artQ").oninput = (e) => { clearTimeout(tmr); q = e.target.value; page = 1; tmr = setTimeout(render, 260); };
      el.querySelector("#artCat").onchange = (e) => { category = e.target.value; page = 1; render(); };
      el.querySelector("#artSt").onchange = (e) => { status = e.target.value; page = 1; render(); };
      el.querySelector("#artPrev").onclick = () => { if (page > 1) { page--; render(); } };
      el.querySelector("#artNext").onclick = () => { page++; render(); };
      el.querySelector("#artAdd").onclick = () => navigate("article-edit", { id: null });
      el.querySelectorAll(".art-edit").forEach((b) => { b.onclick = () => navigate("article-edit", { id: Number(b.dataset.id) }); });
      el.querySelectorAll(".art-del").forEach((b) => {
        b.onclick = async () => {
          if (!await confirmDialog({ title: "Xóa bài viết?", message: "Bài viết sẽ bị ẩn khỏi website.", confirmText: "Xóa", danger: true })) return;
          await api(`/api/admin/articles/${b.dataset.id}`, { method: "DELETE" });
          toast("Đã xóa bài viết.", "ok"); render();
        };
      });
    }
    await render();
  });

  A.registerView("article-edit", async (el, params) => {
    const isNew = !params.id;
    const a = isNew ? { title: "", slug: "", category: "news", author: "Piano Miền Bắc", excerpt: "", content_html: "", featured_image: "", status: "published", published_at: new Date().toISOString().slice(0, 10), scheduled_at: "", seo_title: "", seo_description: "", noindex: false, revisions: [] } : await api(`/api/admin/articles/${params.id}`);
    el.innerHTML = `
      <div class="adm-page-head">
        <div><h1 class="adm-page-title">${isNew ? "Soạn bài viết mới" : `Sửa bài viết: ${esc(a.title)}`}</h1></div>
        <div class="adm-page-actions">
          <button type="button" class="adm-btn" id="aeBack">&larr; Danh sách bài viết</button>
          ${!isNew ? `<a href="/blogs/${esc(a.category)}/${esc(a.slug)}" target="_blank" class="adm-btn">Xem bài &nearr;</a>` : ""}
          <button type="button" class="adm-btn adm-btn--primary" id="aeSave">Lưu &amp; Xuất bản</button>
        </div>
      </div>
      <form id="aeForm" class="adm-split-main">
        <div class="adm-card"><div class="adm-card-body">
          <div class="adm-field"><label class="adm-label">Tiêu đề bài viết *</label><input name="title" class="adm-input" required value="${esc(a.title)}" /></div>
          <div class="adm-field"><label class="adm-label">Tóm tắt ngắn (Excerpt)</label><textarea name="excerpt" class="adm-textarea">${esc(a.excerpt || "")}</textarea></div>
          <div class="adm-field"><label class="adm-label">Nội dung bài viết (WYSIWYG)</label><div id="aeWys"></div></div>
        </div></div>
        <div>
          <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Xuất bản &amp; Chuyên mục</h3></div><div class="adm-card-body">
            <div class="adm-field"><label class="adm-label">Trạng thái</label><select name="status" class="adm-select"><option value="published" ${a.status==="published"?"selected":""}>Xuất bản ngay</option><option value="draft" ${a.status==="draft"?"selected":""}>Bản nháp</option><option value="scheduled" ${a.status==="scheduled"?"selected":""}>Đặt lịch xuất bản</option></select></div>
            <div class="adm-field"><label class="adm-label">Lịch xuất bản (nếu đặt lịch)</label><input type="datetime-local" name="scheduled_at" class="adm-input" value="${esc((a.scheduled_at || "").slice(0,16))}" /></div>
            <div class="adm-field"><label class="adm-label">Chuyên mục</label><select name="category" class="adm-select">${["news","danh-sach-hang-moi-ve","khuyen-mai","y-kien-khach-hang","tuyen-dung-1"].map((c) => `<option value="${c}" ${a.category===c?"selected":""}>${c}</option>`).join("")}</select></div>
            <div class="adm-field"><label class="adm-label">Tác giả</label><input name="author" class="adm-input" value="${esc(a.author || "Piano Miền Bắc")}" /></div>
            <div class="adm-field"><label class="adm-label">Ảnh đại diện</label><div style="display:flex;gap:6px;"><input name="featured_image" id="aeImg" class="adm-input" value="${esc(a.featured_image || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="aePickImg">Chọn ảnh</button></div></div>
            <div class="adm-field"><label class="adm-label">URL Slug</label><input name="slug" class="adm-input" value="${esc(a.slug || "")}" /></div>
            <div class="adm-field"><label class="adm-label">SEO Title</label><input name="seo_title" class="adm-input" value="${esc(a.seo_title || "")}" /></div>
            <div class="adm-field"><label class="adm-label">SEO Description</label><textarea name="seo_description" class="adm-textarea">${esc(a.seo_description || "")}</textarea></div>
          </div></div>
        </div>
      </form>`;
    const wys = mountWysiwyg(el.querySelector("#aeWys"), a.content_html || "", () => setDirty(true));
    el.querySelector("#aePickImg").onclick = () => openMediaPicker({ onSelect: (u) => { el.querySelector("#aeImg").value = u; setDirty(true); } });
    el.querySelector("#aeBack").onclick = () => navigate("articles");
    el.querySelector("#aeSave").onclick = async () => {
      const fd = new FormData(el.querySelector("#aeForm"));
      const payload = {
        title: String(fd.get("title") || "").trim(), slug: String(fd.get("slug") || "").trim() || null,
        category: String(fd.get("category") || "news"), author: String(fd.get("author") || "Piano Miền Bắc"),
        excerpt: String(fd.get("excerpt") || ""), content_html: wys.getValue(),
        featured_image: String(fd.get("featured_image") || ""), status: String(fd.get("status") || "published"),
        scheduled_at: fd.get("scheduled_at") ? String(fd.get("scheduled_at")) : null,
        seo_title: String(fd.get("seo_title") || ""), seo_description: String(fd.get("seo_description") || ""),
      };
      const r = isNew ? await api("/api/admin/articles", { method: "POST", json: payload }) : await api(`/api/admin/articles/${params.id}`, { method: "PATCH", json: payload });
      setDirty(false);
      toast("Đã lưu bài viết thành công!", "ok");
      navigate("article-edit", { id: isNew ? r.id : params.id });
    };
  });

  A.registerView("pages", async (el) => {
    const res = await api("/api/admin/pages");
    el.innerHTML = `
      <div class="adm-page-head">
        <div><h1 class="adm-page-title">Trang nội dung tĩnh (${res.items.length})</h1><div class="adm-page-sub">Giới thiệu, Bảo hành, Đổi trả, Thanh toán, Bảo mật và các trang tùy chỉnh — không cần sửa file HTML</div></div>
        <button type="button" class="adm-btn adm-btn--primary" id="pgAdd">+ Tạo trang mới</button>
      </div>
      <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><table class="adm-table">
        <thead><tr><th>Tiêu đề trang</th><th>Đường dẫn URL</th><th>Trạng thái</th><th>Cập nhật</th><th style="text-align:right;">Thao tác</th></tr></thead>
        <tbody>
          ${res.items.map((pg) => `<tr>
            <td><strong>${esc(pg.title)}</strong></td>
            <td><code>/pages/${esc(pg.slug)}</code></td>
            <td><span class="adm-badge ${pg.status==="published"?"adm-badge--ok":"adm-badge--warn"}">${esc(pg.status)}</span></td>
            <td style="font-size:12px;">${fmtDate(pg.updated_at)}</td>
            <td style="text-align:right;"><a href="/pages/${esc(pg.slug)}" target="_blank" class="adm-btn adm-btn--sm">&nearr;</a> <button type="button" class="adm-btn adm-btn--sm pg-edit" data-id="${pg.id}">Sửa</button></td>
          </tr>`).join("")}
        </tbody>
      </table></div></div>`;
    el.querySelector("#pgAdd").onclick = () => navigate("page-edit", { id: null });
    el.querySelectorAll(".pg-edit").forEach((b) => { b.onclick = () => navigate("page-edit", { id: Number(b.dataset.id) }); });
  });

  A.registerView("page-edit", async (el, params) => {
    const isNew = !params.id;
    const pg = isNew ? { title: "", slug: "", content_html: "", status: "published", seo_title: "", seo_description: "" } : await api(`/api/admin/pages/${params.id}`);
    el.innerHTML = `
      <div class="adm-page-head">
        <div><h1 class="adm-page-title">${isNew ? "Tạo trang nội dung mới" : `Chỉnh sửa trang: ${esc(pg.title)}`}</h1></div>
        <div class="adm-page-actions"><button type="button" class="adm-btn" id="pgeBack">&larr; Danh sách trang</button><button type="button" class="adm-btn adm-btn--primary" id="pgeSave">Lưu trang</button></div>
      </div>
      <form id="pgeForm" class="adm-card"><div class="adm-card-body">
        <div class="adm-grid-3">
          <div class="adm-field"><label class="adm-label">Tiêu đề trang *</label><input name="title" class="adm-input" required value="${esc(pg.title)}" /></div>
          <div class="adm-field"><label class="adm-label">URL Slug (/pages/...)</label><input name="slug" class="adm-input" value="${esc(pg.slug)}" /></div>
          <div class="adm-field"><label class="adm-label">Trạng thái</label><select name="status" class="adm-select"><option value="published" ${pg.status==="published"?"selected":""}>Công khai</option><option value="draft" ${pg.status==="draft"?"selected":""}>Bản nháp</option></select></div>
        </div>
        <div class="adm-field"><label class="adm-label">Nội dung trang (WYSIWYG)</label><div id="pgeWys"></div></div>
        <div class="adm-grid-2">
          <div class="adm-field"><label class="adm-label">SEO Title</label><input name="seo_title" class="adm-input" value="${esc(pg.seo_title || "")}" /></div>
          <div class="adm-field"><label class="adm-label">SEO Description</label><input name="seo_description" class="adm-input" value="${esc(pg.seo_description || "")}" /></div>
        </div>
      </div></form>`;
    const wys = mountWysiwyg(el.querySelector("#pgeWys"), pg.content_html || "", () => setDirty(true));
    el.querySelector("#pgeBack").onclick = () => navigate("pages");
    el.querySelector("#pgeSave").onclick = async () => {
      const fd = new FormData(el.querySelector("#pgeForm"));
      const payload = { title: String(fd.get("title") || ""), slug: String(fd.get("slug") || "") || null, status: String(fd.get("status") || "published"), content_html: wys.getValue(), seo_title: String(fd.get("seo_title") || ""), seo_description: String(fd.get("seo_description") || "") };
      const r = isNew ? await api("/api/admin/pages", { method: "POST", json: payload }) : await api(`/api/admin/pages/${params.id}`, { method: "PATCH", json: payload });
      setDirty(false);
      toast("Đã lưu trang nội dung!", "ok");
      navigate("page-edit", { id: isNew ? r.id : params.id });
    };
  });

  // -------------------------------------------------------------------------
  // 8. SHOWROOMS & SEO / REDIRECTS (§20 & §22)
  // -------------------------------------------------------------------------
  A.registerView("showrooms", async (el) => {
    let cache = null;
    async function render(fresh) {
      if (fresh || !cache) cache = (await api("/api/admin/showrooms")).items || [];
      const items = cache;
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Hệ thống Showroom (${items.length})</h1><div class="adm-page-sub">Đồng bộ tự động lên Trang chủ, Footer và trang Liên hệ</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="srAdd">+ Thêm Showroom</button>
        </div>
        <div class="adm-grid-2">
          ${items.map((sr) => `<div class="adm-card"><div class="adm-card-body">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;"><strong>${esc(sr.name)}</strong> ${sr.is_visible?'<span class="adm-badge adm-badge--ok">Hiện</span>':'<span class="adm-badge adm-badge--warn">Ẩn</span>'}</div>
            <div style="font-size:13px;margin-bottom:6px;">${esc(sr.address)}</div>
            <div style="font-size:12.5px;color:var(--adm-muted);margin-bottom:12px;">Hotline: <strong>${esc(sr.hotline)}</strong> · Giờ mở cửa: ${esc(sr.hours)}</div>
            <div style="display:flex;gap:8px;"><button type="button" class="adm-btn adm-btn--sm sr-edit" data-id="${sr.id}">Chỉnh sửa</button><button type="button" class="adm-btn adm-btn--sm sr-del" data-id="${sr.id}" style="color:var(--adm-danger);">Xóa</button></div>
          </div></div>`).join("")}
        </div>`;
      const byId = Object.fromEntries(items.map((x) => [x.id, x]));
      function openSr(sr) {
        const isE = Boolean(sr);
        const c = sr || { name: "", address: "", hotline: "0985 982 949", hours: "8h00 – 21h00", image_url: "", map_url: "", sort_order: items.length + 1, is_visible: true };
        openModal({
          title: isE ? `Sửa Showroom: ${c.name}` : "Thêm Showroom mới",
          bodyHtml: `<form id="srForm">
            <div class="adm-field"><label class="adm-label">Tên Showroom *</label><input name="name" class="adm-input" required value="${esc(c.name)}" /></div>
            <div class="adm-field"><label class="adm-label">Địa chỉ chi tiết *</label><textarea name="address" class="adm-textarea" required>${esc(c.address)}</textarea></div>
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Hotline</label><input name="hotline" class="adm-input" value="${esc(c.hotline)}" /></div>
              <div class="adm-field"><label class="adm-label">Giờ mở cửa</label><input name="hours" class="adm-input" value="${esc(c.hours)}" /></div>
            </div>
            <div class="adm-field"><label class="adm-label">Liên kết Google Maps</label><input name="map_url" class="adm-input" value="${esc(c.map_url || "")}" /></div>
            <label><input type="checkbox" name="is_visible" ${c.is_visible?"checked":""} /> Hiển thị công khai</label>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="srSave">Lưu</button>`,
          onMount: (m) => {
            m.querySelector("#srSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#srForm"));
              const payload = { name: String(fd.get("name")||""), address: String(fd.get("address")||""), hotline: String(fd.get("hotline")||""), hours: String(fd.get("hours")||""), map_url: String(fd.get("map_url")||""), sort_order: c.sort_order, is_visible: m.querySelector("[name=is_visible]").checked };
              const saved = Object.assign({}, isE ? c : {}, payload, { is_visible: payload.is_visible ? 1 : 0 });
              const btn = m.querySelector("#srSave"); btn.disabled = true; btn.textContent = "Đang lưu…";
              try {
                if (isE) { await api(`/api/admin/showrooms/${c.id}`, { method: "PATCH", json: payload }); cache = cache.map((x) => (x.id === c.id ? saved : x)); }
                else { const r = await api("/api/admin/showrooms", { method: "POST", json: payload }); saved.id = r.id; cache = cache.concat([saved]); }
              } catch (err) { btn.disabled = false; btn.textContent = "Lưu"; toast(err.message || "Lưu thất bại", "err"); return; }
              toast("Đã lưu Showroom!", "ok"); closeModal(); render();
            };
          },
        });
      }
      el.querySelector("#srAdd").onclick = () => openSr(null);
      el.querySelectorAll(".sr-edit").forEach((b) => { b.onclick = () => openSr(byId[Number(b.dataset.id)]); });
      el.querySelectorAll(".sr-del").forEach((b) => { b.onclick = async () => {
        if (!await confirmDialog({ title: "Xóa Showroom?", message: "Xác nhận xóa showroom này?", confirmText: "Xóa", danger: true })) return;
        const sid = Number(b.dataset.id); const backup = cache;
        cache = cache.filter((x) => x.id !== sid); render();
        try { await api(`/api/admin/showrooms/${sid}`, { method: "DELETE" }); toast("Đã xóa showroom.", "ok"); }
        catch (err) { cache = backup; render(); toast(err.message || "Xóa thất bại", "err"); }
      }; });
    }
    await render(true);
  });

  A.registerView("seo", async (el) => {
    async function render() {
      const [setRes, redRes] = await Promise.all([api("/api/admin/settings"), api("/api/admin/redirects")]);
      const st = setRes.settings || {};
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý SEO &amp; Redirect 301</h1><div class="adm-page-sub">Sitemap XML tự động cập nhật theo dữ liệu đã xuất bản</div></div>
          <a href="/sitemap.xml" target="_blank" class="adm-btn">Xem Sitemap.xml &nearr;</a>
        </div>
        <div class="adm-grid-2">
          <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">SEO Trang chủ &amp; Open Graph mặc định</h2></div><div class="adm-card-body">
            <form id="seoHomeForm">
              <div class="adm-field"><label class="adm-label">SEO Title Trang chủ</label><input name="seo_home_title" class="adm-input" value="${esc(st.seo_home_title || "")}" /></div>
              <div class="adm-field"><label class="adm-label">Meta Description Trang chủ</label><textarea name="seo_home_description" class="adm-textarea">${esc(st.seo_home_description || "")}</textarea></div>
              <div class="adm-field"><label class="adm-label">Open Graph Image</label><div style="display:flex;gap:6px;"><input name="seo_home_og_image" id="seoOgImg" class="adm-input" value="${esc(st.seo_home_og_image || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="seoPickOg">Chọn ảnh</button></div></div>
              <button type="submit" class="adm-btn adm-btn--primary">Lưu cấu hình SEO</button>
            </form>
          </div></div>
          <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Quản lý Chuyển hướng Redirect 301 (${redRes.items.length})</h2></div><div class="adm-card-body">
            <form id="redAddForm" style="display:flex;gap:6px;margin-bottom:12px;">
              <input name="src" class="adm-input" required placeholder="/duong-dan-cu" />
              <input name="tgt" class="adm-input" required placeholder="/duong-dan-moi" />
              <button type="submit" class="adm-btn adm-btn--primary">Thêm 301</button>
            </form>
            ${redRes.items.length ? `<table class="adm-table"><thead><tr><th>Nguồn</th><th>Đích</th><th>Lượt</th><th></th></tr></thead><tbody>
              ${redRes.items.map((r) => `<tr><td><code>${esc(r.source_path)}</code></td><td><code>${esc(r.target_path)}</code></td><td>${r.hit_count}</td><td><button class="adm-btn adm-btn--sm red-del" data-id="${r.id}" style="color:var(--adm-danger);">&times;</button></td></tr>`).join("")}
            </tbody></table>` : `<div class="adm-empty">Chưa có rule Redirect 301 nào (tự tạo khi đổi URL slug sản phẩm/danh mục/bài viết).</div>`}
          </div></div>
        </div>`;
      el.querySelector("#seoPickOg").onclick = () => openMediaPicker({ onSelect: (u) => { el.querySelector("#seoOgImg").value = u; } });
      el.querySelector("#seoHomeForm").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        await api("/api/admin/settings", { method: "PATCH", json: { seo_home_title: fd.get("seo_home_title"), seo_home_description: fd.get("seo_home_description"), seo_home_og_image: fd.get("seo_home_og_image") } });
        toast("Đã lưu cấu hình SEO trang chủ!", "ok");
      };
      el.querySelector("#redAddForm").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        await api("/api/admin/redirects", { method: "POST", json: { source_path: fd.get("src"), target_path: fd.get("tgt"), status_code: 301 } });
        toast("Đã thêm Redirect 301.", "ok"); render();
      };
      el.querySelectorAll(".red-del").forEach((b) => { b.onclick = async () => { await api(`/api/admin/redirects/${b.dataset.id}`, { method: "DELETE" }); toast("Đã xóa redirect.", "ok"); render(); }; });
    }
    await render();
  });
})();
