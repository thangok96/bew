/* ==========================================================================
   PIANO MIỀN BẮC — UNIFIED STOREFRONT CONTROLLER
   Hero Carousel, Live Search, Cart Drawer/Sync, ComparePD, Variants, Video Shopping
   ========================================================================== */

(function () {
  "use strict";

  window.gtag = window.gtag || function () {};
  window.fbq = window.fbq || function () {};
  window.Haravan = window.Haravan || {};

  function formatVndFromCents(cents) {
    var vnd = Math.round((Number(cents) || 0) / 100);
    if (vnd <= 0) return "Liên hệ";
    return vnd.toLocaleString("en-US") + "₫";
  }

  function formatVndDirect(vnd) {
    var n = Math.round(Number(vnd) || 0);
    if (n <= 0) return "Liên hệ";
    return n.toLocaleString("en-US") + "₫";
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /* ------------------------------------------------------------------------
     Toast Feedback
     ------------------------------------------------------------------------ */
  var toastTimer = null;
  function showToast(message) {
    var el = document.getElementById("pmbToast");
    if (!el) return;
    el.textContent = message;
    el.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.remove("is-visible");
    }, 2800);
  }

  /* ------------------------------------------------------------------------
     Overlay / Drawer / Modal Manager
     ------------------------------------------------------------------------ */
  var backdrop = document.getElementById("pmbBackdrop");

  function closeAllOverlays() {
    document.querySelectorAll(".pmb-drawer.is-open, .pmb-search-panel.is-open, .pmb-modal.is-open").forEach(function (el) {
      el.classList.remove("is-open");
      el.setAttribute("aria-hidden", "true");
    });
    if (backdrop) backdrop.classList.remove("is-open");
    document.body.classList.remove("pmb-no-scroll");
  }

  function openOverlay(el) {
    if (!el) return;
    closeAllOverlays();
    el.classList.add("is-open");
    el.setAttribute("aria-hidden", "false");
    if (backdrop) backdrop.classList.add("is-open");
    document.body.classList.add("pmb-no-scroll");
  }

  if (backdrop) {
    backdrop.addEventListener("click", closeAllOverlays);
  }

  document.querySelectorAll("[data-pmb-close]").forEach(function (btn) {
    btn.addEventListener("click", closeAllOverlays);
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      closeAllOverlays();
    }
  });

  /* Mobile Nav Drawer */
  var mobileNavDrawer = document.getElementById("pmbMobileNavDrawer");
  document.querySelectorAll("[data-pmb-open-mobile-nav]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      openOverlay(mobileNavDrawer);
    });
  });

  document.querySelectorAll(".pmb-mob-nav-toggle").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var grp = btn.closest(".pmb-mob-nav-group");
      if (!grp) return;
      var expanded = grp.classList.toggle("is-expanded");
      btn.setAttribute("aria-expanded", expanded ? "true" : "false");
    });
  });

  /* Mobile Filter Drawer on Collection Pages */
  var filterDrawer = document.getElementById("pmbFilterDrawer");
  document.querySelectorAll("[data-pmb-open-filters]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      openOverlay(filterDrawer);
    });
  });

  /* Account / Checkout Transparent Notice Modal (§17) */
  var accountModal = document.getElementById("pmbAccountModal");
  document.querySelectorAll("[data-pmb-open-account]").forEach(function (btn) {
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      openOverlay(accountModal);
    });
  });

  /* ------------------------------------------------------------------------
     HERO CAROUSEL (#main-slider / #sync1 / #sync2)
     ------------------------------------------------------------------------ */
  function initHeroCarousel() {
    var root = document.getElementById("main-slider");
    if (!root) return;
    var slides = Array.prototype.slice.call(root.querySelectorAll(".pmb-hero__slide"));
    var dots = Array.prototype.slice.call(root.querySelectorAll(".pmb-hero__dot"));
    var prevBtn = root.querySelector(".pmb-hero__arrow--prev");
    var nextBtn = root.querySelector(".pmb-hero__arrow--next");
    if (slides.length <= 1) return;

    var current = 0;
    var timer = null;
    var paused = false;
    var AUTO_MS = 6500;

    function goTo(index) {
      current = (index + slides.length) % slides.length;
      slides.forEach(function (s, i) {
        var active = i === current;
        s.classList.toggle("is-active", active);
        s.setAttribute("aria-hidden", active ? "false" : "true");
      });
      dots.forEach(function (d, i) {
        var active = i === current;
        d.classList.toggle("is-active", active);
        d.setAttribute("aria-selected", active ? "true" : "false");
      });
    }

    function startTimer() {
      stopTimer();
      if (paused) return;
      timer = setInterval(function () {
        goTo(current + 1);
      }, AUTO_MS);
    }

    function stopTimer() {
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
    }

    if (prevBtn) {
      prevBtn.addEventListener("click", function () {
        goTo(current - 1);
        startTimer();
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", function () {
        goTo(current + 1);
        startTimer();
      });
    }
    dots.forEach(function (dot, idx) {
      dot.addEventListener("click", function () {
        goTo(idx);
        startTimer();
      });
    });

    root.addEventListener("mouseenter", function () {
      paused = true;
      stopTimer();
    });
    root.addEventListener("mouseleave", function () {
      paused = false;
      startTimer();
    });
    root.addEventListener("focusin", function () {
      paused = true;
      stopTimer();
    });
    root.addEventListener("focusout", function () {
      paused = false;
      startTimer();
    });

    /* Touch Swipe Support */
    var touchStartX = 0;
    var touchEndX = 0;
    root.addEventListener("touchstart", function (e) {
      if (e.touches && e.touches.length) {
        touchStartX = e.touches[0].clientX;
        stopTimer();
      }
    }, { passive: true });
    root.addEventListener("touchend", function (e) {
      if (e.changedTouches && e.changedTouches.length) {
        touchEndX = e.changedTouches[0].clientX;
        var diff = touchStartX - touchEndX;
        if (Math.abs(diff) > 45) {
          goTo(diff > 0 ? current + 1 : current - 1);
        }
        startTimer();
      }
    }, { passive: true });

    startTimer();
  }

  /* ------------------------------------------------------------------------
     LIVE SEARCH OVERLAY (Connected to /search & /api/search)
     ------------------------------------------------------------------------ */
  function initLiveSearch() {
    var panel = document.getElementById("pmbSearchPanel");
    var input = document.getElementById("pmbSearchInput");
    var form = document.getElementById("pmbSearchForm");
    var resultsWrap = document.getElementById("pmbSearchResults");
    if (!panel || !input || !resultsWrap) return;

    document.querySelectorAll("[data-pmb-open-search]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        openOverlay(panel);
        setTimeout(function () {
          input.focus();
        }, 120);
      });
    });

    var debounceTimer = null;
    var activeController = null;

    function runSearch(query) {
      var q = query.trim();
      if (!q) {
        resultsWrap.innerHTML = '<div class="pmb-search-status">Nhập tên model, thương hiệu hoặc loại nhạc cụ (ví dụ: Yamaha U3H, Kawai, Roland FP30X, Guitar)...</div>';
        return;
      }

      if (activeController) {
        activeController.abort();
      }
      activeController = new AbortController();
      resultsWrap.innerHTML = '<div class="pmb-search-status">Đang tìm kiếm “' + escapeHtml(q) + '”...</div>';

      var enc = encodeURIComponent(q);
      Promise.all([
        fetch("/search?q=filter=(title:product**" + enc + ")&type=product&view=products", { signal: activeController.signal }).then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        }),
        fetch("/search?q=filter=(title:article**" + enc + ")&type=article&view=article", { signal: activeController.signal }).then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        })
      ]).then(function (pair) {
        var prods = Array.isArray(pair[0]) ? pair[0] : [];
        var arts = Array.isArray(pair[1]) ? pair[1] : [];

        if (prods.length === 0 && arts.length === 0) {
          resultsWrap.innerHTML = '<div class="pmb-search-status">Không tìm thấy sản phẩm hoặc bài viết phù hợp với “' + escapeHtml(q) + '”.</div>';
          return;
        }

        var prodHtml = "";
        if (prods.length > 0) {
          prodHtml += '<div class="pmb-search-col-head"><span>Sản phẩm (' + prods.length + '+)</span><a href="/search?q=' + enc + '&type=product">Xem tất cả &rarr;</a></div>';
          prodHtml += '<div class="pmb-search-prod-list">';
          prods.slice(0, 6).forEach(function (p) {
            var img = p.featured_image || "/assets/images/no-image.png";
            var priceStr = formatVndFromCents(p.price);
            prodHtml +=
              '<a class="pmb-search-prod-item" href="' + escapeHtml(p.url) + '">' +
                '<img src="' + escapeHtml(img) + '" alt="' + escapeHtml(p.title) + '" loading="lazy" />' +
                '<div>' +
                  '<div class="pmb-search-prod-item__title">' + escapeHtml(p.title) + '</div>' +
                  '<div class="pmb-search-prod-item__price">' + escapeHtml(priceStr) + '</div>' +
                '</div>' +
              '</a>';
          });
          prodHtml += "</div>";
        } else {
          prodHtml = '<div class="pmb-search-col-head"><span>Sản phẩm</span></div><div class="pmb-search-status">Không có sản phẩm trùng khớp.</div>';
        }

        var artHtml = "";
        if (arts.length > 0) {
          artHtml += '<div class="pmb-search-col-head"><span>Bài viết (' + arts.length + '+)</span><a href="/search?q=' + enc + '&type=article">Xem tất cả &rarr;</a></div>';
          artHtml += '<div class="pmb-search-art-list">';
          arts.slice(0, 4).forEach(function (a) {
            var img = a.image || "/assets/images/no-image.png";
            artHtml +=
              '<a class="pmb-search-art-item" href="' + escapeHtml(a.url) + '">' +
                '<img src="' + escapeHtml(img) + '" alt="' + escapeHtml(a.title) + '" loading="lazy" />' +
                '<div class="pmb-search-art-item__title">' + escapeHtml(a.title) + '</div>' +
              '</a>';
          });
          artHtml += "</div>";
        } else {
          artHtml = '<div class="pmb-search-col-head"><span>Bài viết</span></div><div class="pmb-search-status">Không có bài viết trùng khớp.</div>';
        }

        resultsWrap.innerHTML = '<div class="pmb-search-columns"><div>' + prodHtml + '</div><div>' + artHtml + '</div></div>';
      }).catch(function (err) {
        if (err && err.name === "AbortError") return;
        resultsWrap.innerHTML = '<div class="pmb-search-status">Không thể kết nối tìm kiếm. Vui lòng thử lại hoặc nhấn Enter để xem trang kết quả.</div>';
      });
    }

    input.addEventListener("input", function () {
      clearTimeout(debounceTimer);
      var val = input.value;
      debounceTimer = setTimeout(function () {
        runSearch(val);
      }, 260);
    });

    if (form) {
      form.addEventListener("submit", function (e) {
        var q = input.value.trim();
        if (!q) {
          e.preventDefault();
          input.focus();
        }
      });
    }
  }

  /* ------------------------------------------------------------------------
     SHOPPING CART DRAWER & LIVE API SYNC (/cart.js, /cart/add.js, /cart/change.js, /cart/clear.js)
     ------------------------------------------------------------------------ */
  var cartDrawer = document.getElementById("pmbCartDrawer");
  var cartDrawerBody = document.getElementById("pmbCartDrawerBody");
  var cartDrawerFooter = document.getElementById("pmbCartDrawerFooter");

  function updateCartBadges(count) {
    document.querySelectorAll("[data-pmb-cart-count], .hd-cart-count, #CartCount").forEach(function (el) {
      el.textContent = String(count);
      if (el.classList.contains("pmb-cart-badge")) {
        el.classList.toggle("is-empty", count <= 0);
      }
    });
  }

  function renderCartDrawer(cart) {
    var count = Number(cart.item_count) || 0;
    updateCartBadges(count);
    if (!cartDrawerBody || !cartDrawerFooter) return;

    if (!cart.items || cart.items.length === 0) {
      cartDrawerBody.innerHTML =
        '<div style="padding:48px 12px;text-align:center;">' +
          '<p style="color:#666666;margin-bottom:20px;">Giỏ hàng của bạn hiện đang trống.</p>' +
          '<a href="/collections/all" class="pmb-btn pmb-btn--dark">Khám phá sản phẩm</a>' +
        '</div>';
      cartDrawerFooter.innerHTML = "";
      return;
    }

    var html = "";
    cart.items.forEach(function (item, idx) {
      var line = idx + 1;
      var unitStr = formatVndFromCents(item.price);
      var lineStr = formatVndFromCents(item.line_price);
      var variantLabel = item.variant_title && item.variant_title !== "Default Title" ? item.variant_title : "";
      html +=
        '<div class="pmb-cart-item" data-variant-id="' + escapeHtml(item.id) + '">' +
          '<a href="' + escapeHtml(item.url) + '"><img class="pmb-cart-item__img" src="' + escapeHtml(item.image || "/assets/images/no-image.png") + '" alt="' + escapeHtml(item.title) + '" /></a>' +
          '<div class="pmb-cart-item__info">' +
            '<a class="pmb-cart-item__title" href="' + escapeHtml(item.url) + '">' + escapeHtml(item.title) + '</a>' +
            (variantLabel ? '<div class="pmb-cart-item__variant">' + escapeHtml(variantLabel) + '</div>' : '') +
            '<div class="pmb-cart-item__price">' + escapeHtml(lineStr !== "Liên hệ" ? lineStr : unitStr) + '</div>' +
            '<div class="pmb-cart-item__controls">' +
              '<div class="pmb-qty-control">' +
                '<button type="button" class="js-cart-qty" data-line="' + line + '" data-qty="' + (item.quantity - 1) + '" aria-label="Giảm số lượng">−</button>' +
                '<input type="number" min="0" value="' + item.quantity + '" readonly aria-label="Số lượng" />' +
                '<button type="button" class="js-cart-qty" data-line="' + line + '" data-qty="' + (item.quantity + 1) + '" aria-label="Tăng số lượng">+</button>' +
              '</div>' +
              '<button type="button" class="pmb-cart-remove js-cart-qty" data-line="' + line + '" data-qty="0">Xóa</button>' +
            '</div>' +
          '</div>' +
        '</div>';
    });
    cartDrawerBody.innerHTML = html;

    var totalStr = formatVndFromCents(cart.total_price);
    cartDrawerFooter.innerHTML =
      '<div class="pmb-cart-subtotal">' +
        '<span class="pmb-cart-subtotal__label">Tạm tính (' + count + ')</span>' +
        '<span class="pmb-cart-subtotal__val">' + escapeHtml(totalStr) + '</span>' +
      '</div>' +
      '<div class="pmb-cart-drawer-actions">' +
        '<a href="/checkout" class="pmb-btn pmb-btn--primary pmb-btn--full">Đặt hàng ngay</a>' +
        '<a href="/cart" class="pmb-btn pmb-btn--outline pmb-btn--sm pmb-btn--full">Xem giỏ hàng chi tiết</a>' +
        '<button type="button" class="pmb-btn pmb-btn--ghost pmb-btn--sm pmb-btn--full js-cart-clear">Xóa toàn bộ giỏ hàng</button>' +
      '</div>';
  }

  function fetchCart(openDrawerAfter) {
    return fetch("/cart.js", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (cart) {
        renderCartDrawer(cart);
        if (openDrawerAfter) openOverlay(cartDrawer);
        return cart;
      })
      .catch(function () {});
  }

  function addToCart(variantId, quantity, openDrawerAfter) {
    var fd = new FormData();
    fd.append("id", String(variantId));
    fd.append("quantity", String(Math.max(1, parseInt(quantity, 10) || 1)));
    return fetch("/cart/add.js", {
      method: "POST",
      body: fd,
      credentials: "same-origin"
    })
      .then(function (r) {
        if (!r.ok) throw new Error("Add failed");
        return r.json();
      })
      .then(function () {
        showToast("Đã thêm sản phẩm vào giỏ hàng.");
        return fetchCart(openDrawerAfter !== false);
      })
      .catch(function () {
        showToast("Không thể thêm vào giỏ hàng, vui lòng thử lại.");
      });
  }

  function changeCartLine(line, qty, reloadIfCartPage) {
    var fd = new FormData();
    fd.append("line", String(line));
    fd.append("quantity", String(Math.max(0, parseInt(qty, 10) || 0)));
    return fetch("/cart/change.js", {
      method: "POST",
      body: fd,
      credentials: "same-origin"
    })
      .then(function (r) { return r.json(); })
      .then(function (cart) {
        renderCartDrawer(cart);
        if (reloadIfCartPage && window.location.pathname === "/cart") {
          window.location.reload();
        }
        return cart;
      });
  }

  function clearCart(reloadIfCartPage) {
    return fetch("/cart/clear.js", {
      method: "POST",
      credentials: "same-origin"
    })
      .then(function (r) { return r.json(); })
      .then(function (cart) {
        renderCartDrawer(cart);
        showToast("Đã xóa toàn bộ giỏ hàng.");
        if (reloadIfCartPage && window.location.pathname === "/cart") {
          window.location.reload();
        }
        return cart;
      });
  }

  document.querySelectorAll("[data-pmb-open-cart]").forEach(function (btn) {
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      fetchCart(true);
    });
  });

  document.addEventListener("click", function (e) {
    var addBtn = e.target.closest(".js-add-to-cart");
    if (addBtn) {
      e.preventDefault();
      var vid = addBtn.getAttribute("data-variant-id");
      if (vid) addToCart(vid, 1, true);
      return;
    }

    var qtyBtn = e.target.closest(".js-cart-qty");
    if (qtyBtn) {
      e.preventDefault();
      var line = qtyBtn.getAttribute("data-line");
      var qty = qtyBtn.getAttribute("data-qty");
      var reloadPage = qtyBtn.hasAttribute("data-cart-page");
      changeCartLine(line, qty, reloadPage);
      return;
    }

    var clearBtn = e.target.closest(".js-cart-clear");
    if (clearBtn) {
      e.preventDefault();
      clearCart(clearBtn.hasAttribute("data-cart-page"));
    }
  });

  /* Intercept #AddToCartForm on PDP */
  var pdpForm = document.getElementById("AddToCartForm");
  if (pdpForm) {
    pdpForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var idField = pdpForm.querySelector("[name='id']");
      var qtyField = pdpForm.querySelector("[name='quantity']");
      if (idField && idField.value) {
        addToCart(idField.value, qtyField ? qtyField.value : 1, true);
      }
    });
  }

  /* PDP Quantity +/- Buttons */
  document.querySelectorAll(".js-pdp-qty").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = document.getElementById("Quantity");
      if (!input) return;
      var delta = parseInt(btn.getAttribute("data-delta"), 10) || 0;
      var next = Math.max(1, (parseInt(input.value, 10) || 1) + delta);
      input.value = String(next);
    });
  });

  /* ------------------------------------------------------------------------
     COMPARE PRODUCTS (Preserves window.Hogwarts.ComparePD & .btn-compare & #compareProduct)
     ------------------------------------------------------------------------ */
  var COMPARE_KEY = "pmb_compare_products_v1";
  var MAX_COMPARE = 4;

  function loadCompareList() {
    try {
      var raw = localStorage.getItem(COMPARE_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }

  function saveCompareList(list) {
    try {
      localStorage.setItem(COMPARE_KEY, JSON.stringify(list));
    } catch (e) {}
  }

  var ComparePD = {
    getList: loadCompareList,
    syncUI: function () {
      var list = loadCompareList();
      var ids = list.map(function (it) { return String(it.id); });

      document.querySelectorAll(".btn-compare, .pdCompare a").forEach(function (el) {
        var id = String(el.getAttribute("data-id") || "");
        var isChecked = ids.indexOf(id) !== -1;
        el.classList.toggle("checked", isChecked);
        if (el.hasAttribute("data-compare-label")) {
          el.textContent = isChecked ? "Đã chọn so sánh" : "So sánh";
        }
      });

      var bar = document.getElementById("compareProduct");
      var listWrap = bar ? bar.querySelector(".listCpPd") : null;
      if (bar && listWrap) {
        if (list.length === 0) {
          bar.classList.remove("has-items");
          listWrap.innerHTML = "";
        } else {
          bar.classList.add("has-items");
          listWrap.innerHTML = list.map(function (it) {
            return (
              '<div class="compareItem pmb-compare-chip" data-id="' + escapeHtml(it.id) + '">' +
                '<img src="' + escapeHtml(it.image || "/assets/images/no-image.png") + '" alt="' + escapeHtml(it.title) + '" />' +
                '<span class="pmb-compare-chip__title">' + escapeHtml(it.title) + '</span>' +
                '<button type="button" class="removeCPItem" data-item="' + escapeHtml(it.id) + '" aria-label="Xóa khỏi so sánh">&times;</button>' +
              '</div>'
            );
          }).join("");
        }
      }
    },
    addItemCompare: function (id, url, image, title) {
      var list = loadCompareList();
      var sid = String(id);
      if (list.some(function (x) { return String(x.id) === sid; })) return;
      if (list.length >= MAX_COMPARE) {
        showToast("Chỉ có thể so sánh tối đa " + MAX_COMPARE + " sản phẩm cùng lúc.");
        return;
      }
      list.push({ id: sid, url: url, image: image, title: title });
      saveCompareList(list);
      this.syncUI();
      showToast("Đã thêm vào danh sách so sánh (" + list.length + "/" + MAX_COMPARE + ").");
    },
    removeItemCompare: function (id) {
      var sid = String(id);
      var list = loadCompareList().filter(function (x) { return String(x.id) !== sid; });
      saveCompareList(list);
      this.syncUI();
      if (window.location.pathname.indexOf("/pages/so-sanh") === 0) {
        renderComparePage();
      }
    },
    clearAll: function () {
      saveCompareList([]);
      this.syncUI();
      if (window.location.pathname.indexOf("/pages/so-sanh") === 0) {
        renderComparePage();
      }
    },
    toggleItem: function (el) {
      var id = String(el.getAttribute("data-id") || "");
      var url = el.getAttribute("data-url") || "";
      var image = el.getAttribute("data-image") || "";
      var title = el.getAttribute("data-title") || "";
      if (!id) return;
      var exists = loadCompareList().some(function (x) { return String(x.id) === id; });
      if (exists) {
        this.removeItemCompare(id);
      } else {
        this.addItemCompare(id, url, image, title);
      }
    }
  };

  window.Hogwarts = window.Hogwarts || {};
  window.Hogwarts.ComparePD = ComparePD;

  document.addEventListener("click", function (e) {
    var cmpBtn = e.target.closest(".btn-compare, .pdCompare a");
    if (cmpBtn) {
      e.preventDefault();
      ComparePD.toggleItem(cmpBtn);
      return;
    }
    var remBtn = e.target.closest(".removeCPItem");
    if (remBtn) {
      e.preventDefault();
      ComparePD.removeItemCompare(remBtn.getAttribute("data-item"));
      return;
    }
    var clrBtn = e.target.closest(".js-compare-clear");
    if (clrBtn) {
      e.preventDefault();
      ComparePD.clearAll();
    }
  });

  function renderComparePage() {
    var container = document.getElementById("pmbCompareTableContainer");
    if (!container) return;
    var list = loadCompareList();
    if (list.length === 0) {
      container.innerHTML =
        '<div style="padding:48px 20px;text-align:center;border:1px solid #E5E5E5;">' +
          '<p style="color:#666666;margin-bottom:18px;">Chưa có sản phẩm nào trong danh sách so sánh. Nhấn nút “So sánh” trên bất kỳ sản phẩm nào để đối chiếu thông số thực tế.</p>' +
          '<a href="/collections/all" class="pmb-btn pmb-btn--dark">Xem danh mục sản phẩm</a>' +
        '</div>';
      return;
    }

    container.innerHTML = '<p style="padding:20px;color:#666666;">Đang tải dữ liệu sản phẩm...</p>';
    Promise.all(
      list.map(function (it) {
        var jsUrl = (it.url || "").replace(/\.html$/, "") + ".js";
        return fetch(jsUrl).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
      })
    ).then(function (products) {
      var valid = products.filter(Boolean);
      if (valid.length === 0) {
        container.innerHTML = '<p style="padding:20px;color:#666666;">Không tải được thông tin sản phẩm so sánh.</p>';
        return;
      }

      function row(label, fn) {
        return "<tr><th>" + label + "</th>" + valid.map(function (p) { return "<td>" + fn(p) + "</td>"; }).join("") + "</tr>";
      }

      var tableHtml =
        '<div class="pmb-compare-table-wrap"><table class="pmb-compare-table"><tbody>' +
        row("Sản phẩm", function (p) {
          return (
            '<div style="text-align:center;">' +
              '<a href="' + escapeHtml(p.url) + '"><img src="' + escapeHtml(p.featured_image || "/assets/images/no-image.png") + '" alt="' + escapeHtml(p.title) + '" style="width:160px;height:160px;object-fit:contain;margin:0 auto 12px;background:#F5F5F5;padding:8px;" /></a>' +
              '<div style="font-weight:600;margin-bottom:8px;"><a href="' + escapeHtml(p.url) + '">' + escapeHtml(p.title) + '</a></div>' +
              '<button type="button" class="removeCPItem pmb-btn pmb-btn--ghost pmb-btn--sm" data-item="' + escapeHtml(p.id) + '">Bỏ so sánh</button>' +
            '</div>'
          );
        }) +
        row("Giá bán", function (p) {
          var s = '<strong style="color:#801C25;font-size:17px;">' + escapeHtml(formatVndFromCents(p.price)) + '</strong>';
          if (p.compare_at_price > p.price && p.price > 0) {
            s += '<div style="text-decoration:line-through;color:#888;font-size:13px;">' + escapeHtml(formatVndFromCents(p.compare_at_price)) + '</div>';
          }
          return s;
        }) +
        row("Thương hiệu", function (p) { return escapeHtml(p.vendor || "—"); }) +
        row("Phân loại", function (p) { return escapeHtml(p.type || "—"); }) +
        row("Tình trạng", function (p) { return p.available ? "Còn hàng" : "Liên hệ"; }) +
        row("Phiên bản / Biến thể", function (p) {
          var vars = p.variants || [];
          return vars.map(function (v) { return escapeHtml(v.title || "Mặc định"); }).join(", ") || "—";
        }) +
        row("Hành động", function (p) {
          var v0 = (p.variants && p.variants[0]) ? p.variants[0] : null;
          var buy = (v0 && p.price > 0)
            ? '<button type="button" class="pmb-btn pmb-btn--primary pmb-btn--sm js-add-to-cart" data-variant-id="' + escapeHtml(v0.id) + '">Thêm vào giỏ</button> '
            : '';
          return buy + '<a href="' + escapeHtml(p.url) + '" class="pmb-btn pmb-btn--outline pmb-btn--sm">Xem chi tiết</a>';
        }) +
        "</tbody></table></div>";
      container.innerHTML = tableHtml;
    });
  }

  /* ------------------------------------------------------------------------
     PRODUCT DETAIL PAGE (Gallery, Lightbox Zoom, Variants, Tabs, Recently Viewed)
     ------------------------------------------------------------------------ */
  function initProductPage() {
    var mainImg = document.getElementById("pmbPdpMainImg");
    var thumbs = document.querySelectorAll(".pmb-pdp-thumb");
    var galleryUrls = [];

    thumbs.forEach(function (btn, idx) {
      var src = btn.getAttribute("data-src");
      if (src) galleryUrls.push(src);
      btn.addEventListener("click", function () {
        thumbs.forEach(function (b) { b.classList.remove("is-active"); });
        btn.classList.add("is-active");
        if (mainImg && src) {
          mainImg.src = src;
          mainImg.setAttribute("data-index", String(idx));
        }
      });
    });

    /* Lightbox Zoom Modal */
    var lightbox = document.getElementById("pmbLightboxModal");
    var lightboxImg = document.getElementById("pmbLightboxImg");
    var lbIndex = 0;

    function showLightbox(idx) {
      if (!lightbox || !lightboxImg) return;
      if (galleryUrls.length === 0 && mainImg) galleryUrls = [mainImg.src];
      lbIndex = (idx + galleryUrls.length) % galleryUrls.length;
      lightboxImg.src = galleryUrls[lbIndex];
      openOverlay(lightbox);
    }

    var mainWrap = document.getElementById("ProductPhoto");
    if (mainWrap && mainImg) {
      mainWrap.addEventListener("click", function () {
        var idx = parseInt(mainImg.getAttribute("data-index") || "0", 10) || 0;
        showLightbox(idx);
      });
    }

    var lbPrev = document.getElementById("pmbLightboxPrev");
    var lbNext = document.getElementById("pmbLightboxNext");
    if (lbPrev) lbPrev.addEventListener("click", function () { showLightbox(lbIndex - 1); });
    if (lbNext) lbNext.addEventListener("click", function () { showLightbox(lbIndex + 1); });

    /* Multi-Variant Selector (Updates price, compare price, SKU, variant ID, and image!) */
    var variantBtns = document.querySelectorAll(".pmb-variant-btn");
    var variantInput = document.getElementById("productSelect");
    var priceEl = document.getElementById("pmbPdpPrice");
    var compareEl = document.getElementById("pmbPdpComparePrice");
    var skuEl = document.getElementById("pmbPdpSku");

    variantBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        variantBtns.forEach(function (b) { b.classList.remove("is-active"); });
        btn.classList.add("is-active");
        var vid = btn.getAttribute("data-variant-id");
        var priceVnd = parseInt(btn.getAttribute("data-price-vnd") || "0", 10);
        var compareVnd = parseInt(btn.getAttribute("data-compare-vnd") || "0", 10);
        var sku = btn.getAttribute("data-sku") || "";
        var imgSrc = btn.getAttribute("data-image") || "";

        if (variantInput && vid) variantInput.value = vid;
        if (priceEl) priceEl.textContent = formatVndDirect(priceVnd);
        if (compareEl) {
          if (compareVnd > priceVnd && priceVnd > 0) {
            compareEl.textContent = formatVndDirect(compareVnd);
            compareEl.style.display = "inline";
          } else {
            compareEl.textContent = "";
            compareEl.style.display = "none";
          }
        }
        if (skuEl && sku) skuEl.textContent = sku;
        if (mainImg && imgSrc) mainImg.src = imgSrc;
      });
    });

    /* PDP Description Tabs */
    var tabBtns = document.querySelectorAll(".pmb-tabs__btn");
    var tabPanels = document.querySelectorAll(".pmb-tabs__panel");
    tabBtns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var target = btn.getAttribute("data-tab");
        tabBtns.forEach(function (b) {
          var act = b === btn;
          b.classList.toggle("is-active", act);
          b.setAttribute("aria-selected", act ? "true" : "false");
        });
        tabPanels.forEach(function (p) {
          p.classList.toggle("is-active", p.id === target);
        });
      });
    });

    /* Recently Viewed Products (Preserves HRVLastViewProducts storage key & /products/<handle>.json) */
    var currentHandle = document.body.getAttribute("data-product-handle");
    var recentWrap = document.getElementById("pmbRecentlyViewed");
    var recentGrid = document.getElementById("pmbRecentlyViewedGrid");
    if (currentHandle) {
      try {
        var RV_KEY = "HRVLastViewProducts";
        var saved = JSON.parse(localStorage.getItem(RV_KEY) || "[]");
        if (!Array.isArray(saved)) saved = [];
        var others = saved.filter(function (h) { return h && h !== currentHandle; });
        var updated = [currentHandle].concat(others).slice(0, 10);
        localStorage.setItem(RV_KEY, JSON.stringify(updated));

        if (recentWrap && recentGrid && others.length > 0) {
          Promise.all(
            others.slice(0, 4).map(function (h) {
              return fetch("/products/" + encodeURIComponent(h) + ".json")
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (d) { return d && d.product ? d.product : null; })
                .catch(function () { return null; });
            })
          ).then(function (items) {
            var valid = items.filter(Boolean);
            if (valid.length === 0) return;
            recentGrid.innerHTML = valid.map(function (p) {
              return (
                '<article class="pmb-card">' +
                  '<a class="pmb-card__media" href="' + escapeHtml(p.url) + '"><img src="' + escapeHtml(p.featured_image || "/assets/images/no-image.png") + '" alt="' + escapeHtml(p.title) + '" loading="lazy" /></a>' +
                  '<div class="pmb-card__body">' +
                    '<div class="pmb-card__vendor">' + escapeHtml(p.vendor || "Piano Miền Bắc") + '</div>' +
                    '<h3 class="pmb-card__title"><a href="' + escapeHtml(p.url) + '">' + escapeHtml(p.title) + '</a></h3>' +
                    '<div class="pmb-card__price-row"><span class="pmb-card__price">' + escapeHtml(formatVndFromCents(p.price)) + '</span></div>' +
                  '</div>' +
                '</article>'
              );
            }).join("");
            recentWrap.style.display = "block";
          });
        }
      } catch (e) {}
    }
  }

  /* ------------------------------------------------------------------------
     VIDEO SHOPPING PLAYER (Supports YouTube + Local MP4/WebM HTTP Streaming)
     ------------------------------------------------------------------------ */
  function initVideoShopping() {
    var stageIframe = document.getElementById("pmbVideoIframe");
    var stageLocal = document.getElementById("pmbVideoLocal");
    var stageTitle = document.getElementById("pmbVideoTitle");
    var stagePrice = document.getElementById("pmbVideoPrice");
    var stageActions = document.getElementById("pmbVideoActions");
    var items = document.querySelectorAll(".pmb-video-item");
    if ((!stageIframe && !stageLocal) || items.length === 0) return;

    items.forEach(function (btn) {
      btn.addEventListener("click", function () {
        items.forEach(function (i) { i.classList.remove("is-active"); });
        btn.classList.add("is-active");

        var srcType = btn.getAttribute("data-source-type") || "youtube";
        var ytId = btn.getAttribute("data-yt-id") || "";
        var videoUrl = btn.getAttribute("data-video-url") || "";
        var title = btn.getAttribute("data-title") || "";
        var priceStr = btn.getAttribute("data-price-str") || "";
        var prodUrl = btn.getAttribute("data-url") || "";
        var variantId = btn.getAttribute("data-variant-id") || "";

        if (srcType === "youtube" && ytId && stageIframe) {
          if (stageLocal) { stageLocal.pause(); stageLocal.style.display = "none"; }
          stageIframe.style.display = "block";
          stageIframe.src = "https://www.youtube.com/embed/" + encodeURIComponent(ytId) + "?autoplay=0&rel=0";
        } else if (videoUrl && stageLocal) {
          if (stageIframe) { stageIframe.src = ""; stageIframe.style.display = "none"; }
          stageLocal.style.display = "block";
          stageLocal.src = videoUrl;
          stageLocal.load();
        }
        if (stageTitle) stageTitle.textContent = title;
        if (stagePrice) {
          stagePrice.textContent = priceStr;
          stagePrice.style.display = priceStr ? "block" : "none";
        }
        if (stageActions) {
          var html = "";
          if (prodUrl) {
            html += '<a href="' + escapeHtml(prodUrl) + '" class="pmb-btn pmb-btn--outline pmb-btn--sm" style="color:#FFFFFF;border-color:#666666;">Xem sản phẩm</a>';
          }
          if (variantId) {
            html += '<button type="button" class="pmb-btn pmb-btn--primary pmb-btn--sm js-add-to-cart" data-variant-id="' + escapeHtml(variantId) + '">Thêm vào giỏ</button>';
          }
          if (!prodUrl && !variantId) {
            html += '<a href="/pages/lienhe" class="pmb-btn pmb-btn--outline pmb-btn--sm" style="color:#FFFFFF;border-color:#666666;">Liên hệ showroom</a>';
          }
          stageActions.innerHTML = html;
        }
      });
    });
  }

  /* ------------------------------------------------------------------------
     CMS STOREFRONT FORMS: PROMO CODE, REAL CHECKOUT ORDER & INQUIRY FORMS
     ------------------------------------------------------------------------ */
  function initStorefrontCmsForms() {
    // 1. Cart Coupon Code Form
    var promoForm = document.getElementById("pmbPromoForm");
    if (promoForm) {
      promoForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var inp = document.getElementById("pmbPromoInput");
        var st = document.getElementById("pmbPromoStatus");
        var code = inp ? inp.value.trim() : "";
        fetch("/api/storefront/cart/promo", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ code: code })
        })
          .then(function (r) { return r.json(); })
          .then(function (data) {
            if (st) st.textContent = data.message || "";
            if (data.valid || !code) {
              setTimeout(function () { window.location.reload(); }, 350);
            }
          })
          .catch(function () { if (st) st.textContent = "Không thể kiểm tra mã giảm giá."; });
      });
    }

    // 2. Real Checkout Order Form -> SQLite orders table
    var checkoutForm = document.getElementById("pmbCheckoutForm");
    if (checkoutForm) {
      checkoutForm.addEventListener("submit", function (e) {
        e.preventDefault();
        var errBox = document.getElementById("pmbCheckoutError");
        var btn = checkoutForm.querySelector("button[type='submit']");
        if (errBox) errBox.textContent = "";
        if (btn) { btn.disabled = true; btn.textContent = "Đang gửi đơn hàng..."; }
        var fd = new FormData(checkoutForm);
        var payload = {};
        fd.forEach(function (v, k) { payload[k] = v; });
        fetch("/api/storefront/orders", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify(payload)
        })
          .then(function (r) {
            return r.json().then(function (d) { return { ok: r.ok, data: d }; });
          })
          .then(function (res) {
            if (!res.ok) {
              if (errBox) errBox.textContent = (res.data && res.data.detail) || "Không thể tạo đơn hàng, vui lòng kiểm tra lại thông tin.";
              if (btn) { btn.disabled = false; btn.textContent = "Xác nhận đặt hàng"; }
              return;
            }
            updateCartBadges(0);
            var wrap = document.getElementById("pmbCheckoutWrap");
            if (wrap) {
              var bankHtml = res.data.bank_transfer_info
                ? '<div style="margin:14px 0;padding:14px;background:#F5F5F5;border-left:3px solid #801C25;font-size:14px;"><strong>Thông tin chuyển khoản:</strong><br>' + escapeHtml(res.data.bank_transfer_info) + '</div>'
                : "";
              wrap.innerHTML =
                '<div style="grid-column:1/-1;max-width:740px;margin:10px auto 48px;padding:36px;border:1px solid #E5E5E5;background:#FFFFFF;">' +
                  '<div style="color:#801C25;font-size:12px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;margin-bottom:8px;">Đã tiếp nhận đơn hàng</div>' +
                  '<h2 style="font-family:var(--font-display);font-size:28px;margin-bottom:12px;">Cảm ơn quý khách! Mã đơn: ' + escapeHtml(res.data.order_code) + '</h2>' +
                  '<p style="color:#555;line-height:1.7;margin-bottom:12px;">' + escapeHtml(res.data.message) + '</p>' +
                  '<p style="font-size:15px;">Tổng giá trị đơn hàng: <strong style="color:#801C25;">' + escapeHtml(res.data.total_formatted) + '</strong></p>' +
                  bankHtml +
                  '<div style="display:flex;gap:12px;margin-top:22px;"><a href="/" class="pmb-btn pmb-btn--primary">Về trang chủ</a><a href="/collections/all" class="pmb-btn pmb-btn--outline">Tiếp tục xem nhạc cụ</a></div>' +
                '</div>';
            }
          })
          .catch(function () {
            if (errBox) errBox.textContent = "Lỗi kết nối máy chủ. Vui lòng thử lại.";
            if (btn) { btn.disabled = false; btn.textContent = "Xác nhận đặt hàng"; }
          });
      });
    }

    // 3. Consultation Modal on PDP + Contact Page Form -> SQLite inquiries table
    var inqModal = document.getElementById("pmbInquiryModal");
    document.querySelectorAll("[data-pmb-open-inquiry]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (inqModal) openOverlay(inqModal);
      });
    });

    function wireInquiryForm(formEl, statusElId, sourceName) {
      if (!formEl) return;
      formEl.addEventListener("submit", function (e) {
        e.preventDefault();
        var st = document.getElementById(statusElId);
        var fd = new FormData(formEl);
        var payload = {
          full_name: fd.get("full_name") || "",
          phone: fd.get("phone") || "",
          email: fd.get("email") || "",
          subject: fd.get("subject") || "Yêu cầu tư vấn nhạc cụ",
          message: fd.get("message") || "",
          source: sourceName
        };
        var pidAttr = formEl.getAttribute("data-product-id");
        if (pidAttr) payload.product_id = parseInt(pidAttr, 10) || null;
        var ptAttr = formEl.getAttribute("data-product-title");
        if (ptAttr) payload.product_title = ptAttr;

        if (st) { st.style.color = "#666"; st.textContent = "Đang gửi yêu cầu..."; }
        fetch("/api/storefront/inquiries", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        })
          .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
          .then(function (res) {
            if (!res.ok) {
              if (st) { st.style.color = "#801C25"; st.textContent = (res.data && res.data.detail) || "Vui lòng kiểm tra lại họ tên và số điện thoại."; }
              return;
            }
            if (st) { st.style.color = "#1B5E20"; st.textContent = res.data.message || "Đã gửi yêu cầu tư vấn thành công!"; }
            formEl.reset();
            showToast("Đã gửi yêu cầu tư vấn thành công.");
          })
          .catch(function () { if (st) { st.style.color = "#801C25"; st.textContent = "Lỗi kết nối máy chủ."; } });
      });
    }
    wireInquiryForm(document.getElementById("pmbContactForm"), "pmbContactStatus", "contact_page");
    wireInquiryForm(document.getElementById("pmbInquiryForm"), "pmbInquiryStatus", "product_detail");
  }

  /* ------------------------------------------------------------------------
     COLLECTION SORT HANDLER
     ------------------------------------------------------------------------ */
  function initCollectionSort() {
    var sel = document.getElementById("SortBy");
    if (!sel) return;
    sel.addEventListener("change", function () {
      var params = new URLSearchParams(window.location.search);
      params.set("sort_by", sel.value);
      params.set("page", "1");
      window.location.search = params.toString();
    });
  }

  /* ------------------------------------------------------------------------
     BOOT ALL MODULES ON DOM READY
     ------------------------------------------------------------------------ */
  document.addEventListener("DOMContentLoaded", function () {
    initHeroCarousel();
    initLiveSearch();
    initProductPage();
    initVideoShopping();
    initStorefrontCmsForms();
    initCollectionSort();
    ComparePD.syncUI();
    renderComparePage();
    fetchCart(false);
  });
})();
