'use strict';
PAGE_ROLE='admin';PAGE_HOME='a-ctrl';

// Helper: chuẩn hóa link chia sẻ Google Drive thành URL ảnh trực tiếp
function normalizeDriveUrl(url) {
  if (!url) return '';
  url = String(url).trim();
  var m = url.match(/drive\.google\.com\/file\/d\/([a-zA-Z0-9_-]+)/);
  if (m) return 'https://lh3.googleusercontent.com/d/' + m[1];
  m = url.match(/drive\.google\.com\/open\?id=([a-zA-Z0-9_-]+)/);
  if (m) return 'https://lh3.googleusercontent.com/d/' + m[1];
  m = url.match(/drive\.google\.com\/uc\?(?:export=download&)?id=([a-zA-Z0-9_-]+)/);
  if (m) return 'https://lh3.googleusercontent.com/d/' + m[1];
  return url;
}

/* ================= ADMIN MODULE ================= */
function sideAdmin(){
  var branchCount=window.adminOverview&&Array.isArray(window.adminOverview.branches)?window.adminOverview.branches.length:0;
  return '<aside class="side"><div class="sh"><div class="cap">Trung tâm điều hành</div><div style="font:800 17px var(--f-d);font-stretch:112%;margin-top:6px">Toàn chuỗi · '+branchCount+' chi nhánh</div></div>'+
  sideNav([['a-ctrl','Tổng quan toàn chuỗi','radar'],['a-disp','Điều phối đơn','list'],['a-br','Chi nhánh','pin'],['a-prod','Món ăn','dish'],['a-ord','Đơn hàng','box'],['a-usr','Người dùng','user'],['a-rep','Báo cáo','chart'],['a-stats','Thống kê chi nhánh','chart'],['a-payroll','Lương nhân viên','credit'],['a-cfg','Cấu hình','cog']],S.key)+'</aside>';
}

/* ================= ADMIN: CONTROL ROOM ================= */
S.aDisp=null;
function overviewRevenueChart(series){
  var W=680,H=230,L=52,R=18,T=18,B=34,n=series.length;
  if(!n)return '<div class="empty">Chưa có dữ liệu trong khoảng thời gian này.</div>';
  var vals=series.map(function(row){return Number(row.revenue)||0});
  var mx=Math.max.apply(null,vals);mx=Math.max(1000000,Math.ceil(mx/1000000)*1000000);
  var X=function(i){return L+i*(W-L-R)/(Math.max(n-1,1))},Y=function(v){return T+(1-v/mx)*(H-T-B)};
  var pts=vals.map(function(v,i){return X(i).toFixed(1)+','+Y(v).toFixed(1)}),ticks='',labels='',weekends='';
  [0,.5,1].forEach(function(t){var v=mx*t,y=Y(v);ticks+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y+'" y2="'+y+'" stroke="var(--edge-soft)" stroke-dasharray="3 4"/><text x="'+(L-8)+'" y="'+(y+4)+'" text-anchor="end" font-size="10" fill="var(--ink-3)">'+dec(v/1000000,1)+' tr</text>'});
  series.forEach(function(row,i){var label=row.date.slice(8,10)+'/'+row.date.slice(5,7),day=new Date(row.date+'T12:00:00').getDay();if(n<=8||i%2===0||i===n-1)labels+='<text x="'+X(i)+'" y="'+(H-8)+'" text-anchor="middle" font-size="10" fill="var(--ink-3)">'+label+'</text>';if(day===0||day===6)weekends+='<rect x="'+(X(i)-(W-L-R)/Math.max(n-1,1)/2)+'" y="'+T+'" width="'+((W-L-R)/Math.max(n-1,1))+'" height="'+(H-T-B)+'" fill="var(--paper-3)" opacity=".45"/>'});
  var area=L+','+Y(0)+' '+pts.join(' ')+' '+X(n-1)+','+Y(0),last=vals[n-1];
  return '<svg viewBox="0 0 '+W+' '+H+'" style="width:100%;height:auto;display:block" role="img" aria-label="Doanh thu đơn hoàn thành trong 7 ngày gần nhất, lấy từ cơ sở dữ liệu">'+weekends+ticks+'<polygon points="'+area+'" fill="var(--terra)" opacity=".16"/><polyline points="'+pts.join(' ')+'" fill="none" stroke="var(--ink)" stroke-width="2.2" stroke-linejoin="round"/>'+series.map(function(row,i){return '<circle cx="'+X(i)+'" cy="'+Y(vals[i])+'" r="3" fill="var(--terra)"><title>'+row.date+': '+money(vals[i])+' · '+row.orders+' đơn</title></circle>'}).join('')+'<text x="'+(X(n-1)-7)+'" y="'+(Y(last)-10)+'" text-anchor="end" font-size="11" font-weight="700" fill="var(--ink)">'+dec(last/1000000,1)+' tr</text>'+labels+'</svg>';
}
V['a-ctrl']={dj:['/api/admin/overview/','api_admin_overview','Số liệu tổng hợp trực tiếp từ cơ sở dữ liệu'],html:function(){
  var data=window.adminOverview;
  if(!data){
    var message=window.adminOverviewError?'Không tải được dữ liệu tổng quan. Hãy thử tải lại.':'Đang tải số liệu từ hệ thống…';
    return '<div class="ctrl"><div class="ctrlh"><span class="live">TỔNG QUAN</span><div class="grow"><div style="font:800 20px var(--f-d);font-stretch:118%">Tổng quan toàn chuỗi</div><div class="cap">Dữ liệu đơn hàng và chi nhánh thực tế</div></div><button class="btn ghost" data-act="refreshOverview">Tải lại</button></div><div style="padding:24px;color:#F1E7D3">'+message+'</div></div>';
  }
  var today=data.today||{},branches=data.branches||[],series=data.series||[],recent=data.recent_orders||[];
  var branchRows=branches.map(function(b){
    var status=!b.is_active?'Tạm ngưng':(b.is_accepting_orders?'Đang nhận đơn':'Ngừng nhận đơn');
    var statusClass=!b.is_active?'mute':(b.is_accepting_orders?'ok':'warn');
    return '<tr><td class="nm">'+esc(b.name)+'</td><td>'+pill(status,statusClass)+'</td><td class="tr mono">'+b.orders_today+'</td><td class="tr mono">'+b.active_orders+' / '+(b.max_capacity||'—')+'</td><td class="tr mono">'+b.staff_count+'</td></tr>';
  }).join('');
  var orderRows=recent.map(function(o){
    var status=o.status_label?pill(o.status_label,o.status_class||'mute'):stPill(o.status);
    return '<tr><td>'+pill(o.type||'Đơn online',o.type==='Tại bàn'?'terra':'mute')+'</td><td class="nm mono nw">'+esc(o.code)+'</td><td class="mono nw">'+esc(o.created_at)+'</td><td>'+esc(o.customer)+'</td><td>'+esc(o.branch)+'</td><td style="min-width:180px"><div class="sub">'+esc((o.items||[]).join(' · ')||'Không có món')+'</div></td><td class="tr mono nw">'+money(o.total)+'</td><td><div>'+esc(o.payment_method)+'</div><div class="sub">'+esc(o.payment_status)+'</div></td><td>'+status+'</td></tr>';
  }).join('');
  var completedRevenue=series.reduce(function(sum,row){return sum+(Number(row.revenue)||0)},0);
  return '<div class="ctrl"><div class="ctrlh"><span class="live">TỔNG QUAN</span><div class="grow"><div style="font:800 20px var(--f-d);font-stretch:118%">Tổng quan toàn chuỗi</div><div class="cap"><br>Dữ liệu từ cơ sở dữ liệu · cập nhật '+esc(data.updated_at||'')+'</div></div><button class="btn ghost" data-act="refreshOverview">Làm mới</button></div>'+
  '<div class="kstrip kstrip-4"><div><div class="cap">Đơn đặt hôm nay</div><div class="num">'+(today.orders||0)+'</div><div class="d">Tất cả trạng thái</div></div><div><div class="cap">Đang xử lý</div><div class="num">'+(today.active_orders||0)+'</div><div class="d">Từ chờ tiếp nhận đến đang giao</div></div><div><div class="cap">Hoàn thành hôm nay</div><div class="num">'+(today.completed_orders||0)+'</div><div class="d">Theo ngày đặt đơn</div></div><div><div class="cap">Doanh thu hoàn thành</div><div class="num" style="font-size:clamp(22px,2.5vw,36px)">'+money(today.revenue||0)+'</div><div class="d">Đơn hoàn thành hôm nay</div></div></div>'+
  '<div class="bento" style="padding:16px"><section class="plate s6"><div class="row" style="margin-bottom:8px"><h2 class="h3 grow">Doanh thu đơn hoàn thành · 7 ngày</h2><span class="cap">Tổng '+money(completedRevenue)+'</span></div><div class="cap" style="margin-bottom:8px">Tính theo ngày tạo đơn · chỉ cộng đơn đã hoàn thành</div>'+overviewRevenueChart(series)+'</section>'+
  '<section class="plate s6 tight"><div class="cap" style="padding:8px 10px">Chi nhánh · '+branches.length+' điểm bán</div><div class="tw"><table class="tbl"><thead><tr><th>Chi nhánh</th><th>Trạng thái</th><th class="tr">Đơn hôm nay (mọi trạng thái)</th><th class="tr">Đang xử lý / sức chứa</th><th class="tr">Nhân sự</th></tr></thead><tbody>'+(branchRows||'<tr><td colspan="5"><div class="empty">Chưa có chi nhánh.</div></td></tr>')+'</tbody></table></div></section>'+
  '<section class="plate s12 tight"><div class="cap" style="padding:8px 10px">10 đơn mới nhất</div><div class="tw"><table class="tbl"><thead><tr><th>Loại</th><th>Mã đơn</th><th>Thời gian</th><th>Khách hàng / bàn</th><th>Chi nhánh</th><th>Món</th><th class="tr">Tổng tiền</th><th>Thanh toán</th><th>Trạng thái</th></tr></thead><tbody>'+(orderRows||'<tr><td colspan="9"><div class="empty">Chưa có đơn hàng.</div></td></tr>')+'</tbody></table></div></section></div></div>';
}};
ACT.refreshOverview=function(){loadAdminOverview()};

