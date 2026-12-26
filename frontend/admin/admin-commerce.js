/* ==========================================================================
   PIANO MIỀN BẮC CMS — COMMERCE, MARKETING & SYSTEM MODULES
   Orders (CRUD + Workflow + Print + Export), Customers, Consultation Inquiries,
   Promotions & Coupons, Global Site Settings, Users & RBAC Matrix,
   Audit Logs & Revisions Restore, Backup & Restore Center
   ========================================================================== */
(function () {
  "use strict";
  const A = window.PMBAdmin;
  const { esc, fmtVnd, fmtNum, fmtDate, fmtBytes, api, toast, can, openModal, closeModal, confirmDialog, openMediaPicker, setDirty } = A;

  const ORDER_STATUS = {
    pending: ["Chờ xác nhận", "warn"],
    confirmed: ["Đã xác nhận", "info"],
    preparing: ["Đang chuẩn bị", "info"],
    shipping: ["Đang giao hàng", "info"],
    completed: ["Hoàn thành", "ok"],
    cancelled: ["Đã hủy", "danger"],
  };
  const PAY_STATUS = { unpaid: "Chưa thanh toán", awaiting_transfer: "Chờ chuyển khoản", paid: "Đã thanh toán", refunded: "Đã hoàn tiền" };
  const PAY_METHOD = { cod: "COD (Nhận hàng trả tiền)", bank_transfer: "Chuyển khoản thủ công", showroom: "Tại Showroom" };

  // -------------------------------------------------------------------------
  // 1. ORDERS MANAGEMENT (§17)
  // -------------------------------------------------------------------------
  A.registerView("orders", async (el) => {
    let q = "", status = "all", page = 1;
    async function render() {
      const res = await api(`/api/admin/orders?q=${encodeURIComponent(q)}&status=${status}&page=${page}&limit=25`);
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Quản lý Đơn hàng (${fmtNum(res.total)})</h1><div class="adm-page-sub">Đơn hàng đặt từ website và đơn tạo thủ công — bảo toàn giá tại thời điểm đặt</div></div>
          <div class="adm-page-actions">
            ${can("orders.export") ? `<a href="/api/admin/orders/export/file?fmt=xlsx" class="adm-btn adm-btn--sm">Xuất Excel</a><a href="/api/admin/orders/export/file?fmt=csv" class="adm-btn adm-btn--sm">Xuất CSV</a>` : ""}
            ${can("orders.create") ? `<button type="button" class="adm-btn adm-btn--primary" id="ordCreateBtn">+ Tạo đơn thủ công</button>` : ""}
          </div>
        </div>
        <div class="adm-card">
          <div class="adm-toolbar">
            <input id="ordQ" class="adm-input adm-input--inline" style="min-width:220px;" value="${esc(q)}" placeholder="Mã đơn, tên, SĐT khách..." />
            <select id="ordSt" class="adm-select adm-input--inline">
              <option value="all">Tất cả trạng thái</option>
              ${Object.entries(ORDER_STATUS).map(([k, [lbl]]) => `<option value="${k}" ${status===k?"selected":""}>${lbl}</option>`).join("")}
            </select>
          </div>
          <div class="adm-table-wrap"><table class="adm-table">
            <thead><tr><th>Mã đơn</th><th>Khách hàng</th><th>Sản phẩm</th><th>Tổng tiền</th><th>Thanh toán</th><th>Trạng thái</th><th>Ngày đặt</th><th style="text-align:right;">Thao tác</th></tr></thead>
            <tbody>
              ${res.items.length ? res.items.map((o) => {
                const [lbl, tone] = ORDER_STATUS[o.status] || [o.status, "neutral"];
                return `<tr>
                  <td><strong>${esc(o.order_code)}</strong><div style="font-size:11px;color:var(--adm-muted);">${o.source === "admin" ? "Tạo thủ công" : "Website"}</div></td>
                  <td><strong>${esc(o.customer_name)}</strong><div style="font-size:12px;color:var(--adm-muted);">${esc(o.customer_phone)}</div></td>
                  <td>${o.item_count} SP</td>
                  <td><strong style="color:var(--adm-brand);">${fmtVnd(o.total_vnd)}</strong>${o.promo_code ? `<div style="font-size:11px;color:var(--adm-ok);">Mã: ${esc(o.promo_code)}</div>` : ""}</td>
                  <td style="font-size:12px;">${esc(PAY_METHOD[o.payment_method] || o.payment_method)}<br><small style="color:var(--adm-muted);">${esc(PAY_STATUS[o.payment_status] || o.payment_status)}</small></td>
                  <td><span class="adm-badge adm-badge--${tone}">${lbl}</span></td>
                  <td style="font-size:12px;">${fmtDate(o.created_at)}</td>
                  <td style="text-align:right;white-space:nowrap;">
                    <button type="button" class="adm-btn adm-btn--sm ord-view" data-id="${o.id}">Chi tiết</button>
                    <a href="/api/admin/orders/${o.id}/print" target="_blank" class="adm-btn adm-btn--sm">In phiếu</a>
                  </td>
                </tr>`;
              }).join("") : `<tr><td colspan="8"><div class="adm-empty">Chưa có đơn hàng nào. Đơn khách đặt trên website hoặc tạo thủ công sẽ xuất hiện tại đây.</div></td></tr>`}
            </tbody>
          </table></div>
        </div>`;

      let tmr = null;
      el.querySelector("#ordQ").oninput = (e) => { clearTimeout(tmr); q = e.target.value; page = 1; tmr = setTimeout(render, 260); };
      el.querySelector("#ordSt").onchange = (e) => { status = e.target.value; page = 1; render(); };

      el.querySelectorAll(".ord-view").forEach((b) => {
        b.onclick = async () => {
          const o = await api(`/api/admin/orders/${b.dataset.id}`);
          openModal({
            title: `Đơn hàng ${o.order_code}`,
            wide: true,
            bodyHtml: `
              <div class="adm-grid-2" style="margin-bottom:14px;">
                <div style="padding:12px;border:1px solid var(--adm-border);">
                  <strong>Khách hàng</strong>
                  <div style="margin-top:6px;font-size:13px;">${esc(o.customer_name)} · <strong>${esc(o.customer_phone)}</strong><br>${esc(o.customer_email || "")}<br>${esc(o.shipping_address)}</div>
                  ${o.note ? `<div style="margin-top:8px;font-size:12.5px;color:var(--adm-muted);">Ghi chú khách: ${esc(o.note)}</div>` : ""}
                </div>
                <div style="padding:12px;border:1px solid var(--adm-border);">
                  <div class="adm-grid-2">
                    <div class="adm-field"><label class="adm-label">Trạng thái đơn</label><select id="odSt" class="adm-select">${Object.entries(ORDER_STATUS).map(([k,[l]]) => `<option value="${k}" ${o.status===k?"selected":""}>${l}</option>`).join("")}</select></div>
                    <div class="adm-field"><label class="adm-label">Thanh toán</label><select id="odPaySt" class="adm-select">${Object.entries(PAY_STATUS).map(([k,l]) => `<option value="${k}" ${o.payment_status===k?"selected":""}>${l}</option>`).join("")}</select></div>
                    <div class="adm-field"><label class="adm-label">Giao hàng</label><select id="odShip" class="adm-select">${[["pending","Chờ xuất kho"],["packed","Đã kiểm định/đóng gói"],["in_transit","Đang giao"],["delivered","Đã giao & lắp đặt"],["returned","Hoàn trả"]].map(([k,l]) => `<option value="${k}" ${o.shipping_status===k?"selected":""}>${l}</option>`).join("")}</select></div>
                    <div class="adm-field"><label class="adm-label">Phương thức</label><select id="odPayM" class="adm-select">${Object.entries(PAY_METHOD).map(([k,l]) => `<option value="${k}" ${o.payment_method===k?"selected":""}>${l}</option>`).join("")}</select></div>
                  </div>
                </div>
              </div>
              <table class="adm-table" style="margin-bottom:14px;"><thead><tr><th>Sản phẩm</th><th>SKU</th><th>Đơn giá</th><th>SL</th><th style="text-align:right;">Thành tiền</th></tr></thead><tbody>
                ${(o.items || []).map((it) => `<tr><td><strong>${esc(it.product_title)}</strong> ${it.variant_title && it.variant_title!=="Default Title"?`<small>(${esc(it.variant_title)})</small>`:""}</td><td>${esc(it.sku)}</td><td>${fmtVnd(it.unit_price_vnd)}</td><td>${it.quantity}</td><td style="text-align:right;"><strong>${fmtVnd(it.line_total_vnd)}</strong></td></tr>`).join("")}
              </tbody></table>
              <div style="text-align:right;margin-bottom:12px;">Tạm tính: ${fmtVnd(o.subtotal_vnd)} · Giảm giá: -${fmtVnd(o.discount_vnd)} · <strong style="font-size:16px;color:var(--adm-brand);">Tổng: ${fmtVnd(o.total_vnd)}</strong></div>
              <div class="adm-field"><label class="adm-label">Ghi chú nội bộ nhân viên</label><textarea id="odIntNote" class="adm-textarea">${esc(o.internal_note || "")}</textarea></div>`,
            footerHtml: `<a href="/api/admin/orders/${o.id}/print" target="_blank" class="adm-btn">In đơn hàng</a><button type="button" class="adm-btn" data-close-modal>Đóng</button><button type="button" class="adm-btn adm-btn--primary" id="odSave">Lưu cập nhật</button>`,
            onMount: (m) => {
              m.querySelector("#odSave").onclick = async () => {
                await api(`/api/admin/orders/${o.id}`, {
                  method: "PATCH",
                  json: {
                    status: m.querySelector("#odSt").value,
                    payment_status: m.querySelector("#odPaySt").value,
                    shipping_status: m.querySelector("#odShip").value,
                    payment_method: m.querySelector("#odPayM").value,
                    internal_note: m.querySelector("#odIntNote").value,
                  },
                });
                toast("Đã cập nhật đơn hàng!", "ok"); closeModal(); render();
              };
            },
          });
        };
      });

      const crBtn = el.querySelector("#ordCreateBtn");
      if (crBtn) crBtn.onclick = () => {
        const pickedItems = [];
        openModal({
          title: "Tạo đơn hàng thủ công",
          wide: true,
          bodyHtml: `<form id="moForm">
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Tên khách hàng *</label><input name="customer_name" class="adm-input" required /></div>
              <div class="adm-field"><label class="adm-label">Số điện thoại *</label><input name="customer_phone" class="adm-input" required /></div>
              <div class="adm-field"><label class="adm-label">Email</label><input name="customer_email" class="adm-input" /></div>
              <div class="adm-field"><label class="adm-label">Phương thức thanh toán</label><select name="payment_method" class="adm-select"><option value="cod">COD</option><option value="bank_transfer">Chuyển khoản thủ công</option><option value="showroom">Tại Showroom</option></select></div>
            </div>
            <div class="adm-field"><label class="adm-label">Địa chỉ giao hàng</label><input name="shipping_address" class="adm-input" /></div>
            <div class="adm-field"><label class="adm-label">Tìm và thêm sản phẩm vào đơn *</label>
              <input id="moProdQ" class="adm-input" placeholder="Gõ tên sản phẩm hoặc SKU..." />
              <div id="moProdHits" style="border:1px solid var(--adm-border);display:none;max-height:150px;overflow-y:auto;"></div>
            </div>
            <div id="moItemsBox" style="margin-bottom:12px;"></div>
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Mã giảm giá (nếu có)</label><input name="promo_code" class="adm-input" /></div>
              <div class="adm-field"><label class="adm-label">Ghi chú đơn hàng</label><input name="note" class="adm-input" /></div>
            </div>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="moSave">Tạo đơn hàng</button>`,
          onMount: (m) => {
            function drawItems() {
              const box = m.querySelector("#moItemsBox");
              if (!pickedItems.length) { box.innerHTML = '<div style="font-size:12.5px;color:var(--adm-muted);">Chưa chọn sản phẩm nào.</div>'; return; }
              box.innerHTML = `<table class="adm-table"><thead><tr><th>Sản phẩm</th><th>Đơn giá</th><th>SL</th><th></th></tr></thead><tbody>
                ${pickedItems.map((it, i) => `<tr><td>${esc(it.product_title)}</td><td><input type="number" class="adm-input mo-up" data-i="${i}" value="${it.unit_price_vnd}" style="width:120px;height:28px;" /></td><td><input type="number" class="adm-input mo-qt" data-i="${i}" value="${it.quantity}" min="1" style="width:66px;height:28px;" /></td><td><button type="button" class="adm-btn adm-btn--sm mo-rm" data-i="${i}">&times;</button></td></tr>`).join("")}
              </tbody></table>`;
              box.querySelectorAll(".mo-up").forEach((x) => { x.oninput = () => { pickedItems[Number(x.dataset.i)].unit_price_vnd = parseInt(x.value, 10) || 0; }; });
              box.querySelectorAll(".mo-qt").forEach((x) => { x.oninput = () => { pickedItems[Number(x.dataset.i)].quantity = Math.max(1, parseInt(x.value, 10) || 1); }; });
              box.querySelectorAll(".mo-rm").forEach((x) => { x.onclick = () => { pickedItems.splice(Number(x.dataset.i), 1); drawItems(); }; });
            }
            drawItems();
            let tmr = null;
            const hits = m.querySelector("#moProdHits");
            m.querySelector("#moProdQ").oninput = (e) => {
              clearTimeout(tmr);
              const s = e.target.value.trim();
              if (!s) { hits.style.display = "none"; return; }
              tmr = setTimeout(async () => {
                const r = await api(`/api/admin/products?q=${encodeURIComponent(s)}&limit=6`);
                hits.innerHTML = r.items.map((p) => `<div class="adm-search-hit" data-id="${p.id}" data-t="${esc(p.title)}" data-p="${p.price_vnd}" data-sku="${esc(p.sku || "")}"><span>${esc(p.title)}</span><strong>${fmtVnd(p.price_vnd)}</strong></div>`).join("");
                hits.style.display = r.items.length ? "block" : "none";
                hits.querySelectorAll(".adm-search-hit").forEach((h) => {
                  h.onclick = () => {
                    pickedItems.push({ product_id: Number(h.dataset.id), product_title: h.dataset.t, sku: h.dataset.sku, unit_price_vnd: Number(h.dataset.p) || 0, quantity: 1 });
                    hits.style.display = "none"; m.querySelector("#moProdQ").value = ""; drawItems();
                  };
                });
              }, 220);
            };
            m.querySelector("#moSave").onclick = async () => {
              if (!pickedItems.length) { toast("Vui lòng thêm ít nhất 1 sản phẩm.", "err"); return; }
              const fd = new FormData(m.querySelector("#moForm"));
              try {
                const r = await api("/api/admin/orders", {
                  method: "POST",
                  json: {
                    customer_name: String(fd.get("customer_name") || ""),
                    customer_phone: String(fd.get("customer_phone") || ""),
                    customer_email: String(fd.get("customer_email") || ""),
                    shipping_address: String(fd.get("shipping_address") || ""),
                    payment_method: String(fd.get("payment_method") || "cod"),
                    promo_code: String(fd.get("promo_code") || ""),
                    note: String(fd.get("note") || ""),
                    items: pickedItems,
                  },
                });
                toast(`Đã tạo đơn hàng ${r.order_code} (${fmtVnd(r.total_vnd)})!`, "ok");
                closeModal(); render();
              } catch (err) { toast(err.message, "err"); }
            };
          },
        });
      };
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 2. CUSTOMERS & CONSULTATION INQUIRIES (§18)
  // -------------------------------------------------------------------------
  A.registerView("customers", async (el) => {
    let q = "";
    async function render() {
      const res = await api(`/api/admin/customers?q=${encodeURIComponent(q)}`);
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Khách hàng (${res.items.length})</h1><div class="adm-page-sub">Dữ liệu khách hàng bảo mật nội bộ — không công khai qua API storefront</div></div>
          <div class="adm-page-actions">
            ${can("customers.export") ? `<a href="/api/admin/customers/export/file" class="adm-btn adm-btn--sm">Xuất CSV</a>` : ""}
            <button type="button" class="adm-btn adm-btn--primary" id="cuAdd">+ Thêm khách hàng</button>
          </div>
        </div>
        <div class="adm-card">
          <div class="adm-toolbar"><input id="cuQ" class="adm-input adm-input--inline" style="min-width:240px;" value="${esc(q)}" placeholder="Tìm tên, SĐT, email..." /></div>
          <div class="adm-table-wrap"><table class="adm-table">
            <thead><tr><th>Họ tên</th><th>Liên hệ</th><th>Nhóm</th><th>Chăm sóc</th><th>Đơn hàng / Chi tiêu</th><th>Tư vấn</th><th style="text-align:right;"></th></tr></thead>
            <tbody>
              ${res.items.length ? res.items.map((c) => `<tr>
                <td><strong>${esc(c.full_name)}</strong><div style="font-size:11.5px;color:var(--adm-muted);">${esc(c.address || "")}</div></td>
                <td>${esc(c.phone)}<br><small style="color:var(--adm-muted);">${esc(c.email || "")}</small></td>
                <td><span class="adm-badge adm-badge--neutral">${esc(c.customer_group)}</span></td>
                <td><span class="adm-badge adm-badge--info">${esc(c.care_status)}</span></td>
                <td>${c.order_count} đơn · <strong>${fmtVnd(c.total_spent_vnd)}</strong></td>
                <td>${c.inquiry_count}</td>
                <td style="text-align:right;"><button type="button" class="adm-btn adm-btn--sm cu-edit" data-id="${c.id}">Chi tiết</button></td>
              </tr>`).join("") : `<tr><td colspan="7"><div class="adm-empty">Chưa có dữ liệu khách hàng thực tế.</div></td></tr>`}
            </tbody>
          </table></div>
        </div>`;
      let tmr = null;
      el.querySelector("#cuQ").oninput = (e) => { clearTimeout(tmr); q = e.target.value; tmr = setTimeout(render, 260); };
      function openCu(c) {
        const isE = Boolean(c);
        const cur = c || { full_name: "", phone: "", email: "", address: "", customer_group: "standard", care_status: "new", internal_notes: "" };
        openModal({
          title: isE ? `Khách hàng: ${cur.full_name}` : "Thêm khách hàng mới",
          bodyHtml: `<form id="cuForm">
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Họ tên *</label><input name="full_name" class="adm-input" required value="${esc(cur.full_name)}" /></div>
              <div class="adm-field"><label class="adm-label">Số điện thoại</label><input name="phone" class="adm-input" value="${esc(cur.phone)}" /></div>
              <div class="adm-field"><label class="adm-label">Email</label><input name="email" class="adm-input" value="${esc(cur.email)}" /></div>
              <div class="adm-field"><label class="adm-label">Nhóm khách hàng</label><select name="customer_group" class="adm-select">${["standard","vip","school","dealer"].map((g) => `<option value="${g}" ${cur.customer_group===g?"selected":""}>${g}</option>`).join("")}</select></div>
            </div>
            <div class="adm-field"><label class="adm-label">Địa chỉ</label><input name="address" class="adm-input" value="${esc(cur.address)}" /></div>
            <div class="adm-field"><label class="adm-label">Trạng thái chăm sóc</label><select name="care_status" class="adm-select">${["new","consulting","showroom_visited","purchased","aftercare"].map((s) => `<option value="${s}" ${cur.care_status===s?"selected":""}>${s}</option>`).join("")}</select></div>
            <div class="adm-field"><label class="adm-label">Ghi chú nội bộ</label><textarea name="internal_notes" class="adm-textarea">${esc(cur.internal_notes || "")}</textarea></div>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Đóng</button><button type="button" class="adm-btn adm-btn--primary" id="cuSave">Lưu</button>`,
          onMount: (m) => {
            m.querySelector("#cuSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#cuForm"));
              const payload = Object.fromEntries(fd.entries());
              if (isE) await api(`/api/admin/customers/${cur.id}`, { method: "PATCH", json: payload });
              else await api("/api/admin/customers", { method: "POST", json: payload });
              toast("Đã lưu thông tin khách hàng.", "ok"); closeModal(); render();
            };
          },
        });
      }
      el.querySelector("#cuAdd").onclick = () => openCu(null);
      el.querySelectorAll(".cu-edit").forEach((b) => { b.onclick = async () => { openCu(await api(`/api/admin/customers/${b.dataset.id}`)); }; });
    }
    await render();
  });

  A.registerView("inquiries", async (el) => {
    let status = "all";
    async function render() {
      const res = await api(`/api/admin/inquiries?status=${status}`);
      el.innerHTML = `
        <div class="adm-page-head"><div><h1 class="adm-page-title">Yêu cầu tư vấn (${res.items.length})</h1><div class="adm-page-sub">Yêu cầu khách gửi từ trang Liên hệ và nút Tư vấn trên trang sản phẩm</div></div></div>
        <div class="adm-card">
          <div class="adm-toolbar">
            <select id="inqSt" class="adm-select adm-input--inline"><option value="all">Tất cả</option><option value="new" ${status==="new"?"selected":""}>Mới</option><option value="contacted" ${status==="contacted"?"selected":""}>Đã liên hệ</option><option value="quoted" ${status==="quoted"?"selected":""}>Đã báo giá</option><option value="closed" ${status==="closed"?"selected":""}>Hoàn tất</option></select>
          </div>
          <div class="adm-table-wrap"><table class="adm-table">
            <thead><tr><th>Khách hàng</th><th>Sản phẩm / Chủ đề</th><th>Nội dung</th><th>Trạng thái</th><th>Ghi chú &amp; Lưu</th></tr></thead>
            <tbody>
              ${res.items.length ? res.items.map((i) => `<tr data-id="${i.id}">
                <td><strong>${esc(i.full_name)}</strong><div style="font-size:12px;">${esc(i.phone)}</div><small style="color:var(--adm-muted);">${fmtDate(i.created_at)}</small></td>
                <td><strong>${esc(i.product_title || i.subject)}</strong><div style="font-size:11px;color:var(--adm-muted);">${esc(i.source)}</div></td>
                <td style="max-width:260px;font-size:12.5px;">${esc(i.message)}</td>
                <td><select class="adm-select inq-s" style="width:130px;height:28px;">${[["new","Mới"],["contacted","Đã liên hệ"],["quoted","Đã báo giá"],["closed","Hoàn tất"]].map(([k,l]) => `<option value="${k}" ${i.status===k?"selected":""}>${l}</option>`).join("")}</select></td>
                <td><div style="display:flex;gap:6px;"><input class="adm-input inq-n" value="${esc(i.internal_notes || "")}" style="height:28px;min-width:140px;" placeholder="Ghi chú..." /><button type="button" class="adm-btn adm-btn--sm adm-btn--primary inq-save">Lưu</button></div></td>
              </tr>`).join("") : `<tr><td colspan="5"><div class="adm-empty">Chưa có yêu cầu tư vấn nào.</div></td></tr>`}
            </tbody>
          </table></div>
        </div>`;
      el.querySelector("#inqSt").onchange = (e) => { status = e.target.value; render(); };
      el.querySelectorAll(".inq-save").forEach((b) => {
        b.onclick = async () => {
          const tr = b.closest("tr");
          await api(`/api/admin/inquiries/${tr.dataset.id}`, { method: "PATCH", json: { status: tr.querySelector(".inq-s").value, internal_notes: tr.querySelector(".inq-n").value } });
          toast("Đã cập nhật trạng thái tư vấn.", "ok"); render();
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 3. PROMOTIONS & COUPON CODES (§19 — Live Pricing & Cart Discount Engine)
  // -------------------------------------------------------------------------
  A.registerView("promotions", async (el) => {
    const [colsRes, brandsRes] = await Promise.all([api("/api/admin/collections"), api("/api/admin/brands")]);
    async function render() {
      const res = await api("/api/admin/promotions");
      const items = res.items || [];
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Khuyến mãi &amp; Mã giảm giá (${items.length})</h1><div class="adm-page-sub">Áp dụng thực tế vào giá bán hiển thị và tính tiền giỏ hàng/đơn hàng theo thứ tự ưu tiên</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="pmAdd">+ Tạo chương trình khuyến mãi</button>
        </div>
        <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><table class="adm-table">
          <thead><tr><th>Chương trình</th><th>Mã Coupon</th><th>Mức giảm / Quà</th><th>Phạm vi</th><th>Lượt dùng</th><th>Trạng thái</th><th style="text-align:right;">Thao tác</th></tr></thead>
          <tbody>
            ${items.length ? items.map((p) => `<tr>
              <td><strong>${esc(p.name)}</strong><div style="font-size:11.5px;color:var(--adm-muted);">Ưu tiên #${p.priority} · ${p.stackable ? "Cho cộng dồn" : "Không cộng dồn"}</div></td>
              <td>${p.code ? `<code><strong>${esc(p.code)}</strong></code>` : '<span style="font-size:12px;color:var(--adm-muted);">Tự động (không cần mã)</span>'}</td>
              <td><strong>${p.promo_type==="percent"?`-${p.value}%`:p.promo_type==="fixed"?`-${fmtVnd(p.value)}`:esc(p.gift_text)}</strong></td>
              <td><span class="adm-badge adm-badge--neutral">${esc(p.scope_type)}</span></td>
              <td>${p.usage_count}${p.usage_limit ? ` / ${p.usage_limit}` : ""}</td>
              <td>${p.is_active ? '<span class="adm-badge adm-badge--ok">Đang chạy</span>' : '<span class="adm-badge adm-badge--warn">Tạm dừng</span>'}</td>
              <td style="text-align:right;"><button type="button" class="adm-btn adm-btn--sm pm-edit" data-id="${p.id}">Sửa</button> <button type="button" class="adm-btn adm-btn--sm pm-del" data-id="${p.id}" style="color:var(--adm-danger);">Xóa</button></td>
            </tr>`).join("") : `<tr><td colspan="7"><div class="adm-empty">Chưa có chương trình khuyến mãi nào. Bấm “+ Tạo chương trình khuyến mãi” để thiết lập.</div></td></tr>`}
          </tbody>
        </table></div></div>`;
      const byId = Object.fromEntries(items.map((x) => [x.id, x]));
      function openPm(p) {
        const isE = Boolean(p);
        const c = p || { name: "", code: "", promo_type: "percent", value: 10, scope_type: "all", scope_ids: [], min_order_vnd: 0, max_discount_vnd: 0, usage_limit: null, gift_text: "", stackable: false, priority: 10, start_at: "", end_at: "", is_active: true };
        openModal({
          title: isE ? `Sửa khuyến mãi: ${c.name}` : "Tạo chương trình khuyến mãi / Mã giảm giá",
          wide: true,
          bodyHtml: `<form id="pmForm">
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Tên chương trình *</label><input name="name" class="adm-input" required value="${esc(c.name)}" placeholder="VD: Giảm 10% đơn hàng đầu tiên" /></div>
              <div class="adm-field"><label class="adm-label">Mã giảm giá Coupon (bỏ trống nếu tự giảm giá sản phẩm)</label><input name="code" class="adm-input" value="${esc(c.code || "")}" placeholder="VD: PIANO10" style="text-transform:uppercase;" /></div>
              <div class="adm-field"><label class="adm-label">Loại ưu đãi</label><select name="promo_type" class="adm-select"><option value="percent" ${c.promo_type==="percent"?"selected":""}>Giảm theo phần trăm (%)</option><option value="fixed" ${c.promo_type==="fixed"?"selected":""}>Giảm số tiền cố định (VNĐ)</option><option value="gift" ${c.promo_type==="gift"?"selected":""}>Quà tặng kèm theo</option></select></div>
              <div class="adm-field"><label class="adm-label">Giá trị (% hoặc VNĐ)</label><input type="number" name="value" class="adm-input" value="${c.value || 0}" min="0" /></div>
              <div class="adm-field"><label class="adm-label">Phạm vi áp dụng</label><select name="scope_type" id="pmScope" class="adm-select"><option value="all" ${c.scope_type==="all"?"selected":""}>Toàn bộ sản phẩm</option><option value="collection" ${c.scope_type==="collection"?"selected":""}>Theo danh mục</option><option value="brand" ${c.scope_type==="brand"?"selected":""}>Theo thương hiệu</option><option value="product" ${c.scope_type==="product"?"selected":""}>Theo ID sản phẩm</option></select></div>
              <div class="adm-field"><label class="adm-label">ID / Tên phạm vi (phân cách dấu phẩy)</label><input name="scope_ids" class="adm-input" value="${esc((c.scope_ids || []).join(", "))}" placeholder="VD: Yamaha hoặc ID danh mục" /></div>
              <div class="adm-field"><label class="adm-label">Đơn hàng tối thiểu (VNĐ)</label><input type="number" name="min_order_vnd" class="adm-input" value="${c.min_order_vnd || 0}" min="0" /></div>
              <div class="adm-field"><label class="adm-label">Giảm tối đa (VNĐ, 0 = không giới hạn)</label><input type="number" name="max_discount_vnd" class="adm-input" value="${c.max_discount_vnd || 0}" min="0" /></div>
              <div class="adm-field"><label class="adm-label">Giới hạn lượt sử dụng</label><input type="number" name="usage_limit" class="adm-input" value="${c.usage_limit != null ? c.usage_limit : ""}" placeholder="Không giới hạn" /></div>
              <div class="adm-field"><label class="adm-label">Quà tặng kèm theo (tùy chọn)</label><input name="gift_text" class="adm-input" value="${esc(c.gift_text || "")}" placeholder="VD: Tặng ghế đàn & khăn phủ phím" /></div>
              <div class="adm-field"><label class="adm-label">Ngày bắt đầu</label><input type="datetime-local" name="start_at" class="adm-input" value="${esc((c.start_at || "").slice(0,16))}" /></div>
              <div class="adm-field"><label class="adm-label">Ngày kết thúc</label><input type="datetime-local" name="end_at" class="adm-input" value="${esc((c.end_at || "").slice(0,16))}" /></div>
            </div>
            <div style="display:flex;gap:18px;align-items:center;">
              <label><input type="checkbox" name="is_active" ${c.is_active?"checked":""} /> Đang kích hoạt</label>
              <label><input type="checkbox" name="stackable" ${c.stackable?"checked":""} /> Cho phép cộng dồn khuyến mãi</label>
              <span style="font-size:12px;">Thứ tự ưu tiên: <input type="number" name="priority" value="${c.priority || 10}" style="width:60px;" /></span>
            </div>
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="pmSave">Lưu khuyến mãi</button>`,
          onMount: (m) => {
            m.querySelector("#pmSave").onclick = async () => {
              const fd = new FormData(m.querySelector("#pmForm"));
              const scRaw = String(fd.get("scope_ids") || "").split(",").map((x) => x.trim()).filter(Boolean);
              const payload = {
                name: String(fd.get("name") || "").trim(),
                code: String(fd.get("code") || "").trim().toUpperCase() || null,
                promo_type: String(fd.get("promo_type") || "percent"),
                value: parseInt(fd.get("value"), 10) || 0,
                scope_type: String(fd.get("scope_type") || "all"),
                scope_ids: scRaw.map((x) => (/^\d+$/.test(x) ? Number(x) : x)),
                min_order_vnd: parseInt(fd.get("min_order_vnd"), 10) || 0,
                max_discount_vnd: parseInt(fd.get("max_discount_vnd"), 10) || 0,
                usage_limit: fd.get("usage_limit") !== "" ? parseInt(fd.get("usage_limit"), 10) : null,
                gift_text: String(fd.get("gift_text") || ""),
                start_at: fd.get("start_at") ? String(fd.get("start_at")) : null,
                end_at: fd.get("end_at") ? String(fd.get("end_at")) : null,
                priority: parseInt(fd.get("priority"), 10) || 10,
                stackable: m.querySelector("[name=stackable]").checked,
                is_active: m.querySelector("[name=is_active]").checked,
              };
              if (isE) await api(`/api/admin/promotions/${c.id}`, { method: "PATCH", json: payload });
              else await api("/api/admin/promotions", { method: "POST", json: payload });
              toast("Đã lưu khuyến mãi & kích hoạt đồng bộ giá/giỏ hàng!", "ok"); closeModal(); render();
            };
          },
        });
      }
      el.querySelector("#pmAdd").onclick = () => openPm(null);
      el.querySelectorAll(".pm-edit").forEach((b) => { b.onclick = () => openPm(byId[Number(b.dataset.id)]); });
      el.querySelectorAll(".pm-del").forEach((b) => { b.onclick = async () => { await api(`/api/admin/promotions/${b.dataset.id}`, { method: "DELETE" }); toast("Đã xóa khuyến mãi.", "ok"); render(); }; });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 4. SITE SETTINGS & BUSINESS INFO (§20 — Auto-Syncs Hotline/Logo/Footer/Owner Everywhere)
  // -------------------------------------------------------------------------
  A.registerView("settings", async (el) => {
    const [res, srRes] = await Promise.all([
      api("/api/admin/settings"),
      api("/api/admin/showrooms").catch(() => ({ items: [] })),
    ]);
    const s = res.settings || {};
    const showrooms = srRes.items || [];
    el.innerHTML = `
      <div class="adm-page-head">
        <div>
          <h1 class="adm-page-title">Thông tin chủ shop, Địa chỉ, Liên hệ &amp; Cấu hình</h1>
          <div class="adm-page-sub">Mọi thay đổi về Tên chủ, Địa chỉ, SĐT, Link Facebook/Zalo, Logo... sẽ tự động đồng bộ ngay lên Header, Footer, trang Liên hệ, trang Sản phẩm và Đặt hàng.</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button type="button" class="adm-btn" id="stGoShowrooms">Quản lý chi nhánh Showroom (${showrooms.length}) &rarr;</button>
          <button type="button" class="adm-btn adm-btn--primary" id="stSaveBtn">Lưu &amp; Đồng bộ toàn website</button>
        </div>
      </div>
      <form id="stForm">
        <div class="adm-grid-2" style="margin-bottom:16px;">
          <div class="adm-card">
            <div class="adm-card-head"><h3 class="adm-card-title">1. Thông tin Chủ sở hữu, Thương hiệu &amp; Địa chỉ</h3></div>
            <div class="adm-card-body">
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">Tên cửa hàng / Doanh nghiệp</label><input name="business_name" class="adm-input" value="${esc(s.business_name || "")}" placeholder="VD: PIANO MIỀN BẮC" /></div>
                <div class="adm-field"><label class="adm-label">Tagline / Năm thành lập</label><input name="tagline" class="adm-input" value="${esc(s.tagline || "")}" placeholder="VD: EST. 2000" /></div>
              </div>
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">Tên chủ cửa hàng / Người đại diện</label><input name="owner_name" class="adm-input" value="${esc(s.owner_name || "")}" placeholder="Nhập họ tên chủ shop / người đại diện" /></div>
                <div class="adm-field"><label class="adm-label">Chức danh hiển thị</label><input name="owner_role" class="adm-input" value="${esc(s.owner_role || "Chủ sở hữu / Người đại diện")}" placeholder="VD: Chủ sở hữu / Giám đốc" /></div>
              </div>
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">SĐT chủ shop (tùy chọn)</label><input name="owner_phone" class="adm-input" value="${esc(s.owner_phone || "")}" placeholder="VD: 09xx xxx xxx" /></div>
                <div class="adm-field"><label class="adm-label">Mã số thuế / Số ĐKKD</label><input name="tax_code" class="adm-input" value="${esc(s.tax_code || "")}" placeholder="Nhập MST hoặc số GPKD (nếu có)" /></div>
              </div>
              <div class="adm-field"><label class="adm-label">Địa chỉ trụ sở chính</label><input name="address" class="adm-input" value="${esc(s.address || "")}" placeholder="Số nhà, đường, quận/huyện, tỉnh/thành phố" /></div>
              <div class="adm-field"><label class="adm-label">Giới thiệu ngắn hiển thị ở Footer</label><textarea name="description" class="adm-textarea" style="min-height:66px;">${esc(s.description || "")}</textarea></div>
              <div style="padding:10px 12px;background:var(--adm-surface-2);border:1px solid var(--adm-border);font-size:12.5px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
                  <strong>Các cơ sở Showroom đang hiển thị (${showrooms.filter((x) => x.is_visible !== 0).length})</strong>
                  <a href="/admin/showrooms" id="stEditShowroomsLink" style="font-weight:600;">Thêm / Sửa địa chỉ chi nhánh &rarr;</a>
                </div>
                ${showrooms.length
                  ? `<ul style="margin:0 0 0 16px;padding:0;line-height:1.55;color:var(--adm-muted);">${showrooms.slice(0, 5).map((sr) => `<li><strong style="color:var(--adm-text);">${esc(sr.name)}:</strong> ${esc(sr.address)}${sr.hotline ? ` (${esc(sr.hotline)})` : ""}</li>`).join("")}</ul>`
                  : `<div style="color:var(--adm-muted);">Chưa có chi nhánh phụ. Website đang dùng Địa chỉ trụ sở chính ở trên.</div>`}
              </div>
            </div>
          </div>

          <div class="adm-card">
            <div class="adm-card-head"><h3 class="adm-card-title">2. Số điện thoại, Email &amp; Mạng xã hội (FB / Zalo)</h3></div>
            <div class="adm-card-body">
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">Hotline chính / SĐT mua hàng</label><input name="hotline" class="adm-input" value="${esc(s.hotline || "")}" placeholder="VD: 0985 982 949" /></div>
                <div class="adm-field"><label class="adm-label">SĐT bảo hành / kỹ thuật</label><input name="warranty_hotline" class="adm-input" value="${esc(s.warranty_hotline || "")}" placeholder="VD: 0243 2636 222" /></div>
                <div class="adm-field"><label class="adm-label">Email liên hệ</label><input name="email" class="adm-input" value="${esc(s.email || "")}" placeholder="email@tenmien.vn" /></div>
                <div class="adm-field"><label class="adm-label">Giờ mở cửa</label><input name="hours" class="adm-input" value="${esc(s.hours || "")}" placeholder="VD: 8h00 – 21h00 hàng ngày" /></div>
              </div>
              <div class="adm-field"><label class="adm-label">Link Facebook (Fanpage hoặc Facebook cá nhân)</label><input name="facebook_url" class="adm-input" value="${esc(s.facebook_url || "")}" placeholder="https://www.facebook.com/..." /></div>
              <div class="adm-grid-2">
                <div class="adm-field"><label class="adm-label">Link Messenger (Chat FB)</label><input name="messenger_url" class="adm-input" value="${esc(s.messenger_url || "")}" placeholder="https://m.me/..." /></div>
                <div class="adm-field"><label class="adm-label">Link Zalo (zalo.me/SĐT)</label><input name="zalo_url" class="adm-input" value="${esc(s.zalo_url || "")}" placeholder="https://zalo.me/0985982949" /></div>
                <div class="adm-field"><label class="adm-label">Link YouTube</label><input name="youtube_url" class="adm-input" value="${esc(s.youtube_url || "")}" placeholder="https://www.youtube.com/..." /></div>
                <div class="adm-field"><label class="adm-label">Link TikTok</label><input name="tiktok_url" class="adm-input" value="${esc(s.tiktok_url || "")}" placeholder="https://www.tiktok.com/@..." /></div>
              </div>
              <div class="adm-field"><label class="adm-label">Thông tin pháp lý hiển thị Footer &amp; Liên hệ</label><input name="legal_info" class="adm-input" value="${esc(s.legal_info || "")}" /></div>
              <div class="adm-field"><label class="adm-label">Dòng bản quyền cuối Footer</label><input name="copyright" class="adm-input" value="${esc(s.copyright || "")}" /></div>
            </div>
          </div>
        </div>

        <div class="adm-card">
          <div class="adm-card-head"><h3 class="adm-card-title">3. Logo, Thanh toán &amp; Tùy chọn hiển thị</h3></div>
          <div class="adm-card-body">
            <div class="adm-grid-3">
              <div class="adm-field"><label class="adm-label">Logo Header (nền trắng)</label><div style="display:flex;gap:6px;"><input name="logo_url" id="stLogo" class="adm-input" value="${esc(s.logo_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="stPickL1">Chọn ảnh</button></div></div>
              <div class="adm-field"><label class="adm-label">Logo Footer (nền đen)</label><div style="display:flex;gap:6px;"><input name="logo_white_url" id="stLogoW" class="adm-input" value="${esc(s.logo_white_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="stPickL2">Chọn ảnh</button></div></div>
              <div class="adm-field"><label class="adm-label">Favicon (icon tab trình duyệt)</label><div style="display:flex;gap:6px;"><input name="favicon_url" id="stFav" class="adm-input" value="${esc(s.favicon_url || "")}" /><button type="button" class="adm-btn adm-btn--sm" id="stPickFav">Chọn ảnh</button></div></div>
            </div>
            <div class="adm-field"><label class="adm-label">Thông tin chuyển khoản ngân hàng (hiển thị khi đặt hàng)</label><textarea name="bank_transfer_info" class="adm-textarea" style="min-height:66px;">${esc(s.bank_transfer_info || "")}</textarea></div>
            <div style="display:flex;flex-wrap:wrap;gap:16px;margin-top:8px;">
              <label><input type="checkbox" name="header_show_showrooms" ${s.header_show_showrooms!==false?"checked":""} /> Hiện Showroom trên Header</label>
              <label><input type="checkbox" name="header_show_hotline" ${s.header_show_hotline!==false?"checked":""} /> Hiện Hotline trên Header</label>
              <label><input type="checkbox" name="header_show_search" ${s.header_show_search!==false?"checked":""} /> Hiện Tìm kiếm</label>
              <label><input type="checkbox" name="header_show_cart" ${s.header_show_cart!==false?"checked":""} /> Hiện Giỏ hàng</label>
              <label><input type="checkbox" name="floating_contact_enabled" ${s.floating_contact_enabled!==false?"checked":""} /> Thanh liên hệ nổi bên phải</label>
            </div>
          </div>
        </div>
      </form>`;
    el.querySelector("#stGoShowrooms").onclick = () => A.navigate("showrooms");
    el.querySelector("#stEditShowroomsLink").onclick = (e) => { e.preventDefault(); A.navigate("showrooms"); };
    el.querySelector("#stPickL1").onclick = () => openMediaPicker({ onSelect: (u) => { el.querySelector("#stLogo").value = u; setDirty(true); } });
    el.querySelector("#stPickL2").onclick = () => openMediaPicker({ onSelect: (u) => { el.querySelector("#stLogoW").value = u; setDirty(true); } });
    el.querySelector("#stPickFav").onclick = () => openMediaPicker({ onSelect: (u) => { el.querySelector("#stFav").value = u; setDirty(true); } });
    el.querySelector("#stForm").addEventListener("input", () => setDirty(true));
    el.querySelector("#stSaveBtn").onclick = async () => {
      const f = el.querySelector("#stForm");
      const fd = new FormData(f);
      const patch = {};
      for (const [k, v] of fd.entries()) patch[k] = typeof v === "string" ? v.trim() : v;
      ["header_show_showrooms","header_show_hotline","header_show_search","header_show_cart","floating_contact_enabled"].forEach((k) => {
        patch[k] = f.querySelector(`[name=${k}]`).checked;
      });
      try {
        await api("/api/admin/settings", { method: "PATCH", json: patch });
        setDirty(false);
        toast("Đã lưu thông tin & cấu hình — toàn bộ website đã đồng bộ ngay!", "ok");
      } catch (err) {
        toast(err.message || "Không thể lưu cấu hình", "err");
      }
    };
  });

  // -------------------------------------------------------------------------
  // 5. USERS & RBAC PERMISSIONS MATRIX (§3)
  // -------------------------------------------------------------------------
  A.registerView("users", async (el) => {
    const [uRes, rRes] = await Promise.all([api("/api/admin/users"), api("/api/admin/roles")]);
    const isOwner = A.state.user && A.state.user.role_code === "owner";

    function render(users) {
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Tài khoản &amp; Phân quyền (${users.length})</h1><div class="adm-page-sub">6 vai trò chuẩn RBAC · Owner có thể tùy chỉnh quyền chi tiết từng tài khoản nhân viên</div></div>
          <button type="button" class="adm-btn adm-btn--primary" id="usAdd">+ Tạo tài khoản nhân viên</button>
        </div>
        <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><table class="adm-table">
          <thead><tr><th>Tài khoản</th><th>Họ tên &amp; Email</th><th>Vai trò</th><th>Quyền tùy chỉnh</th><th>Trạng thái</th><th>Đăng nhập gần nhất</th><th style="text-align:right;">Thao tác</th></tr></thead>
          <tbody>
            ${users.map((u) => `<tr>
              <td><strong>${esc(u.username)}</strong></td>
              <td>${esc(u.full_name)}<br><small style="color:var(--adm-muted);">${esc(u.email || "—")}</small></td>
              <td><span class="adm-badge adm-badge--info">${esc(u.role_name)}</span></td>
              <td style="font-size:12px;">${u.custom_permissions ? `${u.custom_permissions.length} quyền riêng` : "Theo vai trò"}</td>
              <td>${u.is_active ? '<span class="adm-badge adm-badge--ok">Đang hoạt động</span>' : '<span class="adm-badge adm-badge--danger">Vô hiệu hóa</span>'}</td>
              <td style="font-size:12px;">${fmtDate(u.last_login_at)}</td>
              <td style="text-align:right;"><button type="button" class="adm-btn adm-btn--sm us-edit" data-id="${u.id}">Phân quyền / Sửa</button></td>
            </tr>`).join("")}
          </tbody>
        </table></div></div>`;

      const byId = Object.fromEntries(users.map((x) => [x.id, x]));
      function openUserModal(u) {
        const isE = Boolean(u);
        const c = u || { username: "", full_name: "", email: "", role_code: "sales_staff", is_active: true, custom_permissions: null, role_permissions: [] };
        const permsByGrp = {};
        (rRes.all_permissions || []).forEach((p) => { permsByGrp[p.group] = permsByGrp[p.group] || []; permsByGrp[p.group].push(p); });
        const curPerms = new Set(c.custom_permissions || c.role_permissions || []);

        openModal({
          title: isE ? `Quản lý tài khoản: ${c.username}` : "Tạo tài khoản quản trị mới",
          wide: true,
          bodyHtml: `<form id="usForm">
            <div class="adm-grid-2">
              <div class="adm-field"><label class="adm-label">Tên đăng nhập *</label><input name="username" class="adm-input" ${isE?"disabled":""} required value="${esc(c.username)}" /></div>
              <div class="adm-field"><label class="adm-label">${isE ? "Đặt lại mật khẩu mới (bỏ trống nếu không đổi)" : "Mật khẩu *"}</label><input type="password" name="password" class="adm-input" ${isE?"":"required"} minlength="4" /></div>
              <div class="adm-field"><label class="adm-label">Họ tên</label><input name="full_name" class="adm-input" value="${esc(c.full_name)}" /></div>
              <div class="adm-field"><label class="adm-label">Email</label><input name="email" class="adm-input" value="${esc(c.email || "")}" /></div>
              <div class="adm-field"><label class="adm-label">Vai trò</label><select name="role_code" class="adm-select">${(rRes.roles || []).filter((r) => isOwner || r.code !== "owner").map((r) => `<option value="${esc(r.code)}" ${c.role_code===r.code?"selected":""}>${esc(r.name)}</option>`).join("")}</select></div>
              <label style="display:flex;align-items:center;gap:8px;margin-top:22px;"><input type="checkbox" name="is_active" ${c.is_active?"checked":""} /> Kích hoạt tài khoản</label>
            </div>
            ${isOwner && c.role_code !== "owner" ? `
              <hr style="border:0;border-top:1px solid var(--adm-border);margin:12px 0;" />
              <label style="display:flex;align-items:center;gap:8px;margin-bottom:10px;"><input type="checkbox" id="usCustomToggle" ${c.custom_permissions?"checked":""} /> <strong>Tùy chỉnh quyền chi tiết riêng cho tài khoản này (Owner)</strong></label>
              <div id="usPermMatrix" style="display:${c.custom_permissions?"grid":"none"};grid-template-columns:repeat(3,1fr);gap:10px;max-height:240px;overflow-y:auto;padding:10px;border:1px solid var(--adm-border);background:var(--adm-surface-2);">
                ${Object.entries(permsByGrp).map(([g, list]) => `<div><strong style="font-size:11.5px;color:var(--adm-brand);">${esc(g)}</strong>${list.map((p) => `<label style="display:flex;align-items:center;gap:5px;font-size:12px;margin-top:4px;"><input type="checkbox" class="us-perm-chk" value="${esc(p.code)}" ${curPerms.has(p.code)?"checked":""} /> ${esc(p.label)}</label>`).join("")}</div>`).join("")}
              </div>` : ""}
          </form>`,
          footerHtml: `<button type="button" class="adm-btn" data-close-modal>Hủy</button><button type="button" class="adm-btn adm-btn--primary" id="usSave">Lưu tài khoản</button>`,
          onMount: (m) => {
            const ct = m.querySelector("#usCustomToggle");
            if (ct) ct.onchange = () => { m.querySelector("#usPermMatrix").style.display = ct.checked ? "grid" : "none"; };
            m.querySelector("#usSave").onclick = async () => {
              const f = m.querySelector("#usForm");
              const fd = new FormData(f);
              const useCustom = ct && ct.checked;
              const customPerms = useCustom ? Array.from(m.querySelectorAll(".us-perm-chk:checked")).map((x) => x.value) : null;
              try {
                if (isE) {
                  await api(`/api/admin/users/${c.id}`, {
                    method: "PATCH",
                    json: {
                      full_name: String(fd.get("full_name") || ""), email: String(fd.get("email") || ""),
                      role_code: String(fd.get("role_code") || c.role_code), is_active: f.querySelector("[name=is_active]").checked,
                      new_password: String(fd.get("password") || "") || null,
                      custom_permissions: customPerms, use_role_defaults: Boolean(ct && !ct.checked),
                    },
                  });
                } else {
                  await api("/api/admin/users", {
                    method: "POST",
                    json: {
                      username: String(fd.get("username") || "").trim(), password: String(fd.get("password") || ""),
                      full_name: String(fd.get("full_name") || ""), email: String(fd.get("email") || ""),
                      role_code: String(fd.get("role_code") || "sales_staff"), is_active: f.querySelector("[name=is_active]").checked,
                      custom_permissions: customPerms,
                    },
                  });
                }
                toast("Đã lưu tài khoản!", "ok"); closeModal();
                render((await api("/api/admin/users")).users);
              } catch (err) { toast(err.message, "err"); }
            };
          },
        });
      }
      el.querySelector("#usAdd").onclick = () => openUserModal(null);
      el.querySelectorAll(".us-edit").forEach((b) => { b.onclick = () => openUserModal(byId[Number(b.dataset.id)]); });
    }
    render(uRes.users || []);
  });

  // -------------------------------------------------------------------------
  // 6. AUDIT LOGS & REVISIONS RESTORE (§28)
  // -------------------------------------------------------------------------
  A.registerView("audit", async (el) => {
    let tab = "logs";
    async function render() {
      const [logsRes, revRes] = await Promise.all([api("/api/admin/audit-logs?limit=60"), api("/api/admin/revisions?limit=60")]);
      el.innerHTML = `
        <div class="adm-page-head"><div><h1 class="adm-page-title">Nhật ký hoạt động &amp; Lịch sử phiên bản</h1><div class="adm-page-sub">Theo dõi mọi thay đổi của quản trị viên và khôi phục phiên bản cũ của sản phẩm, bài viết, menu, banner, giao diện</div></div></div>
        <div class="adm-tabs">
          <button type="button" class="adm-tab${tab==="logs"?" is-active":""}" data-t="logs">Nhật ký hoạt động (${fmtNum(logsRes.total)})</button>
          <button type="button" class="adm-tab${tab==="revs"?" is-active":""}" data-t="revs">Phiên bản có thể khôi phục (${revRes.items.length})</button>
        </div>
        <div class="adm-card"><div class="adm-card-body adm-card-body--flush"><div class="adm-table-wrap">
          ${tab === "logs" ? `<table class="adm-table"><thead><tr><th>Thời gian</th><th>Người dùng</th><th>Hành động</th><th>Đối tượng</th><th>Tóm tắt</th><th>IP</th></tr></thead><tbody>
            ${logsRes.items.map((l) => `<tr><td style="font-size:12px;white-space:nowrap;">${fmtDate(l.created_at)}</td><td><strong>${esc(l.username)}</strong></td><td><code>${esc(l.action)}</code></td><td>${esc(l.entity_type)} #${esc(l.entity_id)}</td><td>${esc(l.summary)}</td><td style="font-size:12px;color:var(--adm-muted);">${esc(l.ip_address)}</td></tr>`).join("")}
          </tbody></table>` : `<table class="adm-table"><thead><tr><th>ID</th><th>Thời gian</th><th>Loại</th><th>Mã đối tượng</th><th>Mô tả</th><th>Người sửa</th><th style="text-align:right;"></th></tr></thead><tbody>
            ${revRes.items.length ? revRes.items.map((r) => `<tr><td>#${r.id}</td><td style="font-size:12px;">${fmtDate(r.created_at)}</td><td><span class="adm-badge adm-badge--neutral">${esc(r.entity_type)}</span></td><td>${esc(r.entity_id)}</td><td>${esc(r.summary)}</td><td>${esc(r.username)}</td><td style="text-align:right;"><button type="button" class="adm-btn adm-btn--sm adm-btn--primary rev-go" data-id="${r.id}">Khôi phục</button></td></tr>`).join("") : `<tr><td colspan="7"><div class="adm-empty">Chưa có bản ghi phiên bản nào.</div></td></tr>`}
          </tbody></table>`}
        </div></div></div>`;
      el.querySelectorAll(".adm-tab").forEach((t) => { t.onclick = () => { tab = t.dataset.t; render(); }; });
      el.querySelectorAll(".rev-go").forEach((b) => {
        b.onclick = async () => {
          if (!await confirmDialog({ title: "Khôi phục phiên bản cũ?", message: "Dữ liệu đối tượng sẽ trở về đúng trạng thái tại thời điểm lưu phiên bản này.", confirmText: "Khôi phục" })) return;
          await api(`/api/admin/revisions/${b.dataset.id}/restore`, { method: "POST" });
          toast("Đã khôi phục phiên bản thành công!", "ok"); render();
        };
      });
    }
    await render();
  });

  // -------------------------------------------------------------------------
  // 7. BACKUP & RESTORE CENTER (§29)
  // -------------------------------------------------------------------------
  A.registerView("backup", async (el) => {
    async function render() {
      const res = await api("/api/admin/backup");
      const items = res.items || [];
      el.innerHTML = `
        <div class="adm-page-head">
          <div><h1 class="adm-page-title">Sao lưu &amp; Khôi phục dữ liệu</h1><div class="adm-page-sub">Kiểm tra checksum SHA-256 và tính toàn vẹn SQLite trước khi khôi phục · Tự sao lưu an toàn trước các thao tác rủi ro</div></div>
          <label class="adm-btn">+ Tải lên gói Backup (.zip)<input type="file" id="bkUpInp" accept=".zip" style="display:none;" /></label>
        </div>
        <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Tạo bản sao lưu mới</h2></div><div class="adm-card-body">
          <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
            <select id="bkScope" class="adm-select adm-input--inline">
              <option value="database">Cơ sở dữ liệu SQLite (Toàn bộ CMS)</option>
              <option value="products">Dữ liệu sản phẩm &amp; danh mục (JSON)</option>
              <option value="theme">Theme, Menu, Banner &amp; Cấu hình</option>
              <option value="media">Media đã tải lên</option>
              <option value="full">Sao lưu toàn bộ hệ thống (Full ZIP)</option>
            </select>
            <input id="bkNote" class="adm-input adm-input--inline" style="min-width:240px;" placeholder="Ghi chú bản sao lưu..." />
            <button type="button" class="adm-btn adm-btn--primary" id="bkCreateBtn">Tạo bản sao lưu ZIP</button>
          </div>
        </div></div>
        <div class="adm-card"><div class="adm-card-head"><h2 class="adm-card-title">Danh sách bản sao lưu (${items.length})</h2></div>
          <div class="adm-card-body adm-card-body--flush"><table class="adm-table">
            <thead><tr><th>Tên tệp Backup</th><th>Phạm vi</th><th>Dung lượng</th><th>Ghi chú</th><th>Thời gian</th><th>Toàn vẹn</th><th style="text-align:right;">Thao tác</th></tr></thead>
            <tbody>
              ${items.length ? items.map((b) => `<tr>
                <td><strong>${esc(b.filename)}</strong></td>
                <td><span class="adm-badge adm-badge--neutral">${esc(b.scope)}</span></td>
                <td>${fmtBytes(b.size_bytes)} (${b.file_count} tệp)</td>
                <td style="font-size:12px;">${esc(b.note || "—")}</td>
                <td style="font-size:12px;">${fmtDate(b.created_at)}</td>
                <td>${b.valid ? '<span class="adm-badge adm-badge--ok">Hợp lệ</span>' : '<span class="adm-badge adm-badge--danger">Lỗi</span>'}</td>
                <td style="text-align:right;white-space:nowrap;">
                  <a href="/api/admin/backup/download/${encodeURIComponent(b.filename)}" class="adm-btn adm-btn--sm">Tải xuống</a>
                  ${b.valid ? `<button type="button" class="adm-btn adm-btn--sm adm-btn--danger bk-res" data-fn="${esc(b.filename)}">Khôi phục</button>` : ""}
                </td>
              </tr>`).join("") : `<tr><td colspan="7"><div class="adm-empty">Chưa có bản sao lưu nào.</div></td></tr>`}
            </tbody>
          </table></div>
        </div>`;

      el.querySelector("#bkCreateBtn").onclick = async () => {
        const r = await api("/api/admin/backup", { method: "POST", json: { scope: el.querySelector("#bkScope").value, note: el.querySelector("#bkNote").value } });
        toast(`Đã tạo sao lưu ${r.backup.filename}!`, "ok"); render();
      };
      el.querySelector("#bkUpInp").onchange = async (e) => {
        if (!e.target.files || !e.target.files[0]) return;
        const fd = new FormData(); fd.append("file", e.target.files[0]);
        try {
          const r = await api("/api/admin/backup/upload", { method: "POST", body: fd });
          toast(`Đã kiểm tra & tải lên backup hợp lệ: ${r.filename}`, "ok"); render();
        } catch (err) { toast(err.message, "err"); }
      };
      el.querySelectorAll(".bk-res").forEach((b) => {
        b.onclick = async () => {
          const fn = b.dataset.fn;
          if (!await confirmDialog({ title: `Khôi phục từ "${fn}"?`, message: "Hệ thống sẽ tự động tạo 1 bản sao lưu an toàn hiện tại trước khi khôi phục dữ liệu từ file này.", confirmText: "Khôi phục ngay", danger: true })) return;
          const r = await api(`/api/admin/backup/restore/${encodeURIComponent(fn)}`, { method: "POST" });
          toast(`Khôi phục hoàn tất (${(r.restored_parts || []).join(", ")}). Đã tạo bản an toàn: ${r.safety_backup}`, "ok");
          render();
        };
      });
    }
    await render();
  });
})();
