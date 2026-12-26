'use strict';
PAGE_ROLE='branch';PAGE_HOME='b-dash';
/* ================= BRANCH MODULE ================= */
var branchData=null,branchOrders=[],branchOrdersError='',branchUIReady=false,branchPollInProgress=false,branchPollErrorNotified=false,branchActionPending=false,branchActionVersion=0,branchAcceptPending=false;
var branchIngredients=[];
var branchHistory=[];
var branchTables=[];
var branchDineInOrders=[];
var branchSelectedTablePaymentMethod=null;
var branchPrintedTableInvoiceSignatures={};
var branchPurchaseHistory=[]; // Biến lưu lịch sử nhập hàng
var branchProductsAvailability = []; // Biến lưu trạng thái món ăn thật từ DB
var branchPayrolls=[];
var branchPayrollStats={};
var branchPayrollModalCache={};
var branchPayrollFormSeq=0;
var branchFinanceReport=null;
var branchFinanceError='';
var branchFinanceLoading=false;
var branchFinanceRequestSeq=0;
var branchFinanceLastPollAt=0;
var BRANCH_FINANCE_RANGES=[['today','Hôm nay'],['7d','7 ngày'],['30d','30 ngày'],['month','Tháng này']];

S.dineTab = S.dineTab || 'all'; 
S.finRange = S.finRange || '7d';
S.invPending = {}; // { id: { qty, action, price } }

function branchRequest(url,method,data){
  var options={method:method,credentials:'same-origin',headers:{Accept:'application/json'}};
  if(method!=='GET'){
    var csrf=$('#branch-csrf-form input[name="csrfmiddlewaretoken"]');
    options.headers['X-CSRFToken']=csrf?csrf.value:'';
  }
  if(data!==undefined){
    options.headers['Content-Type']='application/json';
    options.body=JSON.stringify(data);
  }
  return fetch(url,options).then(function(response){
    return response.text().then(function(text){
      var payload={};
      if(text){
        try{payload=JSON.parse(text)}catch(error){throw new Error('Máy chủ trả về dữ liệu không đọc được.')}
      }
      if(!response.ok)throw new Error(payload.error||'Yêu cầu thất bại ('+response.status+').');
      return payload;
    });
  });
}

function branchRole(){
  return app.getAttribute('data-user-role')||'';
}
function isBranchAdminRole(){return branchRole()==='branch_admin'}
function isDeliveryRole(){return branchRole()==='delivery'}
function canManageBranchOps(){
  var role=branchRole();
  return role==='branch_admin'||role==='branch_staff';
}
function branchRoleLabel(role){
  return {branch_admin:'Quản trị chi nhánh',branch_staff:'Nhân viên chi nhánh',delivery:'Nhân viên giao hàng'}[role]||role||'';
}
function branchRoleBadgeHtml(role){
  // Tách sau 2 từ đầu để nhãn vai trò hiển thị trên 2 dòng, cột Vai trò gọn và bảng không tràn ngang.
  return esc(branchRoleLabel(role)).replace(/^(\S+ \S+) (.+)$/, '$1<br>$2');
}
function branchAccessDenied(title,message){
  return ph('KHÔNG CÓ QUYỀN TRUY CẬP',title,'')+
    '<div class="plate access-denied">'+
      '<div class="lock-icon">'+ic('lock')+'</div>'+
      '<h3>Không có quyền truy cập</h3>'+
      '<p>'+message+'</p>'+
    '</div>';
}

function loadBranchOrders(){
  return branchRequest('/api/branch/orders/','GET').then(function(payload){
    branchData=payload.branch;
    if(branchData&&branchData.id!=null)S.br=String(branchData.id);
    branchOrders=payload.orders;
    branchShippers=payload.shippers;
    branchOrdersError='';
  }).catch(function(error){
    branchOrdersError=error.message||'Không thể tải đơn hàng chi nhánh.';
    toast(branchOrdersError);
  });
}

function fetchBranchProductsAvailability() {
    var availabilityRequest = branchRequest('/api/branch/product-availability/', 'GET');
    var catalogRequest = branchRequest('/api/products/', 'GET').catch(function(error) {
        console.error('Could not load the shared product catalog for branch images:', error);
        return null;
    });

    return Promise.all([availabilityRequest, catalogRequest]).then(function(results) {
        var imageByCode = {};
        var catalog = results[1] && results[1].products ? results[1].products : [];
        if (catalog.length) {
            setProductCatalog(catalog);
        } else {
            setProductCatalog((results[0].products || []).map(function(product) {
                return { code: product.id, name: product.name, category: product.category, price: product.price, description: '', image_url: product.image_url };
            }));
        }
        catalog.forEach(function(product) {
            imageByCode[product.code] = product.image_url;
        });

        return (results[0].products || []).map(function(product) {
            return Object.assign({}, product, {
                image_url: Object.prototype.hasOwnProperty.call(imageByCode, product.id)
                    ? imageByCode[product.id]
                    : product.image_url
            });
        });
    });
}

function loadBranchProductsAvailability() {
    return fetchBranchProductsAvailability().then(function(products) {
        branchProductsAvailability = products;
    }).catch(function(error) {
        console.error('Lỗi tải trạng thái món:', error);
    });
}

function loadBranchIngredients(){
  return branchRequest('/api/branch/ingredients/','GET').then(function(payload){
    branchIngredients=payload.ingredients;
  }).catch(function(error){
    toast('Không thể tải dữ liệu kho hàng.');
    console.error(error);
  });
}

function loadBranchHistory(){
  return branchRequest('/api/branch/order-history/','GET').then(function(payload){
    branchHistory=payload.history;
  }).catch(function(error){
    console.error('Lỗi tải lịch sử:', error);
  });
}

function loadPurchaseHistory(){
  return branchRequest('/api/branch/purchase-history/','GET').then(function(payload){
    branchPurchaseHistory=payload.history;
  }).catch(function(error){
    console.error('Lỗi tải lịch sử nhập hàng:', error);
  });
}

function loadBranchTables(){
  return branchRequest('/api/branch/tables/','GET').then(function(payload){
    branchTables=payload.tables;
  }).catch(function(error){ console.error(error); });
}

function loadDineInOrders(){
  return branchRequest('/api/branch/dine-in-orders/','GET').then(function(payload){
    branchDineInOrders=payload.orders;
  }).catch(function(error){ console.error(error); });
}

var branchShippers=[];
function branchStatusClass(status){
  return status==='pending'?'warn':(status==='cancelled'?'bad':(status==='completed'?'ok':'terra'));
}

function branchOrderMatches(order){
  var q=fold(S.bq.trim());
  if (!(S.bst==='all'||S.bst===order.status)) return false;
  if (!(S.bpay==='all'||S.bpay===order.payment_method_label)) return false;
  if (q && fold(order.code+' '+order.recipient_name+' '+order.items.map(function(item){return item.name}).join(' ')).indexOf(q) === -1) return false;

  if (!S.delFilterType || S.delFilterType === 'all') return true;
  
  var d = new Date(order.created_at);
  var dStr = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  var now = new Date();
  var localToday = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0');

  if (S.delFilterType === 'today') return dStr === localToday;
  if (S.delFilterType === 'day') return dStr === S.delDateFrom;
  if (S.delFilterType === 'range') return dStr >= S.delDateFrom && dStr <= S.delDateTo;
  if (S.delFilterType === 'month') {
      var mStr = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
      return mStr === S.delMonth;
  }
  if (S.delFilterType === 'year') return d.getFullYear().toString() === S.delYear;
  return true;
}

function branchOrderPage(){
  if(!canManageBranchOps())return branchAccessDenied('Hộp đơn hàng','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép xử lý hộp đơn hàng. Nhân viên giao hàng vui lòng mở mục Giao hàng.');
  if(branchOrdersError)return ph('Hộp đơn chi nhánh','Đơn hàng <span class="it">chưa tải được</span>')+
    '<div class="empty">'+esc(branchOrdersError)+'<br><br><button class="btn terra" data-act="brefresh">Thử tải lại</button></div>';
    
  if (S.bq === undefined) S.bq = '';
  if (S.delFilterType === undefined) S.delFilterType = 'all';
  var now = new Date();
  var localToday = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0');
  if (S.delDateFrom === undefined) S.delDateFrom = localToday;
  if (S.delDateTo === undefined) S.delDateTo = localToday;
  if (S.delMonth === undefined) S.delMonth = localToday.slice(0, 7);
  if (S.delYear === undefined) S.delYear = now.getFullYear().toString();

  var filtered=branchOrders.filter(branchOrderMatches);
  var statuses=[['all','Tất cả'],['pending','Chờ nhận'],['confirmed','Đã xác nhận'],['preparing','Đang chuẩn bị'],['ready','Sẵn sàng giao'],['delivering','Đang giao'],['completed','Hoàn thành']];
  var chips=statuses.map(function(entry){
    var count=entry[0]==='all'?branchOrders.length:branchOrders.filter(function(order){return order.status===entry[0]}).length;
    return '<button class="chip'+(S.bst===entry[0]?' on':'')+'" data-act="bst" data-s="'+entry[0]+'">'+entry[1]+'<span class="n">'+count+'</span></button>';
  }).join('');
  
  var selected=filtered.filter(function(order){return order.code===S.bsel})[0]||filtered[0]||null;
  var list=filtered.length?filtered.map(function(order){
    var selectedClass=selected&&selected.code===order.code?'sel':'';
    return '<tr data-act="bsel" data-no="'+esc(order.code)+'" class="'+selectedClass+'"><td class="nm mono">'+esc(order.code)+'</td><td class="mono">'+esc(new Date(order.created_at).toLocaleString('vi-VN'))+'</td><td>'+esc(order.recipient_name)+'<div class="sub">'+esc(order.payment_method_label)+'</div></td><td style="max-width:220px"><div class="sub" style="color:var(--ink-2)">'+esc(order.items.map(function(item){return item.name+' × '+item.quantity}).join(', '))+'</div></td><td class="tr mono nw">'+money(order.total)+'</td><td><span class="pill '+branchStatusClass(order.status)+'">'+esc(order.status_label)+'</span></td></tr>';
  }).join(''):'<tr><td colspan="6"><div class="empty">Không có đơn khớp bộ lọc.</div></td></tr>';
  
  var detail='<div class="empty">Chọn một đơn để xem chi tiết.</div>';
  if(selected){
    var branchPaused=branchData&&branchData.is_accepting_orders===false;
    var branchLoad=branchData?(Number(branchData.active_orders)||0):0;
    if(branchData&&selected.branch_id===branchData.id&&branchLoad>0)branchLoad-=1;
    var branchCapacity=branchData?(Number(branchData.max_capacity)||0):0;
    var branchOverloaded=branchData&&(branchCapacity<=0||branchLoad>=branchCapacity);
    var claimAllowed = selected.status === 'pending'
      && (!selected.branch_name || (branchData && selected.branch_name === branchData.name));
    var canClaim = claimAllowed && !branchPaused && !branchOverloaded;
    var claimBlockedReason='';
    if(claimAllowed&&branchPaused){
      claimBlockedReason='<div class="dim" style="font-size:13px;margin-top:8px;padding:6px 8px;background:#fff3cd;color:#856404;border-radius:4px">Chi nhánh đang tạm ngưng nhận đơn — hãy bật lại trạng thái nhận đơn trước khi xác nhận đơn này.</div>';
    }else if(claimAllowed&&branchOverloaded){
      claimBlockedReason='<div class="dim" style="font-size:13px;margin-top:8px;padding:6px 8px;background:#fdecea;color:#a94442;border-radius:4px">Chi nhánh đã đủ tải ('+branchLoad+'/'+branchCapacity+' đơn) — chưa thể nhận thêm đơn.</div>';
    }
    var nextStatus=selected.status==='confirmed'?'preparing':
      (selected.status==='preparing'?'ready':null);
    var deliveryLocked='';
    if(selected.status==='delivering'){
      deliveryLocked='<div class="ship-state is-active"><span class="ship-state-dot" aria-hidden="true"></span><div>'+
        '<b>Shipper đang giao đơn</b>'+
        '<div class="sub">'+(selected.shipper_name?'<b>'+esc(selected.shipper_name)+'</b>':'Shipper đã nhận đơn')+(selected.shipper_phone?' · <span class="mono">'+esc(selected.shipper_phone)+'</span>':'')+'</div>'+
        '<div class="sub">Shipper đã tự nhận đơn này. Chỉ shipper xác nhận hoàn tất trong mục Giao hàng.</div>'+
      '</div></div>';
    }else if(selected.status==='ready'){
      deliveryLocked='<div class="ship-state"><span class="ship-state-dot" aria-hidden="true"></span><div>'+
        '<b>Shipper đang nhận đơn</b>'+
        '<div class="sub">Đơn đang chờ shipper thuộc chi nhánh tự nhận trong mục Giao hàng. Nhân viên/quản trị chi nhánh không phân công shipper.</div>'+
      '</div></div>';
    }
    var actionHtml='';
    if(canClaim){
      actionHtml='<button class="btn terra blk" data-act="bclaim" data-no="'+esc(selected.code)+'">Xác nhận đơn hàng</button>';
    }else if(nextStatus){
      actionHtml='<button class="btn terra blk" data-act="bstatus" data-no="'+esc(selected.code)+'" data-status="'+nextStatus+'">'+(nextStatus==='preparing'?'In hóa đơn':'Đánh dấu sẵn sàng giao')+'</button>';
    }
    detail='<aside class="plate" style="position:sticky;top:96px"><div class="row"><b class="num" style="font-size:22px">'+esc(selected.code)+'</b><span class="pill '+branchStatusClass(selected.status)+'">'+esc(selected.status_label)+'</span></div>'+
      '<div class="mono dim" style="font-size:12px;margin:6px 0 14px">Đặt lúc '+esc(new Date(selected.created_at).toLocaleString('vi-VN'))+' · '+esc(selected.payment_method_label)+'</div>'+
      '<div class="cap">Khách hàng</div><div style="margin:4px 0 12px"><b>'+esc(selected.recipient_name)+'</b> · <span class="mono">'+esc(selected.recipient_phone)+'</span><div class="dim" style="font-size:13px">'+esc(selected.delivery_address)+'</div>'+
      (selected.note?'<div style="margin-top:6px;padding:6px 8px;background:var(--paper-2);font-size:13px">Ghi chú: '+esc(selected.note)+'</div>':'')+
      (selected.branch_name
        ?(selected.status==='pending'
          ?'<div class="dim" style="font-size:13px;margin-top:6px;padding:6px 8px;background:#fff3cd;color:#856404;border-radius:4px">Đơn được điều phối tới chi nhánh này — bấm <b>Xác nhận đơn hàng</b> để bắt đầu xử lý.</div>'
          :'<div class="dim" style="font-size:13px;margin-top:6px">Chi nhánh nhận: '+esc(selected.branch_name)+'</div>')
        :'<div class="dim" style="font-size:13px;margin-top:6px">Đơn đang ở hộp chung, chi nhánh nhận trước sẽ xử lý.</div>')+'</div>'+
      '<div class="cap">Món trong đơn</div>'+selected.items.map(function(item){return '<div class="il"><span>'+esc(item.name)+' <b class="mono">× '+item.quantity+'</b>'+(item.note?'<div class="sub">Ghi chú: '+esc(item.note)+'</div>':'')+'</span><span class="mono">'+money(item.line_total)+'</span></div>'}).join('')+
      '<div class="tot"><span class="dim">Tạm tính</span><span class="mono">'+money(selected.subtotal)+'</span></div><div class="tot"><span class="dim">Phí giao</span><span class="mono">'+money(selected.delivery_fee)+'</span></div><div class="tot big"><span class="cap">Tổng</span><span class="num" style="font-size:24px">'+money(selected.total)+'</span></div>'+
      deliveryLocked+claimBlockedReason+actionHtml+'</aside>';
  }

  var filterHtml = `
    <div class="row" style="margin-bottom:20px; gap:12px; flex-wrap:wrap; align-items:flex-end; background:var(--paper-2); padding:16px; border-radius:8px; border:1px solid var(--edge);">
      <div class="fld grow" style="max-width:240px; margin-bottom:0;">
        <label for="bq">Tìm kiếm</label>
        <input id="bq" class="in" type="text" placeholder="Mã đơn, khách, món..." value="${esc(S.bq)}" data-in="bq">
      </div>
      <div class="fld" style="margin-bottom:0;">
        <label>Bộ lọc thời gian</label>
        <select class="in" data-in="deltype">
          <option value="all" ${S.delFilterType==='all'?'selected':''}>Tất cả thời gian</option>
          <option value="today" ${S.delFilterType==='today'?'selected':''}>Hôm nay</option>
          <option value="day" ${S.delFilterType==='day'?'selected':''}>Theo ngày</option>
          <option value="range" ${S.delFilterType==='range'?'selected':''}>Khoảng thời gian</option>
          <option value="month" ${S.delFilterType==='month'?'selected':''}>Theo tháng</option>
          <option value="year" ${S.delFilterType==='year'?'selected':''}>Theo năm</option>
        </select>
      </div>
      ${S.delFilterType==='day'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn ngày</label>
        <input type="date" class="in" data-in="delday" value="${S.delDateFrom}">
      </div>`:''}
      ${S.delFilterType==='range'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Từ ngày</label>
        <input type="date" class="in" data-in="delfrom" value="${S.delDateFrom}">
      </div>
      <div class="fld" style="margin-bottom:0;">
        <label>Đến ngày</label>
        <input type="date" class="in" data-in="delto" value="${S.delDateTo}">
      </div>`:''}
      ${S.delFilterType==='month'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn tháng</label>
        <input type="month" class="in" data-in="delmonth" value="${S.delMonth}">
      </div>`:''}
      ${S.delFilterType==='year'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn năm</label>
        <input type="number" class="in" data-in="delyear" value="${S.delYear}" min="2000" max="2100">
      </div>`:''}
      <div style="flex:1; text-align:right; min-width:100px;">
        <button class="btn ghost" data-act="cleardel">Xóa lọc</button>
      </div>
    </div>
  `;

  return ph((branchData?esc(branchData.name)+' · ':'')+filtered.length+' đơn','Hộp <span class="it">đơn hàng</span>')+
    '<div class="row" style="margin-bottom:16px">'+chips+'</div>'+
    filterHtml +
    '<div class="split"><section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Mã đơn</th><th>Thời gian</th><th>Khách</th><th>Món</th><th class="tr">Tổng</th><th>Trạng thái</th></tr></thead><tbody>'+list+'</tbody></table></div></section>'+detail+'</div>';
}

function branchReloadAfterAction(){
  if(isDeliveryRole())return loadBranchOrders();
  return Promise.all([loadBranchOrders(), loadBranchIngredients(), loadBranchHistory(), loadBranchTables(), loadDineInOrders(), loadPurchaseHistory(), loadBranchProductsAvailability(), loadBranchFinanceReport({renderAfter:false})]);
}

function branchAction(url,data,successMessage){
  branchActionPending=true;
  branchActionVersion++;
  branchRequest(url,'POST',data).then(function(){
    toast(successMessage);
    return branchReloadAfterAction();
  }).then(function(){branchActionPending=false;render()}).catch(function(error){
    branchActionPending=false;
    toast(error.message||'Không thể cập nhật đơn hàng.');
    branchReloadAfterAction().then(function(){render()});
  });
}

function pollBranchOrders(){
  if(!branchUIReady||document.hidden||branchPollInProgress||branchActionPending||branchAcceptPending)return;
  branchPollInProgress=true;
  var actionVersion=branchActionVersion;
  if(isDeliveryRole()){
    var previousOrders=JSON.stringify([branchData,branchOrders,branchShippers,branchOrdersError]);
    branchRequest('/api/branch/orders/','GET').then(function(payload){
      if(actionVersion!==branchActionVersion)return;
      branchData=payload.branch;
      branchOrders=payload.orders;
      branchShippers=payload.shippers;
      branchOrdersError='';
      branchPollErrorNotified=false;
      if(previousOrders!==JSON.stringify([branchData,branchOrders,branchShippers,branchOrdersError])&&['b-ship','b-dash'].indexOf(S.key)>-1){
        render();
      }
    }).catch(function(error){
      if(!branchPollErrorNotified){
        toast('Không thể tự cập nhật dữ liệu: '+(error.message||'Lỗi kết nối.'));
        branchPollErrorNotified=true;
        console.error('Lỗi tự cập nhật chi nhánh.',error);
      }
    }).then(function(){branchPollInProgress=false});
    return;
  }
  var previousOrders=JSON.stringify([branchData,branchOrders,branchShippers,branchOrdersError]);
  var previousIngredients=JSON.stringify(branchIngredients);
  var previousDineIn=JSON.stringify(branchDineInOrders);
  var previousAvailability=JSON.stringify(branchProductsAvailability);
  var previousFinance=branchFinanceComparable(branchFinanceReport);
  var financeRangeRequested=branchFinanceRange();
  var pollFinance=S.key==='b-dash'&&!branchFinanceLoading&&(Date.now()-branchFinanceLastPollAt>=15000);
  if(pollFinance)branchFinanceLastPollAt=Date.now();
  var pollRequests=[
    branchRequest('/api/branch/orders/','GET'),
    branchRequest('/api/branch/ingredients/','GET'),
    branchRequest('/api/branch/dine-in-orders/','GET'),
    fetchBranchProductsAvailability()
  ];
  if(pollFinance){
    pollRequests.push(branchRequest('/api/branch/finance-report/?range='+encodeURIComponent(financeRangeRequested),'GET').catch(function(){return null;}));
  }
  
  Promise.all(pollRequests).then(function(results){
    if(actionVersion!==branchActionVersion)return;
    
    var payloadOrders = results[0];
    branchData=payloadOrders.branch;
    branchOrders=payloadOrders.orders;
    branchShippers=payloadOrders.shippers;
    branchOrdersError='';
    branchPollErrorNotified=false;
    
    var payloadIngredients = results[1];
    branchIngredients = payloadIngredients.ingredients;

    var payloadDineIn = results[2];
    branchDineInOrders = payloadDineIn.orders;

    branchProductsAvailability = results[3];
    
    var currentOrders=JSON.stringify([branchData,branchOrders,branchShippers,branchOrdersError]);
    var currentIngredients=JSON.stringify(branchIngredients);
    var currentDineIn=JSON.stringify(branchDineInOrders);
    var currentAvailability=JSON.stringify(branchProductsAvailability);
    
    var needRender = false;
    
    if(previousOrders!==currentOrders && ['b-dash','b-orders','b-ship','b-history'].indexOf(S.key)>-1){
        needRender = true;
    }
    // Bỏ qua việc auto-render bảng kho nếu đang có thay đổi chưa lưu
    if(previousIngredients!==currentIngredients && ['b-dash','b-inv'].indexOf(S.key)>-1){
        if(S.key === 'b-inv' && Object.keys(S.invPending).length > 0) {
            // Có thay đổi chưa lưu, không tự động render lại
        } else {
            needRender = true;
        }
    }
    if(previousDineIn!==currentDineIn && ['b-dine-in','b-dash','b-tables','b-orders','b-ship','b-menu','b-inv','b-history','b-purchase-history'].indexOf(S.key)>-1){
        needRender = true;
    }
    if(previousAvailability!==currentAvailability && ['b-menu'].indexOf(S.key)>-1){
        needRender = true;
    }
    if(pollFinance && results[4] && !branchFinanceLoading && financeRangeRequested===branchFinanceRange()){
        var incomingFinance=branchFinanceComparable(results[4]);
        if(incomingFinance!==previousFinance){
            branchFinanceReport=results[4];
            branchFinanceError='';
            if(S.key==='b-dash') needRender=true;
        }
    }
    
    if(needRender) render();
  }).catch(function(error){
    if(!branchPollErrorNotified){
      toast('Không thể tự cập nhật dữ liệu: '+(error.message||'Lỗi kết nối.'));
      branchPollErrorNotified=true;
      console.error('Lỗi tự cập nhật chi nhánh.',error);
    }
  }).then(function(){branchPollInProgress=false});
}