/* ================= ADMIN: DISPATCH BOARD ================= */
V['a-disp']={dj:['/quan-tri/dieu-phoi/','admin/dispatch_board.html','DispatchBoardView + POST /quan-tri/don/<id>/reassign/'],html:function(){
  var wait=orders.filter(function(order){return order.st===0||order.br==='ALL'});
  var sel=wait.filter(function(order){return order.no===S.aDisp})[0]||wait[0];
  var dispatchRows=sel&&Array.isArray(sel.snap)?sel.snap:[];
  return ph('Điều phối đơn · '+wait.length+' đơn đang chờ','Hàng đợi <span class="it">đơn từ hệ thống</span>')+
  '<div class="split"><section class="plate tight"><div class="cap" style="padding:8px 10px">Đơn chờ tiếp nhận hoặc chưa được gán chi nhánh</div><div class="tw"><table class="tbl"><thead><tr><th>Đơn</th><th>Chi nhánh</th><th>Trạng thái</th></tr></thead><tbody>'+
  (wait.length?wait.map(function(order){return '<tr data-act="adsel" data-no="'+esc(order.no)+'" class="'+(sel&&sel.no===order.no?'sel':'')+'"><td class="nm mono">'+esc(order.no)+'<div class="sub">'+esc(order.cust)+'</div></td><td>'+esc(BM[order.br]?BM[order.br].n:'Chưa gán')+'</td><td>'+stPill(order.st)+'</td></tr>'}).join(''):'<tr><td colspan="3"><div class="empty">Không có đơn đang chờ.</div></td></tr>')+'</tbody></table></div></section>'+
  '<section class="plate">'+(sel?'<div class="row"><b class="num" style="font-size:22px">'+esc(sel.no)+'</b>'+stPill(sel.st)+'</div><div class="dim" style="font-size:13.5px;margin:6px 0 14px">'+esc(itemsText(sel.items))+'</div><div class="il"><span class="dim">Khách hàng</span><span>'+esc(sel.cust)+'</span></div><div class="il"><span class="dim">Địa chỉ giao</span><span>'+esc(sel.address||'Chưa có địa chỉ')+'</span></div><div class="il"><span class="dim">Chi nhánh hiện tại</span><span>'+esc(BM[sel.br]?BM[sel.br].n:'Chưa gán')+'</span></div>':'<div class="empty">Chưa chọn đơn.</div>')+'</section></div>'+
  (sel?'<section class="plate tight" style="margin-top:22px"><div class="cap" style="padding:8px 10px">Bản ghi điều phối đã lưu</div><div class="tw"><table class="tbl"><thead><tr><th>Chi nhánh</th><th class="tr">Khoảng cách</th><th class="tr">Điểm</th><th>Kết quả</th></tr></thead><tbody>'+
    (dispatchRows.length?dispatchRows.map(function(row){return '<tr><td>'+esc(BM[row.id]?BM[row.id].n:row.id)+'</td><td class="tr mono">'+(row.dist==null?'—':dec(row.dist)+' km')+'</td><td class="tr mono">'+(row.score==null?'—':esc(String(row.score)))+'</td><td>'+esc(row.why||'Đã ghi nhận')+'</td></tr>'}).join(''):'<tr><td colspan="4"><div class="empty">Đơn này chưa có bản ghi điều phối chi tiết.</div></td></tr>')+'</tbody></table></div></section>':'');
}};
ACT.adsel=function(d){S.aDisp=d.no;render()};

/* ================= ADMIN: BRANCHES ================= */
V['a-br']={dj:['/quan-tri/chi-nhanh/','admin/branches.html','BranchAdminListView / BranchUpdateView (Django ModelForm)'],html:function(){
  var b=BM[S.aSel]||BR[0];
  if(!b)return ph('Chi nhánh','Mạng lưới <span class="it">chi nhánh</span>')+'<div class="empty">Chưa có dữ liệu chi nhánh trong cơ sở dữ liệu.</div>';
  return ph('Chi nhánh · '+BR.length+' điểm bán','Mạng lưới <span class="it">chi nhánh</span>')+
  '<div class="split"><section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Chi nhánh</th><th>Mở cửa</th><th>Nhận đơn</th><th>Tải</th></tr></thead><tbody>'+
  BR.map(function(x){var p=liveLoad(x)/(x.cap||1);return '<tr data-act="asel" data-id="'+x.id+'" class="'+(b.id===x.id?'sel':'')+'"><td><b class="nm">'+esc(x.n)+'</b><div class="sub">'+esc(x.addr)+'</div></td><td><button class="sw'+(x.open?' on':'')+'" data-act="bopen" data-id="'+x.id+'" aria-label="Mở cửa '+esc(x.n)+'"></button></td><td><button class="sw'+(x.accepting?' on':'')+'" data-act="accept" data-id="'+x.id+'" aria-label="Nhận đơn '+esc(x.n)+'"></button></td><td style="min-width:110px"><div class="meter '+loadCls(p)+'"><i style="width:'+Math.round(p*100)+'%"></i></div><div class="mono dim" style="font-size:11px;margin-top:3px">'+liveLoad(x)+'/'+(x.cap||'—')+'</div></td></tr>'}).join('')+'</tbody></table></div></section>'+
  '<aside class="plate"><div class="cap">Chi tiết chi nhánh</div><h2 class="h2" style="margin:6px 0 10px">Miêu Quán <span class="it">'+esc(b.n)+'</span></h2>'+
  '<div class="il"><span class="dim">Địa chỉ</span><span style="text-align:right">'+esc(b.addr||'Chưa có địa chỉ')+'</span></div><div class="il"><span class="dim">Tọa độ</span><span class="mono">'+(b.lat!=null&&b.lng!=null?Number(b.lat).toFixed(4)+'°B, '+Number(b.lng).toFixed(4)+'°Đ':'Chưa cấu hình')+'</span></div><div class="il"><span class="dim">Điện thoại</span><span>'+esc(b.tel||'Chưa có')+'</span></div><div class="il"><span class="dim">Nhân sự</span><span>'+(Number(b.staff)||0)+' người</span></div><div class="il"><span class="dim">Sức chứa đồng thời</span><span>'+(b.cap||'Chưa cấu hình')+' đơn</span></div></aside></div>';
}};


/* ================= ADMIN: THỐNG KÊ CHI NHÁNH ================= */
V['a-stats']={dj:['/api/admin/branch-stats/','api_admin_branch_stats','api_admin_branch_stats(request)'],html:function(){
  var data=window.adminBranchStats||{};
  if(window.adminBranchStatsError){
    return ph('Thống kê chi nhánh','Doanh thu · chi phí nguyên liệu · lương nhân sự · lợi nhuận ròng')+
      '<div class="plate"><div class="cap">Tải số liệu chi nhánh</div><div style="padding:20px;color:var(--bad)">Không tải được số liệu chi nhánh. <button class="btn sm ghost" data-act="refreshBranchStats">Thử lại</button></div></div>';
  }
  var summary=data.summary||{};
  var branches=data.branches||[];
  var days=data.days||7;

  var kstrip = '<div class="kstrip kstrip-4">'+
    '<div><div class="cap">Doanh thu</div><div class="num">'+money(summary.total_revenue||0)+'</div><div class="d">Tất cả chi nhánh · '+days+' ngày</div></div>'+
    '<div><div class="cap">Chi phí nguyên liệu (ước tính)</div><div class="num">'+money(summary.total_cogs||0)+'</div><div class="d">Theo công thức món ăn</div></div>'+
    '<div><div class="cap">Tổng lương nhân sự</div><div class="num">'+money(summary.total_salaries||0)+'</div><div class="d">Chi phí trừ khỏi doanh thu</div></div>'+
    '<div><div class="cap">Lợi nhuận ròng</div><div class="num '+(summary.total_net_profit>=0?'ok':'bad')+'">'+money(summary.total_net_profit||0)+'</div><div class="d">Doanh thu − COGS − lương</div></div>'+
    '</div>';

  var branchCards=branches.map(function(b){
    var loadColor=b.pct_load>=90?'bad':(b.pct_load>=75?'warn':'ok');
    var profitColor=b.net_profit>=0?'ok':'bad';
    var avgScore=b.avg_dispatch_score==null?'—':dec(b.avg_dispatch_score,1);
    var statusLabel=b.is_active?(b.is_accepting_orders?'Đang nhận đơn':'Ngừng nhận đơn'):'Tạm ngưng';
    var statusClass=b.is_active?(b.is_accepting_orders?'ok':'warn'):'mute';

    var spark='';
    var daily=b.daily_revenue||[];
    if(daily.length){
      var W=200,H=56,L=4,R=4,T=4,B=8,mx=Math.max.apply(null,daily.concat([1]));
      var X=function(i){return L+i*(W-L-R)/Math.max(daily.length-1,1)},Y=function(v){return T+(H-T-B)*(1-v/mx)};
      var pts=daily.map(function(v,i){return X(i).toFixed(1)+','+Y(v).toFixed(1)}).join(' ');
      var area=L+','+(H-B)+' '+pts+' '+X(daily.length-1)+','+(H-B);
      spark='<svg viewBox="0 0 '+W+' '+H+'" style="width:100%;height:auto;display:block;vertical-align:top">'+
        '<polyline points="'+pts+'" fill="none" stroke="var(--terra)" stroke-width="1.8" stroke-linejoin="round"/>'+
        '<polygon points="'+area+'" fill="var(--terra)" opacity=".12"/></svg>';
    }

    var logs=(b.recent_dispatch||[]).map(function(log){
      return '<tr><td class="nm mono">'+esc(log.order_code||'')+'</td><td class="tr mono">'+(log.score==null?'—':dec(log.score,1))+'</td><td class="tr mono">'+(log.distance_km==null?'—':dec(log.distance_km)+' km')+'</td><td>'+esc(log.reason||'')+'</td><td class="mono dim">'+esc(log.created_at||'')+'</td></tr>';
    }).join('');

    return '<section class="plate tight" style="margin-bottom:16px">'+
      '<div class="row"><h2 class="h3 grow">Miêu Quán <span class="it">'+esc(b.name)+'</span></h2>'+
      '<span class="pill '+statusClass+'">'+statusLabel+'</span></div>'+
      '<div class="kstrip kstrip-4" style="margin:10px 0">'+
        '<div><div class="cap">Doanh thu</div><div class="num">'+money(b.revenue||0)+'</div></div>'+
        '<div><div class="cap">COGS ước tính</div><div class="num">'+money(b.cogs||0)+'</div></div>'+
        '<div><div class="cap">Lương nhân sự</div><div class="num">'+money(b.salaries||0)+'</div></div>'+
        '<div><div class="cap">Lợi nhuận ròng</div><div class="num '+profitColor+'">'+money(b.net_profit||0)+'</div></div>'+
      '</div>'+
      '<div class="split">'+
        '<section class="plate tight" style="flex:1;min-width:240px">'+
          '<div class="cap" style="padding:6px 10px">Đơn hàng &amp; tải</div>'+
          '<table class="tbl">'+
            '<tr><td class="dim">Đơn hoàn thành</td><td class="tr num">'+b.completed_orders+'</td></tr>'+
            '<tr><td class="dim">Đang xử lý (online)</td><td class="tr num">'+b.active_orders+'</td></tr>'+
            '<tr><td class="dim">Đang xử lý (tại bàn)</td><td class="tr num">'+b.active_dine_in+'</td></tr>'+
            '<tr><td class="dim">Tải hiện tại</td><td class="tr num">'+b.load+' / '+(b.max_capacity||'—')+'</td></tr>'+
            '<tr><td class="dim">Tỷ lệ tải</td><td class="tr num">'+b.pct_load+'%</td></tr>'+
            '<tr><td class="dim">Điểm điều phối TB</td><td class="tr num">'+avgScore+'</td></tr>'+
            '<tr><td class="dim">Bản ghi điều phối</td><td class="tr num">'+b.dispatch_count+'</td></tr>'+
          '</table>'+
        '</section>'+
        '<section class="plate tight" style="flex:1;min-width:240px">'+
          '<div class="cap" style="padding:6px 10px">Doanh thu theo ngày ('+days+' ngày)</div>'+
          '<div style="padding:8px 10px">'+spark+'</div>'+
        '</section>'+
      '</div>'+
      '<section class="plate tight" style="margin-top:12px">'+
        '<div class="cap" style="padding:6px 10px">Lịch sử điều phối gần đây</div>'+
        '<div class="tw"><table class="tbl"><thead><tr><th>Đơn</th><th class="tr">Điểm</th><th class="tr">Khoảng cách</th><th>Lý do</th><th class="mono">Thời gian</th></tr></thead><tbody>'+
        (logs||'<tr><td colspan="5"><div class="empty">Chưa có bản ghi điều phối.</div></td></tr>')+
        '</tbody></table></div>'+
      '</section>'+
    '</section>';
  }).join('');

  var daysToggle='<div class="il"><span class="dim">Khoảng thời gian</span>'+
    '<button class="btn sm '+(days===7?'on':'')+'" data-act="aStatsDays" data-days="7">7 ngày</button>'+
    '<button class="btn sm '+(days===14?'on':'')+'" data-act="aStatsDays" data-days="14">14 ngày</button>'+
    '</div>';

  return ph('Thống kê chi nhánh','Doanh thu · chi phí nguyên liệu (ước tính) · lương nhân sự · lợi nhuận ròng')+
    daysToggle+
    '<button class="btn ghost sm" data-act="refreshBranchStats" style="margin-left:8px">Làm mới</button>'+
    '<div class="note" style="margin:8px 0 4px;font-size:12px;color:var(--ink-3)">'+esc(data.note||'')+'</div>'+
    kstrip+
    '<div class="bento" style="padding:16px">'+(branches.length?branchCards:'<div class="empty">Chưa có chi nhánh nào trong hệ thống.</div>')+'</div>';
}};
ACT.aStatsDays=function(d){S.aStatsDays=d.days;loadBranchStats();render()};
ACT.refreshBranchStats=function(){loadBranchStats().then(function(){ if(window.S && window.S.key==='a-stats') render(); });};

