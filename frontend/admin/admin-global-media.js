/* ==========================================================================
   PIANO MIỀN BẮC CMS — GLOBAL MEDIA MANAGER (/admin/media/global)
   Quản lý hình ảnh toàn website: Quét đa nguồn, SHA-256 & dHash dedup,
   Xem tất cả vị trí, Xóa toàn site không vỡ UI, Thay thế hàng loạt, Thùng rác 30 ngày
   ========================================================================== */
(function () {
  "use strict";

  const A = window.PMBAdmin;
  if (!A) return;
  const { esc, fmtNum, fmtBytes, fmtDate, api, toast, openModal, closeModal, confirmDialog, openMediaPicker } = A;

  const REF_KIND_LABEL = {
    direct: { text: "Tham chiếu trực tiếp", cls: "adm-badge--info" },
    shared_product: { text: "Dùng chung từ SP", cls: "adm-badge--ok" },
    derived_thumb: { text: "Thumbnail / Phiên bản", cls: "adm-badge--warn" },
  };

  const ENTITY_TYPE_LABEL = {
    product: "Sản phẩm",
    product_variant: "Biến thể SP",
    collection: "Danh mục",
    banner: "Banner / Slider",
    article: "Bài viết",
    page: "Trang nội dung",
    showroom: "Showroom",
    brand: "Thương hiệu",
    video: "Video Shopping",
    section: "Section trang chủ",
    setting: "Cấu hình web",
    media: "Thư viện cũ",
    css: "CSS Stylesheet",
    html: "HTML nguồn",
    json: "JSON dữ liệu",
  };

  A.registerView("media/global", async (el) => {
    const state = {
      tab: "library", // library | duplicates | trash
      viewMode: localStorage.getItem("pmb_gm_view") || "grid",
      thumbSize: Number(localStorage.getItem("pmb_gm_tsize") || 175),
      q: "",
      filterMode: "all",
      usageType: "all",
      ext: "all",
      sizeRange: "all",
      dimRange: "all",
      dateFrom: "",
      dateTo: "",
      sort: "recommended",
      page: 1,
      limit: 48,
      dupMode: "exact",
      dupPage: 1,
      trashPage: 1,
      selected: new Set(),
      pollTimer: null,
      autoScanAttempted: false,
      lastStats: null,
      lastScan: null,
      lastItems: [],
    };

    function clearPoll() {
      if (state.pollTimer) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
      }
    }

    function startPoll() {
      if (state.pollTimer) return;
      state.pollTimer = setInterval(async () => {
        if (!document.body.contains(el)) {
          clearPoll();
          return;
        }
        try {
          const st = await api("/api/admin/media/global/scan-status");
          state.lastScan = st.scan;
          state.lastStats = st.stats;
          updateProgressBar();
          if (!st.scan.running) {
            clearPoll();
            toast(st.scan.error ? ("Lỗi quét: " + st.scan.error) : (st.scan.message || "Đã quét xong toàn bộ website!"), st.scan.error ? "err" : "ok");
            loadCurrentTab();
          }
        } catch (_) {
          clearPoll();
        }
      }, 900);
    }

    function updateProgressBar() {
      const box = el.querySelector("#gmProgressWrap");
      if (!box) return;
      const sc = state.lastScan;
      if (!sc || !sc.running) {
        box.hidden = true;
        return;
      }
      box.hidden = false;
      box.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:13px;">
          <strong>${esc(sc.message || "Đang quét hình ảnh toàn website...")}</strong>
          <span>${sc.total ? `${fmtNum(sc.done)} / ${fmtNum(sc.total)} · ` : ""}${sc.percent || 0}%</span>
        </div>
        <div class="adm-gm-progress-bar"><div class="adm-gm-progress-fill" style="width:${Math.min(100, Math.max(3, sc.percent || 5))}%"></div></div>`;
    }

    function renderPagination(prefix, page, totalPages, extraText) {
      const tp = Math.max(1, Number(totalPages) || 1);
      const cp = Math.min(tp, Math.max(1, Number(page) || 1));
      return `
        <div class="adm-pagination" style="flex-wrap:wrap;gap:10px;">
          <span>Trang <strong>${fmtNum(cp)}</strong> / ${fmtNum(tp)}${extraText ? ` ${extraText}` : ""}</span>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <button type="button" class="adm-btn adm-btn--sm" id="${prefix}First" ${cp <= 1 ? "disabled" : ""} title="Trang đầu">&laquo;</button>
            <button type="button" class="adm-btn adm-btn--sm" id="${prefix}Prev" ${cp <= 1 ? "disabled" : ""}>&larr; Trước</button>
            <form id="${prefix}JumpForm" style="display:inline-flex;align-items:center;gap:4px;margin:0;">
              <input type="number" id="${prefix}PageInp" class="adm-input adm-input--inline" style="width:74px;height:28px;padding:0 8px;text-align:center;" min="1" max="${tp}" value="${cp}" aria-label="Nhập số trang" title="Nhập số trang (1 - ${tp}) rồi nhấn Enter" />
              <button type="submit" class="adm-btn adm-btn--sm" id="${prefix}Go">Đi</button>
            </form>
            <button type="button" class="adm-btn adm-btn--sm" id="${prefix}Next" ${cp >= tp ? "disabled" : ""}>Sau &rarr;</button>
            <button type="button" class="adm-btn adm-btn--sm" id="${prefix}Last" ${cp >= tp ? "disabled" : ""} title="Trang cuối">&raquo;</button>
          </div>
        </div>`;
    }

    function bindPagination(host, prefix, currentPage, totalPages, onGo) {
      const tp = Math.max(1, Number(totalPages) || 1);
      const go = (target) => {
        const n = Math.min(tp, Math.max(1, Math.floor(Number(target) || 1)));
        if (n === currentPage) return;
        onGo(n);
        window.scrollTo({ top: 0, behavior: "smooth" });
      };
      const first = host.querySelector(`#${prefix}First`);
      const prev = host.querySelector(`#${prefix}Prev`);
      const next = host.querySelector(`#${prefix}Next`);
      const last = host.querySelector(`#${prefix}Last`);
      const form = host.querySelector(`#${prefix}JumpForm`);
      const inp = host.querySelector(`#${prefix}PageInp`);
      if (first) first.onclick = () => go(1);
      if (prev) prev.onclick = () => { if (currentPage > 1) go(currentPage - 1); };
      if (next) next.onclick = () => { if (currentPage < tp) go(currentPage + 1); };
      if (last) last.onclick = () => go(tp);
      if (form && inp) {
        form.onsubmit = (e) => {
          e.preventDefault();
          const raw = Number(inp.value);
          if (!Number.isFinite(raw) || raw < 1) {
            inp.value = String(currentPage);
            return;
          }
          go(raw);
        };
      }
    }

    function renderKpis(stats) {
      if (!stats) return "";
      return `
        <div class="adm-gm-kpis">
          <div class="adm-kpi" data-qf="all" title="Xem tất cả hình ảnh">
            <div class="adm-kpi-label">Tổng số hình ảnh</div>
            <div class="adm-kpi-val">${fmtNum(stats.total)}</div>
            <div class="adm-kpi-meta">${fmtNum(stats.local_count)} local · ${fmtNum(stats.external_count)} URL ngoài</div>
          </div>
          <div class="adm-kpi" data-qf="used" title="Lọc ảnh đang sử dụng">
            <div class="adm-kpi-label">Đang sử dụng</div>
            <div class="adm-kpi-val" style="color:var(--adm-ok);">${fmtNum(stats.used_count)}</div>
            <div class="adm-kpi-meta">${fmtNum(stats.total_refs)} vị trí tham chiếu</div>
          </div>
          <div class="adm-kpi" data-qf="unused" title="Lọc ảnh không sử dụng">
            <div class="adm-kpi-label">Không sử dụng</div>
            <div class="adm-kpi-val" style="color:var(--adm-warn);">${fmtNum(stats.unused_count)}</div>
            <div class="adm-kpi-meta">Chưa gắn ở trang nào</div>
          </div>
          <div class="adm-kpi" data-qf="dup-tab" title="Xem nhóm ảnh trùng lặp & tương tự">
            <div class="adm-kpi-label">Nhóm trùng / tương tự</div>
            <div class="adm-kpi-val">${fmtNum(stats.dup_groups)} <small style="font-size:13px;font-weight:500;color:var(--adm-muted);">/ ${fmtNum(stats.sim_groups)}</small></div>
            <div class="adm-kpi-meta">${fmtNum(stats.dup_items)} bản sao SHA · ${fmtNum(stats.similar_items)} dHash</div>
          </div>
          <div class="adm-kpi" data-qf="broken" title="Lọc ảnh bị lỗi">
            <div class="adm-kpi-label">Ảnh bị lỗi</div>
            <div class="adm-kpi-val" style="color:${stats.broken_count ? "var(--adm-danger)" : "inherit"};">${fmtNum(stats.broken_count)}</div>
            <div class="adm-kpi-meta">Thiếu file / hỏng / 404</div>
          </div>
          <div class="adm-kpi" data-qf="trash-tab" title="Mở thùng rác (${stats.retention_days} ngày)">
            <div class="adm-kpi-label">Tổng dung lượng</div>
            <div class="adm-kpi-val">${esc(fmtBytes(stats.total_bytes))}</div>
            <div class="adm-kpi-meta">Thùng rác: ${fmtNum(stats.trash_count)} mục</div>
          </div>
        </div>`;
    }

    function renderSkeleton() {
      const stats = state.lastStats;
      el.innerHTML = `
        <div class="adm-page-head">
          <div>
            <h1 class="adm-page-title">Quản lý toàn bộ hình ảnh</h1>
            <div class="adm-page-sub" id="gmSubInfo">Trung tâm quét, phát hiện trùng lặp, xem vị trí sử dụng, thay thế và xóa ảnh trên toàn website · Lần quét cuối: ${stats && stats.last_scanned_at ? esc(fmtDate(stats.last_scanned_at)) : "Chưa quét"}</div>
          </div>
          <div class="adm-page-actions">
            <label class="adm-btn">
              + Tải ảnh lên
              <input type="file" id="gmUploadInp" multiple accept="image/jpeg,image/png,image/webp,image/gif,image/svg+xml" style="display:none;" />
            </label>
            <button type="button" class="adm-btn" id="gmCheckExtBtn" title="Kiểm tra HTTP các URL ảnh ngoài">Kiểm tra ảnh ngoài</button>
            <button type="button" class="adm-btn adm-btn--primary" id="gmScanBtn">&#8635; Quét lại toàn bộ website</button>
          </div>
        </div>
        <div id="gmProgressWrap" class="adm-gm-progress" hidden></div>
        <div id="gmKpiHost">${renderKpis(stats)}</div>
        <div class="adm-tabs">
          <button type="button" class="adm-tab${state.tab === "library" ? " is-active" : ""}" data-tab="library">Thư viện toàn website</button>
          <button type="button" class="adm-tab${state.tab === "duplicates" ? " is-active" : ""}" data-tab="duplicates">Trùng lặp &amp; Tương tự (${stats ? fmtNum(stats.dup_groups + stats.sim_groups) : 0})</button>
          <button type="button" class="adm-tab${state.tab === "trash" ? " is-active" : ""}" data-tab="trash">Thùng rác (${stats ? fmtNum(stats.trash_count) : 0})</button>
        </div>
        <div id="gmTabHost"><div class="adm-empty">Đang tải dữ liệu...</div></div>`;

      el.querySelectorAll("[data-tab]").forEach((btn) => {
        btn.onclick = () => {
          state.tab = btn.getAttribute("data-tab");
          renderSkeleton();
          loadCurrentTab();
        };
      });

      el.querySelector("#gmScanBtn").onclick = () => triggerScan(false);
      el.querySelector("#gmCheckExtBtn").onclick = async () => {
        toast("Đang kiểm tra trạng thái các URL ảnh bên ngoài...", "");
        try {
          const r = await api("/api/admin/media/global/check-external", { method: "POST", json: { media_ids: [] } });
          toast(`Đã kiểm tra ${r.checked} ảnh ngoài: ${r.broken} ảnh lỗi.`, r.broken ? "err" : "ok");
          loadCurrentTab();
        } catch (err) { toast(err.message, "err"); }
      };
      el.querySelector("#gmUploadInp").onchange = async (e) => {
        const files = e.target.files;
        if (!files || !files.length) return;
        const fd = new FormData();
        for (const f of files) fd.append("files", f);
        try {
          const r = await api("/api/admin/media/global/upload", { method: "POST", body: fd });
          toast(`Đã tải lên ${r.items.length} ảnh mới và cập nhật danh sách!`, "ok");
          state.page = 1;
          loadCurrentTab();
        } catch (err) { toast(err.message, "err"); }
      };

      bindKpiClicks();
      updateProgressBar();
    }

    function bindKpiClicks() {
      el.querySelectorAll("#gmKpiHost .adm-kpi").forEach((k) => {
        k.onclick = () => {
          const qf = k.getAttribute("data-qf");
          if (qf === "dup-tab") {
            state.tab = "duplicates";
            renderSkeleton();
            loadCurrentTab();
          } else if (qf === "trash-tab") {
            state.tab = "trash";
            renderSkeleton();
            loadCurrentTab();
          } else {
            state.tab = "library";
            state.filterMode = qf || "all";
            state.page = 1;
            renderSkeleton();
            loadCurrentTab();
          }
        };
      });
    }

    async function triggerScan(forceRehash) {
      try {
        const r = await api(`/api/admin/media/global/scan?force_rehash=${forceRehash ? "true" : "false"}`, { method: "POST" });
        state.lastScan = r.scan;
        updateProgressBar();
        startPoll();
      } catch (err) {
        toast(err.message, "err");
      }
    }

    function renderBulkBar() {
      const host = el.querySelector("#gmBulkBarHost");
      if (!host) return;
      const cnt = state.selected.size;
      if (cnt === 0) {
        host.innerHTML = "";
        return;
      }
      host.innerHTML = `
        <div class="adm-gm-bulkbar">
          <div><strong>Đã chọn ${fmtNum(cnt)} ảnh</strong></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="adm-btn adm-btn--sm" id="gmBulkZipBtn">Tải xuống (.zip)</button>
            <button type="button" class="adm-btn adm-btn--danger adm-btn--sm" id="gmBulkDelBtn">Xóa khỏi toàn bộ website</button>
            <button type="button" class="adm-btn adm-btn--sm" id="gmBulkClearBtn">Bỏ chọn</button>
          </div>
        </div>`;
      host.querySelector("#gmBulkClearBtn").onclick = () => {
        state.selected.clear();
        syncCheckboxes();
      };
      host.querySelector("#gmBulkZipBtn").onclick = downloadSelectedZip;
      host.querySelector("#gmBulkDelBtn").onclick = () => confirmAndDeleteMedia(Array.from(state.selected));
    }

    function syncCheckboxes() {
      el.querySelectorAll(".gm-chk-item").forEach((cb) => {
        const id = Number(cb.dataset.id);
        const on = state.selected.has(id);
        cb.checked = on;
        const card = cb.closest(".adm-gm-card");
        if (card) card.classList.toggle("is-checked", on);
      });
      renderBulkBar();
    }

    async function downloadSelectedZip() {
      const ids = Array.from(state.selected);
      if (!ids.length) return;
      try {
        const resp = await fetch("/api/admin/media/global/download-zip", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": A.state.csrfToken || "",
          },
          body: JSON.stringify({ media_ids: ids }),
        });
        if (!resp.ok) throw new Error("Lỗi tạo file nén ZIP.");
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "piano-mien-bac-media.zip";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        toast("Đã tải xuống gói ảnh ZIP.", "ok");
      } catch (err) { toast(err.message, "err"); }
    }

    async function confirmAndDeleteMedia(mediaIds) {
      if (!mediaIds || !mediaIds.length) return;
      let prev;
      try {
        prev = await api("/api/admin/media/global/delete-preview", { method: "POST", json: { media_ids: mediaIds } });
      } catch (err) {
        toast(err.message, "err");
        return;
      }
      if (!prev.total_items) {
        toast("Không có ảnh hợp lệ.", "err");
        return;
      }

      const hasEssential = prev.essential_items && prev.essential_items.length > 0;
      const essentialNames = (prev.essential_items || []).map((x) => x.filename).join(", ");
      const hasBanners = false;

      openModal({
        title: mediaIds.length === 1 ? `Xác nhận xóa ảnh khỏi toàn bộ website` : `Xác nhận xóa hàng loạt ${prev.total_items} hình ảnh`,
        wide: prev.items.length > 1,
        bodyHtml: `
          <div style="padding:12px;border:1px solid var(--adm-border);background:var(--adm-surface-2);margin-bottom:14px;">
            <div><strong>Số lượng ảnh sẽ xóa:</strong> ${fmtNum(prev.total_items)} ảnh</div>
            <div><strong>Tổng số vị trí tham chiếu bị gỡ bỏ:</strong> <span style="color:var(--adm-danger);font-weight:700;">${fmtNum(prev.total_refs)} vị trí</span></div>
            <div style="font-size:12px;color:var(--adm-muted);margin-top:6px;">
              Hệ thống sẽ tự động gỡ khỏi sản phẩm, danh mục, trang chủ, bài viết, banner, CSS/HTML/JSON và chuyển file gốc vào Thùng rác (${state.lastStats ? state.lastStats.retention_days : 30} ngày) để có thể Khôi phục. Không xóa sản phẩm hay nội dung văn bản.
            </div>
          </div>
          ${hasEssential ? `
            <div style="padding:12px;border:1px solid var(--adm-danger);background:var(--adm-danger-bg);color:var(--adm-danger);margin-bottom:14px;">
              <strong>Ảnh thiết yếu (${esc(essentialNames)}):</strong> Đây là Logo / Favicon / Ảnh mặc định của website. Bạn bắt buộc phải chọn ảnh thay thế trước khi xóa!
            </div>` : ""}
          <div class="adm-field">
            <label class="adm-label">${hasEssential ? "Ảnh thay thế bắt buộc *" : "Chọn ảnh thay thế (không bắt buộc — bỏ trống để gỡ hoàn toàn)"}</label>
            <div style="display:flex;gap:8px;">
              <input id="gmDelReplUrl" class="adm-input" placeholder="/media/uploads/... hoặc để trống để gỡ ảnh" />
              <button type="button" class="adm-btn" id="gmDelPickBtn">Chọn ảnh</button>
            </div>
          </div>
          <div class="adm-field">
            <label class="adm-label">Xử lý nếu ảnh thuộc Banner / Hero Slider</label>
            <select id="gmDelBanAct" class="adm-select">
              <option value="hide">Tự động ẩn slide banner trống (khuyên dùng, tránh khung trống)</option>
              <option value="clear">Chỉ xóa đường dẫn ảnh (giữ nguyên slide)</option>
            </select>
          </div>
          <div style="max-height:170px;overflow-y:auto;border:1px solid var(--adm-border);">
            <table class="adm-table">
              <thead><tr><th>Tệp</th><th>Loại</th><th style="text-align:right;">Vị trí đang dùng</th></tr></thead>
              <tbody>
                ${prev.items.map((x) => `
                  <tr>
                    <td><code>${esc(x.filename)}</code>${x.is_essential ? ` <span class="adm-badge adm-badge--danger">Thiết yếu</span>` : ""}</td>
                    <td>${x.source_type === "external" ? "URL ngoài" : "Local"}</td>
                    <td style="text-align:right;"><strong>${fmtNum(x.ref_count)}</strong> vị trí</td>
                  </tr>`).join("")}
              </tbody>
            </table>
          </div>`,
        footerHtml: `
          <button type="button" class="adm-btn" data-close-modal>Hủy</button>
          <button type="button" class="adm-btn adm-btn--danger" id="gmConfirmDelGo">Xác nhận xóa &amp; chuyển vào Thùng rác</button>`,
        onMount: (m) => {
          m.querySelector("#gmDelPickBtn").onclick = async () => {
            const qTerm = prompt("Nhập từ khóa tên ảnh để tìm làm ảnh thay thế (hoặc dán URL trực tiếp):", "");
            if (qTerm === null) return;
            if (qTerm.startsWith("/") || qTerm.startsWith("http")) {
              m.querySelector("#gmDelReplUrl").value = qTerm.trim();
              return;
            }
            const sr = await api(`/api/admin/media/global?q=${encodeURIComponent(qTerm)}&limit=8`);
            if (sr.items && sr.items.length) {
              m.querySelector("#gmDelReplUrl").value = sr.items[0].canonical_url;
              toast(`Đã chọn: ${sr.items[0].filename}`, "ok");
            } else {
              toast("Không tìm thấy ảnh phù hợp.", "err");
            }
          };

          m.querySelector("#gmConfirmDelGo").onclick = async () => {
            const rep = m.querySelector("#gmDelReplUrl").value.trim();
            const banAct = m.querySelector("#gmDelBanAct").value;
            if (hasEssential && !rep) {
              toast("Vui lòng nhập hoặc chọn ảnh thay thế cho tài nguyên thiết yếu.", "err");
              return;
            }
            const btn = m.querySelector("#gmConfirmDelGo");
            btn.disabled = true;
            btn.textContent = "Đang gỡ & đồng bộ...";
            try {
              const res = await api("/api/admin/media/global/delete", {
                method: "POST",
                json: { media_ids: mediaIds, replace_with_url: rep, banner_action: banAct },
              });
              closeModal();
              mediaIds.forEach((id) => state.selected.delete(id));
              toast(`Đã chuyển ${res.trashed_count} ảnh vào thùng rác & gỡ ${fmtNum(res.total_refs_removed)} vị trí sử dụng!`, "ok");
              loadCurrentTab();
            } catch (err) {
              btn.disabled = false;
              btn.textContent = "Xác nhận xóa & chuyển vào Thùng rác";
              toast(err.message, "err");
            }
          };
        },
      });
    }

    async function openDetailModal(mediaId, focusReplace = false) {
      let data;
      try {
        data = await api(`/api/admin/media/global/${mediaId}/details`);
      } catch (err) {
        toast(err.message, "err");
        return;
      }
      const m = data.media;
      const refs = data.refs || [];
      const dups = data.exact_duplicates || [];
      const sims = data.similar_images || [];
      const selectedRefs = new Set();

      openModal({
        title: `Chi tiết hình ảnh: ${m.filename}`,
        wide: true,
        bodyHtml: `
          <div class="adm-split-main" style="grid-template-columns:300px minmax(0,1fr);gap:16px;">
            <div>
              <div style="background:var(--adm-surface-2);border:1px solid var(--adm-border);padding:10px;text-align:center;margin-bottom:10px;">
                <img src="${esc(m.canonical_url)}${m.source_type === "local" ? `?v=${Date.now()}` : ""}" referrerpolicy="no-referrer" style="max-height:240px;margin:0 auto;object-fit:contain;" onerror="this.src='/assets/images/no-image.png'" />
              </div>
              <div style="font-size:12px;line-height:1.6;margin-bottom:10px;">
                <div><strong>Media ID:</strong> #${m.id} (<code>${esc(m.media_uid)}</code>)</div>
                <div><strong>Đường dẫn:</strong> <code style="word-break:break-all;">${esc(m.canonical_url)}</code></div>
                ${m.file_path ? `<div><strong>File gốc:</strong> <code>${esc(m.file_path)}</code></div>` : ""}
                <div><strong>Định dạng:</strong> ${(m.ext || "—").toUpperCase()} · <strong>Nguồn:</strong> ${m.source_type === "external" ? "URL ngoài" : "Local"}</div>
                <div><strong>Kích thước:</strong> ${m.width ? `${m.width} × ${m.height} px` : "Chưa rõ"} · <strong>Dung lượng:</strong> ${fmtBytes(m.size_bytes)}</div>
                <div><strong>Cập nhật:</strong> ${fmtDate(m.file_mtime || m.last_scanned_at)}</div>
                ${m.sha256 ? `<div style="word-break:break-all;"><strong>SHA-256:</strong> <code style="font-size:10.5px;">${esc(m.sha256.slice(0, 20))}...</code></div>` : ""}
                ${m.phash ? `<div><strong>dHash:</strong> <code style="font-size:11px;">${esc(m.phash)}</code></div>` : ""}
                ${m.is_broken ? `<div style="color:var(--adm-danger);font-weight:600;margin-top:4px;">Lỗi: ${esc(m.broken_reason)}</div>` : ""}
                ${m.is_essential ? `<div style="margin-top:6px;"><span class="adm-badge adm-badge--danger">Ảnh thiết yếu website</span></div>` : ""}
              </div>
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <a href="${esc(m.canonical_url)}" target="_blank" class="adm-btn adm-btn--sm">Mở ảnh gốc &nearr;</a>
                <button type="button" class="adm-btn adm-btn--danger adm-btn--sm" id="gmDetDeleteBtn">Xóa khỏi toàn website</button>
              </div>

              ${(dups.length || sims.length) ? `
                <div style="margin-top:14px;padding:10px;border:1px solid var(--adm-border);background:var(--adm-surface-2);">
                  <strong style="font-size:12px;display:block;margin-bottom:6px;">Bản sao &amp; Ảnh tương tự</strong>
                  ${dups.map((d) => `
                    <div style="display:flex;align-items:center;gap:8px;font-size:11.5px;margin-bottom:6px;">
                      <img src="${esc(d.thumb_url)}" referrerpolicy="no-referrer" onerror="this.src='/assets/images/no-image.png'" style="width:36px;height:36px;object-fit:contain;border:1px solid var(--adm-border);background:#fff;" />
                      <div style="min-width:0;flex:1;">
                        <div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(d.filename)}</div>
                        <span class="adm-badge adm-badge--danger" style="font-size:10px;">Trùng 100% SHA-256</span> (${d.ref_count} vị trí)
                      </div>
                    </div>`).join("")}
                  ${sims.slice(0, 5).map((s) => `
                    <div style="display:flex;align-items:center;gap:8px;font-size:11.5px;margin-bottom:6px;">
                      <img src="${esc(s.thumb_url)}" referrerpolicy="no-referrer" onerror="this.src='/assets/images/no-image.png'" style="width:36px;height:36px;object-fit:contain;border:1px solid var(--adm-border);background:#fff;" />
                      <div style="min-width:0;flex:1;">
                        <div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(s.filename)}</div>
                        <span class="adm-badge adm-badge--warn" style="font-size:10px;">Tương tự (${s.width || "?"}×${s.height || "?"})</span>
                      </div>
                    </div>`).join("")}
                </div>` : ""}
            </div>

            <div>
              <div style="padding:12px;border:1px solid var(--adm-border);margin-bottom:14px;${focusReplace ? "border-color:var(--adm-brand);background:var(--adm-brand-soft);" : ""}">
                <strong style="display:block;margin-bottom:8px;">Thay thế hình ảnh (1 vị trí, nhiều vị trí, hoặc Toàn bộ website)</strong>
                <div style="display:flex;gap:8px;margin-bottom:8px;flex-wrap:wrap;">
                  <input id="gmRepUrlInp" class="adm-input" style="flex:1;min-width:200px;" placeholder="Dán URL ảnh mới (/media/uploads/... hoặc https://...)" />
                  <label class="adm-btn adm-btn--sm">
                    Upload ảnh mới
                    <input type="file" id="gmRepUploadInp" accept="image/jpeg,image/png,image/webp,image/gif,image/svg+xml" style="display:none;" />
                  </label>
                </div>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:space-between;">
                  <div style="display:flex;gap:12px;font-size:12.5px;">
                    <label><input type="radio" name="gmRepScope" value="all" checked /> Thay toàn bộ (${refs.length} vị trí)</label>
                    <label><input type="radio" name="gmRepScope" value="selected" /> Chỉ các vị trí đã chọn (<span id="gmSelRefCnt">0</span>)</label>
                  </div>
                  <button type="button" class="adm-btn adm-btn--primary adm-btn--sm" id="gmDoReplaceBtn">Thực hiện thay thế</button>
                </div>
              </div>

              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                <strong>Tất cả vị trí đang sử dụng (${refs.length})</strong>
                ${refs.length ? `<label style="font-size:12px;cursor:pointer;"><input type="checkbox" id="gmSelAllRefs" /> Chọn tất cả vị trí</label>` : ""}
              </div>
              <div style="max-height:380px;overflow-y:auto;border:1px solid var(--adm-border);">
                ${refs.length ? `
                  <table class="adm-table">
                    <thead>
                      <tr>
                        <th style="width:28px;"></th>
                        <th>Vị trí trên website</th>
                        <th>Loại liên kết</th>
                        <th>Trường dữ liệu</th>
                        <th style="text-align:right;">Mở trang</th>
                      </tr>
                    </thead>
                    <tbody>
                      ${refs.map((rf) => {
                        const kl = REF_KIND_LABEL[rf.ref_kind] || { text: rf.ref_kind, cls: "adm-badge--neutral" };
                        return `
                          <tr>
                            <td><input type="checkbox" class="gm-ref-cb" data-ref-id="${rf.id}" /></td>
                            <td>
                              <div style="font-weight:600;">${esc(rf.page_label)}</div>
                              <div style="font-size:11px;color:var(--adm-muted);">${esc(ENTITY_TYPE_LABEL[rf.entity_type] || rf.entity_type)} #${esc(rf.entity_id)} · <code>${esc(rf.source_layer.toUpperCase())}</code></div>
                            </td>
                            <td><span class="adm-badge ${kl.cls}">${esc(kl.text)}</span></td>
                            <td><code style="font-size:11px;">${esc(rf.field_name)}</code></td>
                            <td style="text-align:right;">
                              ${rf.page_url ? `<a href="${esc(rf.page_url)}" target="_blank" class="adm-btn adm-btn--sm">Xem &nearr;</a>` : "—"}
                            </td>
                          </tr>`;
                      }).join("")}
                    </tbody>
                  </table>` : `<div class="adm-empty">Hình ảnh này hiện không được tham chiếu tại vị trí nào trên website.</div>`}
              </div>
            </div>
          </div>`,
        footerHtml: `<button type="button" class="adm-btn" data-close-modal>Đóng</button>`,
        onMount: (md) => {
          md.querySelectorAll(".gm-ref-cb").forEach((cb) => {
            cb.onchange = () => {
              const rid = Number(cb.dataset.refId);
              if (cb.checked) selectedRefs.add(rid); else selectedRefs.delete(rid);
              md.querySelector("#gmSelRefCnt").textContent = String(selectedRefs.size);
              if (selectedRefs.size > 0) {
                const rSel = md.querySelector('input[name="gmRepScope"][value="selected"]');
                if (rSel) rSel.checked = true;
              }
            };
          });
          const selAll = md.querySelector("#gmSelAllRefs");
          if (selAll) {
            selAll.onchange = () => {
              md.querySelectorAll(".gm-ref-cb").forEach((cb) => {
                cb.checked = selAll.checked;
                const rid = Number(cb.dataset.refId);
                if (selAll.checked) selectedRefs.add(rid); else selectedRefs.delete(rid);
              });
              md.querySelector("#gmSelRefCnt").textContent = String(selectedRefs.size);
            };
          }

          md.querySelector("#gmRepUploadInp").onchange = async (e) => {
            const file = e.target.files && e.target.files[0];
            if (!file) return;
            const scope = md.querySelector('input[name="gmRepScope"]:checked').value;
            if (scope === "selected" && !selectedRefs.size) {
              toast("Vui lòng tick chọn ít nhất 1 vị trí muốn thay thế.", "err");
              return;
            }
            const fd = new FormData();
            fd.append("file", file);
            fd.append("scope", scope);
            fd.append("ref_ids_json", JSON.stringify(Array.from(selectedRefs)));
            try {
              const r = await api(`/api/admin/media/global/${mediaId}/replace-upload`, { method: "POST", body: fd });
              toast(`Đã upload ảnh mới và thay thế ${r.replaced_refs} vị trí thành công!`, "ok");
              closeModal();
              loadCurrentTab();
            } catch (err) { toast(err.message, "err"); }
          };

          md.querySelector("#gmDoReplaceBtn").onclick = async () => {
            const newUrl = md.querySelector("#gmRepUrlInp").value.trim();
            if (!newUrl) {
              toast("Vui lòng nhập URL ảnh thay thế hoặc bấm Upload ảnh mới.", "err");
              return;
            }
            const scope = md.querySelector('input[name="gmRepScope"]:checked').value;
            if (scope === "selected" && !selectedRefs.size) {
              toast("Vui lòng tick chọn ít nhất 1 vị trí cần thay thế.", "err");
              return;
            }
            try {
              const r = await api(`/api/admin/media/global/${mediaId}/replace`, {
                method: "POST",
                json: { new_url: newUrl, scope, ref_ids: Array.from(selectedRefs) },
              });
              toast(`Đã thay thế thành công tại ${r.replaced_refs} vị trí (${r.entities_updated} bản ghi)!`, "ok");
              closeModal();
              loadCurrentTab();
            } catch (err) { toast(err.message, "err"); }
          };

          md.querySelector("#gmDetDeleteBtn").onclick = () => {
            closeModal();
            confirmAndDeleteMedia([mediaId]);
          };
        },
      });
    }

    async function loadLibraryTab() {
      const host = el.querySelector("#gmTabHost");
      if (!host) return;
      const qs = new URLSearchParams({
        q: state.q,
        filter_mode: state.filterMode,
        usage_type: state.usageType,
        ext: state.ext,
        size_range: state.sizeRange,
        dim_range: state.dimRange,
        date_from: state.dateFrom,
        date_to: state.dateTo,
        sort: state.sort,
        page: String(state.page),
        limit: String(state.limit),
      });
      const res = await api(`/api/admin/media/global?${qs.toString()}`);
      state.lastStats = res.stats;
      state.lastScan = res.scan;
      state.lastItems = res.items || [];
      el.querySelector("#gmKpiHost").innerHTML = renderKpis(res.stats);
      bindKpiClicks();
      updateProgressBar();

      // Auto-trigger first background scan smoothly if index is empty on very first visit
      if (res.stats.total === 0 && !res.scan.running && !state.autoScanAttempted) {
        state.autoScanAttempted = true;
        triggerScan(false);
      } else if (res.scan.running) {
        startPoll();
      }

      host.innerHTML = `
        <div id="gmBulkBarHost"></div>
        <div class="adm-card">
          <div class="adm-toolbar" style="gap:8px;">
            <input id="gmQ" class="adm-input adm-input--inline" style="flex:1;min-width:210px;" value="${esc(state.q)}" placeholder="Tìm tên file, tên sản phẩm, URL hoặc vị trí sử dụng..." />
            <select id="gmFilterMode" class="adm-select adm-input--inline">
              <option value="all" ${state.filterMode==="all"?"selected":""}>Tất cả trạng thái</option>
              <option value="used" ${state.filterMode==="used"?"selected":""}>Đang sử dụng</option>
              <option value="unused" ${state.filterMode==="unused"?"selected":""}>Không sử dụng (Rác chưa gắn)</option>
              <option value="duplicates" ${state.filterMode==="duplicates"?"selected":""}>Trùng khớp 100% (SHA-256)</option>
              <option value="similar" ${state.filterMode==="similar"?"selected":""}>Tương tự / Thumbnail (dHash)</option>
              <option value="broken" ${state.filterMode==="broken"?"selected":""}>Ảnh bị lỗi</option>
              <option value="local" ${state.filterMode==="local"?"selected":""}>Lưu local</option>
              <option value="external" ${state.filterMode==="external"?"selected":""}>URL bên ngoài</option>
            </select>
            <select id="gmUsageType" class="adm-select adm-input--inline">
              <option value="all" ${state.usageType==="all"?"selected":""}>Mọi đối tượng</option>
              <option value="product" ${state.usageType==="product"?"selected":""}>Ảnh sản phẩm</option>
              <option value="collection" ${state.usageType==="collection"?"selected":""}>Ảnh danh mục</option>
              <option value="banner" ${state.usageType==="banner"?"selected":""}>Banner &amp; Slider</option>
              <option value="article" ${state.usageType==="article"?"selected":""}>Ảnh bài viết</option>
              <option value="showroom" ${state.usageType==="showroom"?"selected":""}>Ảnh showroom</option>
              <option value="brand" ${state.usageType==="brand"?"selected":""}>Ảnh thương hiệu</option>
              <option value="video" ${state.usageType==="video"?"selected":""}>Thumbnail video</option>
              <option value="section" ${state.usageType==="section"?"selected":""}>Section trang chủ</option>
              <option value="css" ${state.usageType==="css"?"selected":""}>Ảnh trong CSS</option>
              <option value="html" ${state.usageType==="html"?"selected":""}>HTML nguồn</option>
              <option value="json" ${state.usageType==="json"?"selected":""}>JSON dữ liệu</option>
            </select>
            <select id="gmExt" class="adm-select adm-input--inline" style="min-width:105px;">
              <option value="all">Mọi đuôi</option>
              ${(res.exts || []).map((x) => `<option value="${esc(x)}" ${state.ext===x?"selected":""}>.${esc(x.toUpperCase())}</option>`).join("")}
            </select>
            <select id="gmSizeRange" class="adm-select adm-input--inline" style="min-width:125px;">
              <option value="all" ${state.sizeRange==="all"?"selected":""}>Mọi dung lượng</option>
              <option value="lt50k" ${state.sizeRange==="lt50k"?"selected":""}>&lt; 50 KB</option>
              <option value="50k_500k" ${state.sizeRange==="50k_500k"?"selected":""}>50 KB – 500 KB</option>
              <option value="500k_2m" ${state.sizeRange==="500k_2m"?"selected":""}>500 KB – 2 MB</option>
              <option value="gt2m" ${state.sizeRange==="gt2m"?"selected":""}>&gt; 2 MB</option>
            </select>
            <select id="gmDimRange" class="adm-select adm-input--inline" style="min-width:125px;">
              <option value="all" ${state.dimRange==="all"?"selected":""}>Mọi kích thước</option>
              <option value="small" ${state.dimRange==="small"?"selected":""}>Nhỏ (&lt; 400px)</option>
              <option value="medium" ${state.dimRange==="medium"?"selected":""}>Trung bình (400–1000px)</option>
              <option value="large" ${state.dimRange==="large"?"selected":""}>Lớn (&gt; 1000px)</option>
              <option value="unknown" ${state.dimRange==="unknown"?"selected":""}>Chưa đo / Ngoài</option>
            </select>
            <input type="date" id="gmDateFrom" class="adm-input adm-input--inline" style="min-width:130px;" value="${esc(state.dateFrom)}" title="Từ ngày" />
            <input type="date" id="gmDateTo" class="adm-input adm-input--inline" style="min-width:130px;" value="${esc(state.dateTo)}" title="Đến ngày" />
            <select id="gmSort" class="adm-select adm-input--inline">
              <option value="recommended" ${state.sort==="recommended"?"selected":""}>Ảnh thực tế &amp; Dùng nhiều</option>
              <option value="refs_desc" ${state.sort==="refs_desc"?"selected":""}>Nhiều vị trí nhất</option>
              <option value="refs_asc" ${state.sort==="refs_asc"?"selected":""}>Ít vị trí nhất</option>
              <option value="size_desc" ${state.sort==="size_desc"?"selected":""}>Dung lượng lớn nhất</option>
              <option value="date_desc" ${state.sort==="date_desc"?"selected":""}>Mới cập nhật nhất</option>
              <option value="name_asc" ${state.sort==="name_asc"?"selected":""}>Tên A → Z</option>
              <option value="dup_group" ${state.sort==="dup_group"?"selected":""}>Gom theo SHA-256 trùng</option>
            </select>
          </div>
          <div class="adm-toolbar" style="justify-content:space-between;background:var(--adm-surface);">
            <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
              <label style="font-size:12.5px;font-weight:600;cursor:pointer;display:flex;align-items:center;gap:6px;">
                <input type="checkbox" id="gmSelectPage" /> Chọn tất cả trang này (${res.items.length})
              </label>
              <button type="button" class="adm-btn adm-btn--sm" id="gmQuickUnusedBtn">Chọn &amp; Dọn ảnh chưa dùng (${fmtNum(res.stats.unused_count)})</button>
              <span style="font-size:12px;color:var(--adm-muted);">Tìm thấy <strong>${fmtNum(res.total)}</strong> ảnh</span>
            </div>
            <div style="display:flex;align-items:center;gap:10px;">
              <label style="font-size:12px;display:flex;align-items:center;gap:6px;">
                Cỡ thumbnail
                <input type="range" id="gmThumbSlider" min="115" max="290" value="${state.thumbSize}" style="width:90px;" />
              </label>
              <div style="display:flex;gap:4px;">
                <button type="button" class="adm-btn adm-btn--sm${state.viewMode==="grid"?" adm-btn--dark":""}" id="gmViewGrid">Grid</button>
                <button type="button" class="adm-btn adm-btn--sm${state.viewMode==="list"?" adm-btn--dark":""}" id="gmViewList">List</button>
              </div>
            </div>
          </div>
          <div class="adm-card-body">
            ${!res.items.length ? `<div class="adm-empty">${res.scan.running ? "Đang quét ảnh lần đầu, danh sách sẽ tự hiển thị sau vài giây..." : "Không có hình ảnh nào phù hợp với bộ lọc."}</div>` : (
              state.viewMode === "grid"
                ? `<div id="gmGridEl" class="adm-gm-grid" style="--gm-tile-size:${state.thumbSize}px;">
                    ${res.items.map((it) => `
                      <div class="adm-gm-card${state.selected.has(it.id) ? " is-checked" : ""}">
                        <input type="checkbox" class="adm-gm-card__check gm-chk-item" data-id="${it.id}" ${state.selected.has(it.id) ? "checked" : ""} />
                        <div class="adm-gm-card__tags">
                          ${it.is_broken ? `<span class="adm-badge adm-badge--danger">Lỗi</span>` : ""}
                          ${it.source_type === "external" ? `<span class="adm-badge adm-badge--info">URL ngoài</span>` : ""}
                          ${it.dup_sha_count > 1 ? `<span class="adm-badge adm-badge--warn" title="Có ${it.dup_sha_count} tệp giống hệt SHA-256">Trùng &times;${it.dup_sha_count}</span>` : ""}
                          ${it.is_essential ? `<span class="adm-badge adm-badge--danger">Thiết yếu</span>` : ""}
                        </div>
                        <div class="adm-gm-card__thumb gm-open-det" data-id="${it.id}">
                          <img src="${esc(it.thumb_url)}" alt="${esc(it.filename)}" referrerpolicy="no-referrer" loading="lazy" onerror="this.src='/assets/images/no-image.png'" />
                        </div>
                        <div class="adm-gm-card__body">
                          <div class="adm-gm-card__name" title="${esc(it.canonical_url)}">${esc(it.filename)}</div>
                          <div class="adm-gm-card__sub">
                            <span>${esc((it.ext || "IMG").toUpperCase())} · ${it.width ? `${it.width}×${it.height}` : "—"}</span>
                            <span>${it.size_bytes ? fmtBytes(it.size_bytes) : (it.source_type === "external" ? "Ngoài" : "0 B")}</span>
                          </div>
                          <div class="adm-gm-card__sub">
                            <span class="adm-badge ${it.ref_count > 0 ? "adm-badge--ok" : "adm-badge--neutral"}">${fmtNum(it.ref_count)} vị trí</span>
                            <span style="font-size:10.5px;">${esc((it.category_tags || []).slice(0, 2).map((t) => ENTITY_TYPE_LABEL[t] || t).join(", "))}</span>
                          </div>
                          <div class="adm-gm-card__actions">
                            <button type="button" class="adm-btn gm-act-det" data-id="${it.id}">Chi tiết</button>
                            <button type="button" class="adm-btn gm-act-rep" data-id="${it.id}">Thay thế</button>
                            <button type="button" class="adm-btn adm-btn--danger gm-act-del" data-id="${it.id}">Xóa</button>
                          </div>
                        </div>
                      </div>`).join("")}
                  </div>`
                : `<div class="adm-table-wrap">
                    <table class="adm-table">
                      <thead>
                        <tr>
                          <th style="width:30px;"></th>
                          <th>Ảnh</th>
                          <th>Tên file / Đường dẫn</th>
                          <th>Loại / Định dạng</th>
                          <th>Kích thước / Dung lượng</th>
                          <th>Vị trí sử dụng</th>
                          <th style="text-align:right;">Thao tác</th>
                        </tr>
                      </thead>
                      <tbody>
                        ${res.items.map((it) => `
                          <tr>
                            <td><input type="checkbox" class="gm-chk-item" data-id="${it.id}" ${state.selected.has(it.id) ? "checked" : ""} /></td>
                            <td><img src="${esc(it.thumb_url)}" class="adm-thumb gm-open-det" data-id="${it.id}" style="cursor:pointer;" referrerpolicy="no-referrer" loading="lazy" onerror="this.src='/assets/images/no-image.png'" /></td>
                            <td>
                              <div style="font-weight:600;max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(it.filename)}</div>
                              <div style="font-size:11px;color:var(--adm-muted);max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"><code>${esc(it.canonical_url)}</code></div>
                            </td>
                            <td>
                              ${(it.ext || "—").toUpperCase()} · ${it.source_type === "external" ? `<span class="adm-badge adm-badge--info">URL ngoài</span>` : "Local"}
                              ${it.dup_sha_count > 1 ? `<span class="adm-badge adm-badge--warn">Trùng &times;${it.dup_sha_count}</span>` : ""}
                              ${it.is_broken ? `<span class="adm-badge adm-badge--danger">Lỗi</span>` : ""}
                            </td>
                            <td>${it.width ? `${it.width}×${it.height}px` : "—"}<br /><small style="color:var(--adm-muted);">${fmtBytes(it.size_bytes)}</small></td>
                            <td><span class="adm-badge ${it.ref_count > 0 ? "adm-badge--ok" : "adm-badge--neutral"}">${fmtNum(it.ref_count)} vị trí</span></td>
                            <td style="text-align:right;white-space:nowrap;">
                              <button type="button" class="adm-btn adm-btn--sm gm-act-det" data-id="${it.id}">Chi tiết</button>
                              <button type="button" class="adm-btn adm-btn--sm gm-act-rep" data-id="${it.id}">Thay thế</button>
                              <button type="button" class="adm-btn adm-btn--danger adm-btn--sm gm-act-del" data-id="${it.id}">Xóa</button>
                            </td>
                          </tr>`).join("")}
                      </tbody>
                    </table>
                  </div>`
            )}
          </div>
          ${renderPagination("gm", res.page, res.total_pages, `(${fmtNum(res.total)} ảnh)`)}
        </div>`;

      // Bind filter events
      let tmr = null;
      host.querySelector("#gmQ").oninput = (e) => {
        clearTimeout(tmr);
        state.q = e.target.value;
        state.page = 1;
        tmr = setTimeout(loadLibraryTab, 280);
      };
      const bindSel = (id, key) => {
        const s = host.querySelector(id);
        if (s) s.onchange = (e) => { state[key] = e.target.value; state.page = 1; loadLibraryTab(); };
      };
      bindSel("#gmFilterMode", "filterMode");
      bindSel("#gmUsageType", "usageType");
      bindSel("#gmExt", "ext");
      bindSel("#gmSizeRange", "sizeRange");
      bindSel("#gmDimRange", "dimRange");
      bindSel("#gmDateFrom", "dateFrom");
      bindSel("#gmDateTo", "dateTo");
      bindSel("#gmSort", "sort");

      host.querySelector("#gmThumbSlider").oninput = (e) => {
        state.thumbSize = Number(e.target.value);
        localStorage.setItem("pmb_gm_tsize", String(state.thumbSize));
        const gr = host.querySelector("#gmGridEl");
        if (gr) gr.style.setProperty("--gm-tile-size", state.thumbSize + "px");
      };
      host.querySelector("#gmViewGrid").onclick = () => { state.viewMode = "grid"; localStorage.setItem("pmb_gm_view", "grid"); loadLibraryTab(); };
      host.querySelector("#gmViewList").onclick = () => { state.viewMode = "list"; localStorage.setItem("pmb_gm_view", "list"); loadLibraryTab(); };
      bindPagination(host, "gm", state.page, res.total_pages, (n) => { state.page = n; loadLibraryTab(); });

      host.querySelectorAll(".gm-chk-item").forEach((cb) => {
        cb.onchange = () => {
          const id = Number(cb.dataset.id);
          if (cb.checked) state.selected.add(id); else state.selected.delete(id);
          syncCheckboxes();
        };
      });
      host.querySelector("#gmSelectPage").onchange = (e) => {
        res.items.forEach((it) => { if (e.target.checked) state.selected.add(it.id); else state.selected.delete(it.id); });
        syncCheckboxes();
      };
      host.querySelector("#gmQuickUnusedBtn").onclick = async () => {
        if (state.filterMode !== "unused") {
          state.filterMode = "unused";
          state.page = 1;
          await loadLibraryTab();
        }
        const ids = state.lastItems.map((x) => x.id);
        if (!ids.length) { toast("Không có ảnh thừa nào chưa sử dụng.", "ok"); return; }
        confirmAndDeleteMedia(ids);
      };

      host.querySelectorAll(".gm-open-det, .gm-act-det").forEach((b) => { b.onclick = () => openDetailModal(Number(b.dataset.id), false); });
      host.querySelectorAll(".gm-act-rep").forEach((b) => { b.onclick = () => openDetailModal(Number(b.dataset.id), true); });
      host.querySelectorAll(".gm-act-del").forEach((b) => { b.onclick = () => confirmAndDeleteMedia([Number(b.dataset.id)]); });
      renderBulkBar();
    }

    async function loadDuplicatesTab() {
      const host = el.querySelector("#gmTabHost");
      if (!host) return;
      const res = await api(`/api/admin/media/global/duplicates?mode=${state.dupMode}&page=${state.dupPage}&limit=15`);
      host.innerHTML = `
        <div class="adm-card">
          <div class="adm-toolbar" style="justify-content:space-between;">
            <div style="display:flex;gap:8px;align-items:center;">
              <button type="button" class="adm-btn adm-btn--sm${state.dupMode==="exact"?" adm-btn--primary":""}" id="gmDupExact">Trùng khớp 100% (SHA-256)</button>
              <button type="button" class="adm-btn adm-btn--sm${state.dupMode==="similar"?" adm-btn--primary":""}" id="gmDupSim">Tương tự &amp; Phiên bản Thumbnail (dHash)</button>
            </div>
            <span style="font-size:12px;color:var(--adm-muted);">Không tự động gộp hoặc xóa nếu chưa được bạn xác nhận. Tìm thấy <strong>${fmtNum(res.total)}</strong> nhóm.</span>
          </div>
          <div class="adm-card-body">
            ${!res.groups.length ? `<div class="adm-empty">Không phát hiện nhóm ảnh nào trong chế độ này.</div>` : res.groups.map((grp, gi) => `
              <div class="adm-gm-dup-group" data-gidx="${gi}">
                <div class="adm-gm-dup-head">
                  <div>
                    <span class="adm-badge ${grp.match_type==="exact"?"adm-badge--danger":"adm-badge--warn"}">${grp.match_type==="exact"?"Giống hệt 100% (SHA-256)":"Ảnh tương tự / Thumbnail (dHash)"}</span>
                    <strong style="margin-left:8px;">${grp.count} tệp</strong>
                  </div>
                  <button type="button" class="adm-btn adm-btn--primary adm-btn--sm gm-merge-btn" data-gidx="${gi}">Gộp bản sao vào ảnh gốc đã chọn</button>
                </div>
                ${grp.members.map((m, mi) => `
                  <div class="adm-gm-dup-row">
                    <label style="display:flex;align-items:center;gap:6px;font-size:12px;min-width:110px;cursor:pointer;">
                      <input type="radio" name="keep_${gi}" value="${m.id}" ${mi === 0 ? "checked" : ""} /> Giữ làm bản chính
                    </label>
                    <img src="${esc(m.thumb_url)}" referrerpolicy="no-referrer" onerror="this.src='/assets/images/no-image.png'" style="width:52px;height:52px;object-fit:contain;border:1px solid var(--adm-border);background:var(--adm-surface-2);" loading="lazy" />
                    <div style="flex:1;min-width:0;">
                      <div style="font-weight:600;">${esc(m.filename)} <span class="adm-badge ${m.ref_count>0?"adm-badge--ok":"adm-badge--neutral"}">${m.ref_count} vị trí</span></div>
                      <div style="font-size:11.5px;color:var(--adm-muted);"><code>${esc(m.canonical_url)}</code></div>
                      <div style="font-size:11.5px;color:var(--adm-muted);">${m.width ? `${m.width}×${m.height}px` : "—"} · ${fmtBytes(m.size_bytes)}</div>
                    </div>
                    <button type="button" class="adm-btn adm-btn--sm gm-dup-det" data-id="${m.id}">Chi tiết</button>
                  </div>`).join("")}
              </div>`).join("")}
          </div>
          ${renderPagination("gmDup", res.page, res.total_pages, `(${fmtNum(res.total)} nhóm)`)}
        </div>`;

      host.querySelector("#gmDupExact").onclick = () => { state.dupMode = "exact"; state.dupPage = 1; loadDuplicatesTab(); };
      host.querySelector("#gmDupSim").onclick = () => { state.dupMode = "similar"; state.dupPage = 1; loadDuplicatesTab(); };
      bindPagination(host, "gmDup", state.dupPage, res.total_pages, (n) => { state.dupPage = n; loadDuplicatesTab(); });
      host.querySelectorAll(".gm-dup-det").forEach((b) => { b.onclick = () => openDetailModal(Number(b.dataset.id)); });
      host.querySelectorAll(".gm-merge-btn").forEach((btn) => {
        btn.onclick = async () => {
          const gi = Number(btn.dataset.gidx);
          const grp = res.groups[gi];
          const checked = host.querySelector(`input[name="keep_${gi}"]:checked`);
          const keepId = Number(checked.value);
          const rmIds = grp.members.map((m) => m.id).filter((id) => id !== keepId);
          const ok = await confirmDialog({
            title: "Xác nhận gộp ảnh trùng lặp",
            message: `Giữ lại bản chính (#${keepId}) và chuyển tất cả tham chiếu của ${rmIds.length} bản sao sang bản chính, sau đó chuyển các bản sao vào Thùng rác?`,
            confirmText: "Gộp ngay",
            danger: true,
          });
          if (!ok) return;
          try {
            const r = await api("/api/admin/media/global/duplicates/merge", { method: "POST", json: { keep_media_id: keepId, remove_media_ids: rmIds } });
            toast(`Đã gộp ${r.trashed_count} bản sao vào bản chính và cập nhật ${r.total_refs_removed} tham chiếu!`, "ok");
            loadCurrentTab();
          } catch (err) { toast(err.message, "err"); }
        };
      });
    }

    async function loadTrashTab() {
      const host = el.querySelector("#gmTabHost");
      if (!host) return;
      const res = await api(`/api/admin/media/global/trash?page=${state.trashPage}&limit=30`);
      host.innerHTML = `
        <div class="adm-card">
          <div class="adm-toolbar" style="justify-content:space-between;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <span style="font-size:13px;">Thời gian lưu thùng rác trước khi tự xóa vĩnh viễn:</span>
              <input type="number" id="gmRetDays" class="adm-input adm-input--inline" style="width:74px;" min="1" max="3650" value="${res.retention_days}" />
              <span style="font-size:13px;">ngày</span>
              <button type="button" class="adm-btn adm-btn--sm" id="gmSaveRetBtn">Lưu cài đặt</button>
            </div>
            <span style="font-size:12px;color:var(--adm-muted);">Tổng: ${fmtNum(res.total)} mục trong thùng rác</span>
          </div>
          <div class="adm-card-body adm-card-body--flush">
            ${!res.items.length ? `<div class="adm-empty">Thùng rác hình ảnh hiện đang trống.</div>` : `
              <div class="adm-table-wrap">
                <table class="adm-table">
                  <thead>
                    <tr>
                      <th>Tệp ảnh</th>
                      <th>Đường dẫn gốc</th>
                      <th>Vị trí đã gỡ trước khi xóa</th>
                      <th>Người xóa / Thời gian</th>
                      <th>Hết hạn lưu</th>
                      <th style="text-align:right;">Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${res.items.map((t) => `
                      <tr>
                        <td><strong>${esc(t.filename)}</strong><br /><small style="color:var(--adm-muted);">${t.width ? `${t.width}×${t.height} · ` : ""}${fmtBytes(t.size_bytes)}</small></td>
                        <td><code style="font-size:11px;">${esc(t.original_url)}</code></td>
                        <td>
                          <span class="adm-badge adm-badge--neutral">${t.refs_count} vị trí</span>
                          <div style="font-size:11px;color:var(--adm-muted);margin-top:3px;">${(t.refs_preview || []).map((x) => esc(x.page_label)).join("; ")}</div>
                        </td>
                        <td>${esc(t.deleted_by_name || "Admin")}<br /><small>${fmtDate(t.deleted_at)}</small></td>
                        <td>${fmtDate(t.expires_at)}</td>
                        <td style="text-align:right;white-space:nowrap;">
                          <button type="button" class="adm-btn adm-btn--primary adm-btn--sm gm-tr-res" data-id="${t.id}">Khôi phục</button>
                          <button type="button" class="adm-btn adm-btn--danger adm-btn--sm gm-tr-purge" data-id="${t.id}">Xóa vĩnh viễn</button>
                        </td>
                      </tr>`).join("")}
                  </tbody>
                </table>
              </div>`}
          </div>
          ${renderPagination("gmTr", res.page, res.total_pages, "")}
        </div>`;

      host.querySelector("#gmSaveRetBtn").onclick = async () => {
        const d = Number(host.querySelector("#gmRetDays").value) || 30;
        try {
          const r = await api("/api/admin/media/global/settings", { method: "PATCH", json: { retention_days: d } });
          toast(`Đã cập nhật thời gian giữ thùng rác thành ${r.retention_days} ngày.`, "ok");
        } catch (err) { toast(err.message, "err"); }
      };
      bindPagination(host, "gmTr", state.trashPage, res.total_pages, (n) => { state.trashPage = n; loadTrashTab(); });

      host.querySelectorAll(".gm-tr-res").forEach((b) => {
        b.onclick = () => handleRestoreTrash(Number(b.dataset.id));
      });
      host.querySelectorAll(".gm-tr-purge").forEach((b) => {
        b.onclick = async () => {
          const tid = Number(b.dataset.id);
          if (!await confirmDialog({
            title: "Xác nhận xóa vĩnh viễn",
            message: "File ảnh gốc trong kho lưu trữ tạm sẽ bị xóa hoàn toàn khỏi ổ đĩa và KHÔNG THỂ hoàn tác. Bạn chắc chắn muốn xóa?",
            confirmText: "Xóa vĩnh viễn",
            danger: true,
          })) return;
          try {
            await api("/api/admin/media/global/trash/purge", { method: "POST", json: { trash_ids: [tid] } });
            toast("Đã xóa vĩnh viễn mục khỏi thùng rác.", "ok");
            loadCurrentTab();
          } catch (err) { toast(err.message, "err"); }
        };
      });
    }

    async function handleRestoreTrash(trashId) {
      try {
        const res = await api(`/api/admin/media/global/trash/${trashId}/restore`, { method: "POST", json: { conflict_mode: "abort" } });
        toast(`Đã khôi phục hình ảnh và ${res.restored_refs} vị trí sử dụng!`, "ok");
        loadCurrentTab();
      } catch (err) {
        // Parse 409 conflict payload safely
        let detail = null;
        try { detail = JSON.parse(err.message); } catch (_) {}
        if (detail && detail.has_conflicts) {
          openModal({
            title: "Cảnh báo xung đột khi khôi phục",
            bodyHtml: `
              <p>Phát hiện <strong>${detail.conflicts.length}</strong> vị trí đã bị chỉnh sửa sau khi hình ảnh này bị xóa (${detail.safe_count} vị trí khác còn nguyên vẹn):</p>
              <ul style="font-size:12.5px;max-height:180px;overflow-y:auto;margin:0 0 12px 18px;">
                ${detail.conflicts.map((c) => `<li><strong>${esc(c.page_label)}</strong> (<code>${esc(c.field_name)}</code>)</li>`).join("")}
              </ul>
              <p style="font-size:12.5px;color:var(--adm-muted);">Chọn cách xử lý để không làm mất nội dung mới bạn đã chỉnh sửa:</p>`,
            footerHtml: `
              <button type="button" class="adm-btn" data-close-modal>Hủy</button>
              <button type="button" class="adm-btn adm-btn--primary" id="gmResSkip">Khôi phục file &amp; Bỏ qua vị trí xung đột</button>
              <button type="button" class="adm-btn adm-btn--danger" id="gmResOver">Buộc ghi đè tất cả</button>`,
            onMount: (m) => {
              m.querySelector("#gmResSkip").onclick = async () => {
                const r = await api(`/api/admin/media/global/trash/${trashId}/restore`, { method: "POST", json: { conflict_mode: "skip_conflicts" } });
                closeModal();
                toast(`Đã khôi phục ảnh (${r.restored_refs} vị trí an toàn, giữ nguyên ${r.skipped_conflicts} vị trí đã sửa)!`, "ok");
                loadCurrentTab();
              };
              m.querySelector("#gmResOver").onclick = async () => {
                const r = await api(`/api/admin/media/global/trash/${trashId}/restore`, { method: "POST", json: { conflict_mode: "overwrite" } });
                closeModal();
                toast(`Đã ghi đè & khôi phục toàn bộ ${r.restored_refs} vị trí!`, "ok");
                loadCurrentTab();
              };
            },
          });
        } else {
          toast(err.message, "err");
        }
      }
    }

    async function loadCurrentTab() {
      const statsRes = await api("/api/admin/media/global/stats").catch(() => null);
      if (statsRes) {
        state.lastStats = statsRes.stats;
        state.lastScan = statsRes.scan;
        const kpiHost = el.querySelector("#gmKpiHost");
        if (kpiHost) { kpiHost.innerHTML = renderKpis(state.lastStats); bindKpiClicks(); }
        const subInfo = el.querySelector("#gmSubInfo");
        if (subInfo) {
          const ts = state.lastStats && state.lastStats.last_scanned_at ? esc(fmtDate(state.lastStats.last_scanned_at)) : "Chưa quét";
          subInfo.textContent = `Trung tâm quét, phát hiện trùng lặp, xem vị trí sử dụng, thay thế và xóa ảnh trên toàn website · Lần quét cuối: ${ts}`;
        }
        const dupTabBtn = el.querySelector('[data-tab="duplicates"]');
        if (dupTabBtn && state.lastStats) {
          dupTabBtn.textContent = `Trùng lặp & Tương tự (${fmtNum((state.lastStats.dup_groups || 0) + (state.lastStats.sim_groups || 0))})`;
        }
        const trashTabBtn = el.querySelector('[data-tab="trash"]');
        if (trashTabBtn && state.lastStats) {
          trashTabBtn.textContent = `Thùng rác (${fmtNum(state.lastStats.trash_count || 0)})`;
        }
        updateProgressBar();
      }
      if (state.tab === "library") await loadLibraryTab();
      else if (state.tab === "duplicates") await loadDuplicatesTab();
      else if (state.tab === "trash") await loadTrashTab();
    }

    renderSkeleton();
    await loadCurrentTab();
  });
})();
