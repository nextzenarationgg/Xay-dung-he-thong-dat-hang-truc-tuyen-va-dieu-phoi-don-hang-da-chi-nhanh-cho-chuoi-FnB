'use strict';
const qrCode = document.body.getAttribute('data-qr');
const MAX_ITEM_QTY = 20;
const MAX_CART_LINES = 50;
let products = [];
let table = {};
let cart = {}; // { product_code: { item, qty, note } }

// [CHANGE] Helper: chuẩn hóa URL ảnh trả về từ API
// - URL tuyệt đối (http/https, VD Drive) → dùng nguyên
// - Đường dẫn tương đối (/media/...)     → ghép origin + cache-bust
function resolveProductImage(url) {
  if (!url) return null;
  if (/^https?:\/\//i.test(url)) return url;
  return window.location.origin + url + '?t=' + Date.now();
}

function escHtml(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
  });
}

function readJson(response) {
  return response.text().then(function (text) {
    var data = {};
    if (text) {
      try { data = JSON.parse(text); } catch (error) { data = {}; }
    }
    if (!response.ok) {
      throw new Error(data.error || ('Lỗi Server: ' + response.status));
    }
    return data;
  });
}

function branchId() {
  return table && table.branch_id != null ? String(table.branch_id) : null;
}

function productStatus(product) {
  if (!product) return 'off';
  var map = product.availability;
  var bid = branchId();
  if (map && typeof map === 'object' && bid != null) {
    if (Object.prototype.hasOwnProperty.call(map, bid)) return map[bid] || 'on';
  }
  if (product.available_branches === 0) return 'off';
  return 'on';
}

function isSellable(product) {
  return productStatus(product) !== 'off';
}

// Tải thông tin bàn và menu
Promise.all([
  fetch('/api/public/table/' + encodeURIComponent(qrCode) + '/').then(readJson),
  fetch('/api/products/').then(readJson)
]).then(function (results) {
  table = results[0] || {};
  products = Array.isArray(results[1].products) ? results[1].products : [];
  document.getElementById('table-title').innerText = table.table_name || 'Bàn';
  document.getElementById('branch-title').innerText = table.branch_name || '';
  renderProducts();
}).catch(function (err) {
  var notice = document.getElementById('qr-notice');
  if (notice) {
    notice.style.display = 'block';
    notice.innerText = err && err.message ? err.message : 'Mã QR không hợp lệ hoặc lỗi kết nối!';
  } else {
    alert(err && err.message ? err.message : 'Mã QR không hợp lệ hoặc lỗi kết nối!');
  }
  renderProducts();
});

function renderProducts() {
  const grid = document.getElementById('qr-products');
  const notice = document.getElementById('qr-notice');
  if (!grid) return;
  const sellable = products.filter(isSellable);
  if (notice) {
    if (table && table.is_accepting_orders === false) {
      notice.style.display = 'block';
      notice.innerText = 'Chi nhánh đang tạm ngưng nhận đơn. Vui lòng quay lại sau.';
    } else if (products.length && !sellable.length) {
      notice.style.display = 'block';
      notice.innerText = 'Hiện chưa có món nào khả dụng tại chi nhánh.';
    } else {
      notice.style.display = 'none';
      notice.innerText = '';
    }
  }
  if (!sellable.length) {
    grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;color:#888;padding:30px 10px;font-size:14px;">Chưa có món nào để chọn.</div>';
    return;
  }
  grid.innerHTML = sellable.map(function (p) {
    // [CHANGE] Dùng helper thay vì luôn ghép origin
    var imgSrc = resolveProductImage(p.image_url);
    var low = productStatus(p) === 'low';
    return `
    <div class="qr-card">
      ${imgSrc ? '<img src="' + escHtml(imgSrc) + '" alt="' + escHtml(p.name) + '" loading="lazy" onerror="this.remove()">' : ''}
      <div class="qr-card-info">
        <div class="qr-card-title">${escHtml(p.name)}${low ? ' <span style="color:#c0392b;font-size:11px;font-weight:600;">· Sắp hết</span>' : ''}</div>
        <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 10px;">
          <span class="qr-card-price">${new Intl.NumberFormat('vi-VN').format(p.price)}đ</span>
          <button class="qr-add-btn" onclick="addToCart('${escHtml(p.code)}', this)" aria-label="Thêm ${escHtml(p.name)}">+</button>
        </div>
      </div>
    </div>
  `;
  }).join('');
}

function addToCart(code, btn) {
  const product = products.find(function (p) { return p.code === code; });
  if (!product || !isSellable(product)) {
    alert('Món này hiện không còn phục vụ tại chi nhánh.');
    return;
  }
  if (table && table.is_accepting_orders === false) {
    alert('Chi nhánh đang tạm ngưng nhận đơn.');
    return;
  }
  if (!cart[code]) {
    if (Object.keys(cart).length >= MAX_CART_LINES) {
      alert('Mỗi đơn chỉ được chọn tối đa ' + MAX_CART_LINES + ' món khác nhau.');
      return;
    }
    cart[code] = { item: product, qty: 0, note: '' };
  }
  if (cart[code].qty >= MAX_ITEM_QTY) {
    alert('Mỗi món chỉ được đặt tối đa ' + MAX_ITEM_QTY + ' phần.');
    return;
  }
  cart[code].qty++;
  updateCartUI();
  if (btn) {
    btn.innerText = '✓';
    setTimeout(function () { btn.innerText = '+'; }, 500);
  }
}