/* ================= ADMIN: LƯƠNG NHÂN VIÊN ================= */
V['a-payroll']={dj:['/api/admin/salaries/','api_admin_salaries','api_admin_salaries(request)'],html:function(){
  var data=window.adminSalaries||{};
  if(window.adminSalariesError){
    return ph('Lương nhân viên','Gán và điều chỉnh lương cho nhân viên chi nhánh')+
      '<div class="plate"><div class="cap">Tải danh sách lương</div><div style="padding:20px;color:var(--bad)">Không tải được danh sách lương. <button class="btn sm ghost" data-act="refreshSalaries">Thử lại</button></div></div>';
  }
  var employees=(data.employees||[]).sort(function(a,b){return (a.branch_name||'').localeCompare(b.branch_name)||(a.full_name||'').localeCompare(b.full_name)});
  var editId=S.aPayEditId||null;
  var rows=employees.map(function(e){
    var isEditing=(editId===e.id);
    var netColor=e.net_salary>=0?'ok':'bad';
    var cells='';
    if(isEditing){
      cells='<td class="tr num"><input class="in" data-in="payBase" data-id="'+e.id+'" value="'+(e.base_salary||0)+'" style="width:100%"></td>'+
        '<td class="tr num"><input class="in" data-in="payAllow" data-id="'+e.id+'" value="'+(e.allowance||0)+'" style="width:100%"></td>'+
        '<td class="tr num"><input class="in" data-in="payDeduct" data-id="'+e.id+'" value="'+(e.deduction||0)+'" style="width:100%"></td>'+
        '<td class="tr num"><input class="in" data-in="payNotes" data-id="'+e.id+'" value="'+esc(e.notes||'')+'" maxlength="500" style="width:100%"></td>'+
        '<td class="tr">'+
          '<button class="btn sm" data-act="paySave" data-id="'+e.id+'">Lưu</button> '+
          '<button class="btn sm ghost" data-act="payCancel" data-id="'+e.id+'">Hủy</button>'+
        '</td>';
    } else {
      cells='<td class="tr num">'+money(e.base_salary||0)+'</td>'+
        '<td class="tr num">'+money(e.allowance||0)+'</td>'+
        '<td class="tr num">'+money(e.deduction||0)+'</td>'+
        '<td class="tr num">'+esc(e.notes||'—')+'</td>'+
        '<td class="tr">'+
          '<button class="btn sm" data-act="payEdit" data-id="'+e.id+'">Sửa lương</button>'+
          (e.has_salary?' <button class="btn sm bad" data-act="payDelete" data-id="'+e.id+'">Xóa</button>':'')+
        '</td>';
    }
    return '<tr data-id="'+e.id+'" class="'+(isEditing?'edit':'')+'">'+
      '<td class="nm"><b>'+esc(e.full_name||'—')+'</b><div class="sub">'+esc(e.username||'')+' · '+esc(e.role||'')+'</div></td>'+
      '<td class="nm">'+esc(e.branch_name||'—')+'<div class="sub">'+(e.is_active?'Hoạt động':'Tạm khóa')+'</div></td>'+
      cells+
      '<td class="tr num '+netColor+'">'+money(e.net_salary||0)+'</td>'+
      '<td class="mono dim">'+esc(e.updated_at||'—')+'</td>'+
    '</tr>';
  }).join('');

  return ph('Lương nhân viên','Gán và điều chỉnh lương cho từng nhân viên chi nhánh · lương là chi phí được trừ khỏi doanh thu khi tính lợi nhuận ròng')+
    '<button class="btn ghost sm" data-act="refreshSalaries">Làm mới</button>'+
    '<div class="bento" style="padding:16px">'+
      '<section class="plate s12 tight">'+
        '<div class="cap" style="padding:8px 10px">Danh sách nhân viên và lương ('+employees.length+')</div>'+
        '<div class="tw"><table class="tbl"><thead><tr><th>Nhân viên</th><th>Chi nhánh</th><th class="tr">Lương cơ bản</th><th class="tr">Phụ cấp</th><th class="tr">Khấu trừ</th><th class="tr">Ghi chú</th><th class="tr">Lương thực lĩnh</th><th class="tr">Cập nhật</th><th class="tr">Hành động</th></tr></thead><tbody>'+
        (rows||'<tr><td colspan="9"><div class="empty">Chưa có nhân viên chi nhánh nào.</div></td></tr>')+
        '</tbody></table></div>'+
      '</section>'+
    '</div>';
}};
ACT.payEdit=function(d){S.aPayEditId=d.id;render()};
ACT.payCancel=function(d){S.aPayEditId=null;render()};
ACT.paySave=function(d){
  var id=d.id;
  var baseEl=document.querySelector('[data-in="payBase"][data-id="'+id+'"]');
  var allowEl=document.querySelector('[data-in="payAllow"][data-id="'+id+'"]');
  var deductEl=document.querySelector('[data-in="payDeduct"][data-id="'+id+'"]');
  var notesEl=document.querySelector('[data-in="payNotes"][data-id="'+id+'"]');
  var base=Number(baseEl&&baseEl.value||0),allowance=Number(allowEl&&allowEl.value||0),deduction=Number(deductEl&&deductEl.value||0);
  if(!isFinite(base)||!isFinite(allowance)||!isFinite(deduction)||base<0||allowance<0||deduction<0){toast('Lương cơ bản, phụ cấp và khấu trừ phải là số không âm.');return;}
  if(deduction>base+allowance){toast('Khấu trừ không được lớn hơn tổng lương cơ bản và phụ cấp.');return;}
  var payload={user_id:id,base_salary:Math.round(base),allowance:Math.round(allowance),deduction:Math.round(deduction),notes:notesEl?notesEl.value:''};
  fetch('/api/admin/salaries/',{method:'PATCH',headers:{'Content-Type':'application/json','X-CSRFToken':getCsrfToken()},body:JSON.stringify(payload),credentials:'same-origin'})
    .then(function(r){return r.json().then(function(data){if(!r.ok&&!data.error)data.error='Cập nhật thất bại ('+r.status+')';return data;});})
    .then(function(data){
      if(data.success){S.aPayEditId=null;loadSalaries().then(function(){render();});toast('Đã cập nhật lương '+(data.employee.full_name||''));}
      else {toast('Lỗi: '+(data.error||'Cập nhật thất bại'));}}
    ).catch(function(err){toast('Lỗi kết nối: '+err.message);});
};
ACT.payDelete=function(d){
  var employee=(window.adminSalaries&&Array.isArray(window.adminSalaries.employees)?window.adminSalaries.employees:[]).filter(function(e){return String(e.id)===String(d.id)})[0];
  var label=employee?(employee.full_name||employee.username):d.id;
  if(!confirm('Xóa lương của nhân viên '+label+'?'))return;
  fetch('/api/admin/salaries/',{method:'DELETE',headers:{'Content-Type':'application/json','X-CSRFToken':getCsrfToken()},body:JSON.stringify({user_id:d.id}),credentials:'same-origin'})
    .then(function(r){return r.json().then(function(data){if(!r.ok&&!data.error)data.error='Xóa thất bại ('+r.status+')';return data;});})
    .then(function(data){
      if(data.success){S.aPayEditId=null;loadSalaries().then(function(){render();});toast('Đã xóa lương.');}
      else {toast('Lỗi: '+(data.error||'Xóa thất bại'));}}
    ).catch(function(err){toast('Lỗi kết nối: '+err.message);});
};
ACT.refreshSalaries=function(){loadSalaries().then(function(){ if(window.S && window.S.key==='a-payroll') render(); });};