setInterval(pollBranchOrders,5000);

document.addEventListener('visibilitychange',function(){
  if(!document.hidden)pollBranchOrders();
});

function sideBranch(){
  var isDelivery=app.getAttribute('data-user-role')==='delivery',
      accepting=branchData&&typeof branchData.is_accepting_orders==='boolean'?branchData.is_accepting_orders:null,
      canToggle=app.getAttribute('data-branch-can-toggle')==='true',
      nw=branchOrders.filter(function(order){return order.status==='pending'||order.status==='confirmed'}).length,
      rd=branchOrders.filter(function(order){return order.status==='ready'}).length,
      dl=branchOrders.filter(function(order){return order.status==='delivering'}).length,
      nd=branchDineInOrders.filter(function(o){return o.status==='pending'}).length;
  var branchLabel=app.getAttribute('data-branch-name');
  var stateLabel=accepting===null?'Chưa tải được trạng thái':accepting?'Đang nhận đơn':'Tạm ngưng nhận đơn';
  var toggle=accepting===null
    ?'<button class="sw" disabled aria-label="Trạng thái nhận đơn chưa tải được"></button>'
    :(canToggle?'<button class="sw'+(accepting?' on':'')+'" data-act="accept" aria-label="Nhận đơn" aria-pressed="'+accepting+'"'+(branchAcceptPending?' disabled':'')+'></button>':'');
  var activeSideKey=['b-hr','b-members','b-payroll'].indexOf(S.key)>-1?'b-hr':S.key;
  return '<aside class="side"><div class="sh"><div class="cap">Bảng điều khiển chi nhánh</div>'+(branchLabel?'<div class="branch-name">MIÊU QUÁN '+esc(branchLabel.toLocaleUpperCase('vi-VN'))+'</div>':'<select id="brsel" data-in="brsel" aria-label="Chọn chi nhánh">'+branchOpt(S.br)+'</select>')+'</div>'+
  sideNav(isDelivery?[ ['b-ship','Giao hàng','truck',(dl+rd)||''] ]:[
    ['b-dash','Tổng quan','grid'],
    ['b-orders','Đơn giao hàng','box',nw||''],
    ['b-dine-in','Đơn tại bàn','list',nd||''],
    ['b-history','Lịch sử đơn','list'],
    ['b-tables','Quản lý bàn','store'],
    ['b-menu','Thực đơn','dish'],
    ['b-inv','Kho hàng','truck'],
    ['b-purchase-history','Lịch sử nhập hàng','box'],
    (app.getAttribute('data-user-role')==='branch_admin'?['b-hr','Nhân sự & lương','user','']:null),
    ['b-ship','Giao hàng','truck',rd||'']
  ].filter(Boolean),activeSideKey)+'<div class="tog">'+(isDelivery?'<span class="branch-status is-accepting"><i class="branch-status-dot" aria-hidden="true"></i>Shipper · tự nhận đơn</span>':(toggle+(canToggle?'<span>'+stateLabel+'</span>':accepting===null?'<span>'+stateLabel+'</span>':'<span class="branch-status '+(accepting?'is-accepting':'is-paused')+'"><i class="branch-status-dot" aria-hidden="true"></i>'+stateLabel+'</span>')))+'</div>'+
    '<a class="side-logout" href="/logout/">Đăng xuất / Đổi tài khoản</a></aside>';
}

ACT.accept=function(){
  if(!isBranchAdminRole()){toast('Chỉ quản trị chi nhánh mới được bật/tắt nhận đơn.');return}
  if(app.getAttribute('data-branch-can-toggle')!=='true'||branchAcceptPending||!branchData||typeof branchData.is_accepting_orders!=='boolean')return;
  var nextStatus=!branchData.is_accepting_orders;
  branchAcceptPending=true;
  branchActionVersion++;
  render();
  branchRequest('/api/branch/accepting-orders/','PATCH',{is_accepting_orders:nextStatus}).then(function(payload){
    if(!payload||payload.success!==true||typeof payload.is_accepting_orders!=='boolean')throw new Error('Máy chủ không xác nhận trạng thái nhận đơn.');
    branchData.is_accepting_orders=payload.is_accepting_orders;
    toast(payload.is_accepting_orders?'Chi nhánh đã mở nhận đơn.':'Chi nhánh đã tạm ngưng nhận đơn.');
  }).catch(function(error){
    toast(error.message||'Không thể cập nhật trạng thái nhận đơn.');
  }).then(function(){
    branchAcceptPending=false;
    render();
  });
};

/* ================= BRANCH FINANCE REPORT ================= */
function branchFinanceRange(){
  var current=S.finRange;
  for(var i=0;i<BRANCH_FINANCE_RANGES.length;i++){
    if(BRANCH_FINANCE_RANGES[i][0]===current)return current;
  }
  return '7d';
}
function branchFinanceComparable(report){
  if(!report)return '';
  try{
    var copy={};
    for(var key in report){
      if(Object.prototype.hasOwnProperty.call(report,key)&&key!=='updated_at')copy[key]=report[key];
    }
    return JSON.stringify(copy);
  }catch(error){return '';}
}
function loadBranchFinanceReport(options){
  options=options||{};
  if(!canManageBranchOps()){branchFinanceLoading=false;return Promise.resolve(null);}
  var range=branchFinanceRange();
  var seq=++branchFinanceRequestSeq;
  branchFinanceLoading=true;
  if(options.renderNow)render();
  return branchRequest('/api/branch/finance-report/?range='+encodeURIComponent(range),'GET').then(function(payload){
    if(seq!==branchFinanceRequestSeq)return null;
    if(range!==branchFinanceRange())return null;
    branchFinanceReport=payload||null;
    branchFinanceError='';
    return payload;
  }).catch(function(error){
    if(seq!==branchFinanceRequestSeq)return null;
    branchFinanceError=(error&&error.message)||'Không thể tải báo cáo thu chi.';
    return null;
  }).then(function(payload){
    if(seq!==branchFinanceRequestSeq)return payload;
    branchFinanceLoading=false;
    if(options.toastOnError&&branchFinanceError)toast(branchFinanceError);
    if(options.renderAfter!==false)render();
    return payload;
  });
}
ACT.finrange=function(d){
  if(!canManageBranchOps())return;
  var range=(d&&d.r)||'';
  var valid=false;
  for(var i=0;i<BRANCH_FINANCE_RANGES.length;i++){
    if(BRANCH_FINANCE_RANGES[i][0]===range)valid=true;
  }
  if(!valid||range===branchFinanceRange())return;
  S.finRange=range;
  branchFinanceRequestSeq++;
  branchFinanceReport=null;
  branchFinanceError='';
  branchFinanceLoading=true;
  render();
  loadBranchFinanceReport({renderAfter:true});
};
ACT.finrefresh=function(){
  if(branchFinanceLoading)return;
  loadBranchFinanceReport({renderNow:true,renderAfter:true,toastOnError:true});
};

function finNumber(value){
  var number=Number(value);
  return isFinite(number)?number:0;
}
function finTrim(value){
  return String(value).replace(/,0+$/,'');
}
function finCompactMoney(value){
  var number=finNumber(value),abs=Math.abs(number),sign=number<0?'−':'';
  if(abs>=1000000000)return sign+finTrim(dec(abs/1000000000,2))+' tỷ';
  if(abs>=1000000)return sign+finTrim(dec(abs/1000000,1))+' tr';
  if(abs>=1000)return sign+Math.round(abs/1000)+' k';
  return sign+money(abs);
}
function finAxisMoney(value){
  var number=finNumber(value),abs=Math.abs(number),sign=number<0?'−':'';
  if(abs===0)return '0';
  if(abs>=1000000000)return sign+finTrim(dec(abs/1000000000,1))+' tỷ';
  if(abs>=1000000)return sign+finTrim(dec(abs/1000000,1))+' tr';
  if(abs>=1000)return sign+Math.round(abs/1000)+' k';
  return sign+money(abs);
}
function finNiceMax(value){
  if(!(value>0))return 1;
  var exp=Math.pow(10,Math.floor(Math.log(value)/Math.LN10));
  var frac=value/exp;
  var nice=frac<=1?1:(frac<=2?2:(frac<=2.5?2.5:(frac<=5?5:10)));
  return nice*exp;
}
function finToneVar(tone){
  var map={terra:'var(--terra)',ink:'var(--ink)',ok:'var(--ok)',gold:'var(--gold)',warn:'var(--warn)',bad:'var(--bad)'};
  return map[tone]||'var(--ink-3)';
}
function finSummaryValue(report,key){
  return report&&report.summary?finNumber(report.summary[key]):0;
}
function finEmptyChartHtml(title,message){
  return '<div class="fin-empty-chart">'+
    '<svg class="fin-empty-art" viewBox="0 0 120 72" aria-hidden="true" focusable="false">'+
      '<line x1="8" y1="62" x2="112" y2="62" stroke="var(--edge)" stroke-width="1.5" stroke-dasharray="3 3"/>'+
      '<rect x="18" y="38" width="13" height="24" fill="var(--paper-3)" stroke="var(--edge-soft)"/>'+
      '<rect x="39" y="28" width="13" height="34" fill="var(--paper-3)" stroke="var(--edge-soft)"/>'+
      '<rect x="60" y="44" width="13" height="18" fill="var(--paper-3)" stroke="var(--edge-soft)"/>'+
      '<rect x="81" y="20" width="13" height="42" fill="var(--paper-3)" stroke="var(--edge-soft)"/>'+
      '<polyline points="18,34 39,22 60,36 81,14 103,24" fill="none" stroke="var(--terra)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="4 4"/>'+
    '</svg>'+
    '<strong>'+esc(title)+'</strong><span>'+esc(message)+'</span>'+
  '</div>';
}
function finTrendChart(report){
  var series=(report&&report.series)||[];
  var canPayroll=!!(report&&report.can_view_payroll);
  if(!series.length)return finEmptyChartHtml('Chưa có dữ liệu biểu đồ','Chọn kỳ báo cáo khác hoặc thử làm mới.');
  var maxVal=0;
  series.forEach(function(row){
    maxVal=Math.max(maxVal,finNumber(row.revenue),finNumber(row.total_cost));
  });
  if(maxVal<=0)return finEmptyChartHtml('Chưa phát sinh thu chi','Các đơn đã thu và phiếu nhập hàng trong kỳ sẽ xuất hiện tại đây.');
  var W=760,H=300,L=58,R=18,T=22,B=40,plotW=W-L-R,plotH=H-T-B,intervals=5;
  var max=finNiceMax(maxVal),n=series.length,slotW=plotW/n;
  var centerX=function(i){return L+slotW*(i+0.5);};
  var grid='',yLabels='',bars='',xLabels='';
  for(var t=0;t<=intervals;t++){
    var y=T+plotH-(t/intervals)*plotH;
    grid+='<line x1="'+L+'" y1="'+y.toFixed(1)+'" x2="'+(W-R)+'" y2="'+y.toFixed(1)+'" class="fin-grid-line'+(t===0?' fin-base-line':'')+'"/>';
    yLabels+='<text x="'+(L-10)+'" y="'+(y+3.5).toFixed(1)+'" text-anchor="end" class="fin-axis-label">'+esc(finAxisMoney(max*t/intervals))+'</text>';
  }
  var barW=Math.max(2,Math.min(22,(slotW-6)/2));
  var gap=Math.max(2,Math.min(4,slotW*0.1));
  var every=n<=8?1:Math.ceil(n/6);
  series.forEach(function(row,i){
    var cx=centerX(i),revenue=finNumber(row.revenue),cost=finNumber(row.total_cost);
    var revH=(Math.min(revenue,max)/max)*plotH,costH=(Math.min(cost,max)/max)*plotH;
    var xRev=cx-(barW*2+gap)/2,xCost=xRev+barW+gap;
    var tip=(row.label||row.date||'')+' · Thu '+money(revenue)+' · '+(canPayroll?'Chi ':'Nhập hàng ')+money(cost)+' · '+finNumber(row.orders)+' đơn';
    if(canPayroll)tip+=' · LN '+money(finNumber(row.profit));
    bars+='<g class="fin-slot"><title>'+esc(tip)+'</title>';
    if(revenue>0)bars+='<rect x="'+xRev.toFixed(1)+'" y="'+(T+plotH-revH).toFixed(1)+'" width="'+barW.toFixed(1)+'" height="'+Math.max(1,revH).toFixed(1)+'" rx="1.5" class="fin-bar-rev"/>';
    if(cost>0)bars+='<rect x="'+xCost.toFixed(1)+'" y="'+(T+plotH-costH).toFixed(1)+'" width="'+barW.toFixed(1)+'" height="'+Math.max(1,costH).toFixed(1)+'" rx="1.5" class="fin-bar-cost"/>';
    bars+='<rect x="'+(L+slotW*i).toFixed(1)+'" y="'+T+'" width="'+slotW.toFixed(1)+'" height="'+plotH+'" fill="transparent" pointer-events="all"/></g>';
    if(i%every===0||i===n-1){
      xLabels+='<text x="'+cx.toFixed(1)+'" y="'+(H-14)+'" text-anchor="middle" class="fin-axis-label">'+esc(row.label||'')+'</text>';
    }
  });
  var costLabel=canPayroll?'tổng chi phí':'chi nhập hàng';
  var aria='Biểu đồ cột so sánh doanh thu và '+costLabel+' theo ngày trong kỳ '+esc((report&&report.range_label)||'');
  return '<svg class="fin-chart" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+aria+'" preserveAspectRatio="xMidYMid meet">'+
    '<desc>'+esc('Tổng doanh thu '+money(finSummaryValue(report,'revenue'))+' và '+costLabel+' '+money(finSummaryValue(report,'total_cost'))+' trong '+((report&&report.range_label)||'kỳ báo cáo'))+'</desc>'+
    grid+yLabels+bars+xLabels+
  '</svg>';
}
function finPaymentCardBody(report){
  var methods=(report&&report.payment_methods)||[];
  var summary=(report&&report.summary)||{};
  if(!methods.length){
    return '<div class="fin-donut-wrap fin-donut-empty">'+
      '<div class="fin-donut-box"><svg class="fin-donut" viewBox="0 0 220 220" role="img" aria-label="Chưa có doanh thu theo phương thức thanh toán">'+
        '<circle cx="110" cy="110" r="76" fill="none" stroke="var(--paper-3)" stroke-width="24" opacity=".72"/>'+
        '<text x="110" y="101" text-anchor="middle" class="fin-donut-label">TỔNG THU</text>'+
        '<text x="110" y="127" text-anchor="middle" class="fin-donut-val">0đ</text>'+
        '<text x="110" y="145" text-anchor="middle" class="fin-donut-sub">Chưa phát sinh</text>'+
      '</svg></div>'+
      '<div class="fin-legend-empty">Chưa có khoản thu nào trong kỳ. Doanh thu sẽ được phân bổ theo COD, QR và tiền mặt tại bàn.</div>'+
    '</div>';
  }
  var total=0;
  methods.forEach(function(method){total+=finNumber(method.amount);});
  var offset=0,segs='';
  methods.forEach(function(method){
    var share=total>0?finNumber(method.amount)/total*100:0;
    var dash=Math.max(0.4,share-0.8);
    segs+='<circle cx="110" cy="110" r="76" fill="none" stroke="'+finToneVar(method.tone)+'" stroke-width="24" pathLength="100" stroke-dasharray="'+dash.toFixed(2)+' '+(100-dash).toFixed(2)+'" stroke-dashoffset="'+(-offset).toFixed(2)+'" transform="rotate(-90 110 110)" class="fin-donut-seg"><title>'+esc((method.name||'')+': '+money(finNumber(method.amount))+' ('+dec(finNumber(method.share),1)+'%)')+'</title></circle>';
    offset+=share;
  });
  var legend=methods.map(function(method){
    return '<li>'+
      '<span class="fin-swatch tone-'+esc(method.tone||'ink')+'"></span>'+
      '<span class="fin-legend-name" title="'+esc(method.name||'')+'">'+esc(method.name||'')+'</span>'+
      '<span class="fin-legend-amt">'+money(finNumber(method.amount))+'</span>'+
      '<span class="fin-legend-meta"><span>'+finNumber(method.count)+' giao dịch</span><span>'+dec(finNumber(method.share),1)+'%</span></span>'+
    '</li>';
  }).join('');
  return '<div class="fin-donut-wrap">'+
    '<div class="fin-donut-box"><svg class="fin-donut" viewBox="0 0 220 220" role="img" aria-label="Cơ cấu doanh thu theo phương thức thanh toán">'+
      '<title>'+esc('Tổng thu '+money(total)+' · '+finNumber(summary.completed_orders)+' đơn')+'</title>'+
      '<circle cx="110" cy="110" r="76" fill="none" stroke="var(--paper-3)" stroke-width="24" opacity=".72"/>'+
      segs+
      '<text x="110" y="101" text-anchor="middle" class="fin-donut-label">TỔNG THU</text>'+
      '<text x="110" y="127" text-anchor="middle" class="fin-donut-val">'+esc(finCompactMoney(total))+'</text>'+
      '<text x="110" y="145" text-anchor="middle" class="fin-donut-sub">'+finNumber(summary.completed_orders)+' đơn hoàn tất</text>'+
    '</svg></div>'+
    '<ul class="fin-legend">'+legend+'</ul>'+
  '</div>';
}
function finTopCardBody(report){
  var items=(report&&report.top_items)||[];
  if(!items.length)return finEmptyChartHtml('Chưa có món bán ra','Các món trong đơn đã thu sẽ được xếp hạng tại đây.');
  var maxQty=0;
  items.forEach(function(item){maxQty=Math.max(maxQty,finNumber(item.quantity));});
  if(maxQty<=0)maxQty=1;
  return '<div class="fin-top-list">'+items.map(function(item,index){
    var qty=finNumber(item.quantity);
    var pct=Math.max(4,Math.round(qty/maxQty*100));
    var rank=(index+1)<10?'0'+(index+1):String(index+1);
    return '<div class="fin-top-item">'+
      '<div class="fin-top-head"><span class="fin-rank">'+rank+'</span><span class="fin-top-name" title="'+esc(item.name||'')+'">'+esc(item.name||'')+'</span><span class="fin-top-qty">×'+qty+'</span></div>'+
      '<div class="fin-top-bar" aria-hidden="true"><i style="width:'+pct+'%"></i></div>'+
      '<div class="fin-top-foot"><span>'+money(finNumber(item.revenue))+'</span><span>'+dec(finNumber(item.quantity_share),1)+'% sản lượng</span></div>'+
    '</div>';
  }).join('')+'</div>';
}
function finLedgerCardBody(report){
  var rows=(report&&report.recent_transactions)||[];
  if(!rows.length)return finEmptyChartHtml('Chưa có giao dịch','Đơn đã thu và phiếu nhập hàng trong kỳ sẽ xuất hiện tại đây.');
  return '<div class="fin-ledger">'+rows.map(function(tx){
    var income=tx.type==='income';
    var subtitle=tx.subtitle||'';
    return '<div class="fin-ledger-row">'+
      '<span class="fin-ledger-mark '+(income?'in':'out')+'" aria-hidden="true">'+(income?'+':'−')+'</span>'+
      '<div class="fin-ledger-main">'+
        '<div class="fin-ledger-title" title="'+esc(tx.title||'')+'">'+esc(tx.title||'')+'</div>'+
        (subtitle?'<div class="fin-ledger-sub" title="'+esc(subtitle)+'">'+esc(subtitle)+'</div>':'')+
      '</div>'+
      '<div class="fin-ledger-side">'+
        '<b class="fin-ledger-amount '+(income?'in':'out')+'">'+(income?'+':'−')+money(finNumber(tx.amount))+'</b>'+
        '<span class="fin-ledger-time">'+esc(tx.at||'')+'</span>'+
      '</div>'+
    '</div>';
  }).join('')+'</div>';
}
function finKpiCard(opts){
  return '<article class="fin-kpi tone-'+opts.tone+(opts.negative?' is-negative':'')+'">'+
    '<div class="fin-kpi-top"><span class="fin-kpi-ico">'+ic(opts.icon)+'</span><span class="fin-kpi-index">'+opts.index+'</span></div>'+
    '<div class="fin-kpi-label">'+esc(opts.label)+'</div>'+
    '<div class="fin-kpi-value num">'+opts.value+'</div>'+
    '<div class="fin-kpi-sub">'+opts.sub+'</div>'+
    (opts.extra||'')+
    (opts.foot?'<div class="fin-kpi-foot">'+opts.foot+'</div>':'')+
  '</article>';
}
function finKpisHtml(report){
  var s=(report&&report.summary)||{};
  var canPayroll=!!(report&&report.can_view_payroll);
  var revenue=finNumber(s.revenue),completed=finNumber(s.completed_orders);
  var cards='';
  cards+=finKpiCard({
    tone:'terra',icon:'cash',index:'01',label:'Doanh thu',
    value:money(revenue),
    sub:'Online '+money(finNumber(s.online_revenue))+' · Tại bàn '+money(finNumber(s.dine_in_revenue)),
    foot:'TB '+money(finNumber(s.revenue_per_day))+'/ngày · '+money(finNumber(s.avg_order_value))+'/đơn'
  });
  if(canPayroll){
    var totalCost=finNumber(s.total_cost),purchase=finNumber(s.purchase_cost),salary=finNumber(s.salary_cost);
    var purchasePct=totalCost>0?Math.max(0,Math.min(100,purchase/totalCost*100)):0;
    var payrollPct=totalCost>0?100-purchasePct:0;
    var costBar='<div class="fin-costbar" aria-hidden="true"><i class="purchase" style="width:'+purchasePct.toFixed(1)+'%"></i><i class="payroll" style="width:'+payrollPct.toFixed(1)+'%"></i></div>'+
      '<div class="fin-costkeys"><span><i class="k purchase"></i>Nhập hàng '+money(purchase)+'</span><span><i class="k payroll"></i>Lương '+money(salary)+'</span></div>';
    cards+=finKpiCard({
      tone:'ink',icon:'box',index:'02',label:'Tổng chi',
      value:money(totalCost),
      sub:'Nhập hàng + lương phân bổ',
      extra:costBar
    });
    var profit=finNumber(s.profit);
    cards+=finKpiCard({
      tone:profit>=0?'ok':'bad',icon:'chart',index:'03',label:'Lợi nhuận',
      value:(profit<0?'−':'')+money(Math.abs(profit)),
      sub:revenue>0?('Biên lợi nhuận '+dec(finNumber(s.profit_margin),1)+'%'):'Chưa có doanh thu trong kỳ',
      foot:'Doanh thu − tổng chi phí',
      negative:profit<0
    });
    cards+=finKpiCard({
      tone:'gold',icon:'check-circle',index:'04',label:'Đơn hoàn tất',
      value:String(completed),
      sub:'Online '+finNumber(s.online_orders)+' · Tại bàn '+finNumber(s.dine_in_orders),
      foot:finNumber(s.purchase_count)+' phiếu nhập hàng trong kỳ'
    });
  }else{
    cards+=finKpiCard({
      tone:'ink',icon:'box',index:'02',label:'Chi nhập hàng',
      value:money(finNumber(s.purchase_cost)),
      sub:finNumber(s.purchase_count)+' phiếu nhập kho trong kỳ',
      foot:'Lương & lợi nhuận do quản trị chi nhánh xem'
    });
    cards+=finKpiCard({
      tone:'gold',icon:'check-circle',index:'03',label:'Đơn hoàn tất',
      value:String(completed),
      sub:'Online '+finNumber(s.online_orders)+' · Tại bàn '+finNumber(s.dine_in_orders),
      foot:'Đơn đã thu tiền trong kỳ'
    });
    cards+=finKpiCard({
      tone:'terra',icon:'dish',index:'04',label:'Giá trị TB/đơn',
      value:money(finNumber(s.avg_order_value)),
      sub:'Doanh thu / số đơn hoàn tất',
      foot:'Kỳ báo cáo '+finNumber(report&&report.days)+' ngày'
    });
  }
  return '<div class="fin-kpis">'+cards+'</div>';
}
function finReportHeadHtml(){
  var current=branchFinanceRange();
  var seg=BRANCH_FINANCE_RANGES.map(function(range){
    var active=range[0]===current;
    return '<button type="button" class="'+(active?'on':'')+'" data-act="finrange" data-r="'+range[0]+'" aria-pressed="'+(active?'true':'false')+'">'+esc(range[1])+'</button>';
  }).join('');
  return '<div class="fin-head">'+
    '<div class="fin-head-copy">'+
      '<div class="fin-kicker"><span class="fin-kicker-line" aria-hidden="true"></span>Báo cáo tài chính chi nhánh</div>'+
      '<h2 class="fin-title" id="fin-title">Thu chi <span class="it">& doanh thu</span></h2>'+
      '<p class="fin-sub">Doanh thu đã thu, chi phí vận hành và hiệu quả kinh doanh của chi nhánh theo từng ngày.</p>'+
    '</div>'+
    '<div class="fin-controls">'+
      '<div class="seg fin-range" role="group" aria-label="Kỳ báo cáo thu chi">'+seg+'</div>'+
      '<button type="button" class="btn ghost sm fin-refresh" data-act="finrefresh"'+(branchFinanceLoading?' disabled':'')+'>'+(branchFinanceLoading?'Đang tải…':'Làm mới')+'</button>'+
    '</div>'+
  '</div>';
}
function finMetaHtml(report){
  return '<div class="fin-meta">'+
    '<span class="fin-meta-dot" aria-hidden="true"></span>'+
    '<span><b>'+esc(report.range_label||'')+'</b></span>'+
    '<span class="fin-meta-sep">/</span>'+
    '<span>'+esc(report.date_from_display||'')+' – '+esc(report.date_to_display||'')+'</span>'+
    '<span class="fin-meta-sep">/</span>'+
    '<span>'+finNumber(report.days)+' ngày</span>'+
    '<span class="fin-live">'+(branchFinanceLoading?'<i class="fin-spin" aria-hidden="true"></i>Đang cập nhật…':'Cập nhật '+esc(report.updated_at||''))+'</span>'+
  '</div>';
}
function finRoleNoteHtml(){
  return '<div class="fin-role-note">'+ic('lock')+'<span>Bạn đang xem với quyền nhân viên chi nhánh: chi phí lương và lợi nhuận chỉ hiển thị cho quản trị chi nhánh.</span></div>';
}
function finSkeletonHtml(){
  var cards='';
  for(var i=0;i<4;i++)cards+='<div class="fin-sk-card"></div>';
  return '<div class="fin-meta"><span class="fin-meta-dot" aria-hidden="true"></span><span>Đang tổng hợp số liệu thu chi…</span></div>'+
    '<div class="fin-skeleton" aria-hidden="true">'+cards+
      '<div class="fin-sk-card wide"></div><div class="fin-sk-card side"></div>'+
      '<div class="fin-sk-card wide"></div><div class="fin-sk-card side"></div>'+
    '</div>';
}
function finErrorHtml(message){
  return '<div class="fin-error" role="alert">'+
    '<div class="fin-error-copy">'+
      '<span class="fin-error-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 3 2.8 19.5h18.4L12 3Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M12 9v5M12 16.8v.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></span>'+
      '<div><b>Không tải được báo cáo thu chi</b><span>'+esc(message||'Vui lòng thử lại sau ít phút.')+'</span></div>'+
    '</div>'+
    '<button type="button" class="btn sm" data-act="finrefresh">Thử lại</button>'+
  '</div>';
}
function branchFinanceSectionHtml(){
  var report=branchFinanceReport,error=branchFinanceError,loading=branchFinanceLoading;
  var html='<section class="fin-report" aria-labelledby="fin-title">'+finReportHeadHtml();
  if(!report){
    html+=loading?finSkeletonHtml():finErrorHtml(error);
    return html+'</section>';
  }
  html+=finMetaHtml(report);
  if(error)html+='<div class="fin-inline-error" role="status"><span><b>Chưa cập nhật được số liệu mới:</b> '+esc(error)+'</span><button type="button" class="btn ghost sm" data-act="finrefresh">Thử lại</button></div>';
  if(!report.can_view_payroll)html+=finRoleNoteHtml();
  html+=finKpisHtml(report);
  var canPayroll=!!report.can_view_payroll;
  var costLegend=canPayroll?'Chi phí':'Chi nhập hàng';
  var topCount=(report.top_items||[]).length;
  var ledgerCount=(report.recent_transactions||[]).length;
  html+='<div class="fin-grid">'+
    '<section class="fin-card fin-span-8">'+
      '<div class="fin-card-head">'+
        '<div><div class="fin-card-eyebrow">Dòng tiền theo ngày</div><h3 class="fin-card-title">Xu hướng thu – chi</h3><p class="fin-card-note">So sánh doanh thu đã thu với '+costLegend.toLowerCase()+' trong '+finNumber(report.days)+' ngày</p></div>'+
        '<div class="fin-legend-chips"><span class="fin-legend-chip"><i class="fin-dot tone-terra"></i>Doanh thu '+money(finSummaryValue(report,'revenue'))+'</span><span class="fin-legend-chip"><i class="fin-dot tone-cost"></i>'+esc(costLegend)+' '+money(finSummaryValue(report,'total_cost'))+'</span></div>'+
      '</div>'+
      '<div class="fin-chart-wrap">'+finTrendChart(report)+'</div>'+
    '</section>'+
    '<section class="fin-card fin-span-4">'+
      '<div class="fin-card-head"><div><div class="fin-card-eyebrow">Cơ cấu doanh thu</div><h3 class="fin-card-title">Phương thức thanh toán</h3><p class="fin-card-note">Tỷ trọng các nguồn thu đã ghi nhận</p></div></div>'+
      finPaymentCardBody(report)+
    '</section>'+
    '<section class="fin-card fin-span-5 fin-top-card">'+
      '<div class="fin-card-head"><div><div class="fin-card-eyebrow">Sản phẩm</div><h3 class="fin-card-title">Món bán chạy</h3><p class="fin-card-note">Xếp hạng theo số lượng trong đơn hoàn tất</p></div><span class="cap fin-card-corner">Top '+topCount+'</span></div>'+
      finTopCardBody(report)+
    '</section>'+
    '<section class="fin-card fin-span-7">'+
      '<div class="fin-card-head"><div><div class="fin-card-eyebrow">Sổ giao dịch</div><h3 class="fin-card-title">Thu chi gần đây</h3><p class="fin-card-note">Đơn đã thu và phiếu nhập hàng mới nhất trong kỳ</p></div><span class="cap fin-card-corner">'+ledgerCount+' bản ghi</span></div>'+
      finLedgerCardBody(report)+
    '</section>'+
  '</div>'+
  '<div class="fin-footnotes">'+
    '<span>• Doanh thu ghi nhận khi đơn giao hoàn tất đã thu tiền hoặc đơn tại bàn hoàn tất &amp; đã thanh toán.</span>'+
    (canPayroll
      ?'<span>• Tổng chi = nhập hàng thực tế + lương phân bổ (lương tháng hiện hành của nhân sự đang hoạt động × số ngày / 30); lợi nhuận = doanh thu − tổng chi.</span>'
      :'<span>• Chi nhập hàng lấy từ phiếu nhập kho thực tế; chi phí lương và lợi nhuận chỉ hiển thị với quản trị chi nhánh.</span>')+
  '</div>';
  return html+'</section>';
}