function removeFromCart(code) {
  if (cart[code]) {
    cart[code].qty--;
    if (cart[code].qty <= 0) delete cart[code];
    updateCartUI();
  }
}

function setItemNote(code, value) {
  if (cart[code]) cart[code].note = String(value || '').slice(0, 500);
}

function updateCartUI() {
  let count = 0, total = 0;
  Object.values(cart).forEach(function (c) {
    count += c.qty;
    total += c.item.price * c.qty;
  });

  const countEl = document.getElementById('cart-count');
  const totalEl = document.getElementById('cart-total');
  if (countEl) countEl.innerText = count;
  if (totalEl) totalEl.innerText = new Intl.NumberFormat('vi-VN').format(total) + 'đ';

  const cartItemsDiv = document.getElementById('cart-items');
  if (!cartItemsDiv) return;
  if (count === 0) {
    cartItemsDiv.innerHTML = '<div style="text-align:center;color:#999;padding:30px 0;font-size:15px;">Giỏ hàng đang trống</div>';
  } else {
    cartItemsDiv.innerHTML = Object.values(cart).map(function (c) {
      var code = escHtml(c.item.code);
      return `
      <div style="padding:12px 0;border-bottom:1px solid #f0f0f0">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <div style="flex:1; padding-right: 10px;">
            <div style="font-weight:600; font-size:15px; color:#333; margin-bottom:4px;">${escHtml(c.item.name)}</div>
            <div style="color:#c0392b;font-size:14px;font-weight:600;">${new Intl.NumberFormat('vi-VN').format(c.item.price)}đ</div>
          </div>
          <div style="display:flex;align-items:center;gap:12px; background: #f8f9fa; padding: 4px; border-radius: 20px;">
            <button onclick="removeFromCart('${code}')" style="width:28px;height:28px;border-radius:50%;border:none;background:white;box-shadow:0 1px 3px rgba(0,0,0,0.1); font-size:16px; cursor:pointer; display:flex; align-items:center; justify-content:center;">-</button>
            <span style="font-weight:700;width:16px;text-align:center; font-size: 15px;">${c.qty}</span>
            <button onclick="addToCart('${code}', this)" style="width:28px;height:28px;border-radius:50%;border:none;background:#c0392b;color:white;box-shadow:0 1px 3px rgba(0,0,0,0.1); font-size:16px; cursor:pointer; display:flex; align-items:center; justify-content:center;">+</button>
          </div>
        </div>
        <input type="text" maxlength="500" value="${escHtml(c.note || '')}" placeholder="Ghi chú cho món (VD: ít cay, không hành...)" oninput="setItemNote('${code}', this.value)" style="width:100%;margin-top:8px;padding:8px 10px;border:1px solid #e5e5e5;border-radius:8px;font-size:13px;font-family:inherit;box-sizing:border-box;">
      </div>
    `;
    }).join('');
  }
}

function openCart() {
  if (Object.keys(cart).length === 0) return alert('Vui lòng chọn món trước!');
  updateCartUI();
  document.getElementById('cart-overlay').style.display = 'block';
  document.getElementById('cart-panel').classList.add('open');
}

function closeCart() {
  document.getElementById('cart-overlay').style.display = 'none';
  document.getElementById('cart-panel').classList.remove('open');
}

function submitOrder(btn) {
  const items = Object.values(cart).map(function (c) {
    return { product_code: c.item.code, quantity: c.qty, note: c.note || '' };
  });
  if (!items.length) {
    alert('Vui lòng chọn món trước!');
    return;
  }
  const noteEl = document.getElementById('order-note');
  const note = noteEl ? noteEl.value : '';
  const originalText = btn ? btn.innerText : '';

  if (btn) {
    btn.innerText = 'Đang gửi...';
    btn.disabled = true;
  }

  fetch('/api/public/dine-in-orders/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ qr_code: qrCode, items: items, note: note })
  }).then(readJson).then(function (data) {
    if (data && data.ok) {
      cart = {};
      updateCartUI();
      alert('Đã gửi đơn xuống bếp thành công!');
      window.location.reload();
      return;
    }
    throw new Error((data && data.error) || 'Có lỗi xảy ra');
  }).catch(function (err) {
    console.error(err);
    alert('Không thể gửi đơn: ' + (err && err.message ? err.message : 'Vui lòng thử lại!'));
    if (btn) {
      btn.innerText = originalText || 'Gửi đơn xuống bếp';
      btn.disabled = false;
    }
  });
}
