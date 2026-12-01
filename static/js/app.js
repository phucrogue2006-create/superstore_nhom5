/* Client-side validation, HTML CSV/Excel Exporter, Master-Detail Builder & Cloud Sync */
(function () {
  // 1. Copy helper
  window.copyText = function (elementId, btn) {
    const el = document.getElementById(elementId);
    if (!el) return;
    navigator.clipboard.writeText(el.innerText).then(() => {
      if (btn) {
        const old = btn.textContent;
        btn.textContent = "Đã sao chép!";
        setTimeout(() => (btn.textContent = old), 1500);
      }
    });
  };

  // 2. Responsive sidebar drawer
  window.toggleSidebar = function (forceClose) {
    if (forceClose === true) {
      document.body.classList.remove("sidebar-open");
    } else {
      document.body.classList.toggle("sidebar-open");
    }
  };

  // 3. Direct HTML Table -> CSV & Excel (.xls) Client Exporter
  function extractTableMatrix(tableId) {
    const table = document.getElementById(tableId) || document.querySelector("table.data-table");
    if (!table) return null;
    const rows = [];
    table.querySelectorAll("tr").forEach((tr) => {
      const cells = [];
      tr.querySelectorAll("th, td").forEach((cell) => {
        if (cell.classList.contains("no-export")) return;
        let txt = (cell.innerText || "").replace(/\s+/g, " ").trim();
        cells.push(txt);
      });
      if (cells.length) rows.push(cells);
    });
    return rows;
  }

  window.exportTableCSV = function (tableId, filename) {
    const matrix = extractTableMatrix(tableId);
    if (!matrix || !matrix.length) return alert("Không tìm thấy bảng dữ liệu để xuất CSV!");
    const csvLines = matrix.map((row) =>
      row
        .map((val) => {
          const s = String(val ?? "");
          return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
        })
        .join(",")
    );
    const blob = new Blob(["\ufeff" + csvLines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = (filename || "superstore_export") + ".csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  window.exportTableExcel = function (tableId, filename, title) {
    const matrix = extractTableMatrix(tableId);
    if (!matrix || !matrix.length) return alert("Không tìm thấy bảng dữ liệu để xuất Excel!");
    const esc = (s) =>
      String(s ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    let html =
      '<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel" xmlns="http://www.w3.org/TR/REC-html40">' +
      '<head><meta charset="UTF-8"><style>table{border-collapse:collapse;font-family:Segoe UI,Arial,sans-serif;font-size:11pt;}th{background:#1d4ed8;color:#fff;font-weight:bold;border:1px solid #cbd5e1;padding:6px 10px;}td{border:1px solid #cbd5e1;padding:5px 10px;}</style></head><body>';
    if (title) html += `<h3>${esc(title)}</h3>`;
    html += "<table>";
    matrix.forEach((row, rIdx) => {
      const tag = rIdx === 0 ? "th" : "td";
      html += "<tr>" + row.map((c) => `<${tag}>${esc(c)}</${tag}>`).join("") + "</tr>";
    });
    html += "</table></body></html>";
    const blob = new Blob(["\ufeff" + html], { type: "application/vnd.ms-excel;charset=utf-8;" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = (filename || "superstore_export") + ".xls";
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  // 4. Comprehensive Client-side Form Validation (Required, Email, Phone, Price/Cost, Dates)
  document.addEventListener("submit", function (e) {
    const form = e.target;
    if (!form || form.tagName !== "FORM") return;

    // Date range check on any filter/report form (tu_ngay <= den_ngay)
    const tuNgay = form.querySelector("[name='tu_ngay']");
    const denNgay = form.querySelector("[name='den_ngay']");
    if (tuNgay && denNgay && tuNgay.value && denNgay.value && tuNgay.value > denNgay.value) {
      denNgay.classList.add("invalid");
      alert("Khoảng ngày không hợp lệ: 'Từ ngày' không được lớn hơn 'Đến ngày'!");
      e.preventDefault();
      return;
    }

    // Ship date check against OrderDate on order status transition
    const shipDateEl = form.querySelector("[name='ship_date']");
    const minOrderDate = form.dataset.orderDate;
    if (shipDateEl && shipDateEl.value && minOrderDate && shipDateEl.value < minOrderDate) {
      shipDateEl.classList.add("invalid");
      alert(`Ngày giao hàng (${shipDateEl.value}) không được nhỏ hơn ngày đặt hàng (${minOrderDate})!`);
      e.preventDefault();
      return;
    }

    if (form.dataset.validate !== "true") return;

    let ok = true;
    form.querySelectorAll("[required]").forEach((inp) => {
      if (!String(inp.value || "").trim()) {
        inp.classList.add("invalid");
        ok = false;
      } else {
        inp.classList.remove("invalid");
      }
    });

    const priceEl = form.querySelector("[name='unit_price']");
    const costEl = form.querySelector("[name='unit_cost']");
    if (priceEl && costEl) {
      const price = parseFloat(priceEl.value);
      const cost = parseFloat(costEl.value);
      if (!(price > 0) || !(cost > 0) || cost > price) {
        costEl.classList.add("invalid");
        alert("Lỗi kiểm tra dữ liệu: Giá bán > 0, Giá vốn > 0 và Giá vốn không được lớn hơn Giá bán!");
        e.preventDefault();
        return;
      }
    }

    const stockEl = form.querySelector("[name='units_in_stock']");
    if (stockEl && parseInt(stockEl.value || "0", 10) < 0) {
      stockEl.classList.add("invalid");
      alert("Số lượng tồn kho phải >= 0!");
      e.preventDefault();
      return;
    }

    const emailEl = form.querySelector("input[type='email']");
    if (emailEl && emailEl.value.trim()) {
      const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
      if (!re.test(emailEl.value.trim())) {
        emailEl.classList.add("invalid");
        alert("Email không đúng định dạng (vd: ten@example.com)!");
        e.preventDefault();
        return;
      }
    }

    const phoneEl = form.querySelector("[name='phone']");
    if (phoneEl && phoneEl.value.trim()) {
      if (!/^[0-9 +()-]+$/.test(phoneEl.value.trim())) {
        phoneEl.classList.add("invalid");
        alert("Số điện thoại chỉ được chứa chữ số, khoảng trắng và các ký tự + ( ) -");
        e.preventDefault();
        return;
      }
    }

    const pwEl = form.querySelector("[name='password']");
    const cpwEl = form.querySelector("[name='confirm_password']");
    if (pwEl && cpwEl && pwEl.value !== cpwEl.value) {
      cpwEl.classList.add("invalid");
      alert("Mật khẩu nhập lại không khớp!");
      e.preventDefault();
      return;
    }

    if (!ok) {
      alert("Vui lòng điền đầy đủ các trường bắt buộc (*)!");
      e.preventDefault();
    }
  });

  // 5. Master-Detail Order Builder on /orders/new (with instant product search filter)
  const orderBody = document.getElementById("order-lines-body");
  if (orderBody && window.PRODUCTS_DATA) {
    const addBtn = document.getElementById("add-line-btn");
    const grandTotalEl = document.getElementById("grand-total");
    const filterInput = document.getElementById("product-quick-filter");
    const canDiscount = Boolean(window.CAN_DISCOUNT);

    function buildProductOptions(selectedId, keyword) {
      const kw = (keyword || "").trim().toLowerCase();
      let html = '<option value="">-- Chọn sản phẩm --</option>';
      window.PRODUCTS_DATA.forEach((p) => {
        const hay = `${p.ProductID} ${p.ProductName} ${p.CategoryName} ${p.SubCategoryName}`.toLowerCase();
        if (kw && p.ProductID !== selectedId && !hay.includes(kw)) return;
        const disabled = p.UnitsInStock <= 0 ? "disabled" : "";
        const sel = p.ProductID === selectedId ? "selected" : "";
        const stockLabel = p.UnitsInStock <= 0 ? "HẾT HÀNG" : `Tồn: ${p.UnitsInStock}`;
        html += `<option value="${p.ProductID}" data-price="${p.UnitPrice}" data-stock="${p.UnitsInStock}" ${disabled} ${sel}>[${p.ProductID}] ${p.ProductName} ($${p.UnitPrice.toFixed(2)} | ${stockLabel})</option>`;
      });
      return html;
    }

    function recalc() {
      let total = 0;
      orderBody.querySelectorAll("tr").forEach((tr) => {
        const sel = tr.querySelector(".line-product");
        const opt = sel.options[sel.selectedIndex];
        const price = opt && opt.dataset.price ? parseFloat(opt.dataset.price) : 0;
        const stock = opt && opt.dataset.stock ? parseInt(opt.dataset.stock, 10) : 0;
        const qtyInput = tr.querySelector(".line-qty");
        const discInput = tr.querySelector(".line-discount");
        const qty = Math.max(0, parseInt(qtyInput.value || "0", 10));
        const disc = discInput ? Math.min(1, Math.max(0, parseFloat(discInput.value || "0"))) : 0;
        const sub = qty * price * (1 - disc);

        tr.querySelector(".cell-stock").textContent = opt && opt.value ? stock : "-";
        tr.querySelector(".cell-price").textContent = "$" + price.toFixed(2);
        tr.querySelector(".cell-subtotal").textContent = "$" + sub.toFixed(2);

        if (opt && opt.value && qty > stock) {
          qtyInput.classList.add("invalid");
        } else {
          qtyInput.classList.remove("invalid");
        }
        total += sub;
      });
      if (grandTotalEl) {
        grandTotalEl.textContent = "$" + total.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      }
    }

    function addLine(defaultPid) {
      const kw = filterInput ? filterInput.value : "";
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>
          <select name="product_id[]" class="form-control line-product" required>
            ${buildProductOptions(defaultPid || "", kw)}
          </select>
        </td>
        <td class="num cell-stock">-</td>
        <td class="num cell-price">$0.00</td>
        <td class="num">
          <input type="number" name="quantity[]" class="form-control num line-qty" min="1" value="1" required>
        </td>
        ${
          canDiscount
            ? '<td class="num"><input type="number" name="discount[]" class="form-control num line-discount" min="0" max="1" step="0.01" value="0"></td>'
            : ""
        }
        <td class="num cell-subtotal" style="font-weight:700;">$0.00</td>
        <td><button type="button" class="btn btn-danger btn-sm btn-remove-line">Xóa</button></td>
      `;
      orderBody.appendChild(tr);
      recalc();
    }

    if (filterInput) {
      filterInput.addEventListener("input", function () {
        const kw = filterInput.value;
        orderBody.querySelectorAll(".line-product").forEach((sel) => {
          const curVal = sel.value;
          sel.innerHTML = buildProductOptions(curVal, kw);
        });
      });
    }

    orderBody.addEventListener("change", recalc);
    orderBody.addEventListener("input", recalc);
    orderBody.addEventListener("click", function (e) {
      if (e.target.classList.contains("btn-remove-line")) {
        if (orderBody.querySelectorAll("tr").length <= 1) {
          alert("Đơn hàng phải có ít nhất 1 dòng sản phẩm!");
          return;
        }
        e.target.closest("tr").remove();
        recalc();
      }
    });

    const createForm = document.getElementById("order-create-form");
    if (createForm) {
      createForm.addEventListener("submit", function (e) {
        const seen = new Set();
        let err = "";
        orderBody.querySelectorAll("tr").forEach((tr) => {
          const sel = tr.querySelector(".line-product");
          const opt = sel.options[sel.selectedIndex];
          const pid = sel.value;
          const stock = opt && opt.dataset.stock ? parseInt(opt.dataset.stock, 10) : 0;
          const qty = parseInt(tr.querySelector(".line-qty").value || "0", 10);
          if (pid && seen.has(pid)) {
            err = `Sản phẩm ${pid} bị trùng nhiều dòng! Hãy gộp số lượng vào 1 dòng.`;
          }
          if (pid) seen.add(pid);
          if (pid && qty > stock) {
            err = `Sản phẩm ${pid} chỉ còn ${stock} trong kho (bạn đang nhập ${qty})!`;
          }
        });
        if (err) {
          alert(err);
          e.preventDefault();
        }
      });
    }

    if (addBtn) addBtn.addEventListener("click", () => addLine(""));
    addLine("");
  }

  // 6. Live Cloud DB Sync Indicator (polls /api/sync-status so multiple devices see live updates)
  const syncText = document.getElementById("cloud-sync-text");
  if (syncText) {
    function refreshSync() {
      fetch("/api/sync-status", { credentials: "same-origin" })
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (data && data.orders !== undefined) {
            syncText.textContent = `Đồng bộ Cloud (${data.orders} đơn • ${data.products} SP)`;
            syncText.title = `Cập nhật lúc ${data.server_time} | Đơn mới nhất: ${data.latest_order} (${data.latest_status})`;
          }
        })
        .catch(() => {});
    }
    refreshSync();
    setInterval(refreshSync, 30000);
  }
})();