/* ================= BRANCH DASHBOARD ================= */
V['b-dash']={dj:['/api/branch/orders/','branch/dashboard.html','GET /api/branch/orders/'],html:function(){
  if(isDeliveryRole()){
    var branchName=branchData?branchData.name:(app.getAttribute('data-branch-name')||'Chi nhánh');
    var deliveringOrders=branchOrders.filter(function(order){return order.status==='delivering'});
    var completedCount=branchOrders.filter(function(order){return order.status==='completed'}).length;
    var codDue=deliveringOrders.filter(function(order){return order.payment_method==='cod'&&order.payment_status!=='paid'}).reduce(function(sum,order){return sum+Number(order.total||0)},0);
    return ph(esc(branchName),'Giao hàng <span class="it">của tôi</span>','<button class="btn terra" data-act="go" data-k="b-ship">Mở trang giao hàng</button>')+
      '<div class="bento"><div class="plate s4 terra"><div class="kpi"><span class="cap">Đơn đang giao</span><span class="num">'+deliveringOrders.length+'</span></div></div>'+
      '<div class="plate s4"><div class="kpi"><span class="cap">COD cần thu</span><span class="num" style="font-size:clamp(24px,3vw,42px)">'+money(codDue)+'</span></div></div>'+
      '<div class="plate s4"><div class="kpi"><span class="cap">Đơn đã hoàn thành</span><span class="num">'+completedCount+'</span></div></div>'+
      '<section class="plate s12"><div class="row"><h2 class="h3 grow">Đơn đang giao</h2><button class="btn sm terra" data-act="go" data-k="b-ship">Xem chi tiết</button></div>'+
      (deliveringOrders.length?deliveringOrders.slice(0,6).map(function(order){
        return '<div class="il" style="align-items:center;flex-wrap:wrap"><span><b class="mono">'+esc(order.code)+'</b> · '+esc(order.recipient_name)+
          '<div class="sub dim" style="font-size:12px">'+esc(order.delivery_address)+'</div>'+
          '<div class="sub">'+order.items.map(function(item){return esc(item.name)+' × '+item.quantity}).join(', ')+'</div></span>'+
          '<span class="row" style="flex-wrap:nowrap"><b class="mono">'+money(order.total)+'</b>'+deliveryPayBadge(order)+'</span></div>';
      }).join(''):'<div class="empty">Bạn chưa nhận đơn nào đang giao. Mở mục Giao hàng để nhận đơn sẵn sàng.</div>')+'</section></div>';
  }
  var branchName=branchData?branchData.name:(app.getAttribute('data-branch-name')||'Chi nhánh');
  var count=function(status){return branchOrders.filter(function(order){return order.status===status}).length};
  var readyCount=count('ready');
  
  var low = branchIngredients.filter(function(i){ return i.quantity < i.min_quantity; });
  var offs = []; 

  var summary=branchOrdersError?
    '<div class="plate"><div class="row"><span class="grow">'+esc(branchOrdersError)+'</span><button class="btn" data-act="brefresh">Thử tải lại</button></div></div>':
    '<div class="bento"><div class="plate s3 terra"><div class="kpi"><span class="cap">Chờ tiếp nhận (Ship)</span><span class="num">'+count('pending')+'</span></div></div>'+
    '<div class="plate s3"><div class="kpi"><span class="cap">Sẵn sàng giao</span><span class="num">'+readyCount+'</span>'+(readyCount>0?'<button class="btn sm" data-act="go" data-k="b-ship">Xem mục Giao hàng</button>':'')+'</div></div>'+
    '<div class="plate s3"><div class="kpi"><span class="cap">Đơn tại bàn mới</span><span class="num">'+branchDineInOrders.filter(function(o){return o.status==='pending'}).length+'</span>'+(branchDineInOrders.filter(function(o){return o.status==='pending'}).length>0?'<button class="btn sm" data-act="go" data-k="b-dine-in">Xử lý</button>':'')+'</div></div>'+
    '<div class="plate ink s3"><div class="kpi"><span class="cap">Đang giao</span><span class="num">'+count('delivering')+'</span></div></div>'+
    '<section class="plate s12"><div class="row"><h2 class="h3">Đơn giao hàng gần đây</h2><button class="btn ghost sm" data-act="go" data-k="b-orders">Mở hộp đơn</button></div>'+
    (branchOrders.length?branchOrders.slice(0,5).map(function(order){
      return '<div class="il"><span><b class="mono">'+esc(order.code)+'</b> · '+esc(order.recipient_name)+'<div class="sub">'+esc(order.items.map(function(item){return item.name+' × '+item.quantity}).join(', '))+'</div></span><span class="pill '+branchStatusClass(order.status)+'">'+esc(order.status_label)+'</span></div>';
    }).join(''):'<div class="empty">Chưa có đơn hàng.</div>')+'</section></div>';
  return ph(branchName,'Tổng quan <span class="it">chi nhánh</span>')+summary+
    branchFinanceSectionHtml()+
    '<div class="bento" style="margin-top:20px"><section class="plate s6"><div class="row"><h2 class="h3">Kho sắp hết</h2><button class="btn ghost sm" data-act="go" data-k="b-inv">Mở kho</button></div>'+
    (low.length?low.map(function(item){return '<div class="il"><span>'+esc(item.name)+'</span><span class="mono">'+item.quantity+' / '+item.min_quantity+' '+item.unit+'</span></div>'}).join(''):'<div class="empty">Kho đủ hàng.</div>')+'</section>'+
    '<section class="plate s6"><div class="row"><h2 class="h3">Món cần kiểm tra</h2><button class="btn ghost sm" data-act="go" data-k="b-menu">Quản lý</button></div>'+
    (offs.length?offs.map(function(d){return '<div class="il"><span>'+esc(d.n)+'</span>'+pill('Hết','bad')+'</div>'}).join(''):'<div class="empty">Tất cả món đang bán bình thường.</div>')+'</section></div>';
}};

/* ---- branch orders ---- */
V['b-orders']={dj:['/api/branch/orders/','branch/orders.html','GET orders + POST claim/status'],html:branchOrderPage};
INP.bq=function(v){S.bq=v;render()};
INP.deltype = function(v) { S.delFilterType = v; render(); };
INP.delday = function(v) { S.delDateFrom = v; render(); };
INP.delfrom = function(v) { S.delDateFrom = v; render(); };
INP.delto = function(v) { S.delDateTo = v; render(); };
INP.delmonth = function(v) { S.delMonth = v; render(); };
INP.delyear = function(v) { S.delYear = v; render(); };
ACT.cleardel = function() {
    S.bq = '';
    S.delFilterType = 'all';
    render();
};
ACT.bst=function(d){S.bst=d.s;render()};
ACT.bsel=function(d){S.bsel=d.no;render()};
V['b-orders'].html=branchOrderPage;
ACT.brefresh=function(){branchReloadAfterAction().then(function(){render()})};
ACT.bclaim=function(d){
  branchAction('/api/branch/orders/'+encodeURIComponent(d.no)+'/claim/',undefined,'Chi nhánh đã nhận đơn.');
};
function openOrderInvoice(order,onPrinted){
  var printWindow=window.open('','_blank','width=900,height=800');
  if(!printWindow){toast('Cho phép cửa sổ bật lên để mở hóa đơn PDF.');return false}

  var symbol=document.querySelector('#cat');
  var logo=symbol?'<svg class="logo" viewBox="0 0 120 120" role="img" aria-label="Logo Miêu Quán">'+symbol.innerHTML+'</svg>':'<div class="logo-fallback">MQ</div>';
  var fullBranchName=(branchData&&branchData.name)||order.branch_name||'';
  var branchLocation=fullBranchName.replace(/^Miêu Quán\s*/,'');
  var itemRows=order.items.map(function(item){
    var itemName=esc(item.name)+(item.note?'<div class="note">Ghi chú: '+esc(item.note)+'</div>':'');
    return '<tr><td>'+itemName+'</td><td class="num">'+item.quantity+'</td><td class="money">'+money(item.unit_price)+'</td><td class="money">'+money(item.line_total)+'</td></tr>';
  }).join('');
  var address=(branchData&&branchData.address)||'';
  var phone=(branchData&&branchData.phone)||'';
  var paymentStatus=order.payment_status_label||order.payment_status||'';
  var receiptTitle=order.receiptTitle||'HÓA ĐƠN BÁN HÀNG';
  var customerSectionTitle=order.customerSectionTitle||'Khách hàng';
  var nameLabel=order.nameLabel||'Người nhận';
  var phoneLabel=order.phoneLabel||'Điện thoại';
  var addressLabel=order.addressLabel||'Địa chỉ';
  var receiptLines=10+Math.ceil((order.delivery_address||'').length/32)+(order.note?Math.ceil(order.note.length/32):0);
  order.items.forEach(function(item){receiptLines+=Math.max(1,Math.ceil(item.name.length/28));if(item.note)receiptLines+=Math.max(1,Math.ceil(item.note.length/28))});
  var receiptHeight=Math.max(130,Math.min(800,95+receiptLines*5));
  var css='@page{size:80mm '+receiptHeight+'mm;margin:3mm}*{box-sizing:border-box}body{margin:0;color:#26231f;background:#fff;font:11px "Be Vietnam Pro",Arial,"DejaVu Sans",sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}.invoice{width:100%;margin:0 auto}.head{text-align:center}.brand{display:flex;align-items:center;justify-content:center;gap:8px}.logo{width:46px;height:46px;color:#302720;flex:none}.cterra{fill:#d97853}.ceye{fill:#faeee0}.cgold{stroke:#c69b4b}.cline{stroke:#302720}.logo-fallback{width:46px;height:46px;border:1.5px solid #302720;border-radius:50%;display:grid;place-items:center;font-weight:800}.brand-name{font-size:16px;font-weight:800;letter-spacing:.5px}.branch,.contact{margin-top:2px;font-size:9px;color:#625b55}.title{margin-top:8px}.title h1{font-size:14px;margin:0 0 3px}.code{font:700 10px "Be Vietnam Pro",Arial,sans-serif}.muted{font-size:9px;color:#625b55;margin-top:2px}.rule{border:0;border-top:1px dashed #777;margin:8px 0}.section-title{font-size:9px;text-transform:uppercase;letter-spacing:.4px;font-weight:700;margin:8px 0 4px}.customer div{line-height:1.45;overflow-wrap:anywhere}.items{width:100%;border-collapse:collapse;margin-top:7px}.items th{font-size:8px;text-transform:uppercase;text-align:left;padding:4px 2px;border-bottom:1px solid #777}.items td{font-size:9px;padding:5px 2px;border-bottom:1px dotted #aaa;vertical-align:top;overflow-wrap:anywhere}.items tr{break-inside:avoid}.items .num{text-align:center;width:7%}.items .money{text-align:right;white-space:nowrap;width:24%}.note{font-size:8px;color:#625b55;margin-top:2px}.totals{width:100%;margin:8px 0 0}.total-line{display:flex;justify-content:space-between;padding:3px 0}.grand{display:flex;justify-content:space-between;margin-top:4px;padding-top:6px;border-top:1px solid #352d27;font-size:12px;font-weight:800}.payment{margin-top:8px;padding:5px 0;border-top:1px dashed #777;font-size:9px}.footer{margin-top:10px;padding-top:7px;border-top:1px dashed #777;text-align:center;color:#625b55;font-size:9px;line-height:1.5}@media screen{body{background:#ece8e2;padding:16px}.invoice{width:74mm;min-height:100mm;background:#fff;padding:4mm;box-shadow:0 2px 12px #0002}}@media print{.invoice{width:100%}}';
  var html='<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hoa-don-'+esc(order.code)+'</title><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700;800&display=swap"><style>'+css+'</style></head><body><main class="invoice"><header class="head"><div class="brand">'+logo+'<div><div class="brand-name">MIÊU QUÁN</div>'+(branchLocation?'<div class="branch">Chi nhánh '+esc(branchLocation)+'</div>':'')+(address?'<div class="contact">'+esc(address)+'</div>':'')+(phone?'<div class="contact">Điện thoại: '+esc(phone)+'</div>':'')+'</div></div><div class="title"><h1>'+esc(receiptTitle)+'</h1><div class="code">'+esc(order.code)+'</div><div class="muted">'+esc(new Date(order.created_at).toLocaleString('vi-VN'))+'</div></div></header><hr class="rule"><section><div class="section-title">'+esc(customerSectionTitle)+'</div><div class="customer"><div><b>'+esc(nameLabel)+':</b> '+esc(order.recipient_name)+'</div><div><b>'+esc(phoneLabel)+':</b> '+esc(order.recipient_phone)+'</div><div><b>'+esc(addressLabel)+':</b> '+esc(order.delivery_address)+'</div>'+(order.note?'<div><b>Ghi chú:</b> '+esc(order.note)+'</div>':'')+'</div></section><table class="items"><thead><tr><th>Món</th><th class="num">SL</th><th class="money">Đơn giá</th><th class="money">Thành tiền</th></tr></thead><tbody>'+itemRows+'</tbody></table><section class="totals"><div class="total-line"><span>Tạm tính</span><b>'+money(order.subtotal)+'</b></div><div class="total-line"><span>Phí giao</span><b>'+money(order.delivery_fee)+'</b></div><div class="grand"><span>Tổng cộng</span><span>'+money(order.total)+'</span></div></section><div class="payment"><b>Thanh toán:</b> '+esc(order.payment_method_label)+' · '+esc(paymentStatus)+'</div><footer class="footer">Cảm ơn quý khách đã đặt món tại Miêu Quán!<br>Chúc quý khách ngon miệng.</footer></main></body></html>';
  try{
    printWindow.document.open();
    printWindow.document.write(html);
    printWindow.document.close();
    if(typeof onPrinted==='function'){
      printWindow.addEventListener('afterprint',function(){onPrinted()},{once:true});
    }
    var printStarted=false;
    var startPrint=function(){
      if(printStarted)return;
      printStarted=true;
      try{printWindow.focus();printWindow.print()}catch(error){toast('Không mở được hộp thoại in hóa đơn.')}
    };
    if(printWindow.document.fonts&&printWindow.document.fonts.ready){
      printWindow.document.fonts.ready.then(startPrint,startPrint);
      window.setTimeout(startPrint,1800);
    }else{
      window.setTimeout(startPrint,500);
    }
  }catch(error){
    printWindow.close();
    toast('Không mở được hóa đơn. Hãy thử cho phép cửa sổ bật lên.');
    return false;
  }
  return true;
}
ACT.bstatus=function(d){
  if(branchActionPending)return;
  if(isDeliveryRole()){
    if(d.status!=='completed'){toast('Nhân viên giao hàng chỉ được xác nhận hoàn tất đơn đang giao của mình.');return}
    var deliveredOrder=branchOrders.filter(function(row){return row.code===d.no})[0];
    var deliveredMessage=deliveredOrder&&deliveredOrder.payment_method==='cod'
      ?'Đã xác nhận giao hàng và thu tiền COD.'
      :'Đã xác nhận giao hàng thành công.';
    branchAction('/api/branch/orders/'+encodeURIComponent(d.no)+'/status/',{status:d.status},deliveredMessage);
    return;
  }
  if(!canManageBranchOps()){toast('Bạn không có quyền cập nhật trạng thái đơn.');return}
  if(d.status==='completed'){
    toast('Đơn đã có shipper nhận — chỉ shipper mới được xác nhận hoàn tất trong mục Giao hàng.');
    return;
  }
  if(d.status==='preparing'){
    var order=branchOrders.filter(function(row){return row.code===d.no})[0];
    if(!order){toast('Không tìm thấy dữ liệu đơn để lập hóa đơn.');return}
    if(!openOrderInvoice(order))return;
    branchAction('/api/branch/orders/'+encodeURIComponent(d.no)+'/status/',{status:d.status},'Đã mở hóa đơn. Chọn In hoặc Lưu dưới dạng PDF; đơn sẽ chuyển sang đang chuẩn bị.');
    return;
  }
  if(d.status!=='ready'){toast('Trạng thái cập nhật không hợp lệ.');return}
  branchAction('/api/branch/orders/'+encodeURIComponent(d.no)+'/status/',{status:d.status},'Đơn đã sẵn sàng giao.');
};
ACT.bcodpaid=function(d){
  if(!canManageBranchOps()){toast('Chỉ quản trị chi nhánh hoặc nhân viên chi nhánh mới được xác nhận thu COD.');return}
  branchAction('/api/branch/orders/'+encodeURIComponent(d.no)+'/cod-payment/',undefined,'Đã xác nhận thu tiền COD và tạo phiếu thanh toán.');
};

