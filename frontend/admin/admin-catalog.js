/* ==========================================================================
   PIANO MIỀN BẮC CMS — DASHBOARD, REPORTS & FULL CATALOG MODULES
   Dashboard, Reports, Products, Product Editor, Pricing Manager,
   Bulk Editor & Excel/CSV Import/Export, Collections Tree, Brands, Inventory, Attributes
   ========================================================================== */
(function () {
  "use strict";
  const A = window.PMBAdmin;
  const { esc, fmtVnd, fmtNum, fmtDate, api, toast, can, navigate, openModal, closeModal, confirmDialog, openMediaPicker, mountWysiwyg, setDirty, setSaveStatus } = A;

  // -------------------------------------------------------------------------
  // 1. DASHBOARD (§5 — 100% Real Database Metrics, Zero Fake Numbers)
  // -------------------------------------------------------------------------
  A.registerView("dashboard", async (el) => {
    let rangeType = "day";
    async function render() {
      const data = await api(`/api/admin/dashboard?range_type=${rangeType}`);
      const m = data.metrics;
      const chartRows = data.chart || [];

      const chartHtml = chartRows.length
        ? (() => {
            const maxRev = Math.max(...chartRows.map((c) => Number(c.revenue_vnd) || 0), 1);
            const bars = chartRows.map((c) => {
              const h = Math.max(6, Math.round(((Number(c.revenue_vnd) || 0) / maxRev) * 140));
              return `<div style="flex:1;min-width:34px;display:flex;flex-direction:column;align-items:center;gap:4px;" title="${esc(c.bucket)}: ${c.order_count} đơn · ${fmtVnd(c.revenue_vnd)}">
                <div style="font-size:10px;color:var(--adm-muted);">${c.order_count}đ</div>
                <div style="width:100%;max-width:32px;height:${h}px;background:var(--adm-brand);"></div>
                <div style="font-size:10px;color:var(--adm-muted);white-space:nowrap;">${esc(String(c.bucket).slice(-5))}</div>
              </div>`;
            }).join("");
            return `<div style="display:flex;align-items:flex-end;gap:8px;height:190px;padding:12px 6px 4px;overflow-x:auto;">${bars}</div>`;
          })()
        : `<div class="adm-empty" style="padding:36px 12px;">Chưa có dữ liệu đơn hàng thực tế để vẽ biểu đồ doanh thu. Khi khách đặt hàng hoặc Admin tạo đơn, biểu đồ sẽ tự động hiển thị tại đây.</div>`;

      el.innerHTML = `
        <div class="adm-page-head">
          <div>
            <h1 class="adm-page-title">Tổng quan hệ thống</h1>
            <div class="adm-page-sub">Số liệu trực tiếp từ cơ sở dữ liệu SQLite Piano Miền Bắc</div>
          </div>
          <div class="adm-page-actions">
            ${can("website.edit") ? `<button type="button" class="adm-btn" id="dashVeBtn">Mở trình chỉnh sửa trực quan</button>` : ""}
            ${can("products.create") ? `<button type="button" class="adm-btn adm-btn--primary" id="dashAddProd">+ Thêm sản phẩm</button>` : ""}
          </div>
        </div>

        <div class="adm-grid-4" style="margin-bottom:16px;">
          <div class="adm-kpi"><div class="adm-kpi-label">Tổng sản phẩm</div><div class="adm-kpi-val">${fmtNum(m.total_products)}</div><div class="adm-kpi-meta">Hiển thị: ${fmtNum(m.published_products)} · Đã ẩn/nháp: ${fmtNum(m.hidden_products)}</div></div>
          <div class="adm-kpi"><div class="adm-kpi-label">Danh mục &amp; Thương hiệu</div><div class="adm-kpi-val">${fmtNum(m.collections_count)}</div><div class="adm-kpi-meta">${fmtNum(m.brands_count)} thương hiệu · ${fmtNum(m.articles_count)} bài viết</div></div>
          <div class="adm-kpi"><div class="adm-kpi-label">Đơn hàng thực tế</div><div class="adm-kpi-val">${fmtNum(m.total_orders)}</div><div class="adm-kpi-meta">Đơn mới chờ xác nhận: <strong>${fmtNum(m.new_orders)}</strong> · Doanh thu hợp lệ: <strong>${m.valid_revenue_vnd > 0 ? fmtVnd(m.valid_revenue_vnd) : "0₫"}</strong></div></div>
          <div class="adm-kpi"><div class="adm-kpi-label">Tư vấn &amp; Chất lượng dữ liệu</div><div class="adm-kpi-val">${fmtNum(m.new_inquiries)}</div><div class="adm-kpi-meta">Tư vấn mới (${fmtNum(m.total_inquiries)} tổng) · Thiếu ảnh: ${fmtNum(m.missing_image_products)} · Hết hàng: ${fmtNum(m.out_of_stock_variants)}</div></div>
        </div>

        <div class="adm-grid-2">
          <div class="adm-card">
            <div class="adm-card-head">
              <h2 class="adm-card-title">Biểu đồ đơn hàng &amp; doanh thu thực tế</h2>
              <select id="dashRangeSel" class="adm-select" style="width:auto;height:28px;font-size:12px;">
                <option value="day" ${rangeType === "day" ? "selected" : ""}>Theo ngày</option>
                <option value="week" ${rangeType === "week" ? "selected" : ""}>Theo tuần</option>
                <option value="month" ${rangeType === "month" ? "selected" : ""}>Theo tháng</option>
              </select>
            </div>
            <div class="adm-card-body">${chartHtml}</div>
          </div>

          <div class="adm-card">
            <div class="adm-card-head"><h2 class="adm-card-title">Phân bổ sản phẩm theo thương hiệu hàng đầu</h2></div>
            <div class="adm-card-body">
              ${(data.top_vendors || []).map((v) => {
                const pct = Math.min(100, Math.round((v.cnt / Math.max(m.total_products, 1)) * 100));
                return `<div style="margin-bottom:10px;">
                  <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:3px;"><span>${esc(v.vendor)}</span><strong>${fmtNum(v.cnt)} SP</strong></div>
                  <div style="height:6px;background:var(--adm-surface-2);border:1px solid var(--adm-border);"><div style="height:100%;width:${pct}%;background:var(--adm-brand);"></div></div>
                </div>`;
              }).join("")}
            </div>
          </div>
        </div>

        <div class="adm-grid-2">
          <div class="adm-card">
            <div class="adm-card-head"><h2 class="adm-card-title">Đơn hàng gần đây</h2><button type="button" class="adm-btn adm-btn--sm" id="dashGoOrders">Xem tất cả</button></div>
            <div class="adm-card-body adm-card-body--flush">
              ${data.recent_orders.length ? `<table class="adm-table"><thead><tr><th>Mã đơn</th><th>Khách hàng</th><th>Tổng tiền</th><th>Trạng thái</th></tr></thead><tbody>
                ${data.recent_orders.map((o) => {
                  const stMap = { pending: ["Chờ xác nhận","warn"], confirmed: ["Đã xác nhận","info"], preparing: ["Đang chuẩn bị","info"], shipping: ["Đang giao hàng","info"], completed: ["Hoàn thành","ok"], cancelled: ["Đã hủy","danger"] };
                  const [sl, st] = stMap[o.status] || [o.status, "neutral"];
                  return `<tr><td><strong>${esc(o.order_code)}</strong></td><td>${esc(o.customer_name)}<br><small style="color:var(--adm-muted)">${esc(o.customer_phone)}</small></td><td><strong>${fmtVnd(o.total_vnd)}</strong></td><td><span class="adm-badge adm-badge--${st}">${sl}</span></td></tr>`;
                }).join("")}
              </tbody></table>` : `<div class="adm-empty">Chưa có đơn hàng nào được ghi nhận.</div>`}
            </div>
          </div>

          <div class="adm-card">
            <div class="adm-card-head"><h2 class="adm-card-title">Hoạt động quản trị gần đây</h2><button type="button" class="adm-btn adm-btn--sm" id="dashGoAudit">Xem nhật ký</button></div>
            <div class="adm-card-body adm-card-body--flush">
              ${data.recent_audit.length ? `<table class="adm-table"><thead><tr><th>Người dùng</th><th>Thao tác</th><th>Thời gian</th></tr></thead><tbody>
                ${data.recent_audit.map((a) => `<tr><td><strong>${esc(a.username)}</strong></td><td>${esc(a.summary || a.action)}</td><td style="white-space:nowrap;color:var(--adm-muted);font-size:12px;">${fmtDate(a.created_at)}</td></tr>`).join("")}
              </tbody></table>` : `<div class="adm-empty">Chưa có nhật ký hoạt động.</div>`}
            </div>
          </div>
        </div>`;

      const bVe = el.querySelector("#dashVeBtn"); if (bVe) bVe.onclick = () => navigate("visual-editor");
      const bAp = el.querySelector("#dashAddProd"); if (bAp) bAp.onclick = () => navigate("product-new");
      el.querySelector("#dashGoOrders").onclick = () => navigate("orders");
      el.querySelector("#dashGoAudit").onclick = () => navigate("audit");
      el.querySelector("#dashRangeSel").onchange = (e) => { rangeType = e.target.value; render(); };
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 2. REPORTS (§5)
  // -------------------------------------------------------------------------
  A.registerView("reports", async (el) => {
    let period = "month";
    async function render() {
      const res = await api(`/api/admin/reports?period=${period}`);
      const pt = res.price_tiers || {};
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Báo cáo &amp; Phân tích dữ liệu thực</h1><div class="adm-page-sub">Thống kê bán hàng và cơ cấu kho sản phẩm hiện có</div></div>
          <select id="repPeriod" class="adm-select" style="width:auto;"><option value="day" ${period==="day"?"selected":""}>Theo ngày</option><option value="week" ${period==="week"?"selected":""}>Theo tuần</option><option value="month" ${period==="month"?"selected":""}>Theo tháng</option></select>
        </div>
        <div class="adm-grid-2">
          <div class="adm-card">
            <div class="adm-card-head"><h2 class="adm-card-title">Doanh thu &amp; Đơn hàng theo kỳ</h2></div>
            <div class="adm-card-body adm-card-body--flush">
              ${res.order_series.length ? `<table class="adm-table"><thead><tr><th>Kỳ</th><th>Tổng đơn</th><th>Hoàn thành</th><th>Hủy</th><th>Doanh thu hợp lệ</th></tr></thead><tbody>
                ${res.order_series.map((r) => `<tr><td>${esc(r.period)}</td><td>${r.total_orders}</td><td>${r.completed_orders}</td><td>${r.cancelled_orders}</td><td><strong>${fmtVnd(r.revenue_vnd)}</strong></td></tr>`).join("")}
              </tbody></table>` : `<div class="adm-empty">Chưa có dữ liệu đơn hàng thực tế.</div>`}
            </div>
          </div>
          <div class="adm-card">
            <div class="adm-card-head"><h2 class="adm-card-title">Phân khúc giá sản phẩm hiện tại</h2></div>
            <div class="adm-card-body">
              <table class="adm-table"><tbody>
                <tr><td>Giá “Liên hệ” (0₫)</td><td style="text-align:right"><strong>${fmtNum(pt.contact_price)} SP</strong></td></tr>
                <tr><td>Dưới 10 triệu</td><td style="text-align:right"><strong>${fmtNum(pt.under_10m)} SP</strong></td></tr>
                <tr><td>10 – 25 triệu</td><td style="text-align:right"><strong>${fmtNum(pt.p10_25m)} SP</strong></td></tr>
                <tr><td>25 – 50 triệu</td><td style="text-align:right"><strong>${fmtNum(pt.p25_50m)} SP</strong></td></tr>
                <tr><td>50 – 100 triệu</td><td style="text-align:right"><strong>${fmtNum(pt.p50_100m)} SP</strong></td></tr>
                <tr><td>Trên 100 triệu</td><td style="text-align:right"><strong>${fmtNum(pt.over_100m)} SP</strong></td></tr>
              </tbody></table>
            </div>
          </div>
        </div>
        <div class="adm-card">
          <div class="adm-card-head"><h2 class="adm-card-title">Cơ cấu danh mục loại nhạc cụ</h2></div>
          <div class="adm-card-body adm-card-body--flush">
            <table class="adm-table"><thead><tr><th>Loại sản phẩm</th><th>Số lượng</th><th>Giá trung bình (có niêm yết)</th></tr></thead><tbody>
              ${res.by_type.map((t) => `<tr><td>${esc(t.product_type)}</td><td><strong>${fmtNum(t.cnt)}</strong></td><td>${t.avg_price ? fmtVnd(Math.round(t.avg_price)) : "—"}</td></tr>`).join("")}
            </tbody></table>
          </div>
        </div>`;
      el.querySelector("#repPeriod").onchange = (e) => { period = e.target.value; render(); };
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 3. ALL PRODUCTS LIST (§6 — Search, Filter, Inline Quick Edit, Bulk Actions)
  // -------------------------------------------------------------------------
  A.registerView("products", async (el) => {
    const f = { q: "", collection_id: "", vendor: "", status: "all", sort: "updated_desc", missing_image: false, include_deleted: false, page: 1 };
    const selected = new Set();
    const [colsRes, brandsRes] = await Promise.all([api("/api/admin/collections"), api("/api/admin/brands")]);

    async function render() {
      const qs = new URLSearchParams({
        q: f.q, status: f.status, sort: f.sort, page: String(f.page), limit: "25",
        missing_image: f.missing_image ? "true" : "false",
        include_deleted: f.include_deleted ? "true" : "false",
      });
      if (f.collection_id) qs.set("collection_id", f.collection_id);
      if (f.vendor) qs.set("vendor", f.vendor);
      const res = await api(`/api/admin/products?${qs.toString()}`);

      const statusBadge = (st, del) => {
        if (del) return '<span class="adm-badge adm-badge--danger">Thùng rác</span>';
        if (st === "published") return '<span class="adm-badge adm-badge--ok">Đang hiển thị</span>';
        if (st === "hidden") return '<span class="adm-badge adm-badge--warn">Đã ẩn</span>';
        if (st === "draft") return '<span class="adm-badge adm-badge--neutral">Nháp</span>';
        return '<span class="adm-badge adm-badge--neutral">Lưu trữ</span>';
      };

      el.innerHTML = `
        <div class="adm-page-head">
          <div>
            <h1 class="adm-page-title">Quản lý sản phẩm (${fmtNum(res.total)})</h1>
            <div class="adm-page-sub">Nhấn trực tiếp vào ô giá để sửa nhanh, hoặc bấm “Sửa” để mở đầy đủ thông tin, biến thể &amp; thông số nhạc cụ</div>
          </div>
          <div class="adm-page-actions">
            <a class="adm-btn adm-btn--sm" href="/api/admin/products/export/file?fmt=xlsx">Xuất Excel</a>
            <button type="button" class="adm-btn adm-btn--sm" id="pGoPrice">Quản lý giá hàng loạt</button>
            <button type="button" class="adm-btn adm-btn--sm" id="pGoBulk">Bulk Editor / Import</button>
            ${can("products.create") ? `<button type="button" class="adm-btn adm-btn--primary" id="pAddBtn">+ Thêm sản phẩm</button>` : ""}
          </div>
        </div>

        <div class="adm-card">
          <div class="adm-toolbar">
            <input id="pQ" class="adm-input adm-input--inline" style="min-width:220px;" value="${esc(f.q)}" placeholder="Tìm tên, SKU, model..." />
            <select id="pCol" class="adm-select adm-input--inline" style="max-width:200px;">
              <option value="">Tất cả danh mục</option>
              ${colsRes.items.map((c) => `<option value="${c.id}" ${String(f.collection_id)===String(c.id)?"selected":""}>${esc(c.title)} (${c.product_count})</option>`).join("")}
            </select>
            <select id="pVendor" class="adm-select adm-input--inline" style="max-width:170px;">
              <option value="">Tất cả thương hiệu</option>
              ${brandsRes.items.map((b) => `<option value="${esc(b.name)}" ${f.vendor===b.name?"selected":""}>${esc(b.name)} (${b.product_count})</option>`).join("")}
            </select>
            <select id="pStatus" class="adm-select adm-input--inline" style="max-width:145px;">
              <option value="all" ${f.status==="all"?"selected":""}>Mọi trạng thái</option>
              <option value="published" ${f.status==="published"?"selected":""}>Đang hiển thị</option>
              <option value="hidden" ${f.status==="hidden"?"selected":""}>Đã ẩn</option>
              <option value="draft" ${f.status==="draft"?"selected":""}>Bản nháp</option>
              <option value="archived" ${f.status==="archived"?"selected":""}>Lưu trữ</option>
            </select>
            <select id="pSort" class="adm-select adm-input--inline" style="max-width:165px;">
              <option value="updated_desc" ${f.sort==="updated_desc"?"selected":""}>Cập nhật mới nhất</option>
              <option value="price_asc" ${f.sort==="price_asc"?"selected":""}>Giá tăng dần</option>
              <option value="price_desc" ${f.sort==="price_desc"?"selected":""}>Giá giảm dần</option>
              <option value="title_asc" ${f.sort==="title_asc"?"selected":""}>Tên A → Z</option>
            </select>
            <label style="display:flex;align-items:center;gap:5px;font-size:12px;cursor:pointer;"><input type="checkbox" id="pMissImg" ${f.missing_image?"checked":""}/> Thiếu ảnh</label>
            <label style="display:flex;align-items:center;gap:5px;font-size:12px;cursor:pointer;"><input type="checkbox" id="pTrash" ${f.include_deleted?"checked":""}/> Thùng rác</label>
          </div>

          <div id="pBulkBar" class="adm-toolbar" style="display:${selected.size ? "flex" : "none"};background:var(--adm-brand-soft);">
            <strong>Đã chọn <span id="pSelCnt">${selected.size}</span> sản phẩm:</strong>
            <button type="button" class="adm-btn adm-btn--sm" data-bulk="publish">Hiển thị</button>
            <button type="button" class="adm-btn adm-btn--sm" data-bulk="hide">Ẩn</button>
            <button type="button" class="adm-btn adm-btn--sm" data-bulk="set_featured">Đánh dấu nổi bật</button>
            <button type="button" class="adm-btn adm-btn--sm adm-btn--danger" data-bulk="${f.include_deleted ? "restore" : "delete"}">${f.include_deleted ? "Khôi phục" : "Đưa vào thùng rác"}</button>
          </div>

          <div class="adm-table-wrap">
            <table class="adm-table">
              <thead>
                <tr>
                  <th style="width:32px;"><input type="checkbox" id="pCheckAll" /></th>
                  <th>Sản phẩm</th><th>SKU / Model</th><th>Thương hiệu</th>
                  <th>Giá bán (sửa nhanh)</th><th>Giá niêm yết</th><th>Tồn kho</th><th>Trạng thái</th><th>Cập nhật</th><th style="text-align:right;">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                ${res.items.length ? res.items.map((p) => `
                  <tr data-pid="${p.id}">
                    <td><input type="checkbox" class="p-chk" value="${p.id}" ${selected.has(p.id)?"checked":""} /></td>
                    <td>
                      <div style="display:flex;align-items:center;gap:10px;">
                        <img class="adm-thumb" src="${esc(p.featured_image || "/assets/images/no-image.png")}" alt="" loading="lazy" />
                        <div>
                          <a href="javascript:void(0)" class="p-open-edit" data-id="${p.id}" style="font-weight:600;color:var(--adm-text);">${esc(p.title)}</a>
                          <div style="font-size:11.5px;color:var(--adm-muted);">${esc(p.product_type || "")} ${p.variant_count > 1 ? `· ${p.variant_count} biến thể` : ""} ${p.is_featured ? "· ★ Nổi bật" : ""}</div>
                        </div>
                      </div>
                    </td>
                    <td style="font-size:12px;">${esc(p.sku || "—")}${p.model && p.model !== p.sku ? `<br><small style="color:var(--adm-muted)">${esc(p.model)}</small>` : ""}</td>
                    <td>${esc(p.vendor || "—")}</td>
                    <td>
                      <div style="display:flex;align-items:center;gap:4px;">
                        <input type="number" class="adm-input p-inline-price" data-id="${p.id}" value="${p.is_contact_price ? 0 : p.price_vnd}" min="0" step="10000" style="width:124px;height:28px;font-size:12.5px;font-weight:600;" title="Nhập 0 để đặt giá Liên hệ, nhấn Enter hoặc nút Lưu" />
                        <button type="button" class="adm-btn adm-btn--sm p-save-price" data-id="${p.id}" style="display:none;">Lưu</button>
                      </div>
                      <div style="font-size:11px;color:var(--adm-muted);margin-top:2px;">${p.is_contact_price ? "Liên hệ" : fmtVnd(p.price_vnd)}</div>
                    </td>
                    <td style="font-size:12.5px;color:var(--adm-muted);">${p.compare_at_price_vnd > 0 ? fmtVnd(p.compare_at_price_vnd) : "—"}</td>
                    <td style="font-size:12px;">${p.total_stock != null ? `<strong>${p.total_stock}</strong>` : '<span style="color:var(--adm-muted);">Chưa kiểm kê</span>'}</td>
                    <td>${statusBadge(p.status, p.is_deleted)}</td>
                    <td style="font-size:12px;color:var(--adm-muted);white-space:nowrap;">${fmtDate(p.updated_at)}</td>
                    <td style="text-align:right;white-space:nowrap;">
                      <button type="button" class="adm-btn adm-btn--sm p-open-edit" data-id="${p.id}">Sửa</button>
                      <button type="button" class="adm-btn adm-btn--sm p-dup" data-id="${p.id}" title="Nhân bản">Nhân bản</button>
                      <a href="/products/${esc(p.handle)}" target="_blank" class="adm-btn adm-btn--sm" title="Xem trên web">&nearr;</a>
                      ${p.is_deleted
                        ? `<button type="button" class="adm-btn adm-btn--sm adm-btn--primary p-restore" data-id="${p.id}">Khôi phục</button>`
                        : `<button type="button" class="adm-btn adm-btn--sm p-del" data-id="${p.id}" style="color:var(--adm-danger);">Xóa</button>`}
                    </td>
                  </tr>
                `).join("") : `<tr><td colspan="10"><div class="adm-empty">Không tìm thấy sản phẩm nào phù hợp.</div></td></tr>`}
              </tbody>
            </table>
          </div>

          <div class="adm-pagination">
            <span>Hiển thị trang ${res.page} / ${res.total_pages} — Tổng ${fmtNum(res.total)} sản phẩm</span>
            <div style="display:flex;gap:6px;">
              <button type="button" class="adm-btn adm-btn--sm" id="pPrev" ${res.page <= 1 ? "disabled" : ""}>&larr; Trang trước</button>
              <button type="button" class="adm-btn adm-btn--sm" id="pNext" ${res.page >= res.total_pages ? "disabled" : ""}>Trang sau &rarr;</button>
            </div>
          </div>
        </div>`;

      // Bindings
      let tmr = null;
      el.querySelector("#pQ").oninput = (e) => { clearTimeout(tmr); f.q = e.target.value; f.page = 1; tmr = setTimeout(render, 280); };
      el.querySelector("#pCol").onchange = (e) => { f.collection_id = e.target.value; f.page = 1; render(); };
      el.querySelector("#pVendor").onchange = (e) => { f.vendor = e.target.value; f.page = 1; render(); };
      el.querySelector("#pStatus").onchange = (e) => { f.status = e.target.value; f.page = 1; render(); };
      el.querySelector("#pSort").onchange = (e) => { f.sort = e.target.value; f.page = 1; render(); };
      el.querySelector("#pMissImg").onchange = (e) => { f.missing_image = e.target.checked; f.page = 1; render(); };
      el.querySelector("#pTrash").onchange = (e) => { f.include_deleted = e.target.checked; f.page = 1; selected.clear(); render(); };
      el.querySelector("#pPrev").onclick = () => { if (f.page > 1) { f.page--; render(); } };
      el.querySelector("#pNext").onclick = () => { f.page++; render(); };
      el.querySelector("#pGoPrice").onclick = () => navigate("pricing");
      el.querySelector("#pGoBulk").onclick = () => navigate("bulk");
      const addB = el.querySelector("#pAddBtn"); if (addB) addB.onclick = () => navigate("product-new");

      // Inline price quick save
      el.querySelectorAll(".p-inline-price").forEach((inp) => {
        const pid = Number(inp.getAttribute("data-id"));
        const btn = el.querySelector(`.p-save-price[data-id="${pid}"]`);
        inp.oninput = () => { if (btn) btn.style.display = "inline-flex"; };
        const doSave = async () => {
          const val = Math.max(0, parseInt(inp.value, 10) || 0);
          try {
            setSaveStatus("saving");
            await api(`/api/admin/products/${pid}/quick`, { method: "PATCH", json: { price_vnd: val, is_contact_price: val <= 0 } });
            setSaveStatus("saved", "Đã cập nhật giá");
            toast(`Đã lưu giá mới (${fmtVnd(val)}) — website đã đồng bộ ngay!`, "ok");
            if (btn) btn.style.display = "none";
            render();
          } catch (err) { toast(err.message, "err"); }
        };
        inp.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); doSave(); } };
        if (btn) btn.onclick = doSave;
      });

      el.querySelectorAll(".p-open-edit").forEach((b) => { b.onclick = () => navigate("product-edit", { id: Number(b.getAttribute("data-id")) }); });
      el.querySelectorAll(".p-dup").forEach((b) => {
        b.onclick = async () => {
          try {
            const r = await api(`/api/admin/products/${b.getAttribute("data-id")}/duplicate`, { method: "POST" });
            toast("Đã nhân bản sản phẩm (trạng thái Bản nháp).", "ok");
            navigate("product-edit", { id: r.id });
          } catch (err) { toast(err.message, "err"); }
        };
      });
      el.querySelectorAll(".p-del").forEach((b) => {
        b.onclick = async () => {
          if (!await confirmDialog({ title: "Đưa sản phẩm vào thùng rác?", message: "Sản phẩm sẽ bị ẩn khỏi website và chuyển vào Thùng rác (có thể khôi phục lại).", confirmText: "Đưa vào thùng rác", danger: true })) return;
          await api(`/api/admin/products/${b.getAttribute("data-id")}`, { method: "DELETE" });
          toast("Đã chuyển sản phẩm vào thùng rác.", "ok");
          render();
        };
      });
      el.querySelectorAll(".p-restore").forEach((b) => {
        b.onclick = async () => {
          await api(`/api/admin/products/${b.getAttribute("data-id")}/restore`, { method: "POST" });
          toast("Đã khôi phục sản phẩm.", "ok");
          render();
        };
      });

      // Selection & bulk actions
      const syncSel = () => {
        el.querySelector("#pBulkBar").style.display = selected.size ? "flex" : "none";
        el.querySelector("#pSelCnt").textContent = String(selected.size);
      };
      el.querySelector("#pCheckAll").onchange = (e) => {
        el.querySelectorAll(".p-chk").forEach((c) => {
          c.checked = e.target.checked;
          const id = Number(c.value);
          if (e.target.checked) selected.add(id); else selected.delete(id);
        });
        syncSel();
      };
      el.querySelectorAll(".p-chk").forEach((c) => {
        c.onchange = () => {
          const id = Number(c.value);
          if (c.checked) selected.add(id); else selected.delete(id);
          syncSel();
        };
      });
      el.querySelectorAll("[data-bulk]").forEach((b) => {
        b.onclick = async () => {
          const act = b.getAttribute("data-bulk");
          if (act === "delete" && !await confirmDialog({ title: "Xóa hàng loạt?", message: `Đưa ${selected.size} sản phẩm đã chọn vào thùng rác?`, confirmText: "Xác nhận", danger: true })) return;
          try {
            await api("/api/admin/products/bulk-action", { method: "POST", json: { product_ids: Array.from(selected), action: act } });
            toast(`Đã thực hiện thao tác cho ${selected.size} sản phẩm.`, "ok");
            selected.clear();
            render();
          } catch (err) { toast(err.message, "err"); }
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 4. FULL PRODUCT EDITOR (§6 — Add & Edit with Tabs, Variants, Specs, SEO)
  // -------------------------------------------------------------------------
  async function renderProductEditor(el, productId) {
    const isNew = !productId;
    const [colsRes, brandsRes, attrsRes, prod] = await Promise.all([
      api("/api/admin/collections"),
      api("/api/admin/brands"),
      api("/api/admin/attributes"),
      isNew ? Promise.resolve(null) : api(`/api/admin/products/${productId}`),
    ]);

    const p = prod || {
      title: "", handle: "", model: "", sku: "", vendor: "", brand_id: null, product_type: "Đàn Piano Cơ",
      primary_collection_id: null, collection_ids: [], condition: "new", short_description: "", body_html: "",
      specs: {}, origin: "", color: "", dimensions: "", weight: "", warranty: "Bảo hành chính hãng tại gia",
      featured_image: "", images: [], video_url: "", tags: [], price_vnd: 0, compare_at_price_vnd: 0,
      sale_price_vnd: 0, cost_price_vnd: null, is_contact_price: false, is_featured: false, status: "published",
      seo_title: "", seo_description: "", canonical_url: "", og_title: "", og_description: "", og_image: "", noindex: false,
      variants: [{ title: "Default Title", sku: "", option1: "Default Title", color: "", condition: "new", price_vnd: 0, compare_at_price_vnd: 0, sale_price_vnd: 0, inventory_quantity: null, inventory_status: "untracked", featured_image: "", available: true }],
      revisions: [],
    };
    let images = Array.isArray(p.images) ? [...p.images] : [];
    let variants = Array.isArray(p.variants) && p.variants.length ? p.variants.map((v) => ({ ...v })) : [];
    let specs = { ...(p.specs || {}) };
    let activeTab = "general";

    // Group attributes by instrument_group
    const attrGroups = {};
    (attrsRes.items || []).forEach((a) => {
      attrGroups[a.instrument_group] = attrGroups[a.instrument_group] || [];
      attrGroups[a.instrument_group].push(a);
    });
    const ptLow = (p.product_type || "").toLowerCase();
    let specGroup = ptLow.includes("guitar") ? "guitar" : (ptLow.includes("điện") || ptLow.includes("dien")) ? "piano_dien" : (ptLow.includes("phụ kiện") || ptLow.includes("amply")) ? "phu_kien" : "piano_co";

    el.innerHTML = `
      <div class="adm-page-head">
        <div>
          <h1 class="adm-page-title">${isNew ? "Thêm sản phẩm mới" : `Chỉnh sửa: ${esc(p.title)}`}</h1>
          <div class="adm-page-sub">${isNew ? "Điền thông tin sản phẩm, giá, biến thể & hình ảnh" : `ID #${p.id} · URL: /products/${esc(p.handle)}`}</div>
        </div>
        <div class="adm-page-actions">
          <button type="button" class="adm-btn" id="peBack">&larr; Danh sách</button>
          ${!isNew ? `<a href="/products/${esc(p.handle)}" target="_blank" class="adm-btn">Xem trên web &nearr;</a>` : ""}
          <button type="button" class="adm-btn adm-btn--primary" id="peSaveBtn">Lưu &amp; Đồng bộ website</button>
        </div>
      </div>

      <div class="adm-tabs" id="peTabs">
        <button type="button" class="adm-tab is-active" data-t="general">Thông tin chung</button>
        <button type="button" class="adm-tab" data-t="pricing">Giá &amp; Phân loại</button>
        <button type="button" class="adm-tab" data-t="variants">Biến thể (${variants.length})</button>
        <button type="button" class="adm-tab" data-t="media">Hình ảnh &amp; Video (${images.length})</button>
        <button type="button" class="adm-tab" data-t="specs">Thông số nhạc cụ</button>
        <button type="button" class="adm-tab" data-t="seo">SEO &amp; Phiên bản</button>
      </div>

      <form id="peForm">
        <div data-pane="general" class="adm-split-main">
          <div>
            <div class="adm-card"><div class="adm-card-body">
              <div class="adm-field"><label class="adm-label">Tên sản phẩm *</label><input name="title" class="adm-input" required value="${esc(p.title)}" /></div>
              <div class="adm-grid-3">
                <div class="adm-field"><label class="adm-label">Mã SKU</label><input name="sku" class="adm-input" value="${esc(p.sku)}" /></div>
                <div class="adm-field"><label class="adm-label">Model</label><input name="model" class="adm-input" value="${esc(p.model)}" /></div>
                <div class="adm-field"><label class="adm-label">Loại nhạc cụ</label><input name="product_type" class="adm-input" value="${esc(p.product_type)}" list="peTypesList" />
                  <datalist id="peTypesList"><option value="Upright Piano"><option value="Grand Piano"><option value="Đàn Piano Điện"><option value="Đàn Guitar Acoustic"><option value="Đàn Guitar Classic"><option value="Đàn Organ"><option value="Phụ kiện Piano"></datalist>
                </div>
              </div>
              <div class="adm-field"><label class="adm-label">Mô tả ngắn / Ưu đãi nổi bật</label><div id="peShortWys"></div></div>
              <div class="adm-field"><label class="adm-label">Mô tả chi tiết sản phẩm</label><div id="peBodyWys"></div></div>
            </div></div>
          </div>
          <div>
            <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Hiển thị &amp; Phân loại</h3></div><div class="adm-card-body">
              <div class="adm-field"><label class="adm-label">Trạng thái hiển thị</label>
                <select name="status" class="adm-select">
                  <option value="published" ${p.status==="published"?"selected":""}>Hiển thị công khai (Published)</option>
                  <option value="hidden" ${p.status==="hidden"?"selected":""}>Ẩn khỏi website</option>
                  <option value="draft" ${p.status==="draft"?"selected":""}>Bản nháp (Draft)</option>
                  <option value="archived" ${p.status==="archived"?"selected":""}>Lưu trữ (Archived)</option>
                </select>
              </div>
              <div class="adm-field"><label class="adm-label">Tình trạng nhạc cụ</label>
                <select name="condition" class="adm-select">
                  <option value="unspecified" ${p.condition==="unspecified"?"selected":""}>Chưa phân loại</option>
                  <option value="new" ${p.condition==="new"?"selected":""}>Mới 100% (Fullbox)</option>
                  <option value="used" ${p.condition==="used"?"selected":""}>Đã qua sử dụng (Nhật bãi / Secondhand)</option>
                  <option value="display" ${p.condition==="display"?"selected":""}>Hàng trưng bày Showroom</option>
                  <option value="preorder" ${p.condition==="preorder"?"selected":""}>Đặt trước (Pre-order)</option>
                </select>
              </div>
              <div class="adm-field"><label class="adm-label">Thương hiệu</label>
                <input name="vendor" class="adm-input" value="${esc(p.vendor)}" list="peBrandsList" />
                <datalist id="peBrandsList">${brandsRes.items.map((b) => `<option value="${esc(b.name)}">`).join("")}</datalist>
              </div>
              <label style="display:flex;align-items:center;gap:8px;margin:10px 0;cursor:pointer;"><input type="checkbox" name="is_featured" ${p.is_featured?"checked":""} /> Đánh dấu sản phẩm nổi bật</label>
              <div class="adm-field"><label class="adm-label">Tags (phân cách dấu phẩy)</label><input name="tags" class="adm-input" value="${esc((p.tags || []).join(", "))}" /></div>
            </div></div>
          </div>
        </div>

        <div data-pane="pricing" style="display:none;">
          <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Quản lý giá bán (VNĐ)</h3></div><div class="adm-card-body">
            <label style="display:flex;align-items:center;gap:8px;margin-bottom:14px;cursor:pointer;"><input type="checkbox" name="is_contact_price" ${p.is_contact_price?"checked":""} /> <strong>Đặt giá là “Liên hệ”</strong></label>
            <div class="adm-grid-4">
              <div class="adm-field"><label class="adm-label">Giá bán chính thức (VNĐ)</label><input type="number" name="price_vnd" class="adm-input" min="0" value="${p.price_vnd || 0}" /></div>
              <div class="adm-field"><label class="adm-label">Giá niêm yết / Giá gạch (VNĐ)</label><input type="number" name="compare_at_price_vnd" class="adm-input" min="0" value="${p.compare_at_price_vnd || 0}" /></div>
              <div class="adm-field"><label class="adm-label">Giá khuyến mãi trực tiếp (VNĐ)</label><input type="number" name="sale_price_vnd" class="adm-input" min="0" value="${p.sale_price_vnd || 0}" /></div>
              <div class="adm-field"><label class="adm-label">Giá nhập nội bộ (chỉ Admin thấy)</label><input type="number" name="cost_price_vnd" class="adm-input" min="0" value="${p.cost_price_vnd != null ? p.cost_price_vnd : ""}" placeholder="Không công khai" /></div>
            </div>
            <div class="adm-field"><label class="adm-label">Danh mục chính</label>
              <select name="primary_collection_id" class="adm-select">
                <option value="">-- Tự động theo bộ lọc danh mục thông minh --</option>
                ${colsRes.items.map((c) => `<option value="${c.id}" ${String(p.primary_collection_id)===String(c.id)?"selected":""}>${esc(c.title)}</option>`).join("")}
              </select>
            </div>
            <div class="adm-field"><label class="adm-label">Gán thêm vào các danh mục phụ</label>
              <div style="max-height:190px;overflow-y:auto;border:1px solid var(--adm-border);padding:10px;display:grid;grid-template-columns:repeat(3,1fr);gap:6px;">
                ${colsRes.items.map((c) => `<label style="font-size:12.5px;display:flex;align-items:center;gap:6px;"><input type="checkbox" class="pe-col-chk" value="${c.id}" ${(p.collection_ids || []).includes(c.id)?"checked":""} /> ${esc(c.title)}</label>`).join("")}
              </div>
            </div>
          </div></div>
        </div>

        <div data-pane="variants" style="display:none;">
          <div class="adm-card">
            <div class="adm-card-head"><h3 class="adm-card-title">Danh sách biến thể (Màu sắc / Phiên bản)</h3><button type="button" class="adm-btn adm-btn--sm adm-btn--primary" id="peAddVar">+ Thêm biến thể</button></div>
            <div class="adm-card-body adm-card-body--flush"><div id="peVarWrap"></div></div>
          </div>
        </div>

        <div data-pane="media" style="display:none;">
          <div class="adm-card">
            <div class="adm-card-head"><h3 class="adm-card-title">Ảnh đại diện &amp; Gallery hình ảnh</h3><button type="button" class="adm-btn adm-btn--sm adm-btn--primary" id="peAddImg">+ Chọn / Tải ảnh lên</button></div>
            <div class="adm-card-body">
              <div id="peImgGrid" class="adm-media-grid" style="margin-bottom:16px;"></div>
              <div class="adm-field"><label class="adm-label">Video sản phẩm (URL YouTube hoặc video MP4/WebM đã tải lên)</label>
                <div style="display:flex;gap:8px;"><input name="video_url" id="peVideoUrl" class="adm-input" value="${esc(p.video_url || "")}" placeholder="https://www.youtube.com/watch?v=... hoặc /media/uploads/..." /><button type="button" class="adm-btn adm-btn--sm" id="pePickVideo">Chọn Video</button></div>
              </div>
            </div>
          </div>
        </div>

        <div data-pane="specs" style="display:none;">
          <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Thông số kỹ thuật theo từng loại nhạc cụ</h3>
            <select id="peSpecGroup" class="adm-select" style="width:auto;">
              <option value="piano_co" ${specGroup==="piano_co"?"selected":""}>Nhóm Piano Cơ</option>
              <option value="piano_dien" ${specGroup==="piano_dien"?"selected":""}>Nhóm Piano Điện</option>
              <option value="guitar" ${specGroup==="guitar"?"selected":""}>Nhóm Guitar</option>
              <option value="organ_khac" ${specGroup==="organ_khac"?"selected":""}>Organ &amp; Nhạc cụ khác</option>
              <option value="phu_kien" ${specGroup==="phu_kien"?"selected":""}>Phụ kiện</option>
            </select>
          </div><div class="adm-card-body">
            <div class="adm-grid-3">
              <div class="adm-field"><label class="adm-label">Xuất xứ</label><input name="origin" class="adm-input" value="${esc(p.origin || "")}" placeholder="Nhật Bản / Đức / Indonesia..." /></div>
              <div class="adm-field"><label class="adm-label">Màu sắc</label><input name="color" class="adm-input" value="${esc(p.color || "")}" placeholder="Đen bóng (PE) / Nâu gỗ..." /></div>
              <div class="adm-field"><label class="adm-label">Chính sách bảo hành</label><input name="warranty" class="adm-input" value="${esc(p.warranty || "")}" /></div>
              <div class="adm-field"><label class="adm-label">Kích thước (R×C×S)</label><input name="dimensions" class="adm-input" value="${esc(p.dimensions || "")}" /></div>
              <div class="adm-field"><label class="adm-label">Trọng lượng</label><input name="weight" class="adm-input" value="${esc(p.weight || "")}" /></div>
            </div>
            <hr style="border:0;border-top:1px solid var(--adm-border);margin:14px 0;" />
            <div id="peDynamicSpecs" class="adm-grid-2"></div>
          </div></div>
        </div>

        <div data-pane="seo" style="display:none;">
          <div class="adm-grid-2">
            <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Cấu hình SEO &amp; Đường dẫn URL</h3></div><div class="adm-card-body">
              <div class="adm-field"><label class="adm-label">URL Slug (đổi slug sẽ tự tạo Redirect 301 bảo toàn SEO)</label><input name="handle" class="adm-input" value="${esc(p.handle || "")}" /></div>
              <div class="adm-field"><label class="adm-label">SEO Title</label><input name="seo_title" class="adm-input" value="${esc(p.seo_title || "")}" /></div>
              <div class="adm-field"><label class="adm-label">Meta Description</label><textarea name="seo_description" class="adm-textarea">${esc(p.seo_description || "")}</textarea></div>
              <div class="adm-field"><label class="adm-label">Canonical URL (để trống nếu dùng mặc định)</label><input name="canonical_url" class="adm-input" value="${esc(p.canonical_url || "")}" /></div>
              <label style="display:flex;align-items:center;gap:8px;cursor:pointer;"><input type="checkbox" name="noindex" ${p.noindex?"checked":""} /> Không cho công cụ tìm kiếm lập chỉ mục (noindex)</label>
            </div></div>
            <div class="adm-card"><div class="adm-card-head"><h3 class="adm-card-title">Lịch sử phiên bản chỉnh sửa</h3></div><div class="adm-card-body adm-card-body--flush">
              ${(p.revisions || []).length ? `<table class="adm-table"><thead><tr><th>Thời gian</th><th>Người sửa</th><th>Thao tác</th></tr></thead><tbody>
                ${p.revisions.map((r) => `<tr><td style="font-size:12px;">${fmtDate(r.created_at)}<br><small>${esc(r.summary)}</small></td><td>${esc(r.username)}</td><td><button type="button" class="adm-btn adm-btn--sm pe-rev-restore" data-rid="${r.id}">Khôi phục</button></td></tr>`).join("")}
              </tbody></table>` : `<div class="adm-empty">Chưa có lịch sử chỉnh sửa nào.</div>`}
            </div></div>
          </div>
        </div>
      </form>`;

    const shortWys = mountWysiwyg(el.querySelector("#peShortWys"), p.short_description || "", () => setDirty(true));
    const bodyWys = mountWysiwyg(el.querySelector("#peBodyWys"), p.body_html || "", () => setDirty(true));

    function renderSpecs() {
      const list = attrGroups[specGroup] || [];
      el.querySelector("#peDynamicSpecs").innerHTML = list.map((a) => {
        const val = specs[a.attr_key] || "";
        if (a.input_type === "select" && (a.options || []).length) {
          return `<div class="adm-field"><label class="adm-label">${esc(a.label)}</label>
            <select class="adm-select pe-spec-inp" data-key="${esc(a.attr_key)}">
              <option value="">-- Chọn --</option>
              ${a.options.map((op) => `<option value="${esc(op)}" ${val===op?"selected":""}>${esc(op)}</option>`).join("")}
            </select></div>`;
        }
        return `<div class="adm-field"><label class="adm-label">${esc(a.label)} ${a.unit ? `(${esc(a.unit)})` : ""}</label>
          <input class="adm-input pe-spec-inp" data-key="${esc(a.attr_key)}" value="${esc(val)}" /></div>`;
      }).join("");
      el.querySelectorAll(".pe-spec-inp").forEach((inp) => {
        inp.oninput = inp.onchange = () => { specs[inp.getAttribute("data-key")] = inp.value; setDirty(true); };
      });
    }
    renderSpecs();
    el.querySelector("#peSpecGroup").onchange = (e) => { specGroup = e.target.value; renderSpecs(); };

    function renderImgs() {
      const g = el.querySelector("#peImgGrid");
      if (!images.length) { g.innerHTML = '<div class="adm-empty" style="grid-column:1/-1;">Chưa có ảnh nào. Bấm "+ Chọn / Tải ảnh lên".</div>'; return; }
      g.innerHTML = images.map((u, idx) => `
        <div class="adm-media-tile">
          <div class="adm-media-tile__thumb"><img src="${esc(u)}" alt="" /></div>
          <div class="adm-media-tile__meta" style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
            <span style="font-size:11px;font-weight:700;color:${idx===0?"var(--adm-brand)":"var(--adm-muted)"};">${idx===0?"Ảnh đại diện":`Ảnh #${idx+1}`}</span>
            <div>
              ${idx>0?`<button type="button" class="adm-btn adm-btn--sm pe-img-main" data-i="${idx}" title="Đặt làm ảnh đại diện">★</button>`:""}
              <button type="button" class="adm-btn adm-btn--sm pe-img-rm" data-i="${idx}" style="color:var(--adm-danger);">&times;</button>
            </div>
          </div>
        </div>`).join("");
      g.querySelectorAll(".pe-img-main").forEach((b) => {
        b.onclick = () => { const i = Number(b.getAttribute("data-i")); const [im] = images.splice(i, 1); images.unshift(im); setDirty(true); renderImgs(); };
      });
      g.querySelectorAll(".pe-img-rm").forEach((b) => {
        b.onclick = () => { images.splice(Number(b.getAttribute("data-i")), 1); setDirty(true); renderImgs(); };
      });
    }
    renderImgs();

    function renderVars() {
      el.querySelector("#peVarWrap").innerHTML = `<table class="adm-table">
        <thead><tr><th>Tên biến thể / Màu</th><th>SKU</th><th>Giá bán (VNĐ)</th><th>Giá niêm yết</th><th>Tồn kho</th><th>Trạng thái kho</th><th></th></tr></thead>
        <tbody>
          ${variants.map((v, idx) => `
            <tr>
              <td><input class="adm-input pv-f" data-i="${idx}" data-k="title" value="${esc(v.title)}" /></td>
              <td><input class="adm-input pv-f" data-i="${idx}" data-k="sku" value="${esc(v.sku || "")}" style="width:120px;" /></td>
              <td><input type="number" class="adm-input pv-f" data-i="${idx}" data-k="price_vnd" value="${v.price_vnd || 0}" style="width:130px;" /></td>
              <td><input type="number" class="adm-input pv-f" data-i="${idx}" data-k="compare_at_price_vnd" value="${v.compare_at_price_vnd || 0}" style="width:130px;" /></td>
              <td><input type="number" class="adm-input pv-f" data-i="${idx}" data-k="inventory_quantity" value="${v.inventory_quantity != null ? v.inventory_quantity : ""}" placeholder="Chưa kiểm" style="width:96px;" /></td>
              <td><select class="adm-select pv-f" data-i="${idx}" data-k="inventory_status" style="width:140px;">
                <option value="untracked" ${v.inventory_status==="untracked"?"selected":""}>Chưa kiểm kê</option>
                <option value="in_stock" ${v.inventory_status==="in_stock"?"selected":""}>Còn hàng</option>
                <option value="out_of_stock" ${v.inventory_status==="out_of_stock"?"selected":""}>Hết hàng</option>
                <option value="preorder" ${v.inventory_status==="preorder"?"selected":""}>Đặt trước</option>
                <option value="display" ${v.inventory_status==="display"?"selected":""}>Hàng trưng bày</option>
                <option value="used" ${v.inventory_status==="used"?"selected":""}>Đã qua sử dụng</option>
              </select></td>
              <td>${variants.length > 1 ? `<button type="button" class="adm-btn adm-btn--sm pv-rm" data-i="${idx}" style="color:var(--adm-danger);">&times;</button>` : ""}</td>
            </tr>`).join("")}
        </tbody></table>`;
      el.querySelectorAll(".pv-f").forEach((inp) => {
        inp.oninput = inp.onchange = () => {
          const i = Number(inp.getAttribute("data-i"));
          const k = inp.getAttribute("data-k");
          if (k === "price_vnd" || k === "compare_at_price_vnd") variants[i][k] = parseInt(inp.value, 10) || 0;
          else if (k === "inventory_quantity") variants[i][k] = inp.value === "" ? null : parseInt(inp.value, 10);
          else { variants[i][k] = inp.value; if (k === "title") { variants[i].option1 = inp.value; variants[i].color = inp.value; } }
          setDirty(true);
        };
      });
      el.querySelectorAll(".pv-rm").forEach((b) => { b.onclick = () => { variants.splice(Number(b.getAttribute("data-i")), 1); setDirty(true); renderVars(); }; });
    }
    renderVars();

    el.querySelector("#peAddVar").onclick = () => {
      variants.push({ title: "Màu mới", sku: "", option1: "Màu mới", color: "", condition: "new", price_vnd: Number(el.querySelector("[name=price_vnd]").value) || 0, compare_at_price_vnd: 0, sale_price_vnd: 0, inventory_quantity: null, inventory_status: "untracked", featured_image: "", available: true });
      setDirty(true);
      renderVars();
    };
    el.querySelector("#peAddImg").onclick = () => openMediaPicker({ mediaType: "image", onSelect: (u) => { images.push(u); setDirty(true); renderImgs(); } });
    el.querySelector("#pePickVideo").onclick = () => openMediaPicker({ mediaType: "video", onSelect: (u) => { el.querySelector("#peVideoUrl").value = u; setDirty(true); } });

    el.querySelectorAll("#peTabs .adm-tab").forEach((t) => {
      t.onclick = () => {
        activeTab = t.getAttribute("data-t");
        el.querySelectorAll("#peTabs .adm-tab").forEach((x) => x.classList.toggle("is-active", x === t));
        el.querySelectorAll("[data-pane]").forEach((pn) => { pn.style.display = pn.getAttribute("data-pane") === activeTab ? "" : "none"; });
      };
    });
    el.querySelector("#peForm").addEventListener("input", () => setDirty(true));
    el.querySelector("#peBack").onclick = () => navigate("products");

    el.querySelectorAll(".pe-rev-restore").forEach((b) => {
      b.onclick = async () => {
        if (!await confirmDialog({ title: "Khôi phục phiên bản?", message: "Phiên bản sản phẩm cũ sẽ được khôi phục lại ngay lập tức.", confirmText: "Khôi phục" })) return;
        await api(`/api/admin/revisions/${b.getAttribute("data-rid")}/restore`, { method: "POST" });
        toast("Đã khôi phục phiên bản sản phẩm!", "ok");
        setDirty(false);
        navigate("product-edit", { id: productId });
      };
    });

    el.querySelector("#peSaveBtn").onclick = async () => {
      const form = el.querySelector("#peForm");
      const fd = new FormData(form);
      const colIds = Array.from(el.querySelectorAll(".pe-col-chk:checked")).map((c) => Number(c.value));
      const payload = {
        title: String(fd.get("title") || "").trim(),
        handle: String(fd.get("handle") || "").trim() || null,
        model: String(fd.get("model") || ""),
        sku: String(fd.get("sku") || ""),
        vendor: String(fd.get("vendor") || ""),
        product_type: String(fd.get("product_type") || ""),
        primary_collection_id: fd.get("primary_collection_id") ? Number(fd.get("primary_collection_id")) : null,
        collection_ids: colIds,
        condition: String(fd.get("condition") || "unspecified"),
        short_description: shortWys.getValue(),
        body_html: bodyWys.getValue(),
        specs,
        origin: String(fd.get("origin") || ""),
        color: String(fd.get("color") || ""),
        dimensions: String(fd.get("dimensions") || ""),
        weight: String(fd.get("weight") || ""),
        warranty: String(fd.get("warranty") || ""),
        featured_image: images[0] || "",
        images,
        video_url: String(fd.get("video_url") || ""),
        tags: String(fd.get("tags") || "").split(",").map((x) => x.trim()).filter(Boolean),
        price_vnd: parseInt(fd.get("price_vnd"), 10) || 0,
        compare_at_price_vnd: parseInt(fd.get("compare_at_price_vnd"), 10) || 0,
        sale_price_vnd: parseInt(fd.get("sale_price_vnd"), 10) || 0,
        cost_price_vnd: fd.get("cost_price_vnd") !== "" ? parseInt(fd.get("cost_price_vnd"), 10) : null,
        is_contact_price: form.querySelector("[name=is_contact_price]").checked,
        is_featured: form.querySelector("[name=is_featured]").checked,
        status: String(fd.get("status") || "published"),
        seo_title: String(fd.get("seo_title") || ""),
        seo_description: String(fd.get("seo_description") || ""),
        canonical_url: String(fd.get("canonical_url") || ""),
        noindex: form.querySelector("[name=noindex]").checked,
        variants,
      };
      if (!payload.title) { toast("Vui lòng nhập tên sản phẩm.", "err"); return; }
      try {
        setSaveStatus("saving");
        const res = isNew
          ? await api("/api/admin/products", { method: "POST", json: payload })
          : await api(`/api/admin/products/${productId}`, { method: "PATCH", json: payload });
        setSaveStatus("saved", "Đã lưu & đồng bộ");
        toast("Đã lưu sản phẩm thành công — website công khai đã cập nhật ngay!", "ok");
        setDirty(false);
        navigate("product-edit", { id: res.id });
      } catch (err) {
        setSaveStatus("dirty");
        toast(err.message, "err");
      }
    };
  }
  A.registerView("product-new", (el) => renderProductEditor(el, null));
  A.registerView("product-edit", (el, params) => renderProductEditor(el, params.id));

  // -------------------------------------------------------------------------
  // 5. PRICE MANAGER (§7 — Preview Old/New -> Confirm -> Apply -> Undo Batch)
  // -------------------------------------------------------------------------
  A.registerView("pricing", async (el) => {
    const [colsRes, brandsRes, histRes] = await Promise.all([
      api("/api/admin/collections"), api("/api/admin/brands"), api("/api/admin/pricing/history"),
    ]);
    let lastPreviewPayload = null;

    el.innerHTML = `
      <div class="adm-page-head">
        <div><h1 class="adm-page-title">Quản lý giá bán hàng loạt</h1><div class="adm-page-sub">Chọn danh mục/thương hiệu → Xem trước giá cũ &amp; giá mới → Xác nhận áp dụng (tự tạo backup và hỗ trợ Hoàn tác)</div></div>
      </div>
      <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Thiết lập điều chỉnh giá</h2></div><div class="adm-card-body">
        <div class="adm-grid-3">
          <div class="adm-field"><label class="adm-label">Lọc theo danh mục</label>
            <select id="prCol" class="adm-select"><option value="">Tất cả danh mục</option>${colsRes.items.map((c) => `<option value="${c.id}">${esc(c.title)} (${c.product_count})</option>`).join("")}</select>
          </div>
          <div class="adm-field"><label class="adm-label">Lọc theo thương hiệu</label>
            <select id="prBrand" class="adm-select"><option value="">Tất cả thương hiệu</option>${brandsRes.items.map((b) => `<option value="${esc(b.name)}">${esc(b.name)} (${b.product_count})</option>`).join("")}</select>
          </div>
          <div class="adm-field"><label class="adm-label">Trường giá cần thay đổi</label>
            <select id="prField" class="adm-select"><option value="price_vnd">Giá bán chính thức</option><option value="compare_at_price_vnd">Giá niêm yết</option><option value="sale_price_vnd">Giá khuyến mãi</option></select>
          </div>
          <div class="adm-field"><label class="adm-label">Phép điều chỉnh</label>
            <select id="prOp" class="adm-select">
              <option value="decrease_percent">Giảm theo phần trăm (%)</option>
              <option value="increase_percent">Tăng theo phần trăm (%)</option>
              <option value="decrease_amount">Giảm theo số tiền (VNĐ)</option>
              <option value="increase_amount">Tăng theo số tiền (VNĐ)</option>
              <option value="set_contact">Đặt toàn bộ thành giá “Liên hệ”</option>
            </select>
          </div>
          <div class="adm-field"><label class="adm-label">Giá trị (% hoặc VNĐ)</label><input type="number" id="prVal" class="adm-input" value="5" min="0" /></div>
          <div class="adm-field"><label class="adm-label">Làm tròn giá</label>
            <select id="prRound" class="adm-select"><option value="0">Không làm tròn</option><option value="10000">Làm tròn 10,000₫</option><option value="100000" selected>Làm tròn 100,000₫</option></select>
          </div>
        </div>
        <div class="adm-field"><label class="adm-label">Lý do cập nhật giá (lưu nhật ký)</label><input id="prReason" class="adm-input" placeholder="Ví dụ: Chương trình ưu đãi Yamaha tháng 12..." /></div>
        <button type="button" class="adm-btn adm-btn--primary" id="prPreviewBtn">Xem trước bảng thay đổi giá</button>
      </div></div>
      <div id="prPreviewCard"></div>
      <div class="adm-card">
        <div class="adm-card-head"><h2 class="adm-card-title">Lịch sử đợt cập nhật giá &amp; Hoàn tác (Undo)</h2></div>
        <div class="adm-card-body adm-card-body--flush">
          ${histRes.batches.length ? `<table class="adm-table"><thead><tr><th>Mã đợt</th><th>Số SP</th><th>Lý do</th><th>Người thực hiện</th><th>Thời gian</th><th></th></tr></thead><tbody>
            ${histRes.batches.map((b) => `<tr><td><strong>${esc(b.batch_id)}</strong></td><td>${b.product_count}</td><td>${esc(b.reason)}</td><td>${esc(b.username)}</td><td style="font-size:12px;">${fmtDate(b.created_at)}</td>
              <td style="text-align:right;">${b.reverted ? '<span class="adm-badge adm-badge--neutral">Đã hoàn tác</span>' : `<button type="button" class="adm-btn adm-btn--sm pr-undo" data-bid="${esc(b.batch_id)}">Hoàn tác (Undo)</button>`}</td></tr>`).join("")}
          </tbody></table>` : `<div class="adm-empty">Chưa có đợt cập nhật giá hàng loạt nào.</div>`}
        </div>
      </div>`;

    el.querySelector("#prPreviewBtn").onclick = async () => {
      lastPreviewPayload = {
        collection_id: el.querySelector("#prCol").value ? Number(el.querySelector("#prCol").value) : null,
        vendor: el.querySelector("#prBrand").value,
        target_field: el.querySelector("#prField").value,
        operation: el.querySelector("#prOp").value,
        value: Number(el.querySelector("#prVal").value) || 0,
        round_to: Number(el.querySelector("#prRound").value) || 0,
        reason: el.querySelector("#prReason").value,
      };
      try {
        const pv = await api("/api/admin/pricing/preview", { method: "POST", json: lastPreviewPayload });
        el.querySelector("#prPreviewCard").innerHTML = `
          <div class="adm-card" style="border-color:var(--adm-brand);">
            <div class="adm-card-head">
              <h2 class="adm-card-title">Xem trước: ${pv.changed_count} / ${pv.total_matched} sản phẩm sẽ đổi giá</h2>
              <button type="button" class="adm-btn adm-btn--primary" id="prApplyBtn" ${pv.changed_count ? "" : "disabled"}>Xác nhận áp dụng ${pv.changed_count} sản phẩm</button>
            </div>
            <div class="adm-card-body adm-card-body--flush"><div class="adm-table-wrap" style="max-height:360px;">
              <table class="adm-table"><thead><tr><th>Sản phẩm</th><th>Thương hiệu</th><th>Giá cũ</th><th>Giá dự kiến mới</th><th>Chênh lệch</th></tr></thead><tbody>
                ${pv.items.map((it) => `<tr><td>${esc(it.title)}</td><td>${esc(it.vendor)}</td><td>${fmtVnd(it.old_value)}</td><td><strong style="color:var(--adm-brand);">${it.is_contact ? "Liên hệ" : fmtVnd(it.new_value)}</strong></td><td style="color:${it.diff < 0 ? "var(--adm-ok)" : it.diff > 0 ? "var(--adm-danger)" : "var(--adm-muted)"};">${it.diff > 0 ? "+" : ""}${fmtNum(it.diff)}₫</td></tr>`).join("")}
              </tbody></table>
            </div></div>
          </div>`;
        const applyBtn = el.querySelector("#prApplyBtn");
        if (applyBtn) {
          applyBtn.onclick = async () => {
            if (!await confirmDialog({ title: "Xác nhận đổi giá hàng loạt?", message: `Áp dụng giá mới cho ${pv.changed_count} sản phẩm? Hệ thống sẽ tự sao lưu DB trước khi thực hiện.`, confirmText: "Áp dụng ngay" })) return;
            const res = await api("/api/admin/pricing/apply", { method: "POST", json: lastPreviewPayload });
            toast(`Đã cập nhật giá ${res.updated} sản phẩm (Đợt ${res.batch_id}).`, "ok");
            navigate("pricing");
          };
        }
      } catch (err) { toast(err.message, "err"); }
    };

    el.querySelectorAll(".pr-undo").forEach((b) => {
      b.onclick = async () => {
        const bid = b.getAttribute("data-bid");
        if (!await confirmDialog({ title: `Hoàn tác đợt giá ${bid}?`, message: "Toàn bộ sản phẩm trong đợt này sẽ trở về giá trước đó.", confirmText: "Hoàn tác" })) return;
        const r = await api(`/api/admin/pricing/undo/${encodeURIComponent(bid)}`, { method: "POST" });
        toast(`Đã hoàn tác giá cho ${r.reverted} sản phẩm.`, "ok");
        navigate("pricing");
      };
    });
  });

  // -------------------------------------------------------------------------
  // 6. BULK EDITOR & CSV / XLSX IMPORT/EXPORT (§23)
  // -------------------------------------------------------------------------
  A.registerView("bulk", async (el) => {
    let page = 1;
    let q = "";
    let importPreviewData = null;

    async function loadGrid() {
      const res = await api(`/api/admin/products?q=${encodeURIComponent(q)}&page=${page}&limit=25`);
      const tbody = el.querySelector("#bkTbody");
      tbody.innerHTML = res.items.map((p) => `
        <tr data-id="${p.id}">
          <td style="font-size:11.5px;color:var(--adm-muted);">${p.id}</td>
          <td><input class="adm-input bk-c" data-f="title" value="${esc(p.title)}" /></td>
          <td><input class="adm-input bk-c" data-f="sku" value="${esc(p.sku || "")}" style="width:110px;" /></td>
          <td><input class="adm-input bk-c" data-f="vendor" value="${esc(p.vendor || "")}" style="width:120px;" /></td>
          <td><input type="number" class="adm-input bk-c" data-f="price_vnd" value="${p.price_vnd}" style="width:120px;" /></td>
          <td><input type="number" class="adm-input bk-c" data-f="compare_at_price_vnd" value="${p.compare_at_price_vnd}" style="width:120px;" /></td>
          <td><select class="adm-select bk-c" data-f="status" style="width:115px;">
            <option value="published" ${p.status==="published"?"selected":""}>Hiển thị</option>
            <option value="hidden" ${p.status==="hidden"?"selected":""}>Ẩn</option>
            <option value="draft" ${p.status==="draft"?"selected":""}>Nháp</option>
          </select></td>
          <td><input class="adm-input bk-c" data-f="tags" value="${esc((p.tags || []).join(", "))}" style="width:140px;" /></td>
        </tr>`).join("");
      el.querySelector("#bkPageInfo").textContent = `Trang ${res.page} / ${res.total_pages} (${fmtNum(res.total)} SP)`;
      tbody.querySelectorAll(".bk-c").forEach((inp) => {
        inp.oninput = inp.onchange = () => { inp.closest("tr").dataset.modified = "1"; setDirty(true); };
        // Support multi-cell TSV paste directly from Excel!
        inp.onpaste = (e) => {
          const text = (e.clipboardData || window.clipboardData).getData("text");
          if (!text || (!text.includes("\t") && !text.includes("\n"))) return;
          e.preventDefault();
          const lines = text.replace(/\r/g, "").split("\n").filter((l) => l.length > 0);
          const allTrs = Array.from(tbody.querySelectorAll("tr"));
          const startTr = inp.closest("tr");
          const rIdx = allTrs.indexOf(startTr);
          const fields = ["title", "sku", "vendor", "price_vnd", "compare_at_price_vnd", "status", "tags"];
          const cIdx = fields.indexOf(inp.getAttribute("data-f"));
          lines.forEach((line, dr) => {
            const tr = allTrs[rIdx + dr];
            if (!tr) return;
            line.split("\t").forEach((val, dc) => {
              const fk = fields[cIdx + dc];
              const cell = fk ? tr.querySelector(`[data-f="${fk}"]`) : null;
              if (cell) { cell.value = val.trim(); tr.dataset.modified = "1"; }
            });
          });
          setDirty(true);
          toast(`Đã dán ${lines.length} dòng dữ liệu từ Excel vào bảng.`, "ok");
        };
      });
    }

    el.innerHTML = `
      <div class="adm-page-head">
        <div><h1 class="adm-page-title">Chỉnh sửa hàng loạt &amp; Nhập/Xuất Excel</h1><div class="adm-page-sub">Sửa nhiều dòng trực tiếp (hỗ trợ dán nhiều ô từ Excel), hoặc nhập CSV/XLSX có xem trước sự khác biệt</div></div>
        <div class="adm-page-actions">
          <a href="/api/admin/products/export/file?fmt=xlsx" class="adm-btn">Xuất Excel (.xlsx)</a>
          <a href="/api/admin/products/export/file?fmt=csv" class="adm-btn">Xuất CSV</a>
          <button type="button" class="adm-btn adm-btn--primary" id="bkSaveAll">Lưu các dòng đã sửa</button>
        </div>
      </div>
      <div class="adm-card">
        <div class="adm-card-head"><h2 class="adm-card-title">Nhập sản phẩm / bảng giá từ Excel (.xlsx) hoặc CSV</h2></div>
        <div class="adm-card-body">
          <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;">
            <input type="file" id="bkImportFile" accept=".csv,.xlsx" />
            <button type="button" class="adm-btn adm-btn--dark" id="bkImportPreviewBtn">Kiểm tra &amp; Xem trước Import</button>
            <span style="font-size:12px;color:var(--adm-muted);">Cột hỗ trợ: id, handle, title, sku, vendor, product_type, price_vnd, compare_at_price_vnd, status</span>
          </div>
          <div id="bkImportPreviewBox" style="margin-top:14px;"></div>
        </div>
      </div>
      <div class="adm-card">
        <div class="adm-toolbar">
          <input id="bkQ" class="adm-input adm-input--inline" style="min-width:240px;" placeholder="Lọc sản phẩm trong bảng..." />
          <span id="bkPageInfo" style="margin-left:auto;font-size:12.5px;color:var(--adm-muted);"></span>
          <button type="button" class="adm-btn adm-btn--sm" id="bkPrev">&larr;</button>
          <button type="button" class="adm-btn adm-btn--sm" id="bkNext">&rarr;</button>
        </div>
        <div class="adm-table-wrap"><table class="adm-table">
          <thead><tr><th>ID</th><th>Tên sản phẩm</th><th>SKU</th><th>Thương hiệu</th><th>Giá bán</th><th>Giá niêm yết</th><th>Trạng thái</th><th>Tags</th></tr></thead>
          <tbody id="bkTbody"></tbody>
        </table></div>
      </div>`;

    await loadGrid();
    let tmr = null;
    el.querySelector("#bkQ").oninput = (e) => { clearTimeout(tmr); q = e.target.value; page = 1; tmr = setTimeout(loadGrid, 260); };
    el.querySelector("#bkPrev").onclick = () => { if (page > 1) { page--; loadGrid(); } };
    el.querySelector("#bkNext").onclick = () => { page++; loadGrid(); };

    el.querySelector("#bkSaveAll").onclick = async () => {
      const modRows = [];
      el.querySelectorAll("#bkTbody tr[data-modified='1']").forEach((tr) => {
        modRows.push({
          id: Number(tr.getAttribute("data-id")),
          title: tr.querySelector("[data-f=title]").value,
          sku: tr.querySelector("[data-f=sku]").value,
          vendor: tr.querySelector("[data-f=vendor]").value,
          price_vnd: parseInt(tr.querySelector("[data-f=price_vnd]").value, 10) || 0,
          compare_at_price_vnd: parseInt(tr.querySelector("[data-f=compare_at_price_vnd]").value, 10) || 0,
          status: tr.querySelector("[data-f=status]").value,
          tags: tr.querySelector("[data-f=tags]").value.split(",").map((x) => x.trim()).filter(Boolean),
        });
      });
      if (!modRows.length) { toast("Chưa có dòng nào được chỉnh sửa.", "err"); return; }
      const r = await api("/api/admin/products/bulk-edit", { method: "POST", json: { rows: modRows } });
      setDirty(false);
      toast(`Đã cập nhật đồng loạt ${r.updated} sản phẩm!`, "ok");
      loadGrid();
    };

    el.querySelector("#bkImportPreviewBtn").onclick = async () => {
      const fInput = el.querySelector("#bkImportFile");
      if (!fInput.files || !fInput.files[0]) { toast("Vui lòng chọn file CSV hoặc XLSX.", "err"); return; }
      const fd = new FormData();
      fd.append("file", fInput.files[0]);
      try {
        const pv = await api("/api/admin/products/import/preview", { method: "POST", body: fd });
        importPreviewData = pv;
        el.querySelector("#bkImportPreviewBox").innerHTML = `
          <div style="padding:12px;border:1px solid var(--adm-brand);background:var(--adm-surface-2);">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:10px;">
              <div><strong>Kết quả kiểm tra:</strong> Hợp lệ: <span style="color:var(--adm-ok)">${pv.valid_count}</span> · Lỗi: <span style="color:var(--adm-danger)">${pv.error_count}</span> · Tạo mới: <strong>${pv.create_count}</strong> · Cập nhật: <strong>${pv.update_count}</strong></div>
              <button type="button" class="adm-btn adm-btn--primary" id="bkCommitBtn" ${pv.valid_count ? "" : "disabled"}>Xác nhận Import (${pv.valid_count} dòng)</button>
            </div>
            ${pv.errors.length ? `<div style="color:var(--adm-danger);font-size:12px;margin-bottom:8px;">${pv.errors.map((e) => `Dòng ${e.row}: ${esc(e.error)}`).join(" | ")}</div>` : ""}
            <div class="adm-table-wrap" style="max-height:260px;"><table class="adm-table"><thead><tr><th>Dòng</th><th>Hành động</th><th>Sản phẩm</th><th>Giá bán</th><th>Thay đổi</th></tr></thead><tbody>
              ${pv.preview.map((it) => `<tr><td>${it.row}</td><td><span class="adm-badge ${it.mode==="create"?"adm-badge--ok":"adm-badge--info"}">${it.mode==="create"?"Tạo mới":"Cập nhật"}</span></td><td>${esc(it.title)}</td><td>${fmtVnd(it.price_vnd)}</td><td style="font-size:11.5px;">${Object.entries(it.changes || {}).map(([k, v]) => `${k}: ${esc(v.before)} → <strong>${esc(v.after)}</strong>`).join("; ") || "—"}</td></tr>`).join("")}
            </tbody></table></div>
          </div>`;
        const cb = el.querySelector("#bkCommitBtn");
        if (cb) {
          cb.onclick = async () => {
            if (!await confirmDialog({ title: "Xác nhận Import dữ liệu?", message: `Tạo mới ${pv.create_count} và cập nhật ${pv.update_count} sản phẩm? Hệ thống sẽ tự sao lưu trước khi ghi.`, confirmText: "Thực hiện Import" })) return;
            const res = await api("/api/admin/products/import/commit", { method: "POST", json: { items: importPreviewData.payload_items } });
            toast(`Import hoàn tất: tạo ${res.created}, cập nhật ${res.updated} (Backup: ${res.backup}).`, "ok");
            el.querySelector("#bkImportPreviewBox").innerHTML = "";
            loadGrid();
          };
        }
      } catch (err) { toast(err.message, "err"); }
    };
  });

  // -------------------------------------------------------------------------
  // 7. COLLECTIONS TREE (§8 — Hierarchical Tree, DnD, Safe Delete w/ Move)
  // -------------------------------------------------------------------------
  A.registerView("collections", async (el) => {
    async function render() {
      const res = await api("/api/admin/collections");
      const items = res.items || [];
      const byParent = {};
      items.forEach((c) => {
        const pid = c.parent_id || 0;
        byParent[pid] = byParent[pid] || [];
        byParent[pid].push(c);
      });
      const flatTree = [];
      function walk(pid, depth) {
        (byParent[pid] || []).forEach((c) => {
          flatTree.push({ ...c, depth });
          walk(c.id, depth + 1);
        });
      }
      walk(0, 0);
      // Append any orphan nodes just in case
      const seen = new Set(flatTree.map((x) => x.id));
      items.forEach((c) => { if (!seen.has(c.id)) flatTree.push({ ...c, depth: 0 }); });

      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý danh mục (${items.length})</h1><div class="adm-page-sub">Cây danh mục phân cấp — kéo thả sắp xếp, chỉnh SEO, quy tắc tự động và chuyển sản phẩm an toàn khi xóa</div></div>
          <div class="adm-page-actions">
            <button type="button" class="adm-btn adm-btn--primary" id="colAddBtn">+ Thêm danh mục</button>
          </div>
        </div>
        <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><div class="adm-table-wrap">
          <table class="adm-table">
            <thead><tr><th style="width:32px;"></th><th>Tên danh mục (Cây phân cấp)</th><th>URL Handle</th><th>Loại</th><th>Số SP</th><th>Hiển thị</th><th style="text-align:right;">Thao tác</th></tr></thead>
            <tbody id="colTbody">
              ${flatTree.map((c) => `
                <tr draggable="true" data-cid="${c.id}" data-pid="${c.parent_id || ""}">
                  <td class="adm-drag-handle" title="Kéo thả để sắp xếp">&#9776;</td>
                  <td style="padding-left:${12 + c.depth * 24}px;">
                    ${c.depth > 0 ? '<span style="color:var(--adm-muted);margin-right:4px;">└─</span>' : ""}
                    <strong>${esc(c.title)}</strong>
                  </td>
                  <td style="font-size:12px;color:var(--adm-muted);">/collections/${esc(c.handle)}</td>
                  <td><span class="adm-badge adm-badge--neutral">${esc(c.rule_type)}</span></td>
                  <td><strong>${fmtNum(c.product_count)}</strong></td>
                  <td>${c.is_visible ? '<span class="adm-badge adm-badge--ok">Hiện</span>' : '<span class="adm-badge adm-badge--warn">Ẩn</span>'}</td>
                  <td style="text-align:right;white-space:nowrap;">
                    <a href="/collections/${esc(c.handle)}" target="_blank" class="adm-btn adm-btn--sm" title="Xem trước">&nearr;</a>
                    <button type="button" class="adm-btn adm-btn--sm col-edit" data-cid="${c.id}">Sửa</button>
                    <button type="button" class="adm-btn adm-btn--sm col-del" data-cid="${c.id}" style="color:var(--adm-danger);">Xóa</button>
                  </td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div></div></div>`;

      const mapById = Object.fromEntries(items.map((c) => [c.id, c]));

      function openColModal(col) {
        const isEdit = Boolean(col);
        const c = col || { title: "", handle: "", parent_id: null, description: "", image_url: "", banner_url: "", rule_type: "manual", rules: {}, is_visible: true, seo_title: "", seo_description: "" };
        openModal({
          title: isEdit ? `Chỉnh sửa danh mục: ${c.title}` : "Tạo danh mục mới",
          wide: true,
          bodyHtml: `
            <form id="colModalForm">
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">Tên danh mục *</label><input name="title" class="adm-input" required value="${esc(c.title)}" /></div>
                <div class="adm-field"><label class="adm-label">URL Slug (Handle)</label><input name="handle" class="adm-input" value="${esc(c.handle)}" placeholder="Tự tạo nếu để trống" /></div>
                <div class="adm-field"><label class="adm-label">Danh mục cha</label>
                  <select name="parent_id" class="adm-select"><option value="">-- Danh mục gốc --</option>
                    ${items.filter((x) => !isEdit || x.id !== c.id).map((x) => `<option value="${x.id}" ${String(c.parent_id)===String(x.id)?"selected":""}>${esc(x.title)}</option>`).join("")}
                  </select>
                </div>
                <div class="adm-field"><label class="adm-label">Cơ chế phân loại</label>
                  <select name="rule_type" class="adm-select">
                    <option value="smart" ${c.rule_type==="smart"?"selected":""}>Thông minh (Smart + Gán tay)</option>
                    <option value="manual" ${c.rule_type==="manual"?"selected":""}>Thủ công (Chỉ SP được gán)</option>
                  </select>
                </div>
                <div class="adm-field"><label class="adm-label">Ảnh đại diện</label>
                  <div style="display:flex;gap:6px;"><input name="image_url" id="cmImg" class="adm-input" value="${esc(c.image_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="cmPickImg">Chọn ảnh</button></div>
                </div>
                <div class="adm-field"><label class="adm-label">Banner danh mục</label>
                  <div style="display:flex;gap:6px;"><input name="banner_url" id="cmBan" class="adm-input" value="${esc(c.banner_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="cmPickBan">Chọn ảnh</button></div>
                </div>
              </div>
              <div class="adm-grid-3" style="padding:10px;background:var(--adm-surface-2);border:1px solid var(--adm-border);margin-bottom:12px;">
                <div class="adm-field" style="margin:0;"><label class="adm-label">Quy tắc tự động: Thương hiệu</label><input name="rule_vendor" class="adm-input" value="${esc((c.rules && c.rules.vendor) || "")}" placeholder="VD: Yamaha" /></div>
                <div class="adm-field" style="margin:0;"><label class="adm-label">Quy tắc: Loại SP</label><input name="rule_type_kw" class="adm-input" value="${esc((c.rules && c.rules.product_type) || "")}" placeholder="VD: Grand Piano" /></div>
                <div class="adm-field" style="margin:0;"><label class="adm-label">Quy tắc: Từ khóa</label><input name="rule_keyword" class="adm-input" value="${esc((c.rules && c.rules.keyword) || "")}" placeholder="VD: U3H" /></div>
              </div>
              <div class="adm-field"><label class="adm-label">Mô tả danh mục</label><textarea name="description" class="adm-textarea">${esc(c.description || "")}</textarea></div>
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">SEO Title</label><input name="seo_title" class="adm-input" value="${esc(c.seo_title || "")}" /></div>
                <div class="adm-field"><label class="adm-label">SEO Description</label><input name="seo_description" class="adm-input" value="${esc(c.seo_description || "")}" /></div>
              </div>
              <label style="display:flex;align-items:center;gap:8px;"><input type="checkbox" name="is_visible" ${c.is_visible?"checked":""} /> Hiển thị danh mục trên website</label>
            </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="cmSave">Lưu danh mục</button>`,
          onMount: (m) => {
            m.querySelector("#cmPickImg").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#cmImg").value = u; } });
            m.querySelector("#cmPickBan").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#cmBan").value = u; } });
            m.querySelector("#cmSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#colModalForm"));
              const rules = {};
              if (fd.get("rule_vendor")) rules.vendor = fd.get("rule_vendor");
              if (fd.get("rule_type_kw")) rules.product_type = fd.get("rule_type_kw");
              if (fd.get("rule_keyword")) rules.keyword = fd.get("rule_keyword");
              const payload = {
                title: String(fd.get("title") || "").trim(),
                handle: String(fd.get("handle") || "").trim() || null,
                parent_id: fd.get("parent_id") ? Number(fd.get("parent_id")) : null,
                rule_type: String(fd.get("rule_type") || "smart"),
                rules,
                image_url: String(fd.get("image_url") || ""),
                banner_url: String(fd.get("banner_url") || ""),
                description: String(fd.get("description") || ""),
                seo_title: String(fd.get("seo_title") || ""),
                seo_description: String(fd.get("seo_description") || ""),
                is_visible: m.querySelector("[name=is_visible]").checked,
              };
              try {
                if (isEdit) await api(`/api/admin/collections/${c.id}`, { method: "PATCH", json: payload });
                else await api("/api/admin/collections", { method: "POST", json: payload });
                toast("Đã lưu danh mục thành công!", "ok");
                closeModal();
                render();
              } catch (err) { toast(err.message, "err"); }
            };
          },
        });
      }

      el.querySelector("#colAddBtn").onclick = () => openColModal(null);
      el.querySelectorAll(".col-edit").forEach((b) => { b.onclick = () => openColModal(mapById[Number(b.getAttribute("data-cid"))]); });
      el.querySelectorAll(".col-del").forEach((b) => {
        b.onclick = () => {
          const col = mapById[Number(b.getAttribute("data-cid"))];
          openModal({
            title: `Xóa danh mục "${col.title}"`,
            bodyHtml: `
              <p>Danh mục này hiện liên kết <strong>${col.product_count} sản phẩm</strong>. Hệ thống sẽ KHÔNG xóa sản phẩm. Bạn có thể chuyển các sản phẩm sang một danh mục khác trước khi xóa:</p>
              <div class="adm-field"><label class="adm-label">Chuyển sản phẩm sang danh mục (tùy chọn)</label>
                <select id="delMoveTarget" class="adm-select"><option value="">-- Không chuyển, giữ nguyên sản phẩm --</option>
                  ${items.filter((x) => x.id !== col.id).map((x) => `<option value="${x.id}">${esc(x.title)}</option>`).join("")}
                </select>
              </div>`,
            footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--danger" id="delColConfirm">Xác nhận xóa danh mục</button>`,
            onMount: (m) => {
              m.querySelector("#delColConfirm").onclick = async () => {
                const mv = m.querySelector("#delMoveTarget").value;
                await api(`/api/admin/collections/${col.id}?confirm=true${mv ? `&move_to_id=${mv}` : ""}`, { method: "DELETE" });
                toast("Đã xóa danh mục an toàn.", "ok");
                closeModal();
                render();
              };
            },
          });
        };
      });

      // Drag-and-drop reorder
      let dragRow = null;
      const tb = el.querySelector("#colTbody");
      tb.querySelectorAll("tr").forEach((tr) => {
        tr.ondragstart = () => { dragRow = tr; tr.style.opacity = "0.5"; };
        tr.ondragend = () => { tr.style.opacity = "1"; };
        tr.ondragover = (e) => { e.preventDefault(); };
        tr.ondrop = async (e) => {
          e.preventDefault();
          if (!dragRow || dragRow === tr) return;
          tb.insertBefore(dragRow, tr);
          const payload = Array.from(tb.querySelectorAll("tr")).map((row, idx) => ({
            id: Number(row.getAttribute("data-cid")),
            parent_id: row.getAttribute("data-pid") ? Number(row.getAttribute("data-pid")) : null,
            sort_order: idx + 1,
          }));
          await api("/api/admin/collections/reorder", { method: "POST", json: { items: payload } });
          toast("Đã lưu thứ tự danh mục.", "ok");
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 8. BRANDS MANAGER (§9)
  // -------------------------------------------------------------------------
  A.registerView("brands", async (el) => {
    async function render() {
      const res = await api("/api/admin/brands");
      const items = res.items || [];
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý thương hiệu (${items.length})</h1><div class="adm-page-sub">Đồng bộ trực tiếp trên bộ lọc danh mục, trang sản phẩm và dải đối tác trang chủ</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="brAddBtn">+ Thêm thương hiệu</button>
        </div>
        <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><div class="adm-table-wrap">
          <table class="adm-table"><thead><tr><th>Logo</th><th>Tên thương hiệu</th><th>Slug</th><th>Số SP</th><th>Hiển thị</th><th style="text-align:right;">Thao tác</th></tr></thead>
          <tbody>
            ${items.map((b) => `<tr>
              <td>${b.logo_url ? `<img src="${esc(b.logo_url)}" style="height:28px;max-width:72px;object-fit:contain;" />` : '<span style="color:var(--adm-muted);font-size:11px;">Chưa có</span>'}</td>
              <td><strong>${esc(b.name)}</strong></td>
              <td style="font-size:12px;color:var(--adm-muted);">${esc(b.slug)}</td>
              <td>${fmtNum(b.product_count)}</td>
              <td>${b.is_visible ? '<span class="adm-badge adm-badge--ok">Hiện</span>' : '<span class="adm-badge adm-badge--warn">Ẩn</span>'}</td>
              <td style="text-align:right;white-space:nowrap;">
                <a href="/collections/vendors?q=${encodeURIComponent(b.name)}" target="_blank" class="adm-btn adm-btn--sm">Xem SP &nearr;</a>
                <button type="button" class="adm-btn adm-btn--sm br-edit" data-id="${b.id}">Sửa</button>
                <button type="button" class="adm-btn adm-btn--sm br-del" data-id="${b.id}" style="color:var(--adm-danger);">Xóa</button>
              </td>
            </tr>`).join("")}
          </tbody></table>
        </div></div></div>`;

      const byId = Object.fromEntries(items.map((x) => [x.id, x]));
      function openBrandModal(b) {
        const isE = Boolean(b);
        const cur = b || { name: "", slug: "", logo_url: "", banner_url: "", description: "", sort_order: 0, is_visible: true };
        openModal({
          title: isE ? `Chỉnh sửa thương hiệu: ${cur.name}` : "Thêm thương hiệu mới",
          bodyHtml: `<form id="brForm">
            <div class="adm-field"><label class="adm-label">Tên thương hiệu *</label><input name="name" class="adm-input" required value="${esc(cur.name)}" /></div>
            <div class="adm-field"><label class="adm-label">Logo thương hiệu</label><div style="display:flex;gap:6px;"><input name="logo_url" id="brLogo" class="adm-input" value="${esc(cur.logo_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="brPickLogo">Chọn ảnh</button></div></div>
            <div class="adm-field"><label class="adm-label">Banner thương hiệu</label><div style="display:flex;gap:6px;"><input name="banner_url" id="brBan" class="adm-input" value="${esc(cur.banner_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="brPickBan">Chọn ảnh</button></div></div>
            <div class="adm-field"><label class="adm-label">Mô tả</label><textarea name="description" class="adm-textarea">${esc(cur.description || "")}</textarea></div>
            <label style="display:flex;align-items:center;gap:8px;"><input type="checkbox" name="is_visible" ${cur.is_visible?"checked":""} /> Hiển thị công khai</label>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="brSave">Lưu</button>`,
          onMount: (m) => {
            m.querySelector("#brPickLogo").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#brLogo").value = u; } });
            m.querySelector("#brPickBan").onclick = () => openMediaPicker({ onSelect: (u) => { m.querySelector("#brBan").value = u; } });
            m.querySelector("#brSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#brForm"));
              const payload = {
                name: String(fd.get("name") || "").trim(),
                logo_url: String(fd.get("logo_url") || ""),
                banner_url: String(fd.get("banner_url") || ""),
                description: String(fd.get("description") || ""),
                is_visible: m.querySelector("[name=is_visible]").checked,
              };
              try {
                if (isE) await api(`/api/admin/brands/${cur.id}`, { method: "PATCH", json: payload });
                else await api("/api/admin/brands", { method: "POST", json: payload });
                toast("Đã lưu thương hiệu!", "ok");
                closeModal();
                render();
              } catch (err) { toast(err.message, "err"); }
            };
          },
        });
      }
      el.querySelector("#brAddBtn").onclick = () => openBrandModal(null);
      el.querySelectorAll(".br-edit").forEach((b) => { b.onclick = () => openBrandModal(byId[Number(b.getAttribute("data-id"))]); });
      el.querySelectorAll(".br-del").forEach((b) => {
        b.onclick = async () => {
          if (!await confirmDialog({ title: "Xóa thương hiệu?", message: "Sản phẩm thuộc thương hiệu vẫn được giữ nguyên.", confirmText: "Xóa", danger: true })) return;
          await api(`/api/admin/brands/${b.getAttribute("data-id")}`, { method: "DELETE" });
          toast("Đã xóa thương hiệu.", "ok");
          render();
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 9. INVENTORY & VARIANTS (§10 — Honest Untracked State + Stock Logs)
  // -------------------------------------------------------------------------
  A.registerView("inventory", async (el) => {
    let q = "", status = "all", page = 1;
    async function render() {
      const [res, logsRes] = await Promise.all([
        api(`/api/admin/inventory?q=${encodeURIComponent(q)}&status=${status}&page=${page}&limit=25`),
        api("/api/admin/inventory/logs?limit=15"),
      ]);
      const s = res.summary || {};
      const stLabels = { untracked: "Chưa kiểm kê", in_stock: "Còn hàng", out_of_stock: "Hết hàng", preorder: "Đặt trước", display: "Trưng bày", used: "Đã qua sử dụng" };
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Tồn kho &amp; Biến thể (${fmtNum(s.total_variants)})</h1><div class="adm-page-sub">Không tự gán số lượng giả — sản phẩm chưa kiểm kê được đánh dấu rõ ràng để nhập kho thực tế</div></div>
        </div>
        <div class="adm-grid-4" style="margin-bottom:14px;">
          <div class="adm-kpi"><div class="adm-kpi-label">Chưa kiểm kê</div><div class="adm-kpi-val">${fmtNum(s.untracked_count)}</div></div>
          <div class="adm-kpi"><div class="adm-kpi-label">Còn hàng</div><div class="adm-kpi-val" style="color:var(--adm-ok);">${fmtNum(s.in_stock_count)}</div></div>
          <div class="adm-kpi"><div class="adm-kpi-label">Sắp hết / Hết hàng</div><div class="adm-kpi-val" style="color:var(--adm-danger);">${fmtNum(s.low_stock_count)} / ${fmtNum(s.out_of_stock_count)}</div></div>
          <div class="adm-kpi"><div class="adm-kpi-label">Trưng bày / Đặt trước</div><div class="adm-kpi-val">${fmtNum(s.display_count)} / ${fmtNum(s.preorder_count)}</div></div>
        </div>
        <div class="adm-card">
          <div class="adm-toolbar">
            <input id="invQ" class="adm-input adm-input--inline" style="min-width:220px;" value="${esc(q)}" placeholder="Tìm sản phẩm, biến thể, SKU..." />
            <select id="invSt" class="adm-select adm-input--inline">
              <option value="all" ${status==="all"?"selected":""}>Tất cả trạng thái</option>
              <option value="untracked" ${status==="untracked"?"selected":""}>Chưa kiểm kê</option>
              <option value="in_stock" ${status==="in_stock"?"selected":""}>Còn hàng</option>
              <option value="low_stock" ${status==="low_stock"?"selected":""}>Tồn kho thấp</option>
              <option value="out_of_stock" ${status==="out_of_stock"?"selected":""}>Hết hàng</option>
              <option value="preorder" ${status==="preorder"?"selected":""}>Đặt trước</option>
              <option value="display" ${status==="display"?"selected":""}>Hàng trưng bày</option>
              <option value="used" ${status==="used"?"selected":""}>Đã qua sử dụng</option>
            </select>
          </div>
          <div class="adm-table-wrap"><table class="adm-table">
            <thead><tr><th>Sản phẩm &amp; Biến thể</th><th>SKU</th><th>Số lượng kho</th><th>Trạng thái kho</th><th>Lý do / Ghi chú</th><th></th></tr></thead>
            <tbody>
              ${res.items.map((v) => `<tr data-vid="${v.id}">
                <td><strong>${esc(v.product_title)}</strong><div style="font-size:11.5px;color:var(--adm-muted);">${v.title !== "Default Title" ? esc(v.title) : "Mặc định"} · ${esc(v.vendor || "")}</div></td>
                <td style="font-size:12px;">${esc(v.sku || "—")}</td>
                <td><input type="number" class="adm-input inv-qty" value="${v.inventory_quantity != null ? v.inventory_quantity : ""}" placeholder="—" min="0" style="width:86px;height:28px;" /></td>
                <td><select class="adm-select inv-stat" style="width:140px;height:28px;">
                  ${Object.entries(stLabels).map(([k, l]) => `<option value="${k}" ${v.inventory_status===k?"selected":""}>${l}</option>`).join("")}
                </select></td>
                <td><input class="adm-input inv-rsn" placeholder="Nhập kho / kiểm kê..." style="height:28px;min-width:140px;" /></td>
                <td><button type="button" class="adm-btn adm-btn--sm adm-btn--primary inv-save">Cập nhật</button></td>
              </tr>`).join("")}
            </tbody>
          </table></div>
          <div class="adm-pagination">
            <span>Trang ${res.page} / ${res.total_pages}</span>
            <div style="display:flex;gap:6px;"><button class="adm-btn adm-btn--sm" id="invPrev" ${page<=1?"disabled":""}>&larr;</button><button class="adm-btn adm-btn--sm" id="invNext" ${page>=res.total_pages?"disabled":""}>&rarr;</button></div>
          </div>
        </div>
        <div class="adm-card">
          <div class="adm-card-head"><h2 class="adm-card-title">Lịch sử nhập xuất &amp; điều chỉnh tồn kho</h2></div>
          <div class="adm-card-body adm-card-body--flush">
            ${logsRes.items.length ? `<table class="adm-table"><thead><tr><th>Thời gian</th><th>Sản phẩm</th><th>Thay đổi</th><th>Trạng thái mới</th><th>Lý do</th><th>Người thực hiện</th></tr></thead><tbody>
              ${logsRes.items.map((l) => `<tr><td style="font-size:12px;">${fmtDate(l.created_at)}</td><td>${esc(l.product_title || "")}</td><td>${l.previous_qty ?? "—"} → <strong>${l.new_qty ?? "—"}</strong></td><td>${esc(stLabels[l.new_status] || l.new_status)}</td><td>${esc(l.reason)}</td><td>${esc(l.username)}</td></tr>`).join("")}
            </tbody></table>` : `<div class="adm-empty">Chưa có lịch sử điều chỉnh kho nào.</div>`}
          </div>
        </div>`;

      let tmr = null;
      el.querySelector("#invQ").oninput = (e) => { clearTimeout(tmr); q = e.target.value; page = 1; tmr = setTimeout(render, 260); };
      el.querySelector("#invSt").onchange = (e) => { status = e.target.value; page = 1; render(); };
      el.querySelector("#invPrev").onclick = () => { if (page > 1) { page--; render(); } };
      el.querySelector("#invNext").onclick = () => { page++; render(); };
      el.querySelectorAll(".inv-save").forEach((b) => {
        b.onclick = async () => {
          const tr = b.closest("tr");
          const vid = tr.getAttribute("data-vid");
          const qv = tr.querySelector(".inv-qty").value;
          const st = tr.querySelector(".inv-stat").value;
          const rsn = tr.querySelector(".inv-rsn").value;
          await api(`/api/admin/inventory/${vid}`, {
            method: "PATCH",
            json: { inventory_quantity: qv === "" ? null : parseInt(qv, 10), inventory_status: st, reason: rsn || "Cập nhật kho" },
          });
          toast("Đã cập nhật tồn kho & ghi lịch sử!", "ok");
          render();
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 10. INSTRUMENT ATTRIBUTES (§6)
  // -------------------------------------------------------------------------
  A.registerView("attributes", async (el) => {
    async function render() {
      const res = await api("/api/admin/attributes");
      const grpLabels = { piano_co: "Piano Cơ", piano_dien: "Piano Điện", guitar: "Guitar", organ_khac: "Organ & Nhạc cụ khác", phu_kien: "Phụ kiện" };
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Thuộc tính &amp; Thông số theo loại nhạc cụ</h1><div class="adm-page-sub">Mỗi nhóm nhạc cụ có bộ thông số kỹ thuật riêng khi chỉnh sửa sản phẩm</div></div>
        </div>
        <div class="adm-grid-2">
          <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Danh sách thuộc tính (${res.items.length})</h2></div>
            <div class="adm-card-body adm-card-body--flush"><table class="adm-table"><thead><tr><th>Nhóm</th><th>Tên thông số</th><th>Đơn vị</th><th></th></tr></thead><tbody>
              ${res.items.map((a) => `<tr><td><span class="adm-badge adm-badge--neutral">${esc(grpLabels[a.instrument_group] || a.instrument_group)}</span></td><td><strong>${esc(a.label)}</strong><br><small style="color:var(--adm-muted)">${esc(a.attr_key)}</small></td><td>${esc(a.unit || "—")}</td><td><button class="adm-btn adm-btn--sm at-del" data-id="${a.id}" style="color:var(--adm-danger);">Xóa</button></td></tr>`).join("")}
            </tbody></table></div>
          </div>
          <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Thêm thuộc tính kỹ thuật mới</h2></div><div class="adm-card-body">
            <form id="atForm">
              <div class="adm-field"><label class="adm-label">Nhóm nhạc cụ</label><select name="instrument_group" class="adm-select">${Object.entries(grpLabels).map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select></div>
              <div class="adm-field"><label class="adm-label">Tên hiển thị *</label><input name="label" class="adm-input" required placeholder="VD: Búa đàn (Hammer)" /></div>
              <div class="adm-field"><label class="adm-label">Mã thuộc tính (key) *</label><input name="attr_key" class="adm-input" required placeholder="VD: bua_dan" /></div>
              <div class="adm-field"><label class="adm-label">Đơn vị (tùy chọn)</label><input name="unit" class="adm-input" placeholder="cm / kg / W..." /></div>
              <button type="submit" class="adm-btn adm-btn--primary">+ Thêm thuộc tính</button>
            </form>
          </div></div>
        </div>`;
      el.querySelector("#atForm").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        await api("/api/admin/attributes", { method: "POST", json: { instrument_group: fd.get("instrument_group"), label: fd.get("label"), attr_key: fd.get("attr_key"), unit: fd.get("unit") } });
        toast("Đã thêm thuộc tính kỹ thuật.", "ok");
        render();
      };
      el.querySelectorAll(".at-del").forEach((b) => {
        b.onclick = async () => { await api(`/api/admin/attributes/${b.getAttribute("data-id")}`, { method: "DELETE" }); toast("Đã xóa thuộc tính.", "ok"); render(); };
      });
    }
    await render();
  });
})();