/* ================= ADMIN: PRODUCTS ================= */
S.aPc='all';
V['a-prod']={dj:['/quan-tri/mon-an/','admin/products.html','ProductAdminView + CategoryAdminView (ImageField → MEDIA_ROOT)'],html:function(){
  var q=fold(S.apq.trim()),l=D.filter(function(d){return (S.aPc==='all'||d.c===S.aPc)&&(!q||fold(d.n).indexOf(q)>-1)});
  var productLoadError=window.adminProductsError;
  var rejectedProductCount=Math.max(0,(Number(window.adminProductsApiCount)||0)-(Number(window.adminProductsCatalogCount)||0));
  var productLoadNotice=productLoadError
    ? '<div class="plate" style="margin:0 0 16px;color:var(--ink)"><b>Không tải được danh sách món.</b><div class="sub" style="margin:6px 0 12px">'+esc(productLoadError)+'</div><button class="btn ghost sm" data-act="refreshAdminProducts">Thử tải lại</button></div>'
    : (!D.length&&window.adminProductsApiCount===0
      ? '<div class="plate" style="margin:0 0 16px;color:var(--ink)"><b>API hiện trả về 0 món.</b><div class="sub" style="margin-top:6px">Nếu bạn đã tạo món trong database khác, hãy kiểm tra ứng dụng đang kết nối database nào (DATABASE_URL hoặc SQLite local).</div><button class="btn ghost sm" data-act="refreshAdminProducts">Tải lại danh sách</button></div>'
      : (rejectedProductCount>0
        ? '<div class="plate" style="margin:0 0 16px;color:var(--ink)">Đã tải '+Number(window.adminProductsApiCount)+' bản ghi; '+rejectedProductCount+' bản ghi thiếu mã hoặc tên nên chưa thể hiển thị.</div>'
        : ''));
 return ph('Món ăn · '+D.length+' món · '+CATS.length+' danh mục','Danh mục <span class="it">từ cơ sở dữ liệu</span>',
    '<button class="btn terra" data-act="open-add-product">+ Thêm món mới</button>')+
  productLoadNotice+
  '<div class="bento"><section class="plate s3"><div class="cap" style="margin-bottom:8px">Danh mục</div><div class="cats" style="display:flex;flex-direction:column"><button class="chip'+(S.aPc==='all'?' on':'')+'" style="margin-bottom:6px;text-align:left" data-act="apc" data-c="all">Tất cả<span class="n">'+D.length+'</span></button>'+
  CATS.map(function(c){return '<button class="chip'+(S.aPc===c[0]?' on':'')+'" style="margin-bottom:6px;text-align:left" data-act="apc" data-c="'+esc(c[0])+'">'+esc(c[1])+'<span class="n">'+D.filter(function(d){return d.c===c[0]}).length+'</span></button>'}).join('')+'</div></section>'+
  '<section class="plate s9 tight"><div class="row" style="padding:6px 8px"><div class="fld grow" style="max-width:320px"><label for="pq">Tìm món</label><input id="pq" class="in" type="search" data-in="apq" value="'+esc(S.apq)+'" placeholder="Tên món…"></div></div><div class="tw"><table class="tbl"><thead><tr><th>Món</th><th>Danh mục</th><th>Giá (đ)</th><th>Bán toàn chuỗi</th><th>Chi nhánh đang bán</th><th>Thao tác</th></tr></thead><tbody>'+
  (l.length?l.map(function(d){
    var rawUrl = d.image_url;
    var imgSrc = rawUrl ? (/^https?:\/\//i.test(rawUrl) ? rawUrl : rawUrl + '?t=' + Date.now()) : null;
    var fallbackSvg = art(d.id);
    var imgHtml = imgSrc
      ? '<img src="'+imgSrc+'" style="width:100%;height:100%;object-fit:cover;border-radius:8px;" onerror="this.onerror=null; this.outerHTML=\''+fallbackSvg.replace(/'/g, "\\'")+'\'">'
      : fallbackSvg;
    return '<tr><td><div class="row" style="flex-wrap:nowrap"><div class="art" style="width:52px;height:52px;aspect-ratio:auto;border:1.5px solid var(--edge);flex:none">'+ imgHtml +'</div><div><b class="nm">'+esc(d.n)+'</b><div class="sub">'+esc(d.sub)+'</div></div></div></td><td>'+esc(CATN[d.c]||d.c)+'</td><td class="mono"><b>'+money(d.p)+'</b></td><td><button class="sw'+(d.is_active?' on':'')+'" data-act="product-active" data-id="'+esc(d.id)+'" data-active="'+(!d.is_active)+'" aria-label="'+(d.is_active?'Ngừng bán ':'Bật bán ')+esc(d.n)+'"></button></td><td class="mono">'+dishBranches(d.id)+' / '+BR.length+'</td><td><button class="btn sm ghost" data-act="admin-edit-product" data-code="'+esc(d.id)+'">Sửa</button></td></tr>'
  }).join(''):'<tr><td colspan="6"><div class="empty">'+(D.length?'Không có món khớp bộ lọc.':'Chưa có món trong cơ sở dữ liệu.')+'</div></td></tr>')+'</tbody></table></div></section></div>';
}};
INP.apq=function(v){S.apq=v;render()};
ACT.apc=function(d){S.aPc=d.c;render()};
ACT.refreshAdminProducts=function(){
  loadProducts().then(function(){
    render();
    toast('Đã tải lại danh sách món.');
  }).catch(function(error){
    render();
    toast(error.message||'Không tải được danh sách món.');
  });
};
ACT['product-active']=function(d){
  var product=DM[d.id];
  if(!product)return;
  fetch('/api/admin/products/',{method:'PATCH',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':getCsrfToken()||''},body:JSON.stringify({code:product.id,is_active:d.active==='true'})})
    .then(function(response){return response.json().then(function(data){if(!response.ok)throw new Error(data.error||'Không cập nhật được trạng thái món.');return data})})
    .then(function(){return loadProducts()})
    .then(function(){toast('Đã cập nhật trạng thái bán của món.');render()})
    .catch(function(error){toast(error.message||'Không cập nhật được trạng thái món.')});
};

/* ================= ADMIN: ORDERS ================= */
V['a-ord']={dj:['/quan-tri/don-hang/','admin/orders.html','AdminOrderListView (django-filter) + OrderDetail drawer'],html:function(){
  var q=fold(S.aq.trim());
  var l=orders.filter(function(o){return (S.aBr==='all'||o.br===S.aBr)&&(S.aSt==='all'||String(o.st)===S.aSt)&&(S.aPay==='all'||o.pay===S.aPay)&&(!q||fold(o.no+' '+o.cust+' '+o.tel+' '+itemsText(o.items)).indexOf(q)>-1)});
  var sum=l.reduce(function(s,o){return s+(o.st>=0?o.total:0)},0);
  var payOptions=['all'];
  orders.forEach(function(order){if(order.pay&&payOptions.indexOf(order.pay)<0)payOptions.push(order.pay)});
  return ph('Đơn hàng toàn chuỗi · '+l.length+' kết quả','Tra cứu <span class="it">đơn hàng</span>')+
  '<div class="row" style="margin-bottom:18px;align-items:flex-end"><div class="fld grow" style="max-width:320px"><label for="aq">Tìm kiếm</label><input id="aq" class="in" type="search" data-in="aq" value="'+esc(S.aq)+'" placeholder="Mã đơn, khách, món…"></div>'+
  '<div class="fld"><label for="ab">Chi nhánh</label><select id="ab" class="in" data-in="abr">'+branchOpt(S.aBr,true)+'</select></div>'+
  '<div class="fld"><label for="as">Trạng thái</label><select id="as" class="in" data-in="ast"><option value="all">Tất cả</option>'+ST.map(function(s,i){return '<option value="'+i+'"'+(S.aSt===String(i)?' selected':'')+'>'+s+'</option>'}).join('')+'<option value="-1"'+(S.aSt==='-1'?' selected':'')+'>Đã hủy</option></select></div>'+
  '<div class="fld"><label for="ap">Thanh toán</label><select id="ap" class="in" data-in="apay">'+payOptions.map(function(p){return '<option value="'+esc(p)+'"'+(S.aPay===p?' selected':'')+'>'+(p==='all'?'Tất cả':esc(p))+'</option>'}).join('')+'</select></div><div class="right tr"><div class="cap">Tổng giá trị</div><b class="num" style="font-size:26px">'+money(sum)+'</b></div></div>'+
  '<section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Mã đơn</th><th>Thời gian</th><th>Khách</th><th>Chi nhánh</th><th>Món</th><th class="tr">Tổng</th><th>Thanh toán</th><th>Trạng thái</th></tr></thead><tbody>'+
  (l.length?l.map(function(o){return '<tr data-act="oview" data-no="'+o.no+'"><td class="nm mono nw">'+o.no+'</td><td class="mono nw">'+esc(o.t)+'</td><td>'+esc(o.cust)+'</td><td>'+esc(BM[o.br] ? BM[o.br].n : 'Chưa gán')+'</td><td style="max-width:240px"><div class="sub" style="color:var(--ink-2)">'+esc(itemsText(o.items))+'</div></td><td class="tr mono nw">'+money(o.total)+'</td><td>'+esc(o.pay)+'</td><td>'+stPill(o.st)+'</td></tr>'}).join(''):'<tr><td colspan="8"><div class="empty">Không có đơn khớp bộ lọc.</div></td></tr>')+'</tbody></table></div></section>';
}};
INP.aq=function(v){S.aq=v;render()};INP.abr=function(v){S.aBr=v;render()};INP.ast=function(v){S.aSt=v;render()};INP.apay=function(v){S.aPay=v;render()};
ACT.oview=function(d){S.layer={k:'ord',no:d.no};renderLayer()};
LAY.ord=function(l){
  var o=oBy(l.no);if(!o)return '';
  return '<div class="drw" role="dialog" aria-label="Chi tiết đơn"><div class="row" style="margin-bottom:6px"><b class="num" style="font-size:22px">'+o.no+'</b>'+stPill(o.st)+'<button class="btn ghost sm right" data-act="closeLayer">Đóng</button></div>'+
  '<div class="mono dim" style="font-size:12px;margin-bottom:14px">'+esc(o.t)+' · '+esc(o.cust)+' · '+esc(o.tel)+' · '+esc(o.pay)+' · '+esc(o.ps)+'</div>'+
  '<div class="plate flat" style="margin-bottom:18px"><div class="cap" style="margin-bottom:6px">Món</div>'+o.items.map(function(i){var d=DM[i[0]]||{n:'Món đã xóa',p:0};return '<div class="il"><span>'+esc(d.n)+' <b class="mono">× '+i[1]+'</b></span><span class="mono">'+money(d.p*i[1])+'</span></div>'}).join('')+'<div class="tot big"><span class="cap">Tổng</span><span class="num" style="font-size:24px">'+money(o.total)+'</span></div></div>'+
  '<div class="cap" style="margin-bottom:8px">Lịch sử phân bổ khi đặt đơn</div>'+(o.snap&&o.snap.length?'<div class="tw" style="margin-bottom:18px"><table class="tbl"><thead><tr><th>Chi nhánh</th><th class="tr">Km</th><th>Ghi chú</th><th class="tr">Điểm</th></tr></thead><tbody>'+
  o.snap.map(function(s){var ch=s.id===o.br;return '<tr class="'+(ch?'sel':'')+'"><td class="nm">'+(ch?'▸ ':'')+esc(BM[s.id] ? BM[s.id].n : s.id)+'</td><td class="tr mono">'+(s.dist==null?'—':dec(s.dist))+'</td><td>'+esc(s.why||'Đã ghi nhận')+'</td><td class="tr mono">'+(s.score==null?'—':esc(String(s.score)))+'</td></tr>'}).join('')+'</tbody></table></div>':'<div class="empty" style="margin-bottom:18px">Không có bản ghi phân bổ chi tiết cho đơn này.</div>')+
  '<div class="cap" style="margin-bottom:10px">Nhật ký trạng thái</div>'+(o.audit&&o.audit.length?'<ul class="audit">'+o.audit.map(function(x){return '<li><time>'+esc(x.t)+' · '+esc(x.who)+'</time>'+esc(x.ev)+'</li>'}).join('')+'</ul>':'<div class="empty">Chưa có nhật ký trạng thái.</div>')+'</div>';
};

/* ================= ADMIN: USERS ================= */
var ROLES=['Khách hàng','Nhân viên chi nhánh','Giao hàng','Quản trị chi nhánh','Quản trị tổng'];
V['a-usr']={dj:['/quan-tri/nguoi-dung/','admin/users.html','UserAdminView (Group/Permission của Django auth)'],html:function(){
  var q=fold(S.auq.trim()),l=USERS.filter(function(u){return (S.aUr==='all'||u.role===S.aUr)&&(!q||fold(u.n+' '+u.mail).indexOf(q)>-1)});
  var cnt=function(r){return USERS.filter(function(u){return u.role===r}).length};
  return ph('Người dùng · '+USERS.length+' tài khoản','Người dùng <span class="it">và vai trò</span>')+
  '<div class="row" style="margin-bottom:14px">'+[['all','Tất cả']].concat(ROLES.map(function(r){return [r,r]})).map(function(r){return '<button class="chip'+(S.aUr===r[0]?' on':'')+'" data-act="aur" data-r="'+r[0]+'">'+r[1]+'<span class="n">'+(r[0]==='all'?USERS.length:cnt(r[0]))+'</span></button>'}).join('')+'</div>'+
  '<div class="fld" style="max-width:340px;margin-bottom:16px"><label for="uq">Tìm người dùng</label><input id="uq" class="in" type="search" data-in="auq" value="'+esc(S.auq)+'" placeholder="Tên hoặc email…"></div>'+
  '<section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Người dùng</th><th>Vai trò</th><th>Chi nhánh</th><th>Tham gia</th><th>Hoạt động</th></tr></thead><tbody>'+
  l.map(function(u){return '<tr><td><b class="nm">'+esc(u.n)+'</b><div class="sub">'+esc(u.mail)+'</div></td><td><select class="in" style="width:auto;padding:7px 8px" data-in="urole" data-id="'+u.id+'" aria-label="Vai trò của '+esc(u.n)+'">'+ROLES.map(function(r){return '<option'+(u.role===r?' selected':'')+'>'+r+'</option>'}).join('')+'</select></td><td class="mono">'+u.br+'</td><td class="mono">'+u.at+'</td><td><button class="sw'+(u.st==='Hoạt động'?' on':'')+'" data-act="utog" data-id="'+u.id+'" aria-label="Hoạt động"></button></td></tr>'}).join('')+'</tbody></table></div></section>';
}};
INP.auq=function(v){S.auq=v;render()};
INP.urole=function(v,el){var u=USERS.filter(function(x){return x.id===el.dataset.id})[0];u.role=v;if(v==='Khách hàng'||v==='Quản trị')u.br=v==='Quản trị'?'Toàn chuỗi':'—';toast(u.n+' → '+v)};
ACT.aur=function(d){S.aUr=d.r;render()};
ACT.utog=function(d){var u=USERS.filter(function(x){return x.id===d.id})[0];u.st=u.st==='Hoạt động'?'Tạm khóa':'Hoạt động';toast(u.n+': '+u.st);render()};

/* ================= ADMIN: REPORTS ================= */
function lineChart(series,selectedDate){
  var W=640,H=240,L=52,R=16,T=16,B=32,n=series.length;
  if(!n)return '<div class="empty">Chưa có đơn hoàn thành trong kỳ.</div>';
  var vals=series.map(function(row){return (Number(row.order_value)||0)/1000000}),mx=Math.max.apply(null,vals);
  if(mx<=0)mx=1;else mx=Math.ceil(mx/10)*10;
  var X=function(i){return L+i*(W-L-R)/Math.max(n-1,1)},Y=function(v){return T+(1-v/mx)*(H-T-B)};
  var pts=vals.map(function(v,i){return X(i).toFixed(1)+','+Y(v).toFixed(1)}),ticks='',labels='',weekends='';
  [0,.5,1].forEach(function(t){var v=mx*t,y=Y(v);ticks+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y+'" y2="'+y+'" stroke="var(--edge-soft)" stroke-dasharray="3 4"/><text x="'+(L-8)+'" y="'+(y+4)+'" text-anchor="end" font-size="10" fill="var(--ink-3)">'+dec(v,1)+' tr</text>'});
  series.forEach(function(row,i){var label=row.date.slice(8,10)+'/'+row.date.slice(5,7),day=new Date(row.date+'T12:00:00').getDay();if(n<=8||i%2===0||i===n-1)labels+='<text x="'+X(i)+'" y="'+(H-8)+'" text-anchor="middle" font-size="10" fill="var(--ink-3)">'+label+'</text>';if(day===0||day===6)weekends+='<rect x="'+(X(i)-(W-L-R)/Math.max(n-1,1)/2)+'" y="'+T+'" width="'+((W-L-R)/Math.max(n-1,1))+'" height="'+(H-T-B)+'" fill="var(--paper-3)" opacity=".45"/>'});
  var last=vals[n-1],area=L+','+Y(0)+' '+pts.join(' ')+' '+X(n-1)+','+Y(0);
  return '<svg viewBox="0 0 '+W+' '+H+'" style="width:100%;height:auto;display:block" role="img" aria-label="Giá trị đơn giao hoàn thành và đơn tại bàn đã thanh toán, dữ liệu từ cơ sở dữ liệu">'+weekends+ticks+'<polygon points="'+area+'" fill="var(--terra)" opacity=".16"/><polyline points="'+pts.join(' ')+'" fill="none" stroke="var(--ink)" stroke-width="2.2" stroke-linejoin="round"/>'+series.map(function(row,i){var selected=selectedDate===row.date;return '<circle cx="'+X(i)+'" cy="'+Y(vals[i])+'" r="'+(selected?6:4.5)+'" fill="var(--terra)" stroke="'+(selected?'var(--paper)':'none')+'" stroke-width="2" style="cursor:pointer" role="button" tabindex="0" aria-label="Xem số liệu ngày '+row.date+'" data-act="reportday" data-date="'+row.date+'"><title>'+row.date+': '+money(row.order_value)+' · '+row.completed_orders+' đơn hoàn thành/đã thu · bấm để xem số liệu ngày</title></circle>'}).join('')+'<text x="'+(X(n-1)-7)+'" y="'+(Y(last)-10)+'" text-anchor="end" font-size="11" font-weight="700" fill="var(--ink)">'+dec(last,1)+' tr</text>'+labels+'</svg>';
}
function spark(vals){
  if(!vals||!vals.length)return '';
  var W=110,H=28,mx=Math.max.apply(null,vals),mn=Math.min.apply(null,vals),n=vals.length;
  return '<svg viewBox="0 0 '+W+' '+H+'" width="110" height="28" aria-hidden="true"><polyline fill="none" stroke="var(--ink)" stroke-width="1.6" points="'+vals.map(function(v,i){return (i*W/Math.max(n-1,1)).toFixed(1)+','+(H-3-(v-mn)/((mx-mn)||1)*(H-8)).toFixed(1)}).join(' ')+'"/><circle cx="'+W+'" cy="'+(H-3-(vals[n-1]-mn)/((mx-mn)||1)*(H-8)).toFixed(1)+'" r="3" fill="var(--terra)"/></svg>';
}
V['a-rep']={dj:['/api/admin/reports/?days=7|14','api_admin_reports','Đơn hoàn thành và PaymentTransaction trong cơ sở dữ liệu'],html:function(){
  var report=window.adminReport;
  if(!report){
    var message=window.adminReportError?'Không tải được dữ liệu báo cáo. Hãy thử tải lại.':'Đang tải báo cáo từ cơ sở dữ liệu…';
    return ph('Báo cáo','Đơn hàng <span class="it">và thanh toán</span>','<button class="btn ghost" data-act="refreshReports">Làm mới</button>')+'<div class="empty">'+message+'</div>';
  }
  var n=report.days,summary=report.summary,series=report.series||[],branches=report.branches||[],transactions=report.transactions||[];
  var selectedDay=series.filter(function(row){return row.date===S.aReportDate})[0]||null;
  var selectedDateLabel=selectedDay?selectedDay.date.slice(8,10)+'/'+selectedDay.date.slice(5,7)+'/'+selectedDay.date.slice(0,4):'';
  var methods=report.payment_methods||[],methodTotal=methods.reduce(function(sum,m){return sum+m.count},0);
  var branchRows=branches.map(function(b){
    var share=summary.order_value?Math.round(b.order_value/summary.order_value*100):0;
    return '<tr><td class="nm">'+esc(b.id)+' · '+esc(b.name)+'</td><td class="tr mono">'+b.completed_orders+'</td><td class="tr mono"><b>'+dec(b.order_value/1000000,1)+'</b></td><td><div class="meter terra"><i style="width:'+share+'%"></i></div><div class="mono dim" style="font-size:11px;margin-top:3px">'+share+'%</div></td><td>'+spark(b.daily)+'</td><td class="tr mono">'+dec(b.order_value/1000000/n,1)+'</td></tr>';
  }).join('');
  var transactionRows=transactions.map(function(t){
    var statusClass=t.status==='Đã thanh toán'?'ok':(['Đã hủy','Giao không thành công'].indexOf(t.status)>-1?'bad':'warn');
    return '<tr><td>'+pill(t.record_type||'Giao dịch',t.record_type==='Đơn giao không thành công'?'bad':'')+'</td><td class="mono nm nw">'+esc(t.invoice_number||'—')+'</td><td class="mono nw">'+esc(t.provider_transaction_id||'—')+'</td><td class="mono nw">'+esc(t.order_code)+'</td><td>'+esc(t.branch)+'</td><td>'+esc(t.payment_method)+'</td><td class="tr mono nw">'+money(t.amount)+'</td><td class="mono nw">'+esc(t.created_at)+'</td><td class="mono nw">'+esc(t.paid_at||'—')+'</td><td>'+pill(t.status,statusClass)+'</td></tr>';
  }).join('');
  var methodRows=methods.length?methods.map(function(m){return '<div class="row" style="justify-content:space-between;padding:6px 0;border-bottom:1px dashed var(--edge-soft)"><span>'+esc(m.name)+'</span><b class="mono">'+m.count+' · '+money(m.amount)+'</b></div>'}).join(''):'<div class="empty">Chưa có giao dịch thanh toán thành công trong kỳ.</div>';
  return ph('Báo cáo · '+n+' ngày gần nhất','Đơn hoàn thành <span class="it">và thanh toán đã ghi nhận</span>','<div class="row"><button class="btn ghost" data-act="csv" data-w="rev">Xuất doanh thu CSV</button><button class="btn" data-act="csv" data-w="tx">Xuất giao dịch CSV</button></div>')+
  '<div class="row" style="margin-bottom:18px">'+[['7','7 ngày'],['14','14 ngày']].map(function(r){return '<button class="chip'+(String(n)===r[0]?' on':'')+'" data-act="arange" data-r="'+r[0]+'">'+r[1]+'</button>'}).join('')+'</div>'+
  '<div class="bento"><section class="plate s8"><div class="row" style="margin-bottom:10px"><h2 class="h3">Giá trị đơn hoàn thành và đơn tại bàn đã thu</h2><span class="cap right">Triệu đồng</span></div><div class="cap" style="margin-bottom:8px">Đơn giao: theo ngày đặt · đơn tại bàn: theo ngày thanh toán · bấm một điểm để xem theo ngày</div>'+lineChart(series,S.aReportDate)+'</section>'+
  '<section class="plate ink s4"><div class="row"><div class="cap">Giá trị đơn hoàn thành · '+(selectedDay?selectedDateLabel:n+' ngày')+'</div>'+(selectedDay?'<button class="btn ghost sm" data-act="clearReportDay" style="color:#848380">Tổng kết cả kỳ</button>':'')+'</div><div class="num" style="font-size:42px;margin:10px 0">'+money(selectedDay?selectedDay.order_value:summary.order_value)+'</div><div class="mono" style="font-size:12px;opacity:.75">'+(selectedDay?selectedDay.completed_orders+' đơn hoàn thành trong ngày':summary.completed_orders+' đơn hoàn thành · TB '+dec(summary.order_value/1000000/n,1)+' tr/ngày')+'</div><hr class="foil" style="margin:18px 0"><div class="cap" style="margin-bottom:8px">Thanh toán đã xác nhận</div><div class="num" style="font-size:28px">'+money(selectedDay?selectedDay.paid_amount:summary.paid_amount)+'</div><div class="mono" style="font-size:12px;opacity:.75">'+(selectedDay?selectedDay.paid_transactions+' giao dịch đã thanh toán trong ngày':summary.paid_transactions+' giao dịch có trạng thái đã thanh toán')+'</div></section>'+
  '<section class="plate s5"><div class="cap" style="margin-bottom:10px">Giao dịch thanh toán thành công theo phương thức · '+methodTotal+'</div>'+methodRows+'<p class="dim" style="font-size:11.5px;margin:10px 0 0">COD chỉ được ghi nhận là đã thu sau khi chi nhánh xác nhận giao hàng và thu tiền.</p></section>'+
  '<section class="plate s7 tight"><div class="cap" style="padding:8px 10px">Giá trị đơn hoàn thành theo chi nhánh</div><div class="tw"><table class="tbl"><thead><tr><th>Chi nhánh</th><th class="tr">Đơn hoàn thành</th><th class="tr">Giá trị (tr)</th><th style="min-width:100px">Tỷ trọng</th><th>Xu hướng</th><th class="tr">TB/ngày (tr)</th></tr></thead><tbody>'+(branchRows||'<tr><td colspan="6"><div class="empty">Chưa có đơn hoàn thành trong kỳ.</div></td></tr>')+'</tbody></table></div></section>'+
  '<section class="plate s12 tight"><div class="cap" style="padding:8px 10px">Giao dịch thanh toán và đơn online trong kỳ · '+transactions.length+'</div><div class="tw"><table class="tbl"><thead><tr><th>Loại bản ghi</th><th>Mã phiếu</th><th>Mã giao dịch cổng</th><th>Đơn</th><th>Chi nhánh</th><th>Phương thức</th><th class="tr">Số tiền</th><th>Tạo lúc</th><th>Đã thanh toán lúc</th><th>Trạng thái</th></tr></thead><tbody>'+(transactionRows||'<tr><td colspan="10"><div class="empty">Chưa có giao dịch hoặc đơn online trong kỳ.</div></td></tr>')+'</tbody></table></div></section></div>';
}};
ACT.arange=function(d){S.aRange=d.r;S.aReportDate=null;window.adminReport=null;render();loadAdminReports()};
ACT.reportday=function(d){S.aReportDate=d.date;render()};
ACT.clearReportDay=function(){S.aReportDate=null;render()};
ACT.refreshReports=function(){loadAdminReports()};
ACT.csv=function(d){
  var report=window.adminReport;if(!report)return;
  var rows,title;
  if(d.w==='tx'){
    title='Giao dịch thanh toán và đơn online trong kỳ (CSV)';
    rows=[['loai_ban_ghi','ma_phieu','ma_giao_dich_cong','ma_don','chi_nhanh','phuong_thuc','so_tien_vnd','trang_thai','tao_luc','da_thanh_toan_luc']].concat(report.transactions.map(function(t){return [t.record_type,t.invoice_number,t.provider_transaction_id,t.order_code,t.branch,t.payment_method,t.amount,t.status,t.created_at,t.paid_at]}));
  }else{
    title='Đơn hoàn thành và thanh toán theo ngày (CSV)';
    rows=[['ngay','don_hoan_thanh','gia_tri_don_hoan_thanh_vnd','giao_dich_da_thanh_toan','tien_da_thanh_toan_vnd'].concat(report.branches.map(function(b){return b.name+'_gia_tri_don_hoan_thanh_vnd'}))].concat(report.series.map(function(row,index){return [row.date,row.completed_orders,row.order_value,row.paid_transactions,row.paid_amount].concat(report.branches.map(function(b){return b.daily[index]||0}))}));
  }
  var csv=rows.map(function(r){return r.map(function(c){return '"'+String(c==null?'':c).replace(/"/g,'""')+'"'}).join(',')}).join('\n');
  S.layer={k:'csv',title:title,csv:csv};renderLayer();
};
LAY.csv=function(l){return '<div class="mdl" role="dialog" aria-label="'+esc(l.title)+'"><div class="row" style="margin-bottom:10px"><h3 class="h3">'+esc(l.title)+'</h3><button class="btn ghost sm right" data-act="closeLayer">Đóng</button></div><p class="dim" style="font-size:13.5px;margin-bottom:12px">CSV được tạo từ dữ liệu báo cáo đã tải từ cơ sở dữ liệu. Sao chép nội dung bên dưới.</p><textarea id="csvt" class="in" rows="10" readonly style="font-family:var(--f-m);font-size:12px">'+esc(l.csv)+'</textarea><div class="row" style="margin-top:12px"><button class="btn terra" data-act="copycsv">Sao chép CSV</button></div></div>'};
ACT.copycsv=function(){var t=$('#csvt');if(!t)return;t.select();try{navigator.clipboard.writeText(t.value).then(function(){toast('Đã sao chép CSV')},function(){toast('Đã chọn sẵn nội dung, nhấn Ctrl+C để sao chép')})}catch(e){toast('Đã chọn sẵn nội dung, nhấn Ctrl+C để sao chép')}};

/* ================= ADMIN: CONFIG ================= */
V['a-cfg']={dj:['/api/admin/overview/','api_admin_overview','Quy tắc điều phối do máy chủ áp dụng'],html:function(){
  return ph('Cấu hình điều phối','Quy tắc <span class="it">đang dùng trong hệ thống</span>')+
    '<div class="plate"><p class="lead">Đơn hàng được phân chi nhánh theo bộ quy tắc hiện có trên máy chủ.</p><p class="dim">Các tham số tùy chỉnh chưa được lưu trong cơ sở dữ liệu, nên phần chỉnh sửa và xem trước đã được gỡ khỏi trang này.</p></div>';
}};

/* ================= ADMIN: CHỈNH SỬA MÓN ĂN (MODAL) ================= */
ACT['admin-edit-product'] = function(d) {
  var code = d.code;

  fetch('/api/admin/ingredients/', { credentials: 'same-origin' })
  .then(r => r.json())
  .then(function(ingData) {
    if (ingData.error) throw new Error(ingData.error);
    window.currentIngredientsList = ingData.ingredients || [];
    window.ingredientListLoadError = '';

    var modalHtml = `
      <div id="edit-product-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:9999;display:flex;align-items:center;justify-content:center;padding:20px;">
        <div style="background:white;border-radius:12px;width:100%;max-width:600px;max-height:90vh;overflow-y:auto;padding:20px;position:relative;">
          <button id="close-modal" style="position:absolute;top:15px;right:15px;background:none;border:none;font-size:24px;cursor:pointer;">&times;</button>
          <h2 style="margin-top:0;margin-bottom:20px;">Chỉnh sửa món ăn (Toàn hệ thống)</h2>

          <form id="edit-product-form" onsubmit="event.preventDefault();">
            <div class="fld">
              <label>Tên món ăn</label>
              <input type="text" id="ep-name" class="in" style="width:100%;border:1px solid #ddd;padding:10px;border-radius:6px;" required>
            </div>

            <div class="fld" style="margin-top:15px;">
              <label>Danh mục</label>
              <input type="text" id="ep-category" list="edit-product-categories" class="in" style="width:100%;border:1px solid #ddd;padding:10px;border-radius:6px;" required>
              <datalist id="edit-product-categories">${CATS.map(function(category){return '<option value="'+esc(category[0])+'">'+esc(category[1])+'</option>';}).join('')}</datalist>
            </div>

            <div class="fld" style="margin-top:15px;">
              <label>Giá bán (VNĐ)</label>
              <input type="number" id="ep-price" class="in" style="width:100%;border:1px solid #ddd;padding:10px;border-radius:6px;" step="1000" min="0" required>
            </div>

            <div class="fld" style="margin-top:15px;">
              <label>Ảnh món ăn – Link Google Drive hoặc URL ảnh</label>
              <input type="url" id="ep-image-url" class="in" style="width:100%;padding:10px;border:1px solid #ddd;border-radius:6px;" placeholder="https://drive.google.com/file/d/... hoặc https://...">
              <div id="ep-image-preview" style="margin-top:10px;"></div>
            </div>

            <div class="fld" style="margin-top:15px;">
              <label>Mô tả món</label>
              <textarea id="ep-description" class="in" rows="3" style="width:100%;padding:10px;border:1px solid #ddd;border-radius:6px;"></textarea>
            </div>

            <hr style="margin:20px 0;border:none;border-top:1px solid #eee;">

            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
              <h3 style="margin:0;font-size:16px;">Định lượng nguyên liệu (1 phần)</h3>
              <button type="button" class="btn sm terra" onclick="adminAddRecipeRow()">+ Thêm NVL</button>
            </div>
            <div id="ep-recipes-container" style="display:flex;flex-direction:column;gap:10px;"></div>

            <div style="margin-top:30px;text-align:right;">
              <button type="button" class="btn ghost" onclick="document.getElementById('edit-product-modal').remove()">Hủy</button>
              <button type="button" class="btn terra" id="save-product-btn" onclick="adminSaveProduct('${code}')">Lưu thay đổi</button>
            </div>
          </form>
        </div>
      </div>
    `;

    document.body.insertAdjacentHTML('beforeend', modalHtml);

    document.getElementById('close-modal').onclick = function() {
      document.getElementById('edit-product-modal').remove();
    };

    return fetch('/api/branch/products/' + code + '/update/', { credentials: 'same-origin' });
  })
  .then(r => r.json())
  .then(function(data) {
    if(data.error) throw new Error(data.error);
    document.getElementById('ep-name').value = data.name;
    document.getElementById('ep-category').value = data.category || '';
    document.getElementById('ep-price').value = data.price;
    document.getElementById('ep-description').value = data.description || '';

    var epUrlEl = document.getElementById('ep-image-url');
    if (epUrlEl) {
      epUrlEl.value = data.image_url || '';
      epUrlEl.addEventListener('input', function() {
        var prevEl = document.getElementById('ep-image-preview');
        var norm = normalizeDriveUrl(this.value);
        prevEl.innerHTML = norm
          ? '<img src="' + norm + '" style="max-width:200px;max-height:200px;border-radius:8px;border:1px solid #eee;" onerror="this.style.display=\'none\'">'
          : '';
      });
      epUrlEl.dispatchEvent(new Event('input'));
    }

    var container = document.getElementById('ep-recipes-container');
    container.innerHTML = '';

    if (data.recipes && data.recipes.length > 0) {
      data.recipes.forEach(function(r) {
        adminAddRecipeRow(r.name, r.qty, r.unit);
      });
    } else {
      adminAddRecipeRow();
    }
  }).catch(function(err) {
    toast('Lỗi tải thông tin: ' + err.message);
    var m = document.getElementById('edit-product-modal');
    if(m) m.remove();
  });
};

function adminAddRecipeRow(name = '', qty = '', unit = '') {
  var container = document.getElementById('ep-recipes-container');
  var div = document.createElement('div');
  div.className = 'recipe-row';
  div.style.display = 'flex';
  div.style.gap = '10px';
  div.style.alignItems = 'center';

  div.innerHTML = `
    <div class="ingredient-picker" style="flex:2;min-width:0;position:relative;">
      <input type="text" class="in recipe-name" value="${esc(name)}" placeholder="Gõ hoặc chọn NVL..." autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" style="width:100%;padding:8px;" onfocus="openIngredientMenu(this)" oninput="filterIngredientMenu(this)" onkeydown="ingredientMenuKeydown(event,this)">
      <div class="ingredient-options" role="listbox" hidden></div>
    </div>
    <input type="number" class="in recipe-qty" value="${qty}" step="0.001" min="0" placeholder="SL" style="flex:1;padding:8px;border:1px solid #ddd;border-radius:6px;">
    <input type="text" class="in recipe-unit" value="${unit}" placeholder="ĐV" style="flex:1;padding:8px;border:1px solid #ddd;border-radius:6px;" readonly>
    <button type="button" class="btn sm ghost" style="color:red;padding:8px;" onclick="this.parentElement.remove()">Xóa</button>
  `;
  container.appendChild(div);
}

window.adminUpdateRecipeUnit = function(inputEl) {
  updateIngredientUnit(inputEl);
};

function adminSaveProduct(code) {
  var btn = document.getElementById('save-product-btn');
  btn.innerText = 'Đang lưu...';
  btn.disabled = true;

  var newName = document.getElementById('ep-name').value;
  var newCategory = document.getElementById('ep-category').value.trim();
  var newPrice = parseInt(document.getElementById('ep-price').value, 10) || 0;
  var newDescription = document.getElementById('ep-description').value;
  if (!newName.trim() || !newCategory || newPrice < 0) {
    toast('Vui lòng nhập tên, danh mục và giá món hợp lệ.');
    btn.innerText = 'Lưu thay đổi';
    btn.disabled = false;
    return;
  }

  var formData = new FormData();
  formData.append('name', newName.trim());
  formData.append('category', newCategory);
  formData.append('price', newPrice);
  formData.append('description', newDescription);

  formData.append('image_url', document.getElementById('ep-image-url').value || '');

  var csrf = document.querySelector('input[name="csrfmiddlewaretoken"]');
  var headers = { 'X-CSRFToken': csrf ? csrf.value : '' };

  fetch('/api/branch/products/' + code + '/update/', {
    method: 'POST',
    headers: headers,
    body: formData
  })
  .then(r => {
    if (!r.ok) return r.text().then(text => { throw new Error("Lỗi Server: " + text); });
    return r.json();
  })
  .then(data => {
    if (data.error) throw new Error(data.error);

    var recipes = [];
    document.querySelectorAll('#ep-recipes-container .recipe-row').forEach(function(row) {
      var name = row.querySelector('.recipe-name').value.trim();
      var qty = row.querySelector('.recipe-qty').value;
      var unit = row.querySelector('.recipe-unit').value.trim();
      if (name && qty > 0 && unit) {
        recipes.push({ name: name, qty: qty, unit: unit });
      }
    });

    return fetch('/api/branch/products/' + code + '/recipe/', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrf ? csrf.value : ''
      },
      body: JSON.stringify({ recipes: recipes })
    }).then(r => r.json());
  })
  .then(data => {
    if (data.error) throw new Error(data.error);
    return fetch('/api/admin/products/', { credentials: 'same-origin' });
  })
  .then(r => r.json())
  .then(data => {
    if (data.error) throw new Error(data.error);
    setProductCatalog(data.products);
    toast('Đã lưu thay đổi và cập nhật dữ liệu!');
    document.getElementById('edit-product-modal').remove();
    render();
  })
  .catch(err => {
    console.error("Lỗi:", err);
    toast('Lỗi: ' + err.message);
    btn.innerText = 'Lưu thay đổi';
    btn.disabled = false;
  });
}
/* ================= MODAL THÊM MÓN ĂN MỚI ================= */
ACT['open-add-product'] = function() {
  window.ingredientListLoadError = '';
  toast('Đang tải danh sách nguyên liệu...');

  fetch('/api/admin/ingredients/', { credentials: 'same-origin' })
    .then(function(response){
      return response.json().then(function(data){
        if(!response.ok||data.error)throw new Error(data.error||'Không tải được danh sách nguyên liệu.');
        return data;
      });
    })
    .catch(function(error){
      toast('Không tải được danh sách nguyên liệu; bạn vẫn có thể thêm món.');
      return {ingredients:[],loadError:error.message||'Không tải được danh sách.'};
    })
    .then(data => {
      var allIngredients = data.ingredients || [];
      window.currentIngredientsList = allIngredients;
      window.ingredientListLoadError = data.loadError || '';

      var catOptions = CATS.map(function(c) {
          return '<option value="'+esc(c[0])+'">'+esc(c[1])+'</option>';
      }).join('');

      var datalistHtml = '<datalist id="available-product-categories">'+catOptions+'</datalist>';

      var modalHtml = `
        <div id="add-product-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:9999;display:flex;align-items:center;justify-content:center;padding:20px; backdrop-filter: blur(2px);">
          ${datalistHtml}
          <div style="background:var(--paper);color:var(--ink);border-radius:16px;width:100%;max-width:800px;max-height:90vh;display:flex;flex-direction:column;box-shadow:0 10px 40px rgba(0,0,0,0.3); overflow:hidden;">

            <div class="row" style="padding:20px 24px; border-bottom:1px solid var(--edge); flex:none; background:var(--paper-2);">
              <h3 class="h3" style="margin:0; flex:1;">Thêm món vào thực đơn</h3>
              <button id="close-add-modal" style="background:none;border:none;color:var(--ink);font-size:28px;cursor:pointer;line-height:1;">&times;</button>
            </div>

            <div style="padding:24px; overflow-y:auto; flex:1; display:grid; grid-template-columns: 1fr 1.5fr; gap:24px;">

              <!-- CỘT TRÁI: ẢNH & GIÁ -->
              <div>
                <div style="width:100%; aspect-ratio:1/1; border:2px dashed var(--edge); border-radius:12px; display:flex; align-items:center; justify-content:center; overflow:hidden; position:relative; background:#f9f9f9;">
                  <img id="ap-image-preview" style="width:100%; height:100%; object-fit:cover; display:none;">
                  <div id="ap-image-placeholder" style="text-align:center; color:#999;">
                    <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"/></svg>
                    <div style="margin-top:8px; font-size:14px;">Dán link ảnh bên dưới</div>
                  </div>
                </div>
                <div class="fld" style="margin-top:12px;">
                  <label>Link ảnh (Google Drive hoặc URL)</label>
                  <input type="url" id="ap-image-url" class="in" style="width:100%; padding:10px; font-size:13px;" placeholder="https://drive.google.com/file/d/..." oninput="previewProductImageUrl(this)">
                </div>
                <div class="fld" style="margin-top:20px;">
                  <label>Giá bán (VNĐ)</label>
                  <input type="number" id="ap-price" class="in" style="width:100%; padding:10px; font-size:18px; font-weight:bold;" placeholder="Nhập giá món" step="1000">
                </div>
              </div>

              <!-- CỘT PHẢI: THÔNG TIN -->
              <div style="display:flex; flex-direction:column; gap:16px;">
                <div class="fld">
                  <label>Tên món ăn</label>
                  <input type="text" id="ap-name" class="in" style="width:100%; padding:10px; font-size:18px; font-weight:bold;" placeholder="Nhập tên món">
                </div>

                <div class="fld">
                  <label>Danh mục</label>
                  <input type="text" id="ap-cat" list="available-product-categories" class="in" style="width:100%; padding:10px;" placeholder="Nhập danh mục món">
                </div>

                <div class="fld">
                  <label>Mô tả ngắn</label>
                  <textarea id="ap-desc" class="in" rows="2" style="width:100%; padding:10px;" placeholder="Mô tả hương vị, thành phần..."></textarea>
                </div>

                <hr style="border:none; border-top:1px solid var(--edge); margin:4px 0;">

                <div>
                  <div style="font-weight:bold; margin-bottom:12px;">Nguyên liệu (Định lượng 1 phần)</div>
                  <div id="ap-recipes" style="display:flex; flex-direction:column; gap:10px;"></div>
                  <button type="button" class="btn sm ghost" style="margin-top:12px;" onclick="addNewRecipeRow()">+ Thêm nguyên liệu</button>
                </div>
              </div>
            </div>

            <div class="row" style="padding:16px 24px; border-top:1px solid var(--edge); justify-content:flex-end; gap:12px; flex:none; background:var(--paper-2);">
              <button class="btn ghost" onclick="document.getElementById('add-product-modal').remove()">Hủy</button>
              <button class="btn terra" id="btn-save-product" onclick="submitNewProduct()">Lưu món ăn</button>
            </div>
          </div>
        </div>
      `;

      document.body.insertAdjacentHTML('beforeend', modalHtml);
      document.getElementById('close-add-modal').onclick = function() {
        document.getElementById('add-product-modal').remove();
      };

      addNewRecipeRow();
    })
    .catch(err => {
      toast('Lỗi tải danh sách nguyên liệu: ' + err.message);
    });
};

window.previewProductImageUrl = function(input) {
  var norm = normalizeDriveUrl(input.value);
  var img = document.getElementById('ap-image-preview');
  var placeholder = document.getElementById('ap-image-placeholder');
  if (!img) return;
  if (norm) {
    img.src = norm;
    img.style.display = 'block';
    img.onerror = function() {
      img.style.display = 'none';
      if (placeholder) placeholder.style.display = 'block';
    };
    if (placeholder) placeholder.style.display = 'none';
  } else {
    img.style.display = 'none';
    if (placeholder) placeholder.style.display = 'block';
  }
};

window.addNewRecipeRow = function() {
  var container = document.getElementById('ap-recipes');
  var div = document.createElement('div');
  div.className = 'recipe-row';
  div.style.display = 'grid';
  div.style.gridTemplateColumns = '2fr 1fr 1fr auto';
  div.style.gap = '8px';
  div.style.alignItems = 'center';

  div.innerHTML = `
    <div class="ingredient-picker" style="min-width:0;position:relative;">
      <input type="text" class="in recipe-name" placeholder="Gõ hoặc chọn NVL..." autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" style="width:100%;padding:8px;" onfocus="openIngredientMenu(this)" oninput="filterIngredientMenu(this)" onkeydown="ingredientMenuKeydown(event,this)">
      <div class="ingredient-options" role="listbox" hidden></div>
    </div>
    <input type="number" class="in recipe-qty" step="0.001" min="0" placeholder="Số lượng" style="width:100%; padding:8px;">
    <input type="text" class="in recipe-unit" placeholder="Đơn vị" style="width:100%; padding:8px;">
    <button type="button" class="btn ghost" style="padding:8px; color:red;" onclick="this.parentElement.remove()">✕</button>
  `;
  container.appendChild(div);
};

window.autoFillUnit = function(inputEl) {
  updateIngredientUnit(inputEl);
};

function matchingIngredients(value) {
  var query=String(value||'').trim().toLocaleLowerCase('vi');
  var ingredients=Array.isArray(window.currentIngredientsList)?window.currentIngredientsList:[];
  return query?ingredients.filter(function(item){return String(item.name||'').toLocaleLowerCase('vi').indexOf(query)>-1}):ingredients;
}

function updateIngredientUnit(inputEl) {
  var row=inputEl.closest('.recipe-row');
  var unitInput=row&&row.querySelector('.recipe-unit');
  if(!unitInput)return;
  var name=String(inputEl.value||'').trim().toLocaleLowerCase('vi');
  var match=(Array.isArray(window.currentIngredientsList)?window.currentIngredientsList:[]).find(function(item){return String(item.name||'').trim().toLocaleLowerCase('vi')===name});
  unitInput.value=match&&match.unit?match.unit:'';
}

window.openIngredientMenu=function(inputEl){
  renderIngredientMenu(inputEl,inputEl.value);
};

window.filterIngredientMenu=function(inputEl){
  updateIngredientUnit(inputEl);
  renderIngredientMenu(inputEl,inputEl.value);
};

function renderIngredientMenu(inputEl,query){
  var picker=inputEl.closest('.ingredient-picker');
  var menu=picker&&picker.querySelector('.ingredient-options');
  if(!menu)return;
  var rows=matchingIngredients(query);
  menu.innerHTML=rows.length?rows.map(function(item){
    return '<button type="button" class="ingredient-option" role="option" data-ingredient-name="'+esc(item.name)+'" data-ingredient-unit="'+esc(item.unit||'')+'" onmousedown="event.preventDefault()" onclick="chooseIngredientOption(this)"><span>'+esc(item.name)+'</span><small>'+esc(item.unit||'')+'</small></button>';
  }).join(''):'<div class="ingredient-empty">'+(Array.isArray(window.currentIngredientsList)&&window.currentIngredientsList.length?'Không tìm thấy nguyên liệu phù hợp.':(window.ingredientListLoadError?'Không tải được danh sách: '+esc(window.ingredientListLoadError):'Chưa có nguyên liệu trong kho để chọn.'))+'</div>';
  menu.hidden=false;
  menu.dataset.activeIndex='-1';
  inputEl.setAttribute('aria-expanded','true');
}

window.chooseIngredientOption=function(option){
  var picker=option.closest('.ingredient-picker');
  var inputEl=picker&&picker.querySelector('.recipe-name');
  if(!inputEl)return;
  inputEl.value=option.dataset.ingredientName||'';
  updateIngredientUnit(inputEl);
  var menu=picker.querySelector('.ingredient-options');
  if(menu)menu.hidden=true;
  inputEl.setAttribute('aria-expanded','false');
  inputEl.focus();
};

window.ingredientMenuKeydown=function(event,inputEl){
  var picker=inputEl.closest('.ingredient-picker');
  var menu=picker&&picker.querySelector('.ingredient-options');
  if(!menu)return;
  var options=Array.prototype.slice.call(menu.querySelectorAll('.ingredient-option'));
  var index=Number(menu.dataset.activeIndex||-1);
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){
    if(menu.hidden){renderIngredientMenu(inputEl,inputEl.value);options=Array.prototype.slice.call(menu.querySelectorAll('.ingredient-option'));index=-1}
    if(!options.length)return;
    event.preventDefault();
    index=event.key==='ArrowDown'?Math.min(index+1,options.length-1):(index<0?options.length-1:Math.max(index-1,0));
    menu.dataset.activeIndex=String(index);
    options.forEach(function(option,i){option.setAttribute('aria-selected',i===index?'true':'false')});
    options[index].scrollIntoView({block:'nearest'});
  }else if(event.key==='Enter'&&!menu.hidden&&index>=0&&options[index]){
    event.preventDefault();chooseIngredientOption(options[index]);
  }else if(event.key==='Escape'&&!menu.hidden){
    event.preventDefault();menu.hidden=true;inputEl.setAttribute('aria-expanded','false');
  }
};

document.addEventListener('focusout',function(event){
  var picker=event.target&&event.target.closest?event.target.closest('.ingredient-picker'):null;
  if(!picker)return;
  window.setTimeout(function(){
    if(!picker.contains(document.activeElement)){
      var menu=picker.querySelector('.ingredient-options');
      var inputEl=picker.querySelector('.recipe-name');
      if(menu)menu.hidden=true;
      if(inputEl)inputEl.setAttribute('aria-expanded','false');
    }
  },120);
});

window.submitNewProduct = function() {
  var btn = document.getElementById('btn-save-product');
  btn.innerText = 'Đang lưu...';
  btn.disabled = true;

  var name = document.getElementById('ap-name').value;
  var cat = document.getElementById('ap-cat').value;
  var price = document.getElementById('ap-price').value;
  var desc = document.getElementById('ap-desc').value;
  var imageUrl = document.getElementById('ap-image-url').value || '';

  if (!name.trim() || !cat.trim() || price === '' || !Number.isFinite(Number(price)) || Number(price) < 0) {
    toast('Vui lòng nhập tên, danh mục và giá món ăn.');
    btn.innerText = 'Lưu món ăn';
    btn.disabled = false;
    return;
  }

  var recipes = [];
  document.querySelectorAll('#ap-recipes .recipe-row').forEach(function(row) {
    var ingName = row.querySelector('.recipe-name').value.trim();
    var qty = row.querySelector('.recipe-qty').value;
    var unit = row.querySelector('.recipe-unit').value.trim();
    if (ingName && qty > 0 && unit) {
      recipes.push({ name: ingName, qty: parseFloat(qty), unit: unit });
    }
  });

  var formData = new FormData();
  formData.append('name', name.trim());
  formData.append('category', cat.trim());
  formData.append('price', price);
  formData.append('description', desc);
  formData.append('recipes', JSON.stringify(recipes));
  formData.append('image_url', imageUrl);

  var csrf = $('#admin-csrf-form input[name="csrfmiddlewaretoken"]');
  var headers = { 'X-CSRFToken': csrf ? csrf.value : '' };

  fetch('/api/admin/products/create/', {
    method: 'POST',
    headers: headers,
    body: formData
  })
  .then(function(response){
    return response.json().then(function(data){
      if(!response.ok||data.error)throw new Error(data.error||'Máy chủ không lưu được món ăn.');
      return data;
    });
  })
  .then(data => {
    var modal=document.getElementById('add-product-modal');
    if(modal)modal.remove();
    S.aPc='all';
    toast('Đã lưu món ăn.');
    loadProducts().then(function(){render()}).catch(function(error){
      console.error('Đã lưu món nhưng chưa tải lại catalog:',error);
      toast('Món đã lưu. Hãy tải lại trang nếu chưa thấy trong danh sách.');
    });
  })
  .catch(err => {
    toast('Lỗi: ' + err.message);
    btn.innerText = 'Lưu món ăn';
    btn.disabled = false;
  });
};

/* ================= ĐỒNG BỘ DỮ LIỆU TỪ API ================= */
window.bOrd = function(bid) { return window.orders.filter(function(order) { return order.br === bid; }); };

function getCsrfToken() {
    var cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        document.cookie.split(';').some(function(cookie) {
            cookie = cookie.trim();
            if (cookie.indexOf('csrftoken=') === 0) {
                cookieValue = decodeURIComponent(cookie.slice(10));
                return true;
            }
            return false;
        });
    }
    return cookieValue;
}
// 6. Kết nối API Database
function loadBranches() {
    return fetch('/api/admin/branches/', { credentials: 'same-origin' })
        .then(function(response){return response.json().then(function(data){if(!response.ok)throw new Error(data.error||'Không tải được danh sách chi nhánh.');return data})})
        .then(data => {
            window.BR = (data.branches || []).filter(function(branch){return String(branch.id)!=='ALL'}).map(function(branch) {
                return {
                    id: String(branch.id), n: branch.name, addr: branch.address,
                    open: branch.is_active, accepting: branch.is_accepting_orders,
                    cap: branch.max_capacity, active_orders: branch.active_orders,
                    tel: branch.phone, staff: branch.staff_count,
                    lat: branch.lat, lng: branch.lng
                };
            });
            window.BM = Object.create(null);
            window.BR.forEach(function(branch){window.BM[branch.id]=branch});
            if (!window.BM[window.S.aSel]) window.S.aSel = window.BR[0] ? window.BR[0].id : null;
            if (!window.BM[window.S.br]) window.S.br = window.BR[0] ? window.BR[0].id : null;
            return window.BR;
        }).catch(function(error){
            console.error('Lỗi tải danh sách chi nhánh:', error);
            window.BR = window.BR || [];
            window.BM = window.BM || Object.create(null);
            return null;
        });
}

function loadUsers() {
    return fetch('/api/admin/users/', { credentials: 'same-origin' })
        .then(function(r){return r.json().then(function(data){if(!r.ok)throw new Error(data.error||'Không tải được danh sách người dùng.');return data;});})
        .then(data => {
            if (data.users) {
                window.USERS = data.users.map(function(u) {
                    return { id: u.id, n: u.full_name, role: u.role, br: u.branch, mail: u.email, st: u.is_active ? 'Hoạt động' : 'Tạm khóa', at: u.date_joined };
                });
            }
            return window.USERS||[];
        }).catch(function(error){
            console.error('Lỗi tải danh sách người dùng:', error);
            window.USERS = window.USERS || [];
            return null;
        });
}

function loadProducts() {
    return fetch('/api/admin/products/', { credentials: 'same-origin' })
        .then(function(response){
            return response.text().then(function(body){
                var data;
                try { data = JSON.parse(body); }
                catch (error) {
                    throw new Error(response.ok
                        ? 'API danh sách món không trả về JSON (có thể phiên đăng nhập đã hết hạn).'
                        : 'API danh sách món báo lỗi HTTP ' + response.status + '.');
                }
                if (!response.ok) throw new Error(data.error || ('API danh sách món báo lỗi HTTP ' + response.status + '.'));
                if (!data || !Array.isArray(data.products)) throw new Error('API danh sách món thiếu trường products.');
                return data;
            });
        })
        .then(data => {
            window.adminProductsApiCount = data.products.length;
            window.adminProductsCatalogCount = setProductCatalog(data.products).length;
            window.adminProductsError = null;
            return data.products || [];
        })
        .catch(function(error){
            window.adminProductsError = error.message || 'Không tải được danh sách món.';
            throw error;
        });
}

function loadAdminOverview() {
    return fetch('/api/admin/overview/', { credentials: 'same-origin' })
        .then(function(response) {
            if (!response.ok) throw new Error('Không tải được tổng quan quản trị.');
            return response.json();
        })
        .then(function(data) {
            window.adminOverview = data;
            window.adminOverviewError = false;
            if (window.S && window.S.key === 'a-ctrl') window.render();
            return data;
        })
        .catch(function(error) {
            console.error('Lỗi tải tổng quan quản trị:', error);
            window.adminOverviewError = true;
            if (!window.adminOverview && window.S && window.S.key === 'a-ctrl') window.render();
            return null;
        });
}

function loadAdminReports() {
    var days = Number(window.S && window.S.aRange) === 14 ? 14 : 7;
    return fetch('/api/admin/reports/?days=' + days + '&_=' + Date.now(), { credentials: 'same-origin', cache: 'no-store' })
        .then(function(response) {
            if (!response.ok) throw new Error('Không tải được báo cáo quản trị.');
            return response.json();
        })
        .then(function(data) {
            window.adminReport = data;
            window.adminReportError = false;
            if (window.S && window.S.key === 'a-rep') window.render();
            return data;
        })
        .catch(function(error) {
            console.error('Lỗi tải báo cáo quản trị:', error);
            window.adminReportError = true;
            if (!window.adminReport && window.S && window.S.key === 'a-rep') window.render();
            return null;
        });
}

function loadBranchStats() {
    var days = Number(window.S && window.S.aStatsDays) === 14 ? 14 : 7;
    return fetch('/api/admin/branch-stats/?days=' + days + '&_=' + Date.now(), { credentials: 'same-origin', cache: 'no-store' })
        .then(function(response) {
            if (!response.ok) throw new Error('Không tải được số liệu chi nhánh.');
            return response.json();
        })
        .then(function(data) {
            window.adminBranchStats = data;
            window.adminBranchStatsError = false;
            if (window.S && window.S.key === 'a-stats') window.render();
            return data;
        })
        .catch(function(error) {
            console.error('Lỗi tải số liệu chi nhánh:', error);
            window.adminBranchStatsError = true;
            if (!window.adminBranchStats && window.S && window.S.key === 'a-stats') window.render();
            return null;
        });
}

function loadSalaries() {
    return fetch('/api/admin/salaries/', { credentials: 'same-origin', cache: 'no-store' })
        .then(function(response) {
            if (!response.ok) throw new Error('Không tải được danh sách lương.');
            return response.json();
        })
        .then(function(data) {
            window.adminSalaries = data;
            window.adminSalariesError = false;
            if (window.S && window.S.key === 'a-payroll') window.render();
            return data;
        })
        .catch(function(error) {
            console.error('Lỗi tải lương nhân viên:', error);
            window.adminSalariesError = true;
            if (!window.adminSalaries && window.S && window.S.key === 'a-payroll') window.render();
            return null;
        });
}

function syncAdminOrders() {
    return fetch('/api/admin/orders/', { credentials: 'same-origin' })
        .then(r => r.json())
        .then(data => {
            if (data.orders) {
                window.orders = data.orders;
                if (window.S && (window.S.key === 'a-ord' || window.S.key === 'a-disp')) {
                    window.render();
                }
            }
        }).catch(err => console.error("Lỗi đồng bộ đơn hàng:", err));
}

// 7. Khởi tạo dữ liệu
Promise.all([loadBranches(), loadUsers(), loadProducts(), loadAdminOverview(), loadAdminReports(), loadBranchStats(), loadSalaries()])
    .then(() => {
        return syncAdminOrders();
    })
    .then(() => {
        initApp();
    })
    .catch(err => {
        console.error("Lỗi khởi tạo dữ liệu Admin:", err);
        initApp();
    });

// 8. Ghi đè các nút thao tác
ACT.bopen = function(d) {
    var b = BM[d.id]; if (!b) return; var newStatus = !b.open;
    fetch('/api/admin/branches/', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ branch_id: b.id, is_active: newStatus })
    }).then(r => r.json()).then(data => {
        if(data.success) { b.open = newStatus; toast(b.n + (b.open ? ': đã mở cửa' : ': đã đóng cửa')); render(); }
        else { toast('Lỗi: ' + (data.error||'Không cập nhật được chi nhánh.')); }
    }).catch(err => toast('Lỗi kết nối: ' + err.message));
};

ACT.accept = function(d) {
    var b = BM[d.id]; if (!b) return; var newStatus = !b.accepting;
    fetch('/api/admin/branches/', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ branch_id: b.id, is_accepting_orders: newStatus })
    }).then(r => r.json()).then(data => {
        if(data.success) { b.accepting = newStatus; toast(b.n + (b.accepting ? ': đang nhận đơn' : ': tạm ngưng nhận đơn')); render(); }
        else { toast('Lỗi: ' + (data.error||'Không cập nhật được trạng thái nhận đơn.')); }
    }).catch(err => toast('Lỗi kết nối: ' + err.message));
};

ACT.utog = function(d) {
    var u = USERS.filter(function(x){return String(x.id)===String(d.id)})[0]; if (!u) return; var newStatus = u.st !== 'Hoạt động';
    fetch('/api/admin/users/', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ user_id: u.id, is_active: newStatus })
    }).then(r => r.json()).then(data => {
        if(data.success) { u.st = newStatus ? 'Hoạt động' : 'Tạm khóa'; toast(u.n + ': ' + u.st); render(); }
        else { toast('Lỗi: ' + (data.error||'Không cập nhật được người dùng.')); }
    }).catch(err => toast('Lỗi kết nối: ' + err.message));
};

// 9. Tự động cập nhật
setInterval(function() {
    if (window.S && window.S.key === 'a-ctrl') {
        loadAdminOverview();
    } else if (window.S && window.S.key === 'a-rep') {
        loadAdminReports();
    } else if (window.S && (window.S.key === 'a-ord' || window.S.key === 'a-disp')) {
        syncAdminOrders();
    } else if (window.S && window.S.key === 'a-stats') {
        loadBranchStats();
    } else if (window.S && window.S.key === 'a-payroll') {
        loadSalaries();
    }
}, 10000);