/* ---- branch history ---- */
V['b-history']={dj:['/api/branch/order-history/','branch/history.html','Lịch sử đơn'],html:function(){
  if(!canManageBranchOps())return branchAccessDenied('Lịch sử đơn','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép xem lịch sử đơn hàng.');
  if (S.histQ === undefined) S.histQ = '';
  if (S.histFilterType === undefined) S.histFilterType = 'all';
  
  var now = new Date();
  var localToday = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0');
  if (S.histDateFrom === undefined) S.histDateFrom = localToday;
  if (S.histDateTo === undefined) S.histDateTo = localToday;
  if (S.histMonth === undefined) S.histMonth = localToday.slice(0, 7);
  if (S.histYear === undefined) S.histYear = now.getFullYear().toString();

  var filteredHistory = branchHistory.filter(function(order) {
    if (S.histQ && order.code.toLowerCase().indexOf(S.histQ.toLowerCase()) === -1) return false;
    if (S.histFilterType === 'all') return true;

    var d = new Date(order.created_at);
    var dStr = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    
    if (S.histFilterType === 'today') return dStr === localToday;
    if (S.histFilterType === 'day') return dStr === S.histDateFrom;
    if (S.histFilterType === 'range') return dStr >= S.histDateFrom && dStr <= S.histDateTo;
    if (S.histFilterType === 'month') {
        var mStr = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
        return mStr === S.histMonth;
    }
    if (S.histFilterType === 'year') return d.getFullYear().toString() === S.histYear;
    return true;
  });

  var filterHtml = `
    <div class="row" style="margin-bottom:20px; gap:12px; flex-wrap:wrap; align-items:flex-end; background:var(--paper-2); padding:16px; border-radius:8px; border:1px solid var(--edge);">
      <div class="fld grow" style="max-width:240px; margin-bottom:0;">
        <label for="hq">Tìm mã đơn</label>
        <input id="hq" class="in" type="text" placeholder="Nhập mã đơn..." value="${esc(S.histQ)}" data-in="histq">
      </div>
      <div class="fld" style="margin-bottom:0;">
        <label>Bộ lọc thời gian</label>
        <select class="in" data-in="histtype">
          <option value="all" ${S.histFilterType==='all'?'selected':''}>Tất cả thời gian</option>
          <option value="today" ${S.histFilterType==='today'?'selected':''}>Hôm nay</option>
          <option value="day" ${S.histFilterType==='day'?'selected':''}>Theo ngày</option>
          <option value="range" ${S.histFilterType==='range'?'selected':''}>Khoảng thời gian</option>
          <option value="month" ${S.histFilterType==='month'?'selected':''}>Theo tháng</option>
          <option value="year" ${S.histFilterType==='year'?'selected':''}>Theo năm</option>
        </select>
      </div>
      ${S.histFilterType==='day'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn ngày</label>
        <input type="date" class="in" data-in="histday" value="${S.histDateFrom}">
      </div>`:''}
      ${S.histFilterType==='range'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Từ ngày</label>
        <input type="date" class="in" data-in="histfrom" value="${S.histDateFrom}">
      </div>
      <div class="fld" style="margin-bottom:0;">
        <label>Đến ngày</label>
        <input type="date" class="in" data-in="histto" value="${S.histDateTo}">
      </div>`:''}
      ${S.histFilterType==='month'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn tháng</label>
        <input type="month" class="in" data-in="histmonth" value="${S.histMonth}">
      </div>`:''}
      ${S.histFilterType==='year'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn năm</label>
        <input type="number" class="in" data-in="histyear" value="${S.histYear}" min="2000" max="2100">
      </div>`:''}
      <div style="flex:1; text-align:right; min-width:100px;">
        <button class="btn ghost" data-act="clearhist">Xóa bộ lọc</button>
      </div>
    </div>
  `;

  var list = filteredHistory.map(function(order){
    var itemsHtml = order.items.map(function(item){
      var ingHtml = item.ingredients.map(function(i){
        return '<span class="pill warn" style="margin:2px">- '+i.quantity+' '+i.unit+' '+i.name+'</span>';
      }).join('');
      return '<div style="margin-bottom:8px"><b>'+item.quantity+' × '+esc(item.name)+'</b><div style="margin-top:4px">'+(ingHtml||'<span class="dim" style="font-size:12px">Chưa có định lượng nguyên liệu</span>')+'</div></div>';
    }).join('');
    
    var totalHtml = order.total_ingredients.map(function(i){
      return '<span class="pill bad" style="margin:2px;font-weight:bold">- '+i.total+' '+i.unit+' '+i.name+'</span>';
    }).join('');

    var typePill = order.type === 'Tại bàn' ? pill('Tại bàn', 'terra') : pill('Giao hàng', 'ok');
    var profit = order.revenue - order.total_cost;
    var profitHtml = profit >= 0 ? '<span style="color:#27ae60">+'+money(profit)+'</span>' : '<span style="color:#c0392b">'+money(profit)+'</span>';

    return '<div class="plate" style="margin-bottom:16px">'+
      '<div class="row" style="border-bottom:1px solid var(--edge);padding-bottom:8px;margin-bottom:12px">'+
        '<div class="grow"><b class="num">'+esc(order.code)+'</b> '+typePill+' <span class="pill">'+esc(order.status)+'</span></div>'+
        '<div class="mono dim" style="font-size:12px">'+esc(new Date(order.created_at).toLocaleString('vi-VN'))+'</div>'+
      '</div>'+
      '<div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap:16px; margin-bottom:12px; background:var(--paper-2); padding:12px; border-radius:8px;">'+
        '<div><div class="cap" style="margin-bottom:4px">Chi phí NVL</div><b class="mono" style="font-size:16px; color:#c0392b">'+money(order.total_cost)+'</b></div>'+
        '<div><div class="cap" style="margin-bottom:4px">Doanh thu (Tiền đơn)</div><b class="mono" style="font-size:16px; color:#27ae60">'+money(order.revenue)+'</b></div>'+
        '<div><div class="cap" style="margin-bottom:4px">Lợi nhuận ước tính</div><b class="mono" style="font-size:16px">'+profitHtml+'</b></div>'+
      '</div>'+
      '<div class="two" style="gap:20px">'+
        '<div><div class="cap" style="margin-bottom:8px">Món ăn & Định lượng</div>'+itemsHtml+'</div>'+
        '<div><div class="cap" style="margin-bottom:8px;color:var(--terra)">Tổng nguyên liệu đã trừ</div>'+ (totalHtml||'<span class="dim">Không có</span>') +'</div>'+
      '</div>'+
    '</div>';
  }).join('');

  return ph('Lịch sử đơn · '+filteredHistory.length+' đơn','Tổng kết <span class="it">nguyên liệu</span>')+
    filterHtml +
    '<div class="col" style="gap:16px;">'+(list||'<div class="empty">Không tìm thấy đơn hàng nào phù hợp với bộ lọc.</div>')+'</div>';
}};

INP.histq = function(v) { S.histQ = v; render(); };
INP.histtype = function(v) { S.histFilterType = v; render(); };
INP.histday = function(v) { S.histDateFrom = v; render(); };
INP.histfrom = function(v) { S.histDateFrom = v; render(); };
INP.histto = function(v) { S.histDateTo = v; render(); };
INP.histmonth = function(v) { S.histMonth = v; render(); };
INP.histyear = function(v) { S.histYear = v; render(); };

ACT.clearhist = function() {
    S.histQ = '';
    S.histFilterType = 'all';
    render();
};

/* ---- branch purchase history ---- */
V['b-purchase-history']={dj:['/api/branch/purchase-history/','branch/purchase_history.html','Lịch sử nhập hàng'],html:function(){
  if(!canManageBranchOps())return branchAccessDenied('Lịch sử nhập hàng','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép xem lịch sử nhập hàng.');
  if (S.purQ === undefined) S.purQ = '';
  if (S.purFilterType === undefined) S.purFilterType = 'all';
  
  var now = new Date();
  var localToday = now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') + '-' + String(now.getDate()).padStart(2, '0');
  if (S.purDateFrom === undefined) S.purDateFrom = localToday;
  if (S.purDateTo === undefined) S.purDateTo = localToday;
  if (S.purMonth === undefined) S.purMonth = localToday.slice(0, 7);
  if (S.purYear === undefined) S.purYear = now.getFullYear().toString();

  var filteredLogs = branchPurchaseHistory.filter(function(log) {
    if (S.purQ && log.code.toLowerCase().indexOf(S.purQ.toLowerCase()) === -1) return false;
    if (S.purFilterType === 'all') return true;

    var d = new Date(log.created_at);
    var dStr = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    
    if (S.purFilterType === 'today') return dStr === localToday;
    if (S.purFilterType === 'day') return dStr === S.purDateFrom;
    if (S.purFilterType === 'range') return dStr >= S.purDateFrom && dStr <= S.purDateTo;
    if (S.purFilterType === 'month') {
        var mStr = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
        return mStr === S.purMonth;
    }
    if (S.purFilterType === 'year') return d.getFullYear().toString() === S.purYear;
    return true;
  });

  var filterHtml = `
    <div class="row" style="margin-bottom:20px; gap:12px; flex-wrap:wrap; align-items:flex-end; background:var(--paper-2); padding:16px; border-radius:8px; border:1px solid var(--edge);">
      <div class="fld grow" style="max-width:240px; margin-bottom:0;">
        <label for="puq">Tìm mã phiếu nhập</label>
        <input id="puq" class="in" type="text" placeholder="Nhập mã NH..." value="${esc(S.purQ)}" data-in="purq">
      </div>
      <div class="fld" style="margin-bottom:0;">
        <label>Bộ lọc thời gian</label>
        <select class="in" data-in="purtype">
          <option value="all" ${S.purFilterType==='all'?'selected':''}>Tất cả thời gian</option>
          <option value="today" ${S.purFilterType==='today'?'selected':''}>Hôm nay</option>
          <option value="day" ${S.purFilterType==='day'?'selected':''}>Theo ngày</option>
          <option value="range" ${S.purFilterType==='range'?'selected':''}>Khoảng thời gian</option>
          <option value="month" ${S.purFilterType==='month'?'selected':''}>Theo tháng</option>
          <option value="year" ${S.purFilterType==='year'?'selected':''}>Theo năm</option>
        </select>
      </div>
      ${S.purFilterType==='day'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn ngày</label>
        <input type="date" class="in" data-in="purday" value="${S.purDateFrom}">
      </div>`:''}
      ${S.purFilterType==='range'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Từ ngày</label>
        <input type="date" class="in" data-in="purfrom" value="${S.purDateFrom}">
      </div>
      <div class="fld" style="margin-bottom:0;">
        <label>Đến ngày</label>
        <input type="date" class="in" data-in="purto" value="${S.purDateTo}">
      </div>`:''}
      ${S.purFilterType==='month'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn tháng</label>
        <input type="month" class="in" data-in="purmonth" value="${S.purMonth}">
      </div>`:''}
      ${S.purFilterType==='year'?`
      <div class="fld" style="margin-bottom:0;">
        <label>Chọn năm</label>
        <input type="number" class="in" data-in="puryear" value="${S.purYear}" min="2000" max="2100">
      </div>`:''}
      <div style="flex:1; text-align:right; min-width:100px;">
        <button class="btn ghost" data-act="clearpur">Xóa lọc</button>
      </div>
    </div>
  `;

  var list = filteredLogs.map(function(log){
    var itemsHtml = log.details.map(function(item){
      var actionStr = item.action === 'add' ? '<span style="color:green">Nhập</span>' : '<span style="color:red">Xuất</span>';
      var priceDiff = item.old_price !== item.new_price ? '<span style="font-size:12px;color:#888">Giá: '+money(item.old_price)+' → '+money(item.new_price)+'</span>' : '';
      return '<div style="margin-bottom:8px"><b>'+actionStr+' '+item.qty_changed+' '+item.unit+' '+esc(item.name)+'</b><div style="margin-top:4px">'+priceDiff+'</div></div>';
    }).join('');

    return '<div class="plate" style="margin-bottom:16px">'+
      '<div class="row" style="border-bottom:1px solid var(--edge);padding-bottom:8px;margin-bottom:12px">'+
        '<div class="grow"><b class="num">'+esc(log.code)+'</b> <span class="pill ok">Phiếu nhập</span></div>'+
        '<div class="mono dim" style="font-size:12px">'+esc(new Date(log.created_at).toLocaleString('vi-VN'))+'</div>'+
      '</div>'+
      '<div class="two" style="gap:20px">'+
        '<div><div class="cap" style="margin-bottom:8px">Chi tiết hàng hóa</div>'+itemsHtml+'</div>'+
        '<div style="text-align:right;">'+
            '<div class="cap" style="margin-bottom:8px">Tổng chi phí nhập</div>'+
            '<b class="num" style="font-size:24px;color:var(--terra)">'+money(log.total_amount)+'</b>'+
            (log.note?'<div class="dim" style="margin-top:8px;font-size:13px">Ghi chú: '+esc(log.note)+'</div>':'')+
        '</div>'+
      '</div>'+
    '</div>';
  }).join('');

  return ph('Lịch sử nhập hàng · '+filteredLogs.length+' phiếu','Quản lý <span class="it">nhập kho</span>')+
    filterHtml +
    '<div class="col" style="gap:16px;">'+(list||'<div class="empty">Chưa có lịch sử nhập hàng phù hợp với bộ lọc.</div>')+'</div>';
}};

INP.purq = function(v) { S.purQ = v; render(); };
INP.purtype = function(v) { S.purFilterType = v; render(); };
INP.purday = function(v) { S.purDateFrom = v; render(); };
INP.purfrom = function(v) { S.purDateFrom = v; render(); };
INP.purto = function(v) { S.purDateTo = v; render(); };
INP.purmonth = function(v) { S.purMonth = v; render(); };
INP.puryear = function(v) { S.purYear = v; render(); };

ACT.clearpur = function() {
    S.purQ = '';
    S.purFilterType = 'all';
    render();
};

/* ---- branch menu ---- */
V['b-menu']={dj:['/chi-nhanh/thuc-don/','branch/menu_availability.html','BranchMenuView'],html:function(){
  if(!canManageBranchOps())return branchAccessDenied('Thực đơn chi nhánh','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép cập nhật trạng thái món.');
  var b=BM[S.br], q=fold(S.bmq?S.bmq.trim():'');
  var branchLabel=app.getAttribute('data-branch-name')||b.n;
  
  // Trạng thái món được tải từ API của chi nhánh.
  var l = branchProductsAvailability.filter(function(p){ return !q || fold(p.name).indexOf(q)>-1 });
  
  var cnt={on:0,low:0,off:0};
  branchProductsAvailability.forEach(function(p){
      if(cnt[p.status] !== undefined) cnt[p.status]++;
  });
  
  var seg=function(p,v,t){
      var cur = p.status === v;
      return '<button class="'+(cur?'on':'')+'" data-act="avset" data-id="'+p.id+'" data-v="'+v+'">'+t+'</button>';
  };

  return ph('CHI NHÁNH '+esc(branchLabel.toLocaleUpperCase('vi-VN')),'Thực đơn <span class="it">chi nhánh</span>')+
  '<div class="bento" style="margin-bottom:22px"><div class="plate s3"><div class="kpi"><span class="cap">Đang bán</span><span class="num">'+cnt.on+'</span></div></div><div class="plate s3"><div class="kpi"><span class="cap">Sắp hết</span><span class="num">'+cnt.low+'</span></div></div><div class="plate s3"><div class="kpi"><span class="cap">Hết hàng</span><span class="num">'+cnt.off+'</span></div></div>'+
  '<div class="plate sunk s3"><div class="cap">Hai lớp trạng thái</div><p style="font-size:12.5px;margin-top:6px"><b>Toàn chuỗi</b> do quản trị đặt. <b>Tại chi nhánh</b> do bếp quản lý.</p></div></div>'+
  '<div class="fld" style="max-width:340px;margin-bottom:16px"><label for="bmq">Tìm món</label><input id="bmq" class="in" type="search" data-in="bmq" value="'+esc(S.bmq||'')+'" placeholder="Tên món…"></div>'+
  '<section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Món</th><th>Danh mục</th><th class="tr">Giá chuỗi</th><th>Nguyên liệu (1 phần)</th><th>Tại chi nhánh</th></tr></thead><tbody>'+
  (l.length ? l.map(function(d){
    var imgSrc = productImageSrc(d.image_url);
    var imgHtml = imgSrc ? '<img src="'+esc(imgSrc)+'" style="width:44px;height:44px;object-fit:cover;border-radius:4px">' : '<div class="art" style="width:44px;height:44px;aspect-ratio:auto;border:1.5px solid var(--edge);flex:none">'+art(d.id)+'</div>';
    
    // Render danh sách nguyên liệu
    var ingHtml = '';
    if (d.ingredients && d.ingredients.length > 0) {
        ingHtml = d.ingredients.map(function(ing){
            return '<div style="font-size:12px; white-space:nowrap;">- ' + esc(ing.name) + ': <b>' + ing.qty + ' ' + esc(ing.unit) + '</b></div>';
        }).join('');
    } else {
        ingHtml = '<span class="dim" style="font-size:12px;">Chưa có công thức</span>';
    }

    return '<tr>'+
      '<td><div class="row" style="flex-wrap:nowrap">'+imgHtml+'<b class="nm">'+esc(d.name)+'</b></div></td>'+
      '<td>'+ (CATN[d.category] || d.category) +'</td>'+
      '<td class="tr mono">'+money(d.price)+'</td>'+
      '<td>'+ingHtml+'</td>'+
      '<td><div class="seg">'+seg(d,'on','Còn')+seg(d,'low','Sắp hết')+seg(d,'off','Hết')+'</div></td>'+
    '</tr>';
  }).join('') : '<tr><td colspan="5"><div class="empty">Không có món nào.</div></td></tr>')+
  '</tbody></table></div></section>';
}};
INP.bmq=function(v){S.bmq=v;render()};

ACT.avset=function(d){
  var newStatus = d.v;
  branchRequest('/api/branch/product-availability/', 'POST', {
      product_code: d.id,
      status: newStatus
  }).then(function(payload) {
      // Cập nhật lại mảng local
      var prod = branchProductsAvailability.filter(function(p){ return p.id === d.id })[0];
      if(prod) prod.status = payload.status;
      
      var msgMap = {on: 'còn hàng', low: 'sắp hết', off: 'hết hàng'};
      toast('Đã chuyển món sang trạng thái: ' + msgMap[payload.status]);
      render();
  }).catch(function(error) {
      toast('Lỗi cập nhật trạng thái: ' + error.message);
  });
};

/* ---- branch inventory ---- */
function stepOf(u){return {kg:1,'hộp':5,'lọ':5,'bìa':10,'quả':12,'cái':50}[u]||1}

V['b-inv']={dj:['/api/branch/ingredients/','branch/inventory.html','InventoryListView'],html:function(){
  if(!canManageBranchOps())return branchAccessDenied('Kho hàng','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép truy cập kho hàng.');
  var b=BM[S.br], q=fold(S.binvQ ? S.binvQ.trim() : '');
  var all = branchIngredients || [];
  var l = all.filter(function(r){ return !q || fold(r.name).indexOf(q)>-1; });
  var hasPending = Object.keys(S.invPending).length > 0;
  
  var actionBtns = '';
  if (hasPending) {
      actionBtns = '<div class="row" style="gap:8px;">'+
          '<button class="btn ghost" data-act="cancelinv">Hủy</button>'+
          '<button class="btn terra" data-act="saveinv">SAVE</button>'+
      '</div>';
  } else {
      actionBtns = '<button class="btn terra" disabled style="opacity:0.5;cursor:not-allowed">SAVE</button>';
  }
  
  return ph('CHI NHÁNH '+esc((branchData?branchData.name:'Chi nhánh').toLocaleUpperCase('vi-VN'))+' · '+all.length+' nguyên liệu','Kho <span class="it">hàng</span>', actionBtns)+
  '<div class="row" style="margin-bottom:18px;justify-content:space-between; align-items:flex-end;">'+
    '<div class="fld grow" style="max-width:340px; margin-bottom:0;">'+
      '<label for="iq">Tìm nguyên liệu</label>'+
      '<input id="iq" class="in" type="search" data-in="binvq" value="'+esc(S.binvQ||'')+'" placeholder="Tìm nguyên liệu…">'+
    '</div>'+
    '<button class="btn terra" data-act="open-add-ingredient">+ Thêm nguyên liệu</button>'+
  '</div>'+
  
  '<section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Nguyên liệu</th><th style="text-align:center;">Tồn kho</th><th style="text-align:center;">Đơn vị</th><th style="text-align:center;">Đơn giá</th><th style="text-align:center;">Thao tác</th><th style="text-align:center;">Số lượng</th></tr></thead><tbody>'+
  (l.length ? l.map(function(r){
    var isPending = S.invPending[r.id] !== undefined;
    var action = isPending ? S.invPending[r.id].action : null;
    var qty = isPending ? S.invPending[r.id].qty : 1;
    var price = isPending ? S.invPending[r.id].price : r.unit_price;
    
    var btnPlusClass = action === 'add' ? 'terra' : 'ghost';
    var btnMinusClass = action === 'sub' ? 'terra' : 'ghost';
    
    return '<tr '+(isPending?'style="background-color:var(--paper-2);"':'')+'>'+
      '<td class="nm">'+esc(r.name)+'</td>'+
      '<td class="mono dim" style="text-align:center;"><b>'+r.quantity+'</b></td>'+
      '<td style="text-align:center;">'+esc(r.unit)+'</td>'+
      '<td style="text-align:center;">'+
        (isPending ? '<input type="number" class="in" style="width:100px;text-align:center;padding:6px;" data-in="invprice" data-id="'+r.id+'" value="'+price+'" min="0">' : '<span class="mono">'+money(price)+'</span>') +
      '</td>'+
      '<td style="text-align:center;">'+
        '<div class="acts" style="justify-content:center;">'+
          '<button class="btn sm '+btnMinusClass+'" data-act="invadj" data-id="'+r.id+'" data-v="sub">-</button>'+
          '<button class="btn sm '+btnPlusClass+'" data-act="invadj" data-id="'+r.id+'" data-v="add">+</button>'+
        '</div>'+
      '</td>'+
      '<td style="text-align:center;">'+
        (isPending ? '<input type="number" class="in" style="width:80px;text-align:center;padding:6px;" data-in="invqty" data-id="'+r.id+'" value="'+qty+'" min="1">' : '') +
      '</td>'+
    '</tr>';
  }).join('') : '<tr><td colspan="6"><div class="empty">Không có nguyên liệu nào.</div></td></tr>')+
  '</tbody></table></div></section>';
}};
INP.binvq=function(v){S.binvQ=v;render()};

INP.invqty = function(v, el) {
    var id = el.dataset.id;
    var val = parseInt(v, 10);
    if (isNaN(val) || val <= 0) { val = 1; el.value = 1; }
    if (S.invPending[id]) S.invPending[id].qty = val;
};

INP.invprice = function(v, el) {
    var id = el.dataset.id;
    var val = parseFloat(v);
    if (isNaN(val) || val < 0) { val = 0; el.value = 0; }
    if (S.invPending[id]) S.invPending[id].price = val;
};

ACT.invadj=function(d){
  var id = d.id;
  var item = branchIngredients.filter(function(i){ return i.id == id })[0];
  if(!item) return;

  var isPending = S.invPending[id] !== undefined;
  var currentQty = isPending ? S.invPending[id].qty : 1; 
  var currentPrice = isPending ? S.invPending[id].price : item.unit_price;

  S.invPending[id] = {
      qty: currentQty,
      action: d.v,
      price: currentPrice
  };
  render();
};

ACT.cancelinv = function() {
    window.location.reload();
};

ACT.saveinv = function() {
    if (Object.keys(S.invPending).length === 0) return;
    
    var changesHtml = Object.keys(S.invPending).map(function(id) {
        var item = branchIngredients.filter(function(i){ return i.id == id })[0];
        var oldQty = item.quantity;
        var oldPrice = item.unit_price;
        var qty = S.invPending[id].qty;
        var action = S.invPending[id].action;
        var newPrice = S.invPending[id].price;
        
        var newQty = action === 'add' ? (oldQty + qty) : (oldQty - qty);
        if (newQty < 0) newQty = 0; 
        
        var diffText = action === 'add' ? '<span style="color:green">+'+qty+'</span>' : '<span style="color:red">-'+qty+'</span>';
        var priceHtml = oldPrice !== newPrice ? '<span style="font-size:12px;color:#888;display:block">Đơn giá: '+money(oldPrice)+' → <b style="color:var(--terra)">'+money(newPrice)+'</b></span>' : '';
        
        return '<div class="il" style="border-bottom:1px dashed #eee;padding-bottom:6px;margin-bottom:6px;"><span><b>'+esc(item.name)+'</b> '+priceHtml+'</span><span><span class="dim">'+oldQty+' →</span> <b>'+newQty+'</b> ('+diffText+')</span></div>';
    }).join('');

    var modalHtml = `
      <div id="save-inv-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:9999;display:flex;align-items:center;justify-content:center;padding:20px; backdrop-filter: blur(2px);">
        <div style="background:var(--paper);color:var(--ink);border-radius:12px;width:100%;max-width:450px;padding:24px;box-shadow:0 8px 30px rgba(0,0,0,0.3);">
          
          <div class="row" style="margin-bottom:16px; border-bottom:1px solid var(--edge); padding-bottom:12px;">
            <h3 class="h3" style="margin:0;">Xác nhận cập nhật kho</h3>
            <button id="close-save-modal" style="background:none;border:none;color:var(--ink);font-size:24px;cursor:pointer;line-height:1;">&times;</button>
          </div>

          <div class="cap" style="margin-bottom:8px">Danh sách thay đổi</div>
          <div style="background:var(--paper-2);padding:12px;border-radius:8px;margin-bottom:16px; max-height:200px; overflow-y:auto; border:1px solid var(--edge);">
             ${changesHtml}
          </div>

          <div class="fld" style="margin-bottom:20px;">
            <label for="inv-note">Mô tả (Lý do nhập/xuất kho)</label>
            <textarea id="inv-note" class="in" rows="3" placeholder="Ghi chú cho lần nhập kho"></textarea>
          </div>

          <div class="row" style="justify-content:flex-end; gap:10px;">
            <button class="btn ghost" onclick="document.getElementById('save-inv-modal').remove()">Hủy bỏ</button>
            <button class="btn terra" onclick="confirmSaveInv()">Xác nhận Lưu</button>
          </div>
        </div>
      </div>
    `;
    
    document.body.insertAdjacentHTML('beforeend', modalHtml);
    document.getElementById('close-save-modal').onclick = function() {
        document.getElementById('save-inv-modal').remove();
    };
};

window.confirmSaveInv = function() {
    var btn = event.target;
    btn.innerText = 'Đang lưu...';
    btn.disabled = true;

    var note = document.getElementById('inv-note').value;
    var itemsData = Object.keys(S.invPending).map(function(id) {
        return {
            id: id,
            action: S.invPending[id].action,
            qty: S.invPending[id].qty,
            price: S.invPending[id].price
        };
    });

    branchRequest('/api/branch/inventory/save/', 'POST', { items: itemsData, note: note })
    .then(function(res) {
        toast('Đã lưu thay đổi kho hàng (Mã: '+res.code+').');
        S.invPending = {}; 
        document.getElementById('save-inv-modal').remove();
        Promise.all([loadBranchIngredients(), loadPurchaseHistory(), loadBranchProductsAvailability()]).then(function(){ render(); });
    }).catch(function(err) {
        toast('Lỗi lưu kho: ' + err.message);
        btn.innerText = 'Xác nhận Lưu';
        btn.disabled = false;
    });
};

/* ================= THÊM NGUYÊN LIỆU MỚI ================= */
/* ================= THÊM NGUYÊN LIỆU MỚI ================= */
ACT['open-add-ingredient'] = function() {
    var modalHtml = `
      <div id="add-ingredient-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:9999;display:flex;align-items:center;justify-content:center;padding:20px; backdrop-filter: blur(2px);">
        <div style="background:var(--paper);color:var(--ink);border-radius:12px;width:100%;max-width:450px;padding:24px;box-shadow:0 8px 30px rgba(0,0,0,0.3);">
          
          <div class="row" style="margin-bottom:16px; border-bottom:1px solid var(--edge); padding-bottom:12px;">
            <h3 class="h3" style="margin:0;">Thêm nguyên liệu mới</h3>
            <button id="close-add-ing-modal" style="background:none;border:none;color:var(--ink);font-size:24px;cursor:pointer;line-height:1;">&times;</button>
          </div>

          <div class="fld" style="margin-bottom:16px;">
            <label>Tên nguyên liệu <span style="color:red">*</span></label>
            <input type="text" id="ai-name" class="in" style="width:100%;padding:10px;" placeholder="Tên nguyên liệu">
          </div>
          
          <div class="fld" style="margin-bottom:16px;">
            <label>Đơn vị tính <span style="color:red">*</span></label>
            <input type="text" id="ai-unit" class="in" style="width:100%;padding:10px;" placeholder="Đơn vị tính">
          </div>

          <!-- [CHANGE] Đã thay thế ô Định mức tối thiểu bằng Đơn giá nhập -->
          <div class="fld" style="margin-bottom:20px;">
            <label>Đơn giá nhập (VNĐ)</label>
            <input type="number" id="ai-price" class="in" style="width:100%;padding:10px;" value="0" step="1000" min="0">
          </div>

          <div class="row" style="justify-content:flex-end; gap:10px;">
            <button class="btn ghost" onclick="document.getElementById('add-ingredient-modal').remove()">Hủy</button>
            <button class="btn terra" id="btn-save-ing" onclick="submitNewIngredient()">Lưu nguyên liệu</button>
          </div>
        </div>
      </div>
    `;
    document.body.insertAdjacentHTML('beforeend', modalHtml);
    document.getElementById('close-add-ing-modal').onclick = function() {
        document.getElementById('add-ingredient-modal').remove();
    };
};

window.submitNewIngredient = function() {
  var btn = document.getElementById('btn-save-ing');
  btn.innerText = 'Đang lưu...';
  btn.disabled = true;

  var name = document.getElementById('ai-name').value.trim();
  var unit = document.getElementById('ai-unit').value.trim();
  // [CHANGE] Lấy giá trị đơn giá
  var unit_price = parseFloat(document.getElementById('ai-price').value) || 0;

  if (!name || !unit) {
    toast('Vui lòng nhập tên và đơn vị tính.');
    btn.innerText = 'Lưu nguyên liệu';
    btn.disabled = false;
    return;
  }

  // [CHANGE] Gửi unit_price lên Backend
  branchRequest('/api/branch/ingredients/', 'POST', { name: name, unit: unit, unit_price: unit_price })
  .then(function(data) {
    toast('Thêm nguyên liệu thành công!');
    document.getElementById('add-ingredient-modal').remove();
    loadBranchIngredients().then(function(){ render(); });
  })
  .catch(function(err) {
    toast('Lỗi: ' + err.message);
    btn.innerText = 'Lưu nguyên liệu';
    btn.disabled = false;
  });
};

/* ---- delivery ---- */
function deliveryPayBadge(order){
  if(order.payment_method==='cod'){
    return order.payment_status==='paid'?pill('Đã thu COD','ok'):pill('COD · '+money(order.total),'terra');
  }
  return order.payment_status==='paid'?pill('Đã thanh toán QR','ok'):pill('QR chưa thanh toán','bad');
}

function deliveryOrderCard(order, isAvailable){
  var codUnpaid=order.payment_method==='cod'&&order.payment_status!=='paid';
  return '<article class="ship-card">'+
    '<div class="ship-head"><div><b class="mono ship-code">'+esc(order.code)+'</b><div class="sub dim">'+esc(new Date(order.created_at).toLocaleString('vi-VN'))+'</div></div>'+
    deliveryPayBadge(order)+'</div>'+
    '<div class="ship-block"><div class="cap">Khách nhận hàng</div>'+
      '<div><b>'+esc(order.recipient_name)+'</b>'+(order.recipient_phone?' <a class="ship-phone mono" href="tel:'+esc(order.recipient_phone)+'">'+esc(order.recipient_phone)+'</a>':'')+'</div>'+
      '<div class="dim" style="font-size:13px">'+esc(order.delivery_address)+'</div>'+
      (order.note?'<div class="ship-note">Ghi chú: '+esc(order.note)+'</div>':'')+
    '</div>'+
    '<div class="ship-block"><div class="cap">Món cần giao</div>'+
      order.items.map(function(item){return '<div class="il"><span>'+esc(item.name)+' <b class="mono">× '+item.quantity+'</b>'+(item.note?'<div class="sub">Ghi chú món: '+esc(item.note)+'</div>':'')+'</span><span class="mono">'+money(item.line_total)+'</span></div>'}).join('')+
    '</div>'+
    '<div class="ship-foot"><div><div class="cap">'+(codUnpaid?'Tiền cần thu':'Tổng đơn')+'</div><b class="num" style="font-size:24px">'+money(order.total)+'</b></div>'+
    (isAvailable
      ? '<button class="btn terra" data-act="bclaimship" data-no="'+esc(order.code)+'">Nhận đơn</button>'
      : '<button class="btn terra" data-act="bstatus" data-no="'+esc(order.code)+'" data-status="completed">'+(codUnpaid?'Xác nhận đã giao & thu COD':'Xác nhận đã giao hàng')+'</button>')+'</div>'+
  '</article>';
}

function shipPageTitle(deliveryView){
  return deliveryView?'Giao hàng <span class="it">của tôi</span>':'Giao <span class="it">hàng</span>';
}

V['b-ship']={dj:['/api/branch/orders/','branch/delivery.html','GET orders + POST claim-delivery/status'],html:function(){
  var deliveryView=isDeliveryRole();
  var branchName=branchData?branchData.name:(app.getAttribute('data-branch-name')||'Chi nhánh');
  var refreshBtn='<button class="btn ghost" data-act="brefresh">Làm mới</button>';
  if(branchOrdersError){
    return ph(esc(branchName),shipPageTitle(deliveryView),'')+
      '<div class="empty">'+esc(branchOrdersError)+'<br><br><button class="btn terra" data-act="brefresh">Thử tải lại</button></div>';
  }

  if(deliveryView){
    var available=branchOrders.filter(function(order){return order.status==='ready'});
    var delivering=branchOrders.filter(function(order){return order.status==='delivering'});
    var completed=branchOrders.filter(function(order){return order.status==='completed'});
    var codDue=delivering.filter(function(order){return order.payment_method==='cod'&&order.payment_status!=='paid'}).reduce(function(sum,order){return sum+Number(order.total||0)},0);
    return ph(esc(branchName),shipPageTitle(true),refreshBtn)+
      '<div class="bento" style="margin-bottom:18px">'+
        '<div class="plate s3"><div class="kpi"><span class="cap">Đơn chờ nhận</span><span class="num">'+available.length+'</span></div></div>'+
        '<div class="plate s3 terra"><div class="kpi"><span class="cap">Đơn đang giao</span><span class="num">'+delivering.length+'</span></div></div>'+
        '<div class="plate s3"><div class="kpi"><span class="cap">COD cần thu</span><span class="num" style="font-size:clamp(24px,3vw,42px)">'+money(codDue)+'</span></div></div>'+
        '<div class="plate s3"><div class="kpi"><span class="cap">Đã hoàn thành</span><span class="num">'+completed.length+'</span></div></div>'+
      '</div>'+
      '<section class="plate" style="margin-bottom:18px"><div class="row" style="margin-bottom:4px"><h2 class="h3 grow">Đơn sẵn sàng giao</h2><span class="pill '+(available.length?'warn':'mute')+'">'+available.length+' đơn</span></div>'+
        '<div class="ship-sub">Bấm <b>Nhận đơn</b> để bắt đầu giao. Đơn đã nhận sẽ chuyển sang mục <b>Đơn đang giao</b> và chỉ bạn mới xác nhận hoàn tất được.</div>'+
        (available.length?'<div class="ship-grid">'+available.map(function(order){return deliveryOrderCard(order,true)}).join('')+'</div>':'<div class="empty">Chưa có đơn nào sẵn sàng giao. Đơn sẽ xuất hiện khi chi nhánh chuẩn bị xong.</div>')+
      '</section>'+
      '<section class="plate" style="margin-bottom:18px"><div class="row" style="margin-bottom:4px"><h2 class="h3 grow">Đơn đang giao</h2><span class="dim" style="font-size:12px">Tự động cập nhật mỗi 5 giây</span></div>'+
        '<div class="ship-sub">Chỉ hiển thị các đơn bạn đã nhận. Bấm xác nhận sau khi giao xong cho khách.</div>'+
        (delivering.length?'<div class="ship-grid">'+delivering.map(function(order){return deliveryOrderCard(order,false)}).join('')+'</div>':'<div class="empty">Bạn chưa nhận đơn nào đang giao.</div>')+
      '</section>'+
      '<section class="plate"><div class="row" style="margin-bottom:8px"><h2 class="h3 grow">Đã hoàn thành</h2><span class="pill ok">'+completed.length+' đơn</span></div>'+
        (completed.length?completed.map(function(order){
          return '<div class="il" style="align-items:center;flex-wrap:wrap"><span><b class="mono">'+esc(order.code)+'</b> · '+esc(order.recipient_name)+
            '<div class="sub dim">'+esc(order.delivery_address)+' · '+esc(new Date(order.created_at).toLocaleString('vi-VN'))+'</div>'+
            '<div class="sub">'+order.items.map(function(item){return esc(item.name)+' × '+item.quantity}).join(', ')+'</div></span>'+
            '<span class="row" style="flex-wrap:nowrap;gap:8px">'+deliveryPayBadge(order)+'<b class="mono">'+money(order.total)+'</b></span></div>';
        }).join(''):'<div class="empty">Chưa có đơn nào hoàn thành.</div>')+
      '</section>';
  }

  var readyOrders=branchOrders.filter(function(order){return order.status==='ready'});
  var deliveringOrders=branchOrders.filter(function(order){return order.status==='delivering'});
  var completedOrders=branchOrders.filter(function(order){return order.status==='completed'});
  var readyRows=readyOrders.length?readyOrders.map(function(order){
    return '<div class="il" style="align-items:center;flex-wrap:wrap"><span><b class="mono">'+esc(order.code)+'</b> · '+esc(order.recipient_name)+
      '<div class="sub dim">'+esc(order.delivery_address)+' · '+esc(order.recipient_phone)+'</div>'+
      '<div class="sub">'+order.items.map(function(item){return esc(item.name)+' × '+item.quantity}).join(', ')+'</div></span>'+
      '<span class="pill warn">Shipper đang nhận đơn</span></div>';
  }).join(''):'<div class="empty">Chưa có đơn nào sẵn sàng giao.</div>';

  return ph(esc(branchName),shipPageTitle(false),refreshBtn)+
    '<div class="ship-hint">Đơn ở trạng thái <b>Sẵn sàng giao</b> hiển thị trạng thái <b>Shipper đang nhận đơn</b> cho tới khi shipper thuộc chi nhánh tự bấm <b>Nhận đơn</b> trong mục <b>Giao hàng</b>. Nhân viên/quản trị chi nhánh không phân công shipper; sau khi shipper nhận đơn, chỉ shipper xác nhận hoàn tất.</div>'+
    '<section class="plate" style="margin-bottom:18px"><div class="row" style="margin-bottom:8px"><h2 class="h3 grow">Sẵn sàng giao — shipper đang nhận đơn</h2><span class="pill warn">'+readyOrders.length+' đơn</span></div>'+readyRows+'</section>'+
    '<section class="plate" style="margin-bottom:18px"><div class="row" style="margin-bottom:8px"><h2 class="h3 grow">Đang giao</h2><span class="pill terra">'+deliveringOrders.length+' đơn</span></div>'+
      (deliveringOrders.length?deliveringOrders.map(function(order){
        return '<div class="il" style="align-items:center;flex-wrap:wrap"><span><b class="mono">'+esc(order.code)+'</b> · '+esc(order.recipient_name)+
          '<div class="sub dim">'+esc(order.delivery_address)+' · '+esc(order.recipient_phone)+'</div>'+
          '<div class="sub">Shipper: <b>'+esc(order.shipper_name||'Chưa rõ')+'</b>'+(order.shipper_phone?' · '+esc(order.shipper_phone):'')+' · '+esc(order.payment_method_label)+'</div></span>'+
          '<span class="row" style="flex-wrap:nowrap"><b class="mono">'+money(order.total)+'</b><span class="pill mute">Chờ shipper xác nhận</span></span></div>';
      }).join(''):'<div class="empty">Chưa có đơn nào đang giao.</div>')+
    '</section>'+
    '<section class="plate"><div class="row" style="margin-bottom:8px"><h2 class="h3 grow">Đã hoàn thành</h2><span class="pill ok">'+completedOrders.length+' đơn</span></div>'+
      (completedOrders.length?completedOrders.map(function(order){
        var confirmCod=order.payment_method==='cod'&&order.payment_status!=='paid'?'<button class="btn sm ghost" data-act="bcodpaid" data-no="'+esc(order.code)+'">Xác nhận đã thu COD</button>':'';
        return '<div class="il" style="align-items:center;flex-wrap:wrap"><span><b class="mono">'+esc(order.code)+'</b> · '+esc(order.recipient_name)+'<div class="sub dim">'+esc(order.shipper_name||'')+' · '+esc(order.delivery_address)+'</div>'+(order.payment_method==='cod'&&order.payment_status!=='paid'?'<div class="sub">'+esc(order.payment_status_label)+'</div>':'')+'</span><span class="row" style="flex-wrap:nowrap"><b class="mono">'+money(order.total)+'</b>'+confirmCod+'</span></div>';
      }).join(''):'<div class="empty">Chưa có đơn hoàn thành.</div>')+
    '</section>';
}};
ACT.bclaimship=function(d){
  if(branchActionPending)return;
  if(!isDeliveryRole()){toast('Chỉ tài khoản shipper mới được nhận đơn.');return}
  branchAction('/api/branch/orders/'+encodeURIComponent(d.no)+'/claim-delivery/',undefined,'Đã nhận đơn — đơn chuyển sang Đang giao.');
};

/* ================= QUẢN LÝ THÀNH VIÊN CHI NHÁNH ================= */
var branchMembers = [];
var branchMembersStats = {};

function loadBranchMembers() {
  return branchRequest('/api/branch/members/', 'GET').then(function(payload) {
    branchMembers = payload.members || [];
    return branchMembers;
  }).catch(function(error) {
    branchMembers = [];
    throw error;
  });
}

function loadBranchMembersStats() {
  return branchRequest('/api/branch/members/stats/', 'GET').then(function(payload) {
    branchMembersStats = payload || {};
    return branchMembersStats;
  }).catch(function() {
    branchMembersStats = { total: 0, active: 0, inactive: 0, branch_admin: 0, branch_staff: 0, delivery: 0 };
  });
}

function hrSectionHead(title, sub, badge) {
  return '<div class="hr-head"><div><h2 class="h3">' + title + '</h2><div class="hr-sub">' + sub + '</div></div>' + (badge || '') + '</div>';
}

/* ----- Component: KPI Cards ----- */
function renderKpiCards() {
  var stats = branchMembersStats;
  var cards = [
    { label: 'Tổng nhân viên', value: stats.total || 0, icon: 'user', cls: 'info' },
    { label: 'Quản trị', value: stats.branch_admin || 0, icon: 'user', cls: 'primary' },
    { label: 'Nhân viên', value: stats.branch_staff || 0, icon: 'user', cls: 'success' },
    { label: 'Giao hàng', value: stats.delivery || 0, icon: 'truck', cls: 'warn' }
  ];
  return '<div class="kpi-row">' + cards.map(function(c) {
    return '<div class="kpi-card' + (c.cls ? ' ' + c.cls : '') + '"><div class="kpi-icon" aria-hidden="true">' + ic(c.icon) + '</div><div class="kpi-value">' + c.value + '</div><div class="kpi-label">' + c.label + '</div></div>';
  }).join('') + '</div>';
}

/* ----- Component: Bảng gộp Thành viên & Lương tháng ----- */
function renderMemberActionButtons(m, currentUserId) {
  if (!m || m._fromPayroll) return '';
  var isAdmin = app.getAttribute('data-user-role') === 'branch_admin';
  if (!isAdmin) return '';
  var self = Number(m.id) === Number(currentUserId);
  var isLastAdmin = m.role === 'branch_admin' && (branchMembersStats.branch_admin || 0) <= 1;
  var canChangeRole = !self && !(isLastAdmin && m.role === 'branch_admin');
  var canDelete = !self && !isLastAdmin;
  var actions = [];
  if (canChangeRole) {
    actions.push('<button type="button" class="btn sm ghost" data-act="change-role" data-id="' + m.id + '" data-role="' + esc(m.role) + '" title="Đổi vai trò" aria-label="Đổi vai trò ' + esc(m.username) + '">' + ic('edit') + '</button>');
  }
  if (canDelete) {
    actions.push('<button type="button" class="btn sm ghost danger" data-act="remove-member" data-id="' + m.id + '" title="Xóa nhân viên" aria-label="Xóa nhân viên ' + esc(m.username) + '">' + ic('trash') + '</button>');
  }
  return actions.join('');
}

function renderStaffTable() {
  var currentUserId = parseInt(app.getAttribute('data-user-id') || '-1');
  var period = ensurePayrollPeriod();
  function num(v) { return parseFloat(v) || 0; }

  // Ghép danh sách thành viên với bảng lương của kỳ đang chọn theo staff_id.
  var payrollByStaff = {};
  (branchPayrolls || []).forEach(function(p) {
    if (p && p.staff_id != null) payrollByStaff[String(p.staff_id)] = p;
  });
  var mergedRows = [];
  var seen = {};
  (branchMembers || []).forEach(function(m) {
    var key = String(m.id);
    seen[key] = true;
    mergedRows.push({ member: m, payroll: payrollByStaff[key] || null });
  });
  (branchPayrolls || []).forEach(function(p) {
    var key = String(p.staff_id);
    if (seen[key]) return;
    seen[key] = true;
    mergedRows.push({
      member: {
        id: p.staff_id, username: p.username || '', full_name: p.full_name || p.staff_name || p.username || '',
        role: p.role || '', phone: '', email: '', is_active: true, _fromPayroll: true
      },
      payroll: p
    });
  });

  var toolbar = renderPayrollToolbar(period);
  if (!mergedRows.length) {
    return '<section class="plate">' + toolbar +
      '<div class="empty-state" style="border:0;box-shadow:none;padding:44px 20px"><div class="empty-icon">' + ic('user') + '</div><p>Chưa có thành viên nào trong chi nhánh.</p><button class="btn terra" data-act="open-add-modal">+ Thêm thành viên đầu tiên</button></div>' +
    '</section>';
  }

  var rows = mergedRows.map(function(entry) {
    var m = entry.member;
    var active = m.is_active !== false;
    var payroll = entry.payroll;

    var roleBadgeClass = m.role === 'branch_admin' ? 'badge-primary' : (m.role === 'branch_staff' ? 'badge-success' : 'badge-info');
    var roleBadge = '<span class="badge ' + roleBadgeClass + '">' + branchRoleBadgeHtml(m.role) + '</span>';
    var statusBadge = active ? '<span class="badge badge-success">Hoạt động</span>' : '<span class="badge badge-danger">Tạm khóa</span>';

    var displayName = m.full_name && m.full_name !== m.username ? esc(m.full_name) : esc(m.username || '—');
    var metaParts = [];
    if (m.username && m.full_name && m.full_name !== m.username) metaParts.push(esc(m.username));
    if (m.email) metaParts.push(esc(m.email));
    var metaLine = metaParts.length ? metaParts.join(' · ') : '—';
    var avatarSource = m.full_name || m.username || '?';
    var phone = m.phone ? esc(m.phone) : '—';

    var salaryCells = '';
    var salaryStatus = '';
    var salaryActions = '';
    if (!active) {
      salaryCells = '<td class="tr mono dim">—</td><td class="tr mono dim">—</td><td class="tr mono dim">—</td><td class="tr mono dim">—</td>';
      salaryStatus = '<span class="dim" style="font-size:12px">Không tính lương</span>';
    } else {
      if (!payroll) {
        payroll = {
          id: null, staff_id: m.id, username: m.username, full_name: m.full_name, role: m.role,
          period: period, base_salary: '0', allowance: '0', deduction: '0', net_salary: '0',
          status: 'pending', status_display: 'Chờ duyệt', notes: '', is_existing: false
        };
      }
      var existing = !!(payroll.is_existing && payroll.id);
      var status = existing ? (payroll.status || 'pending') : 'draft';
      var statusPill = existing
        ? '<span class="pill ' + payrollStatusClass(status) + '">' + esc(payroll.status_display || status) + '</span>'
        : '<span class="pill warn">Chưa chốt</span>';
      var noteLine = payroll.notes ? '<div class="sub" style="max-width:200px;white-space:normal;line-height:1.35;margin-top:3px">' + esc(payroll.notes) + '</div>' : '';
      salaryCells = '<td class="tr mono">' + money(num(payroll.base_salary)) + '</td>' +
        '<td class="tr mono">' + money(num(payroll.allowance)) + '</td>' +
        '<td class="tr mono">' + money(num(payroll.deduction)) + '</td>' +
        '<td class="tr mono"><b>' + money(num(payroll.net_salary)) + '</b></td>';
      salaryStatus = statusPill + noteLine;
      salaryActions = payrollStatusActions(payroll);
    }

    var memberActions = renderMemberActionButtons(m, currentUserId);
    var actionParts = [];
    if (salaryActions) actionParts.push(salaryActions);
    if (memberActions) actionParts.push(memberActions);
    var actionHtml = actionParts.length
      ? '<div class="hr-actions">' + actionParts.join('<span class="hr-action-sep" aria-hidden="true"></span>') + '</div>'
      : '<span class="dim">—</span>';

    return '<tr data-id="' + m.id + '">' +
      '<td class="col-user">' +
        '<div class="user-cell">' +
          '<div class="user-avatar">' + esc(avatarSource.charAt(0).toUpperCase()) + '</div>' +
          '<div class="user-info">' +
            '<div class="user-name">' + displayName + '</div>' +
            '<div class="user-meta">' + metaLine + '</div>' +
          '</div>' +
        '</div>' +
      '</td>' +
      '<td class="col-role">' + roleBadge + '</td>' +
      '<td class="col-phone">' + phone + '</td>' +
      '<td class="col-status">' + statusBadge + '</td>' +
      salaryCells +
      '<td class="col-paystatus">' + salaryStatus + '</td>' +
      '<td class="col-actions">' + actionHtml + '</td>' +
    '</tr>';
  }).join('');

  return '<section class="plate">' +
    toolbar +
    '<div class="table-wrap hr-table-wrap">' +
      '<table class="tbl hr-table hr-payroll-table" role="grid">' +
        '<thead>' +
          '<tr>' +
            '<th scope="col">Nhân viên</th>' +
            '<th scope="col">Vai trò</th>' +
            '<th scope="col">Số điện thoại</th>' +
            '<th scope="col">Trạng thái</th>' +
            '<th scope="col" class="tr">Lương cơ bản</th>' +
            '<th scope="col" class="tr">Phụ cấp/thưởng</th>' +
            '<th scope="col" class="tr">Khấu trừ</th>' +
            '<th scope="col" class="tr">Thực lĩnh</th>' +
            '<th scope="col" class="col-paystatus">Trạng thái lương / Ghi chú</th>' +
            '<th scope="col" class="col-actions">Thao tác</th>' +
          '</tr>' +
        '</thead>' +
        '<tbody>' + rows + '</tbody>' +
      '</table>' +
    '</div>' +
  '</section>';
}

/* ----- Component: Add Staff Modal ----- */
function renderAddStaffModal() {
  return '<div class="modal-overlay" id="add-staff-modal" role="dialog" aria-modal="true" aria-labelledby="add-staff-title" hidden>' +
    '<div class="modal">' +
      '<div class="modal-header">' +
        '<h2 id="add-staff-title">Thêm thành viên mới</h2>' +
        '<button class="modal-close" data-act="close-add-modal" aria-label="Đóng">' + ic('x') + '</button>' +
      '</div>' +
      '<form id="add-staff-form" class="modal-body" novalidate>' +
        '<div class="form-row">' +
          '<div class="form-group">' +
            '<label for="add-username">Tên đăng nhập <span class="req">*</span></label>' +
            '<input type="text" id="add-username" name="username" class="in" required autocomplete="username" placeholder="vd: nguyenvana">' +
            '<span class="form-error" id="err-username"></span>' +
          '</div>' +
          '<div class="form-group">' +
            '<label for="add-fullname">Họ tên <span class="req">*</span></label>' +
            '<input type="text" id="add-fullname" name="full_name" class="in" required autocomplete="name" placeholder="Nguyễn Văn A">' +
            '<span class="form-error" id="err-fullname"></span>' +
          '</div>' +
        '</div>' +
        '<div class="form-row">' +
          '<div class="form-group">' +
            '<label for="add-role">Vai trò <span class="req">*</span></label>' +
            '<select id="add-role" name="role" class="in" required>' +
              '<option value="">Chọn vai trò</option>' +
              '<option value="branch_staff">Nhân viên chi nhánh</option>' +
              '<option value="delivery">Nhân viên giao hàng</option>' +
              '<option value="branch_admin">Quản trị chi nhánh</option>' +
            '</select>' +
            '<span class="form-error" id="err-role"></span>' +
          '</div>' +
          '<div class="form-group">' +
            '<label for="add-phone">Số điện thoại</label>' +
            '<input type="tel" id="add-phone" name="phone" class="in" autocomplete="tel" placeholder="0901234567">' +
            '<span class="form-error" id="err-phone"></span>' +
          '</div>' +
        '</div>' +
        '<div class="form-row">' +
          '<div class="form-group">' +
            '<label for="add-email">Email</label>' +
            '<input type="email" id="add-email" name="email" class="in" autocomplete="email" placeholder="email@domain.com">' +
            '<span class="form-error" id="err-email"></span>' +
          '</div>' +
          '<div class="form-group">' +
            '<label for="add-password">Mật khẩu tạm</label>' +
            '<input type="password" id="add-password" name="password" class="in" autocomplete="new-password" placeholder="Ít nhất 6 ký tự">' +
            '<span class="form-hint">Để trống để hệ thống tự sinh mật khẩu (hiển thị một lần sau khi tạo)</span>' +
            '<span class="form-error" id="err-password"></span>' +
          '</div>' +
        '</div>' +
        '<div class="form-note">Tài khoản mới sẽ được gán vào chi nhánh hiện tại và đăng nhập tại cổng nội bộ <strong>/login/</strong>.</div>' +
      '</form>' +
      '<div class="modal-footer">' +
        '<button type="button" class="btn ghost" data-act="close-add-modal">Hủy</button>' +
        '<button type="button" class="btn terra" data-act="submit-add-staff" id="btn-submit-add">Lưu</button>' +
      '</div>' +
    '</div>' +
  '</div>';
}

/* ----- Component: Add Staff Success Modal (thông tin đăng nhập một lần) ----- */
function renderAddStaffResultModal() {
  return '<div class="modal-overlay" id="add-staff-result-modal" role="dialog" aria-modal="true" aria-labelledby="add-staff-result-title" hidden>' +
    '<div class="modal modal-sm">' +
      '<div class="modal-header">' +
        '<h2 id="add-staff-result-title">Đã tạo tài khoản</h2>' +
        '<button class="modal-close" data-act="close-add-result-modal" aria-label="Đóng">' + ic('x') + '</button>' +
      '</div>' +
      '<div class="modal-body" id="add-staff-result-body"></div>' +
      '<div class="modal-footer">' +
        '<button type="button" class="btn terra" data-act="close-add-result-modal">Đã hiểu, đóng</button>' +
      '</div>' +
    '</div>' +
  '</div>';
}

/* ----- Component: Change Role Modal ----- */
function renderChangeRoleModal() {
  return '<div class="modal-overlay" id="change-role-modal" role="dialog" aria-modal="true" aria-labelledby="change-role-title" hidden>' +
    '<div class="modal modal-sm">' +
      '<div class="modal-header">' +
        '<h2 id="change-role-title">Đổi vai trò nhân viên</h2>' +
        '<button class="modal-close" data-act="close-change-role-modal" aria-label="Đóng">' + ic('x') + '</button>' +
      '</div>' +
      '<form id="change-role-form" class="modal-body" novalidate>' +
        '<input type="hidden" id="change-role-user-id" name="user_id">' +
        '<div class="form-group">' +
          '<label for="change-role-select">Vai trò mới <span class="req">*</span></label>' +
          '<select id="change-role-select" name="role" class="in" required>' +
            '<option value="branch_staff">Nhân viên chi nhánh</option>' +
            '<option value="delivery">Nhân viên giao hàng</option>' +
            '<option value="branch_admin">Quản trị chi nhánh</option>' +
          '</select>' +
          '<span class="form-error" id="err-change-role"></span>' +
        '</div>' +
        '<div class="form-note warn">Lưu ý: Không thể tự đổi vai trò mình, và không thể hạ cấp admin cuối cùng của chi nhánh.</div>' +
      '</form>' +
      '<div class="modal-footer">' +
        '<button type="button" class="btn ghost" data-act="close-change-role-modal">Hủy</button>' +
        '<button type="button" class="btn terra" data-act="submit-change-role" id="btn-submit-change-role">Lưu thay đổi</button>' +
      '</div>' +
    '</div>' +
  '</div>';
}

/* ----- Main View: gộp Quản lý thành viên + Lương tháng ----- */
V['b-hr'] = {
  dj: ['/api/branch/members/ + /api/branch/payroll/', 'branch/hr.html', 'Nhân sự & lương chi nhánh'],
  html: function() {
    // Guard: chỉ branch_admin mới được quản lý nhân sự và lương
    if (!isBranchAdminRole()) {
      return branchAccessDenied('Nhân sự & lương chi nhánh', 'Chỉ quản trị chi nhánh (branch_admin) mới được phép truy cập trang nhân sự và lương tháng.');
    }

    var stats = branchMembersStats || {};
    var memberBadge = '<span class="pill ' + ((stats.inactive || 0) > 0 ? 'warn' : 'ok') + '">' + (stats.active || 0) + '/' + (stats.total || 0) + ' đang hoạt động</span>';
    var headerActions = '<div class="row" style="gap:8px;flex-wrap:wrap">' +
      '<button class="btn ghost" data-act="open-payroll-modal" id="btn-add-payroll">' + ic('cash') + '<span>Cấu hình lương</span></button>' +
      '<button class="btn terra" data-act="open-add-modal" id="btn-add-staff">' + ic('plus') + '<span>Thêm nhân viên</span></button>' +
    '</div>';

    return ph('NHÂN SỰ & LƯƠNG', 'Đội ngũ và <span class="it">lương tháng</span>', headerActions) +
      hrSectionHead(
        'Thành viên & lương tháng',
        'Mỗi dòng là một thành viên: thông tin tài khoản, vai trò, trạng thái và lương của kỳ đang chọn. Thêm, đổi vai trò hoặc khóa tài khoản sẽ đồng bộ ngay với bảng lương.',
        memberBadge
      ) +
      renderKpiCards() +
      renderPayrollKpiCards() +
      renderStaffTable() +
      renderAddStaffModal() +
      renderAddStaffResultModal() +
      renderChangeRoleModal() +
      renderPayrollModal();
  }
};
// Tương thích các đường dẫn hash cũ trước khi gộp tab (#b-members, #b-payroll).
V['b-members'] = V['b-hr'];
V['b-payroll'] = V['b-hr'];

function branchReloadPayroll(){
  var period = ensurePayrollPeriod();
  return Promise.all([
    loadBranchMembers().catch(function(error) { console.error('Lỗi tải thành viên:', error); }),
    loadBranchMembersStats(),
    loadBranchPayroll(period),
    loadBranchPayrollStats(period)
  ]);
}

function payrollStatusClass(status) {
  return status === 'paid' ? 'ok' : (status === 'approved' ? 'terra' : (status === 'rejected' ? 'bad' : 'warn'));
}

function payrollStatusActions(payroll) {
  if (!payroll || !payroll.is_existing || !payroll.id) {
    return '<button class="btn sm ghost" data-act="open-payroll-modal" data-staff="' + esc(String(payroll ? payroll.staff_id : '')) + '" data-period="' + esc(String(payroll ? payroll.period : '')) + '">Chốt lương</button>';
  }
  var id = esc(String(payroll.id));
  var buttons = [];
  if (payroll.status === 'pending') {
    buttons.push('<button class="btn sm terra" data-act="payroll-status" data-id="' + id + '" data-st="approved">Duyệt</button>');
    buttons.push('<button class="btn sm ghost" data-act="payroll-status" data-id="' + id + '" data-st="rejected">Từ chối</button>');
  } else if (payroll.status === 'approved') {
    buttons.push('<button class="btn sm terra" data-act="payroll-status" data-id="' + id + '" data-st="paid">Đã trả</button>');
    buttons.push('<button class="btn sm ghost" data-act="payroll-status" data-id="' + id + '" data-st="rejected">Từ chối</button>');
  } else if (payroll.status === 'rejected') {
    buttons.push('<button class="btn sm ghost" data-act="payroll-status" data-id="' + id + '" data-st="pending">Chờ duyệt lại</button>');
  } else {
    buttons.push('<span class="dim">Đã chốt</span>');
  }
  if (payroll.status === 'pending' || payroll.status === 'rejected') {
    buttons.push('<button class="btn sm ghost" data-act="open-payroll-modal" data-staff="' + esc(String(payroll.staff_id)) + '" data-period="' + esc(String(payroll.period)) + '">Sửa</button>');
  }
  return '<span class="row" style="flex-wrap:wrap;gap:6px">' + buttons.join('') + '</span>';
}

function renderPayrollKpiCards() {
  var stats = branchPayrollStats || {};
  function num(v) { return parseFloat(v) || 0; }
  var kpis = [
    ['Quỹ lương đã tạo', money(num(stats.total_payroll_fund)), (stats.total_staff_with_payroll || 0) + ' bản ghi lương'],
    ['Đã thanh toán', money(num(stats.paid_amount)), (stats.paid_count || 0) + ' nhân viên'],
    ['Chờ duyệt', money(num(stats.pending_amount)), (stats.pending_count || 0) + ' nhân viên'],
    ['Chưa chốt lương', (stats.staff_without_payroll || 0) + ' NV', 'Dự kiến ' + money(num(stats.potential_total_fund))]
  ];
  return '<div class="bento hr-payroll-kpis">' + kpis.map(function(kpi) {
    return '<div class="plate s3"><div class="kpi"><span class="cap">' + kpi[0] + '</span><span class="num">' + kpi[1] + '</span><span class="dim" style="font-size:12px">' + kpi[2] + '</span></div></div>';
  }).join('') + '</div>';
}

function renderPayrollToolbar(period) {
  period = period || ensurePayrollPeriod();
  var stats = branchPayrollStats || {};
  var periodOptions = payrollPeriodOptions().map(function(value) {
    return '<option value="' + value + '"' + (value === period ? ' selected' : '') + '>' + payrollPeriodLabel(value) + '</option>';
  }).join('');
  return '<div class="hr-payroll-toolbar">' +
    '<label class="cap" for="payroll-period" style="margin:0">Kỳ lương</label>' +
    '<select id="payroll-period" class="in" data-in="payrollperiod" aria-label="Kỳ lương">' + periodOptions + '</select>' +
    '<button class="btn ghost sm" data-act="payroll-refresh">Làm mới</button>' +
    '<a class="btn ghost sm" href="/api/branch/payroll/export/?period=' + encodeURIComponent(period) + '" download>' + ic('box') + 'Xuất CSV</a>' +
    '<span class="grow"></span>' +
    '<span class="dim" style="font-size:12px">' + (stats.paid_count || 0) + ' đã trả · ' + (stats.approved_count || 0) + ' đã duyệt · ' + (stats.rejected_count || 0) + ' từ chối</span>' +
  '</div>';
}

/* ----- Actions ----- */
ACT['open-add-modal'] = function() {
  var modal = $('#add-staff-modal');
  if (modal) {
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
    // Focus first input
    setTimeout(function() { $('#add-username')?.focus(); }, 50);
  }
};

ACT['close-add-modal'] = function() {
  var modal = $('#add-staff-modal');
  if (modal) {
    modal.hidden = true;
    document.body.style.overflow = '';
    // Reset form
    var form = $('#add-staff-form');
    if (form) form.reset();
    // Clear errors
    $$('.form-error', modal).forEach(function(el) { el.textContent = ''; });
    $$('.in', modal).forEach(function(el) { el.classList.remove('error'); });
  }
};

ACT['close-add-result-modal'] = function() {
  var modal = $('#add-staff-result-modal');
  if (modal) {
    modal.hidden = true;
    document.body.style.overflow = '';
    var body = $('#add-staff-result-body');
    if (body) body.innerHTML = '';
  }
};

function showAddStaffResult(member, role, loginPassword, generated) {
  var modal = $('#add-staff-result-modal');
  var body = $('#add-staff-result-body');
  if (!modal || !body) return;
  var username = (member && member.username) || '';
  var roleText = branchRoleLabel((member && member.role) || role);
  var row = function(label, value) {
    return '<div class="cred-row"><span class="cred-key">' + label + '</span><code class="cred-val">' + esc(String(value)) + '</code></div>';
  };
  body.innerHTML =
    '<p class="ship-sub">Tài khoản <strong>' + esc(username) + '</strong> (' + esc(roleText) + ') đã sẵn sàng để đăng nhập.</p>' +
    '<div class="cred-box">' +
      row('Tên đăng nhập', username) +
      row('Mật khẩu', loginPassword) +
      row('Cổng đăng nhập', '/login/') +
    '</div>' +
    '<div class="form-note' + (generated ? ' warn' : '') + '">' +
      (generated
        ? 'Mật khẩu này do hệ thống tự sinh và chỉ hiển thị một lần. Hãy sao chép và gửi cho nhân viên.'
        : 'Hãy gửi tài khoản và mật khẩu trên cho nhân viên.') +
      ' Tài khoản nội bộ đăng nhập tại <strong>/login/</strong>, không đăng nhập ở trang khách hàng.' +
    '</div>';
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
  var closeBtn = modal.querySelector('.modal-close');
  if (closeBtn) setTimeout(function() { closeBtn.focus(); }, 50);
}

ACT['open-payroll-modal'] = function(d) {
  if (!isBranchAdminRole()) { toast('Chỉ quản trị chi nhánh mới được cấu hình lương.'); return; }
  var modal = $('#payroll-modal');
  if (!modal) return;
  branchPayrollModalCache = {};
  branchPayrollFormSeq++;
  var presetPeriod = d && /^\d{4}-\d{2}$/.test(d.period || '') ? d.period : ensurePayrollPeriod();
  var presetStaff = d && d.staff ? String(d.staff) : '';
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
  var periodSelect = $('#payroll-period-modal');
  var staffSelect = $('#payroll-staff');
  populatePayrollPeriodOptions(periodSelect, presetPeriod);
  populatePayrollStaffOptions(presetStaff);
  if (staffSelect) staffSelect.onchange = function() { prefillPayrollForm(); };
  if (periodSelect) periodSelect.onchange = function() { prefillPayrollForm(); };
  var ready = branchMembers.length ? Promise.resolve() : loadBranchMembers().catch(function(error) { console.error('Lỗi tải thành viên:', error); });
  ready.then(function() {
    populatePayrollStaffOptions(presetStaff);
    prefillPayrollForm();
    setTimeout(function() { if (periodSelect && document.body.contains(periodSelect)) periodSelect.focus(); }, 30);
  });
};

ACT['close-payroll-modal'] = function() {
  branchPayrollFormSeq++;
  var modal = $('#payroll-modal');
  if (modal) modal.hidden = true;
  document.body.style.overflow = '';
  var form = $('#payroll-form');
  if (form) form.reset();
  var saveBtn = $('#btn-payroll-save');
  if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = 'Lưu cấu hình'; }
};

ACT['payroll-save'] = function() {
  if (!isBranchAdminRole()) { toast('Chỉ quản trị chi nhánh mới được cấu hình lương.'); return; }
  var saveBtn = $('#btn-payroll-save');
  if (saveBtn && saveBtn.disabled) { toast('Bản ghi lương đã chốt, không thể chỉnh sửa.'); return; }
  var period = selectedPayrollModalPeriod();
  var staffId = selectedPayrollStaffId();
  var base = Math.round(Number($('#payroll-base').value));
  var allowance = Math.round(Number($('#payroll-allowance').value));
  var deduction = Math.round(Number($('#payroll-deduction').value));
  var notes = ($('#payroll-notes').value || '').trim();
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(period)) { toast('Vui lòng chọn tháng lương hợp lệ.'); return; }
  if (!staffId) { toast('Vui lòng chọn nhân viên.'); return; }
  if (!isFinite(base) || !isFinite(allowance) || !isFinite(deduction) || base < 0 || allowance < 0 || deduction < 0) { toast('Lương cơ bản, phụ cấp và khấu trừ phải là số nguyên không âm.'); return; }
  if (deduction > base + allowance) { toast('Khấu trừ không được lớn hơn tổng lương cơ bản và phụ cấp.'); return; }
  if (notes.length > 500) { toast('Ghi chú tối đa 500 ký tự.'); return; }
  var payload = { staff_id: Number(staffId), period: period, base_salary: base, allowance: allowance, deduction: deduction, notes: notes };
  if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = 'Đang lưu...'; }
  branchRequest('/api/branch/payroll/upsert/', 'POST', payload).then(function(res) {
    var payroll = (res && res.payroll) || {};
    toast('Đã ' + (res && res.created ? 'tạo' : 'cập nhật') + ' lương ' + (payroll.period_display || period) + ' cho ' + (payroll.full_name || payroll.username || 'nhân viên') + '.');
    S.payrollPeriod = period;
    ACT['close-payroll-modal']();
    return branchReloadPayroll().then(function() { render(); });
  }).catch(function(error) {
    toast(error.message || 'Không thể lưu cấu hình lương.');
    if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = 'Lưu cấu hình'; }
  });
};

ACT['payroll-status'] = function(d) {
  if (!isBranchAdminRole()) { toast('Chỉ quản trị chi nhánh mới được đổi trạng thái lương.'); return; }
  var id = d.id;
  var next = d.st;
  var payroll = (branchPayrolls || []).filter(function(p) { return String(p.id) === String(id); })[0];
  if (!payroll) { toast('Không tìm thấy bản ghi lương.'); return; }
  var labels = { approved: 'duyệt', paid: 'xác nhận đã thanh toán', rejected: 'từ chối', pending: 'chuyển lại chờ duyệt' };
  var verb = labels[next] || 'đổi trạng thái';
  if (!confirm('Bạn chắc chắn muốn ' + verb + ' lương ' + (payroll.period_display || '') + ' của ' + (payroll.full_name || payroll.username) + ' (' + money(parseFloat(payroll.net_salary) || 0) + ')?')) return;
  branchRequest('/api/branch/payroll/' + encodeURIComponent(id) + '/status/', 'PATCH', { status: next }).then(function(res) {
    var updated = (res && res.payroll) || {};
    toast('Đã chuyển trạng thái lương sang ' + (updated.status_display || next) + '.');
    return branchReloadPayroll().then(function() { render(); });
  }).catch(function(error) {
    toast(error.message || 'Không thể đổi trạng thái lương.');
  });
};

INP.payrollperiod = function(v) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(v || '')) return;
  S.payrollPeriod = v;
  branchPayrolls = [];
  branchPayrollStats = {};
  var period = v;
  Promise.all([loadBranchPayroll(period), loadBranchPayrollStats(period)]).then(function() {
    if (S.payrollPeriod === period) render();
  });
};

ACT['payroll-refresh'] = function() {
  if (!isBranchAdminRole()) { toast('Chỉ quản trị chi nhánh mới được xem lương.'); return; }
  branchReloadPayroll().then(function() { render(); });
};

ACT['submit-add-staff'] = function() {
  var form = $('#add-staff-form');
  var btn = $('#btn-submit-add');
  var username = $('#add-username').value.trim();
  var fullName = $('#add-fullname').value.trim();
  var role = $('#add-role').value;
  var phone = $('#add-phone').value.trim();
  var email = $('#add-email').value.trim();
  var password = $('#add-password').value;

  // Client-side validation
  var hasError = false;
  function showError(fieldId, msg) {
    var el = $('#' + fieldId);
    var errEl = $('#err-' + fieldId.replace('add-', ''));
    if (el) el.classList.add('error');
    if (errEl) errEl.textContent = msg;
    hasError = true;
  }
  function clearError(fieldId) {
    var el = $('#' + fieldId);
    var errEl = $('#err-' + fieldId.replace('add-', ''));
    if (el) el.classList.remove('error');
    if (errEl) errEl.textContent = '';
  }

  ['add-username', 'add-fullname', 'add-role', 'add-phone', 'add-email', 'add-password'].forEach(clearError);

  if (!username) showError('add-username', 'Vui lòng nhập tên đăng nhập');
  else if (username.length < 3) showError('add-username', 'Tên đăng nhập tối thiểu 3 ký tự');

  if (!fullName) showError('add-fullname', 'Vui lòng nhập họ tên');

  if (!role) showError('add-role', 'Vui lòng chọn vai trò');

  if (phone && !/^[0-9]{10,11}$/.test(phone)) showError('add-phone', 'Số điện thoại không hợp lệ (10-11 số)');

  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) showError('add-email', 'Email không hợp lệ');

  if (password && password.length < 6) showError('add-password', 'Mật khẩu tối thiểu 6 ký tự');
  else if (password.length > 128) showError('add-password', 'Mật khẩu tối đa 128 ký tự');

  if (hasError) return;

  // Loading state
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span> Đang lưu...';

  var payload = {
    username: username,
    full_name: fullName,
    role: role,
    phone: phone || null,
    email: email || null,
    password: password || null
  };

  branchRequest('/api/branch/members/add/', 'POST', payload).then(function(res) {
    var member = (res && res.member) || {};
    var generated = !!(res && res.generated_password);
    var loginPassword = (res && res.temporary_password) || password;
    toast('Đã thêm thành viên ' + (member.username || username) + ' (' + branchRoleLabel(member.role || role) + ').');
    ACT['close-add-modal']();
    btn.disabled = false;
    btn.innerHTML = 'Lưu';
    // Tải lại danh sách, thống kê và bảng lương rồi mới render + mở hộp thông
    // tin đăng nhập (render dựng lại DOM nên modal phải được mở sau render).
    return branchReloadPayroll().then(function() {
      render();
      showAddStaffResult(member, role, loginPassword, generated);
    });
  }).catch(function(e) {
    toast(e.message || 'Không thể thêm thành viên.');
    btn.disabled = false;
    btn.innerHTML = 'Lưu';
  });
};

ACT['change-role'] = function(d) {
  var modal = $('#change-role-modal');
  var select = $('#change-role-select');
  var userId = d.id;
  var currentRole = d.role;

  if (modal && select) {
    $('#change-role-user-id').value = userId;
    select.value = currentRole;
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
    setTimeout(function() { select.focus(); }, 50);
  }
};

ACT['close-change-role-modal'] = function() {
  var modal = $('#change-role-modal');
  if (modal) {
    modal.hidden = true;
    document.body.style.overflow = '';
    $('#err-change-role').textContent = '';
    $('#change-role-select').classList.remove('error');
  }
};

ACT['submit-change-role'] = function() {
  var userId = $('#change-role-user-id').value;
  var newRole = $('#change-role-select').value;
  var btn = $('#btn-submit-change-role');

  if (!userId || !newRole) return;

  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span> Đang lưu...';

  branchRequest('/api/branch/members/' + userId + '/change-role/', 'PATCH', { role: newRole }).then(function(res) {
    toast('Đã đổi vai trò thành ' + esc(branchRoleLabel(res.member.role)) + '.');
    ACT['close-change-role-modal']();
    return branchReloadPayroll();
  }).then(function() {
    render();
  }).catch(function(e) {
    var err = e.message || 'Không thể đổi vai trò.';
    toast(err);
    $('#err-change-role').textContent = err;
    $('#change-role-select').classList.add('error');
  }).then(function() {
    btn.disabled = false;
    btn.innerHTML = 'Lưu thay đổi';
  });
};

ACT['remove-member'] = function(d) {
  if (app.getAttribute('data-user-role') !== 'branch_admin') return;
  var member = branchMembers.filter(function(m) { return m.id == d.id })[0];
  if (!member) { toast('Không tìm thấy thành viên.'); return }

  var currentUserId = parseInt(app.getAttribute('data-user-id') || '-1');
  if (member.id === currentUserId) { toast('Không thể xóa chính mình.'); return }

  var isLastAdmin = member.role === 'branch_admin' && branchMembersStats.branch_admin <= 1;
  if (isLastAdmin) { toast('Không thể xóa admin cuối cùng của chi nhánh.'); return }

  if (!confirm('Bạn chắc chắn muốn xóa ' + esc(member.username) + ' khỏi chi nhánh? Tài khoản sẽ bị khóa.')) return;

  branchRequest('/api/branch/members/' + d.id + '/remove/', 'DELETE').then(function() {
    toast('Đã xóa thành viên ' + esc(member.username) + '.');
    return branchReloadPayroll();
  }).then(function() {
    render();
  }).catch(function(e) {
    toast(e.message || 'Không thể xóa thành viên.');
  });
};

/* ================= QUẢN LÝ ĐƠN TẠI BÀN ================= */
V['b-dine-in']={dj:['/api/branch/dine-in-orders/','branch/dinein.html','Đơn tại bàn'],html:function(){
  if(!canManageBranchOps())return branchAccessDenied('Đơn tại bàn','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép xử lý đơn tại bàn.');
  var counts = { all: branchDineInOrders.length, serving: 0, served: 0, completed: 0, cancelled: 0 };
  branchDineInOrders.forEach(function(o) {
      if (o.status === 'pending' || o.status === 'preparing') counts.serving++;
      if (o.status === 'served') counts.served++;
      if (o.status === 'completed') counts.completed++;
      if (o.status === 'cancelled') counts.cancelled++;
  });

  var tabs = [
      ['all', 'Tất cả'],
      ['serving', 'Đang phục vụ'],
      ['served', 'Đã phục vụ'],
      ['completed', 'Hoàn thành'],
      ['cancelled', 'Đã hủy']
  ].map(function(tab) {
      return '<button class="chip '+(S.dineTab === tab[0] ? 'on' : '')+'" data-act="dinetab" data-t="'+tab[0]+'">'+tab[1]+'<span class="n">'+counts[tab[0]]+'</span></button>';
  }).join('');

  var filteredOrders = branchDineInOrders.filter(function(o) {
      if (S.dineTab === 'all') return true;
      if (S.dineTab === 'serving') return ['pending', 'preparing'].indexOf(o.status) > -1;
      if (S.dineTab === 'served') return o.status === 'served';
      if (S.dineTab === 'completed') return o.status === 'completed';
      if (S.dineTab === 'cancelled') return o.status === 'cancelled';
      return true;
  });

  var list = filteredOrders.map(function(order){
    var itemsHtml = order.items.map(function(i){
      return '<div class="il"><span>'+esc(i.name)+' <b class="mono">× '+i.quantity+'</b>'+(i.note?'<div class="sub">'+esc(i.note)+'</div>':'')+'</span><span class="mono">'+money(i.line_total)+'</span></div>';
    }).join('');
    
    var btnAction = '';
    if (order.status === 'pending') {
      btnAction = '<button class="btn terra sm blk" data-act="dine-status" data-id="'+order.id+'" data-st="preparing">Bếp nhận đơn</button>';
    } else if (order.status === 'preparing') {
      btnAction = '<button class="btn sm blk" data-act="dine-status" data-id="'+order.id+'" data-st="served">Đã phục vụ</button>';
    }

    return '<div class="plate" style="margin-bottom:16px">'+
      '<div class="row" style="border-bottom:1px solid var(--edge);padding-bottom:8px;margin-bottom:12px">'+
        '<div class="grow"><h3 class="h3" style="margin:0">'+esc(order.table_name)+'</h3><div class="mono dim" style="font-size:12px">'+esc(new Date(order.created_at).toLocaleTimeString('vi-VN'))+'</div></div>'+
        '<div class="tr">'+pill(esc(order.status_label), order.status==='pending'?'warn':(['served','completed'].indexOf(order.status)>-1?'ok':'terra'))+'</div>'+
      '</div>'+
      '<div class="col">'+itemsHtml+'</div>'+
      (order.note?'<div class="dim" style="margin-top:8px;font-size:13px;background:var(--paper-2);padding:8px;border-radius:4px">Ghi chú: '+esc(order.note)+'</div>':'')+
      '<div class="tot big" style="margin-top:12px"><span class="cap">Tổng</span><span class="num">'+money(order.total)+'</span></div>'+
      (btnAction?'<div class="row" style="margin-top:12px">'+btnAction+'</div>':'')+
    '</div>';
  }).join('');

  return ph('Đơn tại bàn', 'Phục vụ <span class="it">tại quán</span>')+
    '<div class="row" style="margin-bottom:16px">'+tabs+'</div>'+
    '<div class="row" style="margin-bottom:16px"><button class="btn ghost" data-act="refresh-dine">Làm mới</button></div>'+
    '<div class="grid-3" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;">'+(list||'<div class="empty">Chưa có đơn hàng nào trong mục này.</div>')+'</div>';
}};

ACT.dinetab = function(d) {
    S.dineTab = d.t;
    render();
};

ACT['refresh-dine']=function(){loadDineInOrders().then(function(){render()})};
ACT['dine-status']=function(d){
  branchRequest('/api/branch/dine-in-orders/'+d.id+'/status/','POST',{status:d.st}).then(function(){
    toast('Đã cập nhật trạng thái đơn.');
    loadDineInOrders().then(function(){render()});
  }).catch(function(e){toast(e.message)});
};

/* ================= QUẢN LÝ BÀN ================= */
V['b-tables']={dj:['/api/branch/tables/','branch/tables.html','Quản lý bàn'],html:function(){
  if(!canManageBranchOps())return branchAccessDenied('Quản lý bàn','Chỉ quản trị chi nhánh và nhân viên chi nhánh mới được phép quản lý bàn.');
  var list = branchTables.map(function(t){
    var activeOrders = branchDineInOrders.filter(function(o){ return o.table_name === t.name && ['pending','preparing','served'].indexOf(o.status) > -1; });
    var isOccupied = t.status === 'occupied' || activeOrders.length > 0;
    var color = isOccupied ? '#c0392b' : '#27ae60';
    var totalAmount = activeOrders.reduce(function(sum, o){ return sum + o.total; }, 0);
    var orderCountText = activeOrders.length > 0 ? '<br><span style="font-size:12px;color:var(--ink-2)">('+activeOrders.length+' đơn - '+money(totalAmount)+')</span>' : '';

    return '<div class="plate" style="text-align:center; border-top: 4px solid '+color+'">'+
      '<h3 class="h3" style="margin-bottom:8px">'+esc(t.name)+'</h3>'+
      '<div style="margin-bottom:12px; font-weight:bold; color:'+color+'">'+(isOccupied?'Có khách':'Trống') + orderCountText + '</div>'+
      '<button class="btn terra blk" data-act="table-dialog" data-id="'+t.id+'">Chi tiết & QR</button>'+
    '</div>';
  }).join('');

  return ph('Quản lý bàn', 'Sơ đồ <span class="it">bàn</span>', '<button class="btn terra" data-act="add-table">+ Thêm bàn mới</button>')+
    '<div class="grid-3" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:16px;">'+(list||'<div class="empty">Chưa có bàn nào.</div>')+'</div>';
}};

ACT['table-dialog'] = function(d) {
    var table = branchTables.filter(function(t){ return t.id == d.id })[0];
    if(!table) return;

    var activeOrders = activeTableOrders(table);
    var tableStatus = table.status === 'occupied' || activeOrders.length > 0 ? 'occupied' : 'empty';
    var tableStatusLabel = tableStatus === 'occupied' ? 'Có khách' : 'Trống';
    var invoicePrinted = tableStatus === 'occupied' && tableInvoiceWasPrinted(table, activeOrders);
    var totalAmount = activeOrders.reduce(function(sum, o){ return sum + o.total; }, 0);
    
    var itemsHtml = '';
    if(activeOrders.length > 0){
        var itemsMap = {};
        activeOrders.forEach(function(o) {
          o.items.forEach(function(item) {
            if (!itemsMap[item.name]) itemsMap[item.name] = { name: item.name, price: item.unit_price, qty: 0 };
            itemsMap[item.name].qty += item.quantity;
          });
        });
        itemsHtml = Object.keys(itemsMap).map(function(key) {
          var i = itemsMap[key];
          return '<div class="il"><span>'+esc(i.name)+' <b class="mono" style="color:var(--ink-2)">× '+i.qty+'</b></span><span class="mono">'+money(i.price * i.qty)+'</span></div>';
        }).join('');
    } else {
        itemsHtml = '<div class="empty" style="padding:20px 0">Bàn này chưa gọi món.</div>';
    }

    var qrUrl = window.location.origin + '/qr-menu/' + table.qr_code + '/';
    var qrImg = 'https://api.qrserver.com/v1/create-qr-code/?size=150x150&data=' + encodeURIComponent(qrUrl);

    var modalHtml = `
      <div id="table-dialog-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:9999;display:flex;align-items:center;justify-content:center;padding:20px; backdrop-filter: blur(2px);">
        <div style="background:var(--paper);color:var(--ink);border-radius:12px;width:100%;max-width:400px;padding:24px;box-shadow:0 8px 30px rgba(0,0,0,0.3);">
          
          <div class="row" style="margin-bottom:20px; border-bottom:1px solid var(--edge); padding-bottom:12px;">
            <h3 class="h3" style="margin:0;">Chi tiết ${esc(table.name)}</h3>
            <button id="close-table-modal" style="background:none;border:none;color:var(--ink);font-size:24px;cursor:pointer;line-height:1;">&times;</button>
          </div>

          <div class="row" style="margin-bottom:20px; align-items:flex-start;">
             <div style="flex:1;">
                <div class="cap" style="margin-bottom:8px">Trạng thái: ${pill(tableStatusLabel, tableStatus === 'empty' ? 'ok' : 'bad')}</div>
                ${tableStatus === 'empty'
                  ? `<button class="btn terra" style="width:100%; max-width:150px;" onclick="toggleTableStatus(${table.id}, '${tableStatus}')">Đón khách</button>`
                  : invoicePrinted
                    ? `<button id="table-primary-action" class="btn terra" style="width:100%; max-width:150px;" onclick="openTablePaymentDialog(${table.id})">Thanh toán</button>`
                    : `<button id="table-primary-action" class="btn terra" style="width:100%; max-width:150px;" onclick="openTableInvoice(${table.id})">In hóa đơn</button>`}
             </div>
             <div style="text-align:center;">
                <img src="${qrImg}" alt="QR" style="width:100px;height:100px;border-radius:8px;border:1px solid var(--edge); cursor:pointer;" onclick="window.open('${qrImg}')" title="Bấm để xem/phóng to mã QR">
                <div style="font-size:11px;color:var(--ink-2);margin-top:4px;">Quét để gọi món</div>
             </div>
          </div>

          <div class="cap" style="margin-bottom:8px">Món đã gọi</div>
          <div style="background:var(--paper-2);padding:12px;border-radius:8px;margin-bottom:20px; max-height:200px; overflow-y:auto; border:1px solid var(--edge);">
             ${itemsHtml}
             ${activeOrders.length > 0 ? `<div class="tot big" style="margin-top:12px; border-top:1px dashed var(--edge); padding-top:12px;"><span class="cap">Tổng cộng</span><span class="num" style="font-size:20px;color:var(--terra);font-weight:bold;">${money(totalAmount)}</span></div>` : ''}
          </div>

          <button class="btn ghost blk" onclick="document.getElementById('table-dialog-modal').remove()">Đóng</button>
        </div>
      </div>
    `;
    
    document.body.insertAdjacentHTML('beforeend', modalHtml);
    document.getElementById('close-table-modal').onclick = function() {
        document.getElementById('table-dialog-modal').remove();
    };
};

window.openTableInvoice = function(tableId) {
    var table = branchTables.filter(function(t){ return t.id == tableId })[0];
    if (!table) return;
    var activeOrders = activeTableOrders(table);
    if (!activeOrders.length) {
        toast('Bàn này không còn món cần thanh toán.');
        return;
    }
    if (tableInvoiceWasPrinted(table, activeOrders)) {
        window.openTablePaymentDialog(tableId);
        return;
    }

    var totalAmount = activeOrders.reduce(function(sum, order){ return sum + Number(order.total || 0); }, 0);
    var orderRefs = activeOrders.map(function(order){ return '#'+order.id; }).join(', ');
    var invoiceItems = [];
    activeOrders.forEach(function(order){
        order.items.forEach(function(item){invoiceItems.push(item)});
    });
    var dineInReceipt = {
        code: table.name+' · '+orderRefs,
        receiptTitle: 'HÓA ĐƠN TẠM TÍNH',
        customerSectionTitle: 'Thông tin bàn',
        nameLabel: 'Bàn',
        phoneLabel: 'Mã đơn',
        addressLabel: 'Hình thức',
        recipient_name: table.name,
        recipient_phone: orderRefs,
        delivery_address: 'Dùng tại quán',
        note: '',
        subtotal: totalAmount,
        delivery_fee: 0,
        total: totalAmount,
        payment_method_label: 'Chọn sau khi in hóa đơn',
        payment_status_label: 'Chưa thanh toán',
        created_at: new Date().toISOString(),
        items: invoiceItems
    };
    var invoiceSignature = tableInvoiceSignature(activeOrders);
    openOrderInvoice(dineInReceipt,function(){
        markTableInvoicePrinted(table, invoiceSignature);
        var action = document.getElementById('table-primary-action');
        if (action) {
            action.textContent = 'Thanh toán';
            action.onclick = function(){window.openTablePaymentDialog(tableId)};
        }
        toast('Đã in hóa đơn. Khi cần thu tiền, bấm “Thanh toán”.');
    });
};

function activeTableOrders(table) {
    return branchDineInOrders.filter(function(order) {
        return order.table_name === table.name && ['pending', 'preparing', 'served'].indexOf(order.status) > -1;
    });
}

function tableInvoiceStorageKey(table) {
    return 'mq-printed-table-invoice:' + table.qr_code;
}

function tableInvoiceSignature(activeOrders) {
    return JSON.stringify(activeOrders.slice().sort(function(a, b){return a.id - b.id}).map(function(order) {
        return {
            id: order.id,
            total: Number(order.total || 0),
            note: order.note || '',
            items: (order.items || []).map(function(item) {
                return [item.name, Number(item.quantity || 0), Number(item.unit_price || 0), item.note || ''];
            })
        };
    }));
}

function tableInvoiceWasPrinted(table, activeOrders) {
    var key = tableInvoiceStorageKey(table);
    var signature = tableInvoiceSignature(activeOrders);
    try {
        if (window.localStorage.getItem(key) === signature) return true;
    } catch (error) {}
    return branchPrintedTableInvoiceSignatures[key] === signature;
}

function markTableInvoicePrinted(table, signature) {
    var key = tableInvoiceStorageKey(table);
    branchPrintedTableInvoiceSignatures[key] = signature;
    try {
        window.localStorage.setItem(key, signature);
    } catch (error) {}
}

window.openTablePaymentDialog = function(tableId) {
    var table = branchTables.filter(function(t){ return t.id == tableId })[0];
    if (!table) return;
    var activeOrders = activeTableOrders(table);
    if (!activeOrders.length) {
        toast('Bàn này không còn đơn cần thanh toán.');
        return;
    }
    var totalAmount = activeOrders.reduce(function(sum, order){ return sum + Number(order.total || 0); }, 0);
    branchSelectedTablePaymentMethod = null;

    var modalHtml = `
      <div id="table-payment-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:10000;display:flex;align-items:center;justify-content:center;padding:20px;backdrop-filter:blur(2px);">
        <div style="background:var(--paper);color:var(--ink);border-radius:12px;width:100%;max-width:420px;padding:24px;box-shadow:0 8px 30px rgba(0,0,0,0.3);">
          <div class="row" style="margin-bottom:18px;border-bottom:1px solid var(--edge);padding-bottom:12px;">
            <h3 class="h3" style="margin:0;">Thanh toán ${esc(table.name)}</h3>
            <button id="close-table-payment-modal" type="button" style="background:none;border:none;color:var(--ink);font-size:24px;cursor:pointer;line-height:1;">&times;</button>
          </div>
          <div class="row" style="margin-bottom:18px;padding:12px;background:var(--paper-2);border-radius:8px;">
            <span class="cap">Tổng thanh toán</span>
            <b class="num" style="font-size:20px;color:var(--terra);">${money(totalAmount)}</b>
          </div>
          <div class="cap" style="margin-bottom:8px;">Chọn phương thức thanh toán</div>
          <div class="col" style="gap:8px;margin-bottom:12px;">
            <button id="table-payment-cash" type="button" class="btn ghost blk" aria-pressed="false" onclick="selectTablePaymentMethod('cash')">Trả tiền mặt</button>
            <button id="table-payment-qr" type="button" class="btn ghost blk" aria-pressed="false" onclick="selectTablePaymentMethod('qr')">Quét QR</button>
          </div>
          <div id="table-payment-selection" class="dim" style="font-size:12px;margin-bottom:14px;min-height:16px;" aria-live="polite">Vui lòng chọn phương thức thanh toán.</div>
          <button id="confirm-table-payment" type="button" class="btn terra blk" disabled onclick="confirmTablePayment(${table.id})">Xác nhận thanh toán</button>
          <button class="btn ghost blk" style="margin-top:8px;" type="button" onclick="document.getElementById('table-payment-modal').remove()">Đóng</button>
        </div>
      </div>
    `;
    document.body.insertAdjacentHTML('beforeend', modalHtml);
    document.getElementById('close-table-payment-modal').onclick = function() {
        document.getElementById('table-payment-modal').remove();
    };
};

window.selectTablePaymentMethod = function(method) {
    var methods = {
        cash: { id: 'table-payment-cash', label: 'Trả tiền mặt' },
        qr: { id: 'table-payment-qr', label: 'Quét QR' }
    };
    var selected = methods[method];
    if (!selected) return;
    branchSelectedTablePaymentMethod = method;

    Object.keys(methods).forEach(function(key) {
        var button = document.getElementById(methods[key].id);
        if (!button) return;
        button.classList.toggle('terra', key === method);
        button.classList.toggle('ghost', key !== method);
        button.setAttribute('aria-pressed', key === method ? 'true' : 'false');
    });

    var selection = document.getElementById('table-payment-selection');
    if (selection) selection.textContent = 'Đã chọn: ' + selected.label;
    var confirmButton = document.getElementById('confirm-table-payment');
    if (confirmButton) confirmButton.disabled = false;
};

function submitBranchSePayCheckout(checkout) {
    if (!checkout || !checkout.action || !checkout.fields) {
        throw new Error('Không nhận được dữ liệu thanh toán QR.');
    }
    var form = document.createElement('form');
    form.method = checkout.method || 'POST';
    form.action = checkout.action;
    Object.keys(checkout.fields).forEach(function(key) {
        var input = document.createElement('input');
        input.type = 'hidden';
        input.name = key;
        input.value = String(checkout.fields[key]);
        form.appendChild(input);
    });
    document.body.appendChild(form);
    form.submit();
}

window.confirmTablePayment = function(tableId) {
    if (!branchSelectedTablePaymentMethod) return;
    var paymentMethod = branchSelectedTablePaymentMethod;
    var confirmButton = document.getElementById('confirm-table-payment');
    var cashButton = document.getElementById('table-payment-cash');
    var qrButton = document.getElementById('table-payment-qr');
    if (confirmButton) {
        confirmButton.disabled = true;
        confirmButton.textContent = 'Đang xử lý thanh toán…';
    }
    if (cashButton) cashButton.disabled = true;
    if (qrButton) qrButton.disabled = true;
    branchRequest('/api/branch/tables/' + tableId + '/payment/', 'POST', {
        payment_method: paymentMethod
    }).then(function(payload) {
        if (paymentMethod === 'qr') {
            submitBranchSePayCheckout(payload.checkout);
            return;
        }
        var modal = document.getElementById('table-payment-modal');
        if (modal) modal.remove();
        var detailsModal = document.getElementById('table-dialog-modal');
        if (detailsModal) detailsModal.remove();
        toast('Đã thanh toán tiền mặt. Đơn đã hoàn thành.');
        return Promise.all([loadDineInOrders(), loadBranchTables()]).then(function(){ render(); });
    }).catch(function(error) {
        toast(error.message || 'Không thể hoàn tất thanh toán.');
        if (confirmButton) {
            confirmButton.disabled = false;
            confirmButton.textContent = 'Xác nhận thanh toán';
        }
        if (cashButton) cashButton.disabled = false;
        if (qrButton) qrButton.disabled = false;
    });
};

window.toggleTableStatus = function(tableId, currentStatus) {
    if (currentStatus !== 'empty') return;
    branchRequest('/api/branch/tables/' + tableId + '/', 'PATCH', { status: 'occupied' })
    .then(function(){
        toast('Đã đón khách vào bàn.');
        document.getElementById('table-dialog-modal').remove();
        loadBranchTables().then(function(){ render(); });
    }).catch(function(e){ toast(e.message); });
};

ACT['add-table']=function(){
    var name = prompt("Nhập tên bàn:");
  if(!name) return;
  branchRequest('/api/branch/tables/','POST',{name:name}).then(function(){
    toast('Đã tạo bàn '+name);
    loadBranchTables().then(function(){render()});
  }).catch(function(e){toast(e.message)});
};
ACT['del-table']=function(d){
  if(!confirm("Bạn chắc chắn muốn xóa bàn này? Thao tác không thể hoàn tác.")) return;
  branchRequest('/api/branch/tables/'+d.id+'/','DELETE').then(function(){
    toast('Đã xóa bàn.');
    loadBranchTables().then(function(){render()});
  }).catch(function(e){toast(e.message)});
};

function handleDineInPaymentReturn() {
  var params = new URLSearchParams(window.location.search);
  var result = params.get('dine_in_payment_result');
  var invoice = params.get('payment_invoice');
  if (!result || !invoice) return;

  var cleanUrl = new URL(window.location.href);
  cleanUrl.searchParams.delete('dine_in_payment_result');
  cleanUrl.searchParams.delete('payment_invoice');
  cleanUrl.searchParams.delete('table_id');
  window.history.replaceState({}, document.title, cleanUrl.pathname + cleanUrl.search + cleanUrl.hash);

  if (result !== 'success') {
    toast(result === 'cancel' ? 'Bạn đã hủy thanh toán QR.' : 'Thanh toán QR chưa hoàn tất.');
    return;
  }

  toast('Đang chờ SePay xác nhận thanh toán…');
  function checkPayment(attempt) {
    branchRequest('/api/branch/dine-in-payments/' + encodeURIComponent(invoice) + '/', 'GET')
      .then(function(payload) {
        if (payload.paid) {
          toast('SePay đã xác nhận thanh toán. Đơn đã hoàn thành.');
          return Promise.all([loadDineInOrders(), loadBranchTables()]).then(function(){ render(); });
        }
        if (payload.status === 'voided') {
          toast('Giao dịch QR đã bị hủy, đơn chưa hoàn thành.');
          return;
        }
        if (attempt < 20) {
          setTimeout(function(){ checkPayment(attempt + 1); }, 1500);
        } else {
          toast('SePay chưa xác nhận giao dịch. Đơn chỉ hoàn thành sau khi thanh toán được xác nhận.');
        }
      })
      .catch(function(error) {
        toast(error.message || 'Không kiểm tra được trạng thái thanh toán.');
      });
  }
  checkPayment(0);
}

/* ----- Payroll Helper Functions ----- */
function pad2(value) { return (value < 10 ? '0' : '') + value; }
function currentPeriodValue() { var d = new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1); }
function isValidPayrollPeriod(value) { return /^\d{4}-(0[1-9]|1[0-2])$/.test(String(value || '')); }
function ensurePayrollPeriod() {
  if (!isValidPayrollPeriod(S.payrollPeriod)) S.payrollPeriod = currentPeriodValue();
  return S.payrollPeriod;
}
function payrollPeriodLabel(period) {
  var match = /^(\d{4})-(\d{2})$/.exec(period || '');
  return match ? ('Tháng ' + match[2] + ' ' + match[1]) : (period || '');
}
function payrollPeriodOptions() {
  var today = new Date();
  var options = [];
  for (var i = 0; i < 24; i++) {
    var d = new Date(today.getFullYear(), today.getMonth() - i, 1);
    options.push(d.getFullYear() + '-' + pad2(d.getMonth() + 1));
  }
  var selected = ensurePayrollPeriod();
  if (options.indexOf(selected) === -1) {
    options.push(selected);
    options.sort().reverse();
  }
  return options;
}
function fetchBranchPayroll(period) {
  var target = period || ensurePayrollPeriod();
  return branchRequest('/api/branch/payroll/?period=' + encodeURIComponent(target), 'GET').then(function(payload) {
    return { period: target, payrolls: Array.isArray(payload && payload.payrolls) ? payload.payrolls : [] };
  });
}
function loadBranchPayroll(period) {
  var target = period || ensurePayrollPeriod();
  return fetchBranchPayroll(target).then(function(result) {
    if (target === ensurePayrollPeriod()) branchPayrolls = result.payrolls;
    return result;
  }).catch(function(error) {
    console.error('Lỗi tải bảng lương:', error);
    if (target === ensurePayrollPeriod()) branchPayrolls = [];
    return null;
  });
}
function loadBranchPayrollStats(period) {
  var target = period || ensurePayrollPeriod();
  return branchRequest('/api/branch/payroll/stats/?period=' + encodeURIComponent(target), 'GET').then(function(payload) {
    if (target === ensurePayrollPeriod()) branchPayrollStats = payload || {};
    return payload;
  }).catch(function(error) {
    console.error('Lỗi tải thống kê lương:', error);
    if (target === ensurePayrollPeriod()) branchPayrollStats = {};
    return null;
  });
}

function populatePayrollPeriodOptions(select, selected) {
  if (!select) return;
  var period = isValidPayrollPeriod(selected) ? selected : ensurePayrollPeriod();
  var options = payrollPeriodOptions();
  if (options.indexOf(period) === -1) {
    options.push(period);
    options.sort().reverse();
  }
  select.innerHTML = options.map(function(value) {
    return '<option value="' + value + '"' + (value === period ? ' selected' : '') + '>' + payrollPeriodLabel(value) + '</option>';
  }).join('');
  select.value = period;
}

function populatePayrollStaffOptions(selectedId) {
  var select = document.getElementById('payroll-staff');
  if (!select) return;
  var current = selectedId != null && selectedId !== '' ? String(selectedId) : String(select.value || '');
  var members = (branchMembers || []).filter(function(m) { return m && m.is_active; });
  select.innerHTML = '<option value="">Chọn nhân viên</option>' + members.map(function(m) {
    var name = m.full_name || m.username || '';
    var label = name + (m.username && m.username !== name ? ' (' + m.username + ')' : '') + (m.role ? ' · ' + branchRoleLabel(m.role) : '');
    return '<option value="' + esc(String(m.id)) + '"' + (String(m.id) === current ? ' selected' : '') + '>' + esc(label) + '</option>';
  }).join('');
  select.value = current;
  if (select.selectedIndex === -1) select.value = '';
}

function selectedPayrollModalPeriod() { var el = document.getElementById('payroll-period-modal'); return el ? el.value : ''; }
function selectedPayrollStaffId() { var el = document.getElementById('payroll-staff'); return el ? el.value : ''; }

function updatePayrollModalNote(html) {
  var note = document.getElementById('payroll-modal-note');
  if (note) note.innerHTML = html || '';
}

function applyPayrollFormRecord(record) {
  var baseEl = document.getElementById('payroll-base');
  var allowEl = document.getElementById('payroll-allowance');
  var dedEl = document.getElementById('payroll-deduction');
  var notesEl = document.getElementById('payroll-notes');
  var saveBtn = document.getElementById('btn-payroll-save');
  var locked = !!(record && (record.status === 'approved' || record.status === 'paid'));
  if (baseEl) baseEl.value = record ? Math.round(Number(record.base_salary) || 0) : 0;
  if (allowEl) allowEl.value = record ? Math.round(Number(record.allowance) || 0) : 0;
  if (dedEl) dedEl.value = record ? Math.round(Number(record.deduction) || 0) : 0;
  if (notesEl) notesEl.value = record ? (record.notes || '') : '';
  [baseEl, allowEl, dedEl, notesEl].forEach(function(el) { if (el) el.disabled = locked; });
  if (saveBtn) {
    saveBtn.disabled = locked;
    saveBtn.textContent = locked ? 'Đã chốt - không thể sửa' : 'Lưu cấu hình';
  }
  if (locked) {
    updatePayrollModalNote('<span class="dim">Bản ghi tháng này đang ở trạng thái <b>' + esc(record.status_display || record.status) + '</b> nên không thể chỉnh sửa. ' + (record.status === 'approved' ? 'Hãy dùng nút "Đã trả" hoặc "Từ chối" ở bảng lương.' : '') + '</span>');
  } else if (record && record.is_existing) {
    updatePayrollModalNote('<span class="dim">Đang chỉnh sửa bản ghi hiện có (' + esc(record.status_display || 'Chờ duyệt') + '). Lưu thay đổi sẽ giữ nguyên trạng thái duyệt.</span>');
  } else if (record) {
    updatePayrollModalNote('<span class="dim">Nhân viên chưa có bản ghi lương tháng này — lưu để tạo mới ở trạng thái Chờ duyệt.</span>');
  }
}

function prefillPayrollForm() {
  var period = selectedPayrollModalPeriod();
  var staffId = String(selectedPayrollStaffId() || '');
  if (!staffId) {
    applyPayrollFormRecord(null);
    updatePayrollModalNote('<span class="dim">Chọn nhân viên để điền dữ liệu lương.</span>');
    return;
  }
  var seq = ++branchPayrollFormSeq;
  function useRows(rows) {
    if (seq !== branchPayrollFormSeq) return;
    var record = null;
    (rows || []).forEach(function(row) { if (String(row.staff_id) === staffId) record = row; });
    applyPayrollFormRecord(record);
  }
  if (period === ensurePayrollPeriod()) { useRows(branchPayrolls); return; }
  if (branchPayrollModalCache[period]) { useRows(branchPayrollModalCache[period]); return; }
  updatePayrollModalNote('<span class="dim">Đang tải dữ liệu lương...</span>');
  fetchBranchPayroll(period).then(function(result) {
    branchPayrollModalCache[period] = result.payrolls;
    useRows(result.payrolls);
  }).catch(function(error) {
    if (seq !== branchPayrollFormSeq) return;
    applyPayrollFormRecord(null);
    updatePayrollModalNote('<span class="dim">' + esc(error.message || 'Không thể tải dữ liệu lương của kỳ này.') + '</span>');
  });
}

/* ----- Component: Payroll Modal ----- */
function renderPayrollModal() {
  return '<div class="modal-overlay" id="payroll-modal" role="dialog" aria-modal="true" aria-labelledby="payroll-modal-title" hidden>' +
    '<div class="modal modal-lg">' +
      '<div class="modal-header">' +
        '<h2 id="payroll-modal-title">Cấu hình lương tháng</h2>' +
        '<button type="button" class="modal-close" data-act="close-payroll-modal" aria-label="Đóng">' + ic('x') + '</button>' +
      '</div>' +
      '<form id="payroll-form" class="modal-body" novalidate>' +
        '<div class="form-row">' +
          '<div class="form-group">' +
            '<label for="payroll-period-modal">Tháng lương <span class="req">*</span></label>' +
            '<select id="payroll-period-modal" name="period" class="in" required></select>' +
          '</div>' +
          '<div class="form-group">' +
            '<label for="payroll-staff">Nhân viên <span class="req">*</span></label>' +
            '<select id="payroll-staff" name="staff_id" class="in" required><option value="">Chọn nhân viên</option></select>' +
          '</div>' +
        '</div>' +
        '<div class="form-row">' +
          '<div class="form-group">' +
            '<label for="payroll-base">Lương cơ bản</label>' +
            '<input type="number" id="payroll-base" name="base_salary" class="in" value="0" min="0" step="1">' +
          '</div>' +
          '<div class="form-group">' +
            '<label for="payroll-allowance">Phụ cấp/thưởng</label>' +
            '<input type="number" id="payroll-allowance" name="allowance" class="in" value="0" min="0" step="1">' +
          '</div>' +
          '<div class="form-group">' +
            '<label for="payroll-deduction">Khấu trừ</label>' +
            '<input type="number" id="payroll-deduction" name="deduction" class="in" value="0" min="0" step="1">' +
          '</div>' +
        '</div>' +
        '<div class="form-group" style="margin-top:8px">' +
          '<label for="payroll-notes">Ghi chú</label>' +
          '<input type="text" id="payroll-notes" name="notes" class="in" maxlength="500" placeholder="Tối đa 500 ký tự">' +
        '</div>' +
        '<div class="form-note" id="payroll-modal-note" style="margin-top:10px"></div>' +
      '</form>' +
      '<div class="modal-footer">' +
        '<button type="button" class="btn ghost" data-act="close-payroll-modal">Hủy</button>' +
        '<button type="button" class="btn terra" data-act="payroll-save" id="btn-payroll-save">Lưu cấu hình</button>' +
      '</div>' +
    '</div>' +
  '</div>';
}

/* ================= KHỞI ĐỘNG ================= */
function startBranchApp() {
  var tasks = [loadBranchOrders()];
  if (canManageBranchOps()) {
    ensurePayrollPeriod();
    tasks.push(
      loadBranchIngredients(),
      loadBranchHistory(),
      loadBranchTables(),
      loadDineInOrders(),
      loadPurchaseHistory(),
      loadBranchProductsAvailability(),
      loadBranchFinanceReport({renderAfter:false})
    );
  }
  if (isBranchAdminRole()) {
    ensurePayrollPeriod();
    tasks.push(
      loadBranchMembers().catch(function(error) { console.error('Lỗi tải thành viên:', error); }),
      loadBranchMembersStats(),
      loadBranchPayroll(),
      loadBranchPayrollStats()
    );
  }
  return Promise.all(tasks.map(function(task) {
    return Promise.resolve(task).catch(function(error) { console.error('Lỗi tải dữ liệu chi nhánh:', error); });
  })).then(function() {
    branchUIReady = true;
    if (isDeliveryRole()) PAGE_HOME = 'b-ship';
    initApp();
    handleDineInPaymentReturn();
  });
}

startBranchApp();
