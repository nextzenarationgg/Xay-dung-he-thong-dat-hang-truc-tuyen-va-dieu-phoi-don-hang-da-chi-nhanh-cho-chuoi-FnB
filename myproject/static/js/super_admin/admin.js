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
  sideNav([['a-ctrl','Tổng quan toàn chuỗi','radar'],['a-disp','Điều phối đơn','list'],['a-br','Chi nhánh','pin'],['a-prod','Món ăn','dish'],['a-ord','Đơn hàng','box'],['a-usr','Người dùng','user'],['a-rep','Báo cáo','chart'],['a-cfg','Cấu hình','cog']],S.key)+'</aside>';
}

/* ================= ADMIN: CONTROL ROOM ================= */
S.aFeat=null;S.manual=0;S.aDisp=null;
var SIMN=['Lương Bảo Châu','Tạ Quốc Việt','Kiều Thanh Tâm','Đoàn Hữu Phước','Cao Mỹ Duyên','Lý Trọng Nghĩa'];
var SIMI=[[['d1',1],['d10',1]],[['d6',1],['d3',1]],[['d4',2],['d9',1]],[['d2',1],['d11',2]],[['d3',2],['d14',2]],[['d5',1],['d8',1],['d12',1]]];
var SIMA=['A1','A2','A4','A5','A3','A1'];
function simOrder(){
  var i=S.simN%SIMN.length,items=SIMI[i],ak=SIMA[i],res=evalBranches(items,ak),w=res.filter(function(r){return r.ok})[0];
  S.simN++;
  if(!w){toast('Đơn mô phỏng không có bếp phù hợp ('+ADDR[ak].l+')');return null}
  var no='MQ-261012-0'+(ORDN++),o=mkO(no,SIMN[i],String(100+S.simN*37).slice(-3),w.b.id,items,0,['Ví MoMo','Tiền mặt','Chuyển khoản'][i%3],0,ak,hm(NOW+1+S.simN));
  o.mine=false;o.prep=w.prep;o.snap=res.map(function(r){return {id:r.b.id,ok:r.ok,score:r.score,dist:r.dist,why:r.reasons[0]||''}});o.audit=buildAudit(o);orders.unshift(o);
  S.aFeat=o.no;toast('Đơn '+no.slice(-4)+' → Miêu Quán '+w.b.n+' (điểm '+w.score+')');return o;
}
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
  return '<div class="ctrl"><div class="ctrlh"><span class="live">TỔNG QUAN</span><div class="grow"><div style="font:800 20px var(--f-d);font-stretch:118%">Tổng quan toàn chuỗi</div><div class="cap">Dữ liệu từ cơ sở dữ liệu · cập nhật '+esc(data.updated_at||'')+'</div></div><button class="btn ghost" data-act="refreshOverview">Làm mới</button></div>'+
  '<div class="kstrip kstrip-4"><div><div class="cap">Đơn đặt hôm nay</div><div class="num">'+(today.orders||0)+'</div><div class="d">Tất cả trạng thái</div></div><div><div class="cap">Đang xử lý</div><div class="num">'+(today.active_orders||0)+'</div><div class="d">Từ chờ tiếp nhận đến đang giao</div></div><div><div class="cap">Hoàn thành hôm nay</div><div class="num">'+(today.completed_orders||0)+'</div><div class="d">Theo ngày đặt đơn</div></div><div><div class="cap">Doanh thu hoàn thành</div><div class="num" style="font-size:clamp(22px,2.5vw,36px)">'+money(today.revenue||0)+'</div><div class="d">Đơn hoàn thành hôm nay</div></div></div>'+
  '<div class="bento" style="padding:16px"><section class="plate s6"><div class="row" style="margin-bottom:8px"><h2 class="h3 grow">Doanh thu đơn hoàn thành · 7 ngày</h2><span class="cap">Tổng '+money(completedRevenue)+'</span></div><div class="cap" style="margin-bottom:8px">Tính theo ngày tạo đơn · chỉ cộng đơn đã hoàn thành</div>'+overviewRevenueChart(series)+'</section>'+
  '<section class="plate s6 tight"><div class="cap" style="padding:8px 10px">Chi nhánh · '+branches.length+' điểm bán</div><div class="tw"><table class="tbl"><thead><tr><th>Chi nhánh</th><th>Trạng thái</th><th class="tr">Đơn hôm nay (mọi trạng thái)</th><th class="tr">Đang xử lý / sức chứa</th><th class="tr">Nhân sự</th></tr></thead><tbody>'+(branchRows||'<tr><td colspan="5"><div class="empty">Chưa có chi nhánh.</div></td></tr>')+'</tbody></table></div></section>'+
  '<section class="plate s12 tight"><div class="cap" style="padding:8px 10px">10 đơn mới nhất</div><div class="tw"><table class="tbl"><thead><tr><th>Loại</th><th>Mã đơn</th><th>Thời gian</th><th>Khách hàng / bàn</th><th>Chi nhánh</th><th>Món</th><th class="tr">Tổng tiền</th><th>Thanh toán</th><th>Trạng thái</th></tr></thead><tbody>'+(orderRows||'<tr><td colspan="9"><div class="empty">Chưa có đơn hàng.</div></td></tr>')+'</tbody></table></div></section></div></div>';
}};
ACT.refreshOverview=function(){loadAdminOverview()};
ACT.sim=function(){simOrder();render()};

/* ================= ADMIN: DISPATCH BOARD ================= */
V['a-disp']={dj:['/quan-tri/dieu-phoi/','admin/dispatch_board.html','DispatchBoardView + POST /quan-tri/don/<id>/reassign/'],html:function(){
  var live=orders.filter(function(o){return !o.hist}),wait=live.filter(function(o){return o.st<=1&&o.st>=0});
  var sel=oBy(S.aDisp)||wait[0]||live[0],res=sel?evalBranches(sel.items,sel.ak):[];
  var canMove=sel&&sel.st>=0&&sel.st<=1;
  var hist=live.slice().sort(function(x,y){return x.ago-y.ago}).slice(0,10);
  return ph('Điều phối đơn · '+wait.length+' đơn chưa vào bếp','Hàng đợi <span class="it">điều phối</span>','<button class="btn terra" data-act="sim">+ Mô phỏng đơn mới</button>')+
  '<div class="split"><section class="plate tight"><div class="cap" style="padding:8px 10px">Đơn chờ xác nhận hoặc vừa xác nhận</div><div class="tw"><table class="tbl"><thead><tr><th>Đơn</th><th>Bếp hiện tại</th><th>Trạng thái</th></tr></thead><tbody>'+
  (wait.length?wait.map(function(o){return '<tr data-act="adsel" data-no="'+o.no+'" class="'+(sel&&sel.no===o.no?'sel':'')+'"><td class="nm mono">'+o.no.slice(-4)+'<div class="sub">'+esc(o.cust)+'</div></td><td>'+esc(BM[o.br] ? BM[o.br].n : 'Chưa gán')+'</td><td>'+stPill(o.st)+'</td></tr>'}).join(''):'<tr><td colspan="3"><div class="empty">Không có đơn chờ.</div></td></tr>')+'</tbody></table></div></section>'+
  '<section class="plate">'+(sel?'<div class="row"><b class="num" style="font-size:22px">'+sel.no+'</b>'+stPill(sel.st)+'</div><div class="dim" style="font-size:13.5px;margin:6px 0 14px">'+esc(itemsText(sel.items))+' · giao tới '+esc(sel.address || 'Địa chỉ khách hàng')+'</div>'+gateMatrix(res)+
  '<div class="cap" style="margin:16px 0 8px">Chuyển bếp thủ công</div>'+(canMove?'<div class="acts">'+res.filter(function(r){return r.ok&&r.b.id!==sel.br}).map(function(r){return '<button class="btn sm ghost" data-act="reassign" data-no="'+sel.no+'" data-b="'+r.b.id+'">Chuyển sang '+esc(r.b.n)+' ('+r.score+')</button>'}).join('')+(res.filter(function(r){return r.ok&&r.b.id!==sel.br}).length?'':'<span class="dim">Không còn chi nhánh đủ điều kiện khác.</span>')+'</div>':'<p class="dim" style="font-size:13.5px">Chỉ chuyển được khi bếp chưa bắt đầu chế biến.</p>'):'<div class="empty">Chưa có đơn.</div>')+'</section></div>'+
  '<section class="plate tight" style="margin-top:22px"><div class="cap" style="padding:8px 10px">Lịch sử phân bổ gần nhất</div><div class="tw"><table class="tbl"><thead><tr><th>Giờ</th><th>Đơn</th><th>Bếp được chọn</th><th class="tr">Khoảng cách</th><th class="tr">Điểm</th><th>Cách chọn</th></tr></thead><tbody>'+
  hist.map(function(o){var w=o.snap.filter(function(s){return s.id===o.br})[0];return '<tr><td class="mono">'+esc(o.t)+'</td><td class="nm mono">'+o.no.slice(-4)+'</td><td>'+esc(BM[o.br] ? BM[o.br].n : 'Chưa gán')+'</td><td class="tr mono">'+dec(o.dist)+' km</td><td class="tr mono">'+(w?w.score:'—')+'</td><td>'+(o.manual?pill('Thủ công','warn'):pill('Tự động','ok'))+'</td></tr>'}).join('')+'</tbody></table></div></section>';
}};
ACT.adsel=function(d){S.aDisp=d.no;render()};
ACT.reassign=function(d){var o=oBy(d.no),from=BM[o.br],to=BM[d.b];o.br=d.b;o.dist=ADDR[o.ak].d[d.b];o.manual=true;S.manual++;o.audit.push({t:hm(NOW+1+o.audit.length),who:'Quản trị',ev:'Chuyển bếp từ '+(from?from.n:'Chưa gán')+' sang '+to.n});toast('Đã chuyển đơn '+o.no.slice(-4)+' sang '+to.n);render()};

/* ================= ADMIN: BRANCHES ================= */
function branchMini(b){
  var pts=Object.keys(ADDR).slice(0,5).map(function(k){var a=ADDR[k],d=a.d[b.id]||2,ang=Math.atan2(a.pt[1]-b.y,a.pt[0]-b.x),r=d*13,x=150+r*Math.cos(ang),y=100+r*Math.sin(ang),inn=d<=b.radius;return '<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="3.5" fill="'+(inn?'#7ED2A2':'#F58C83')+'"/><text x="'+(x+6).toFixed(1)+'" y="'+(y+3).toFixed(1)+'" font-size="8">'+esc(a.l)+'</text>'}).join('');
  var rr=Math.min((b.radius||10)*13,96);
  return '<svg class="map" viewBox="0 0 300 200" role="img" aria-label="Vùng giao của chi nhánh"><path class="gl" d="M0 100h300M150 0v200"/><circle class="sa" cx="150" cy="100" r="'+rr+'"/>'+pts+'<rect x="144" y="94" width="12" height="12" fill="#F4E4AE" transform="rotate(45 150 100)"/><text x="12" y="192" font-size="9" style="fill:rgba(240,230,208,.55)">Bán kính '+(b.radius||10)+' km · xanh = trong vùng, đỏ = ngoài vùng</text></svg>';
}
V['a-br']={dj:['/quan-tri/chi-nhanh/','admin/branches.html','BranchAdminListView / BranchUpdateView (Django ModelForm)'],html:function(){
  var b=BM[S.aSel]||BR[0];
  return ph('Chi nhánh · '+BR.length+' điểm bán','Mạng lưới <span class="it">chi nhánh</span>')+
  '<div class="split"><section class="plate tight"><div class="tw"><table class="tbl"><thead><tr><th>Chi nhánh</th><th>Mở cửa</th><th>Nhận đơn</th><th>Tải</th></tr></thead><tbody>'+
  BR.map(function(x){var p=liveLoad(x)/(x.cap||1);return '<tr data-act="asel" data-id="'+x.id+'" class="'+(b.id===x.id?'sel':'')+'"><td><b class="nm">'+x.id+' · '+esc(x.n)+'</b><div class="sub">'+esc(x.addr)+'</div></td><td><button class="sw'+(x.open?' on':'')+'" data-act="bopen" data-id="'+x.id+'" aria-label="Mở cửa '+esc(x.n)+'"></button></td><td><button class="sw'+(x.accepting?' on':'')+'" data-act="accept" data-id="'+x.id+'" aria-label="Nhận đơn '+esc(x.n)+'"></button></td><td style="min-width:110px"><div class="meter '+loadCls(p)+'"><i style="width:'+Math.round(p*100)+'%"></i></div><div class="mono dim" style="font-size:11px;margin-top:3px">'+liveLoad(x)+'/'+(x.cap||1)+'</div></td></tr>'}).join('')+'</tbody></table></div></section>'+
  '<aside class="plate"><div class="cap">Chi tiết chi nhánh</div><h2 class="h2" style="margin:6px 0 10px">Miêu Quán <span class="it">'+esc(b.n)+'</span></h2>'+
  '<div class="il"><span class="dim">Địa chỉ</span><span style="text-align:right">'+esc(b.addr)+'</span></div><div class="il"><span class="dim">Tọa độ</span><span class="mono">'+((b.lat||20.9).toFixed(4))+'°B, '+((b.lng||106.3).toFixed(4))+'°Đ</span></div><div class="il"><span class="dim">Giờ mở cửa</span><span class="mono">'+(b.hours||'08:00 - 22:00')+'</span></div><div class="il"><span class="dim">Quản lý</span><span>'+esc(b.mgr||'Quản lý')+' · '+(b.tel||'')+'</span></div><div class="il"><span class="dim">Nhân sự</span><span>'+(b.staff||0)+' người</span></div>'+
  '<div class="fld" style="margin:16px 0"><label for="rad">Vùng giao: '+dec(b.radius||10)+' km</label><input id="rad" type="range" min="2" max="10" step=".5" value="'+(b.radius||10)+'" data-in="radius"></div>'+
  '<div class="fld" style="margin-bottom:16px"><label for="capr">Sức chứa đồng thời: '+(b.cap||10)+' đơn</label><input id="capr" type="range" min="6" max="20" step="1" value="'+(b.cap||10)+'" data-in="cap"></div>'+'<div id="bmini">'+branchMini(b)+'</div></aside></div>';
}};
INP.radius=function(v){var b=BM[S.aSel];b.radius=+v;var l=$('label[for=rad]'),m=$('#bmini');if(l)l.textContent='Vùng giao: '+dec(b.radius)+' km';if(m)m.innerHTML=branchMini(b)};
INP.cap=function(v){var b=BM[S.aSel];b.cap=+v;var l=$('label[for=capr]');if(l)l.textContent='Sức chứa đồng thời: '+b.cap+' đơn'};
ACT.bopen=function(d){var b=BM[d.id];b.open=!b.open;toast(b.n+(b.open?': đã mở cửa':': đã đóng cửa, bị loại khỏi điều phối'));render()};

/* ================= ADMIN: PRODUCTS ================= */
S.sampleI=0;S.aPc='all';
V['a-prod']={dj:['/quan-tri/mon-an/','admin/products.html','ProductAdminView + CategoryAdminView (ImageField → MEDIA_ROOT)'],html:function(){
  var q=fold(S.apq.trim()),l=D.filter(function(d){return (S.aPc==='all'||d.c===S.aPc)&&(!q||fold(d.n).indexOf(q)>-1)});
 return ph('Món ăn · '+D.length+' món · '+CATS.length+' danh mục','Danh mục <span class="it">toàn chuỗi</span>', 
    '<button class="btn terra" data-act="open-add-product">+ Thêm món mới</button>')+
  '<div class="bento"><section class="plate s3"><div class="cap" style="margin-bottom:8px">Danh mục</div><div class="cats" style="display:flex;flex-direction:column"><button class="chip'+(S.aPc==='all'?' on':'')+'" style="margin-bottom:6px;text-align:left" data-act="apc" data-c="all">Tất cả<span class="n">'+D.length+'</span></button>'+
  CATS.map(function(c){return '<div class="row" style="flex-wrap:nowrap;margin-bottom:6px"><button class="chip grow'+(S.aPc===c[0]?' on':'')+'" style="text-align:left" data-act="apc" data-c="'+c[0]+'">'+c[1]+'<span class="n">'+D.filter(function(d){return d.c===c[0]}).length+'</span></button><button class="sw'+(S.catHide[c[0]]?'':' on')+'" data-act="chide" data-c="'+c[0]+'" aria-label="Hiển thị danh mục '+c[1]+'"></button></div>'}).join('')+'</div><p class="mono dim" style="font-size:11.5px;margin-top:10px">Công tắc: hiển thị danh mục trên thực đơn khách.</p></section>'+
  '<section class="plate s9 tight"><div class="row" style="padding:6px 8px"><div class="fld grow" style="max-width:320px"><label for="pq">Tìm món</label><input id="pq" class="in" type="search" data-in="apq" value="'+esc(S.apq)+'" placeholder="Tên món…"></div></div><div class="tw"><table class="tbl"><thead><tr><th>Món</th><th>Danh mục</th><th>Giá (đ)</th><th>Bán toàn chuỗi</th><th>Chi nhánh đang bán</th><th>Thao tác</th></tr></thead><tbody>'+
  l.map(function(d){
    var rawUrl = d.image_url;
    var imgSrc = rawUrl ? (/^https?:\/\//i.test(rawUrl) ? rawUrl : rawUrl + '?t=' + Date.now()) : null;
    var fallbackSvg = art(d.id);
    var imgHtml = imgSrc 
      ? '<img src="'+imgSrc+'" style="width:100%;height:100%;object-fit:cover;border-radius:8px;" onerror="this.onerror=null; this.outerHTML=\''+fallbackSvg.replace(/'/g, "\\'")+'\'">' 
      : fallbackSvg;
    return '<tr><td><div class="row" style="flex-wrap:nowrap"><div class="art" style="width:52px;height:52px;aspect-ratio:auto;border:1.5px solid var(--edge);flex:none">'+ imgHtml +'</div><div><b class="nm">'+esc(d.n)+'</b><div class="sub">'+esc(d.sub)+'</div></div></div></td><td>'+CATN[d.c]+'</td><td class="mono"><b>'+money(d.p)+'</b></td><td><button class="sw'+(d.global?' on':'')+'" data-act="gtoggle" data-id="'+d.id+'" aria-label="Bán toàn chuỗi '+esc(d.n)+'"></button></td><td class="mono">'+dishBranches(d.id)+' / 5</td><td><button class="btn sm ghost" data-act="admin-edit-product" data-code="'+d.id+'">Sửa</button></td></tr>'
  }).join('')+'</tbody></table></div></section>'+
  '<section class="plate s12 sunk"><div class="cap" style="margin-bottom:10px">Thêm món mới</div><div class="row" style="align-items:flex-end"><div class="fld grow" style="min-width:200px"><label for="nn">Tên món</label><input id="nn" class="in" placeholder="Ví dụ: Cơm thố gà xối mỡ"></div><div class="fld"><label for="np">Giá (đ)</label><input id="np" class="in" type="number" step="1000" value="55000" style="width:130px"></div><div class="fld"><label for="nc">Danh mục</label><select id="nc" class="in">'+CATS.map(function(c){return '<option value="'+c[0]+'">'+c[1]+'</option>'}).join('')+'</select></div><button class="btn terra" data-act="adddish">Thêm món</button></div></section></div>';
}};
INP.apq=function(v){S.apq=v;render()};
INP.price=function(v,el){var d=DM[el.dataset.id];if(d)d.p=Math.max(0,parseInt(v,10)||0)};
ACT.apc=function(d){S.aPc=d.c;render()};
ACT.chide=function(d){S.catHide[d.c]=!S.catHide[d.c];toast(CATN[d.c]+(S.catHide[d.c]?': đã ẩn khỏi thực đơn khách':': đã hiển thị'));render()};
ACT.gtoggle=function(d){var x=DM[d.id];x.global=!x.global;toast(x.n+(x.global?': bán lại toàn chuỗi':': ngưng bán toàn chuỗi, mọi bếp bị loại với món này'));render()};
ACT.adddish=function(){
  var n=$('#nn').value.trim(),p=parseInt($('#np').value,10)||0,c=$('#nc').value;
  if(!n){toast('Nhập tên món');return}
  var base=D.filter(function(d){return d.c===c})[0],id='d'+(D.length+1);
  var d={id:id,n:n,c:c,p:p,k:base.k,v:base.v,t:10,pop:99,tag:'Mới',sub:'Món mới thêm, chờ cập nhật mô tả',desc:'Món mới thêm. Cập nhật mô tả và ảnh thật ở bước hoàn thiện.',global:true};
  D.push(d);DM[id]=d;BR.forEach(function(b){AV[b.id][id]='on'});S.aPc='all';toast('Đã thêm '+n);render();
};

/* ================= ADMIN: ORDERS ================= */
V['a-ord']={dj:['/quan-tri/don-hang/','admin/orders.html','AdminOrderListView (django-filter) + OrderDetail drawer'],html:function(){
  var q=fold(S.aq.trim());
  var l=orders.filter(function(o){return (S.aBr==='all'||o.br===S.aBr)&&(S.aSt==='all'||String(o.st)===S.aSt)&&(S.aPay==='all'||o.pay===S.aPay)&&(!q||fold(o.no+' '+o.cust+' '+o.tel+' '+itemsText(o.items)).indexOf(q)>-1)});
  var sum=l.reduce(function(s,o){return s+(o.st>=0?o.total:0)},0);
  return ph('Đơn hàng toàn chuỗi · '+l.length+' kết quả','Tra cứu <span class="it">đơn hàng</span>')+
  '<div class="row" style="margin-bottom:18px;align-items:flex-end"><div class="fld grow" style="max-width:320px"><label for="aq">Tìm kiếm</label><input id="aq" class="in" type="search" data-in="aq" value="'+esc(S.aq)+'" placeholder="Mã đơn, khách, món…"></div>'+
  '<div class="fld"><label for="ab">Chi nhánh</label><select id="ab" class="in" data-in="abr">'+branchOpt(S.aBr,true)+'</select></div>'+
  '<div class="fld"><label for="as">Trạng thái</label><select id="as" class="in" data-in="ast"><option value="all">Tất cả</option>'+ST.map(function(s,i){return '<option value="'+i+'"'+(S.aSt===String(i)?' selected':'')+'>'+s+'</option>'}).join('')+'<option value="-1"'+(S.aSt==='-1'?' selected':'')+'>Đã hủy</option></select></div>'+
  '<div class="fld"><label for="ap">Thanh toán</label><select id="ap" class="in" data-in="apay">'+['all','Tiền mặt','Chuyển khoản','Ví MoMo'].map(function(p){return '<option value="'+p+'"'+(S.aPay===p?' selected':'')+'>'+(p==='all'?'Tất cả':p)+'</option>'}).join('')+'</select></div><div class="right tr"><div class="cap">Tổng giá trị</div><b class="num" style="font-size:26px">'+money(sum)+'</b></div></div>'+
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
  '<div class="cap" style="margin-bottom:8px">Lịch sử phân bổ khi đặt đơn</div><div class="tw" style="margin-bottom:18px"><table class="tbl"><thead><tr><th>Chi nhánh</th><th class="tr">Km</th><th>Kết quả</th><th class="tr">Điểm</th></tr></thead><tbody>'+
  o.snap.map(function(s){var ch=s.id===o.br;return '<tr class="'+(ch?'sel':'')+'"><td class="nm">'+(ch?'▸ ':'')+esc(BM[s.id] ? BM[s.id].n : 'Không rõ')+'</td><td class="tr mono">'+dec(s.dist)+'</td><td>'+(s.ok?pill(ch?'Được chọn':'Đủ điều kiện',ch?'terra':'ok'):'<span class="rsn" style="margin:0">'+esc(s.why)+'</span>')+'</td><td class="tr mono">'+(s.ok?s.score:'—')+'</td></tr>'}).join('')+'</tbody></table></div>'+
  '<div class="cap" style="margin-bottom:10px">Nhật ký trạng thái</div><ul class="audit">'+o.audit.map(function(x){return '<li><time>'+x.t+' · '+esc(x.who)+'</time>'+esc(x.ev)+'</li>'}).join('')+'</ul></div>';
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
  '<section class="plate ink s4"><div class="row"><div class="cap">Giá trị đơn hoàn thành · '+(selectedDay?selectedDateLabel:n+' ngày')+'</div>'+(selectedDay?'<button class="btn ghost sm" data-act="clearReportDay">Cả kỳ</button>':'')+'</div><div class="num" style="font-size:42px;margin:10px 0">'+money(selectedDay?selectedDay.order_value:summary.order_value)+'</div><div class="mono" style="font-size:12px;opacity:.75">'+(selectedDay?selectedDay.completed_orders+' đơn hoàn thành trong ngày':summary.completed_orders+' đơn hoàn thành · TB '+dec(summary.order_value/1000000/n,1)+' tr/ngày')+'</div><hr class="foil" style="margin:18px 0"><div class="cap" style="margin-bottom:8px">Thanh toán đã xác nhận</div><div class="num" style="font-size:28px">'+money(selectedDay?selectedDay.paid_amount:summary.paid_amount)+'</div><div class="mono" style="font-size:12px;opacity:.75">'+(selectedDay?selectedDay.paid_transactions+' giao dịch đã thanh toán trong ngày':summary.paid_transactions+' giao dịch có trạng thái đã thanh toán')+'</div></section>'+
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

/* ================= ADMIN: CONFIG / RULES ================= */
var BASKETS=[['Cơm thố xá xíu + Nem nướng ×2',[['d1',1],['d3',2]]],['Mỳ cay hải sản ×2',[['d4',2]]],['Bún đậu mắm tôm + Chân gà',[['d6',1],['d9',1]]],['Cà phê muối ×2',[['d12',2]]]];
function cfgWeights(){
  var s=(RULES.wd+RULES.wl+RULES.wp)||1,sh=function(v){return Math.round(v/s*100)};
  return '<div class="stack" aria-label="Tỷ trọng sau chuẩn hóa"><div style="flex:'+RULES.wd+' 1 0;background:var(--ink);color:var(--paper)">'+(RULES.wd?sh(RULES.wd)+'%':'')+'</div><div style="flex:'+RULES.wl+' 1 0;background:var(--terra)">'+(RULES.wl?sh(RULES.wl)+'%':'')+'</div><div style="flex:'+RULES.wp+' 1 0;background:var(--gold);color:#1B1305">'+(RULES.wp?sh(RULES.wp)+'%':'')+'</div></div><div class="row mono dim" style="font-size:11.5px;margin-top:8px;gap:14px"><span>■ Khoảng cách</span><span style="color:var(--terra-t)">■ Tải bếp</span><span style="color:var(--gold)">■ Thời gian chuẩn bị</span></div>';
}
function cfgPreview(){
  var it=BASKETS[S.sampleI][1],res=evalBranches(it,S.sampleAddr),win=res.filter(function(r){return r.ok})[0];
  return '<div class="row" style="margin-bottom:12px"><div class="grow"><div class="cap">Bếp được chọn</div><div style="font:800 24px var(--f-d);font-stretch:112%">'+(win?'Miêu Quán '+esc(win.b.n):'Không có bếp phù hợp')+'</div></div>'+(win?'<div class="tr"><div class="cap">Điểm</div><b class="num" style="font-size:34px;color:var(--terra-t)">'+win.score+'</b></div>':'')+'</div>'+
  res.map(function(r,i){var sd=Math.round(r.sd*100),sl=Math.round(r.sl*100),sp=Math.round(r.sp*100);return '<div class="il" style="align-items:center;flex-wrap:wrap;'+(r.ok?'':'opacity:.5')+'"><span style="min-width:120px"><b>'+(r===win?'▸ ':'')+esc(r.b.n)+'</b><div class="mono dim" style="font-size:11px">'+dec(r.dist)+' km · '+Math.round(r.pct*100)+'% · ~'+r.prep+"'"+'</div>'+(r.ok?'':'<span class="rsn">'+esc(r.reasons[0])+'</span>')+'</span><span class="grow" style="min-width:160px;max-width:300px">'+(r.ok?'<div class="meter terra"><i style="width:'+r.score+'%"></i></div><div class="mono dim" style="font-size:10.5px;margin-top:4px">KC '+sd+' · Tải '+sl+' · CB '+sp+'</div>':'')+'</span><b class="num" style="font-size:22px;width:36px;text-align:right">'+(r.ok?r.score:'×')+'</b></div>'}).join('');
}
function slider(id,lab,min,max,step,val,unit,key){return '<div class="fld" style="margin-bottom:18px"><label for="'+id+'">'+lab+': <span id="lv_'+key+'" style="color:var(--ink)">'+val+unit+'</span></label><input id="'+id+'" type="range" min="'+min+'" max="'+max+'" step="'+step+'" value="'+val+'" data-in="cfg_'+key+'"></div>'}
V['a-cfg']={dj:['/quan-tri/cau-hinh/dieu-phoi/','admin/dispatch_rules.html','DispatchRuleUpdateView (model DispatchRule, 1 bản ghi)'],html:function(){
  return ph('Cấu hình · quy tắc điều phối','Trọng số <span class="it">chấm điểm</span>','<div class="row"><button class="btn ghost" data-act="cfgreset">Khôi phục mặc định</button><button class="btn terra" data-act="cfgsave">Lưu cấu hình</button></div>')+
  '<div class="bento"><section class="plate s5"><div class="cap" style="margin-bottom:14px">Trọng số, sẽ được chuẩn hóa về 100%</div>'+
  slider('w1','Khoảng cách',0,100,5,RULES.wd,'','wd')+slider('w2','Tải bếp',0,100,5,RULES.wl,'','wl')+slider('w3','Thời gian chuẩn bị',0,100,5,RULES.wp,'','wp')+'<div id="cfgw">'+cfgWeights()+'</div><hr class="rule" style="margin:22px 0 18px"><div class="cap" style="margin-bottom:14px">Ngưỡng loại và chuẩn hóa</div>'+
  slider('t1','Loại khi tải vượt',60,100,5,RULES.maxLoad,'%','maxLoad')+slider('t2','Khoảng cách tối đa để chấm điểm',4,15,1,RULES.maxKm,' km','maxKm')+slider('t3','Thời gian chuẩn bị tối đa để chấm điểm',30,120,5,RULES.maxPrep,' phút','maxPrep')+
  '<p class="mono dim" style="font-size:11.5px">Điều kiện loại cứng: đóng cửa, ngoài vùng giao, thiếu món. Hòa điểm chọn bếp gần hơn.</p></section>'+
  '<section class="plate s7"><div class="row" style="margin-bottom:14px"><h2 class="h3 grow">Xem trước trực tiếp</h2></div><div class="f2" style="margin-bottom:16px"><div class="fld"><label for="sb">Giỏ hàng mẫu</label><select id="sb" class="in" data-in="sbasket">'+BASKETS.map(function(b,i){return '<option value="'+i+'"'+(S.sampleI===i?' selected':'')+'>'+b[0]+'</option>'}).join('')+'</select></div><div class="fld"><label for="sa">Địa chỉ giao mẫu</label><select id="sa" class="in" data-in="saddr">'+Object.keys(ADDR).slice(0,5).map(function(k){return '<option value="'+k+'"'+(S.sampleAddr===k?' selected':'')+'>'+esc(ADDR[k].l)+' · '+esc(ADDR[k].a.split(', ').slice(-2)[0])+'</option>'}).join('')+'</select></div></div><div id="cfgprev">'+cfgPreview()+'</div></section>'+
  '<section class="s12"><div class="cap" style="margin-bottom:8px">Công thức cho đội phát triển (Django, services/dispatch.py)</div><div class="code"><span class="c"># Loại cứng: mở cửa, nhận đơn, trong vùng giao, đủ món, tải ≤ ngưỡng</span>\n<span class="k">def</span> score(b, order, r):\n    d = <span class="s">1</span> - min(b.distance_km(order) / r.max_km, <span class="s">1</span>)\n    l = <span class="s">1</span> - min(b.active_orders() / b.capacity, <span class="s">1</span>)\n    p = <span class="s">1</span> - min(b.prep_minutes(order) / r.max_prep, <span class="s">1</span>)\n    <span class="k">return</span> round(<span class="s">100</span> * (r.w_distance*d + r.w_load*l + r.w_prep*p)\n                 / (r.w_distance + r.w_load + r.w_prep))\n\n<span class="k">def</span> assign(order):\n    ok = [b <span class="k">for</span> b <span class="k">in</span> Branch.objects.eligible_for(order)]\n    best = max(ok, key=<span class="k">lambda</span> b: (score(b, order, rule), -b.distance_km(order)))\n    <span class="k">return</span> best</div></section></div>';
}};
function cfgLive(key,v,unit){RULES[key]=+v;var e=$('#lv_'+key);if(e)e.textContent=v+unit;var w=$('#cfgw');if(w)w.innerHTML=cfgWeights();var p=$('#cfgprev');if(p)p.innerHTML=cfgPreview()}
INP.cfg_wd=function(v){cfgLive('wd',v,'')};INP.cfg_wl=function(v){cfgLive('wl',v,'')};INP.cfg_wp=function(v){cfgLive('wp',v,'')};
INP.cfg_maxLoad=function(v){cfgLive('maxLoad',v,'%')};INP.cfg_maxKm=function(v){cfgLive('maxKm',v,' km')};INP.cfg_maxPrep=function(v){cfgLive('maxPrep',v,' phút')};
INP.sbasket=function(v){S.sampleI=+v;render()};INP.saddr=function(v){S.sampleAddr=v;render()};
ACT.cfgreset=function(){Object.keys(RULES0).forEach(function(k){RULES[k]=RULES0[k]});toast('Đã khôi phục cấu hình mặc định');render()};
ACT.cfgsave=function(){toast('Đã lưu: khoảng cách '+RULES.wd+', tải '+RULES.wl+', chuẩn bị '+RULES.wp+'. Áp dụng cho đơn mới.')};

/* ================= ADMIN: CHỈNH SỬA MÓN ĂN (MODAL) ================= */
ACT['admin-edit-product'] = function(d) {
  var code = d.code;
  
  fetch('/api/admin/ingredients/', { credentials: 'same-origin' })
  .then(r => r.json())
  .then(function(ingData) {
    if (ingData.error) throw new Error(ingData.error);
    window.currentIngredientsList = ingData.ingredients || []; 

    var datalistHtml = '<datalist id="edit-ingredients-list">';
    window.currentIngredientsList.forEach(function(ing) {
      datalistHtml += '<option value="' + ing.name + '">' + ing.unit + '</option>';
    });
    datalistHtml += '</datalist>';

    var modalHtml = `
      <div id="edit-product-modal" style="position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.6);z-index:9999;display:flex;align-items:center;justify-content:center;padding:20px;">
        ${datalistHtml}
        <div style="background:white;border-radius:12px;width:100%;max-width:600px;max-height:90vh;overflow-y:auto;padding:20px;position:relative;">
          <button id="close-modal" style="position:absolute;top:15px;right:15px;background:none;border:none;font-size:24px;cursor:pointer;">&times;</button>
          <h2 style="margin-top:0;margin-bottom:20px;">Chỉnh sửa món ăn (Toàn hệ thống)</h2>
          
          <form id="edit-product-form" onsubmit="event.preventDefault();">
            <div class="fld">
              <label>Tên món ăn</label>
              <input type="text" id="ep-name" class="in" style="width:100%;border:1px solid #ddd;padding:10px;border-radius:6px;" required>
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
    document.getElementById('ep-price').value = data.price;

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
    <input list="edit-ingredients-list" class="in recipe-name" value="${name}" placeholder="Gõ hoặc chọn NVL..." style="flex:2;padding:8px;border:1px solid #ddd;border-radius:6px;" oninput="adminUpdateRecipeUnit(this)">
    <input type="number" class="in recipe-qty" value="${qty}" step="0.001" min="0" placeholder="SL" style="flex:1;padding:8px;border:1px solid #ddd;border-radius:6px;">
    <input type="text" class="in recipe-unit" value="${unit}" placeholder="ĐV" style="flex:1;padding:8px;border:1px solid #ddd;border-radius:6px;" readonly>
    <button type="button" class="btn sm ghost" style="color:red;padding:8px;" onclick="this.parentElement.remove()">Xóa</button>
  `;
  container.appendChild(div);
}

window.adminUpdateRecipeUnit = function(inputEl) {
  var selectedName = inputEl.value;
  var row = inputEl.parentElement;
  var unitInput = row.querySelector('.recipe-unit');
  
  if (window.currentIngredientsList) {
      var matched = window.currentIngredientsList.find(function(ing) {
          return ing.name.toLowerCase() === selectedName.toLowerCase();
      });
      if (matched && matched.unit) {
          unitInput.value = matched.unit;
      } else {
          unitInput.value = ''; 
      }
  }
};

function adminSaveProduct(code) {
  var btn = document.getElementById('save-product-btn');
  btn.innerText = 'Đang lưu...';
  btn.disabled = true;

  var newName = document.getElementById('ep-name').value;
  var newPrice = parseInt(document.getElementById('ep-price').value, 10) || 0;

  var formData = new FormData();
  formData.append('name', newName);
  formData.append('price', newPrice); 
  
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
    return fetch('/api/products/', { credentials: 'same-origin' });
  })
  .then(r => r.json())
  .then(data => {
    if (data.products) {
      data.products.forEach(function(product) {
        var dish = DM[product.code];
        if (dish) {
          dish.n = product.name;
          dish.c = product.category;
          dish.p = product.price;
          dish.sub = product.description;
          dish.image_url = product.image_url;
        }
      });
    }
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
  toast('Đang tải danh sách nguyên liệu...');
  
  fetch('/api/admin/ingredients/', { credentials: 'same-origin' })
    .then(r => r.json())
    .then(data => {
      if (data.error) throw new Error(data.error);
      
      var allIngredients = data.ingredients || [];
      window.currentIngredientsList = allIngredients; 
      
      var catOptions = CATS.map(function(c) {
          return '<option value="'+c[0]+'">'+c[1]+'</option>';
      }).join('');

      var datalistHtml = '<datalist id="available-ingredients">';
      allIngredients.forEach(function(ing) {
          datalistHtml += '<option value="' + ing.name + '">' + ing.name + ' (' + ing.unit + ')</option>';
      });
      datalistHtml += '</datalist>';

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
                  <input type="number" id="ap-price" class="in" style="width:100%; padding:10px; font-size:18px; font-weight:bold;" placeholder="VD: 55000" step="1000">
                </div>
              </div>

              <!-- CỘT PHẢI: THÔNG TIN -->
              <div style="display:flex; flex-direction:column; gap:16px;">
                <div class="fld">
                  <label>Tên món ăn</label>
                  <input type="text" id="ap-name" class="in" style="width:100%; padding:10px; font-size:18px; font-weight:bold;" placeholder="VD: Bánh Mì Thịt Nướng">
                </div>
                
                <div class="fld">
                  <label>Danh mục</label>
                  <select id="ap-cat" class="in" style="width:100%; padding:10px;">
                    ${catOptions}
                  </select>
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
    <input list="available-ingredients" class="in recipe-name" placeholder="Gõ hoặc chọn NVL..." style="width:100%; padding:8px;" oninput="autoFillUnit(this)">
    <input type="number" class="in recipe-qty" step="0.001" min="0" placeholder="Số lượng" style="width:100%; padding:8px;">
    <input type="text" class="in recipe-unit" placeholder="Đơn vị" style="width:100%; padding:8px;">
    <button type="button" class="btn ghost" style="padding:8px; color:red;" onclick="this.parentElement.remove()">✕</button>
  `;
  container.appendChild(div);
};

window.autoFillUnit = function(inputEl) {
  var val = inputEl.value;
  var unitInput = inputEl.parentElement.querySelector('.recipe-unit');
  
  if (window.currentIngredientsList) {
      var matched = window.currentIngredientsList.find(function(ing) {
          return ing.name.toLowerCase() === val.toLowerCase();
      });
      if (matched && matched.unit) {
          unitInput.value = matched.unit;
      }
  }
};

window.submitNewProduct = function() {
  var btn = document.getElementById('btn-save-product');
  btn.innerText = 'Đang lưu...';
  btn.disabled = true;

  var name = document.getElementById('ap-name').value;
  var cat = document.getElementById('ap-cat').value;
  var price = document.getElementById('ap-price').value;
  var desc = document.getElementById('ap-desc').value;
  var imageUrl = document.getElementById('ap-image-url').value || '';

  if (!name || !price) {
    toast('Vui lòng nhập tên và giá món ăn.');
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
  formData.append('name', name);
  formData.append('category', cat);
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
  .then(r => r.json())
  .then(data => {
    if (data.error) throw new Error(data.error);
    toast('Đã thêm món ăn mới!');
    document.getElementById('add-product-modal').remove();
    setTimeout(() => location.reload(), 800);
  })
  .catch(err => {
    toast('Lỗi: ' + err.message);
    btn.innerText = 'Lưu món ăn';
    btn.disabled = false;
  });
};

/* ================= ĐỒNG BỘ DỮ LIỆU THẬT & TÍNH TOÁN ĐIỀU PHỐI ================= */

// [FIX LỖI] Ghi đè các hàm dùng chung để tránh lỗi undefined ở trang Admin
window.invLow = function(bid) { return []; }; // Tạm thời bỏ qua cảnh báo kho cho Admin
window.slaState = function(o) { return null; }; // Tạm thời bỏ qua cảnh báo trễ hạn
window.bOrd = function(bid) { return window.orders.filter(function(o) { return o.br === bid; }); };

function getCsrfToken() {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, 10) === ('csrftoken=')) {
                cookieValue = decodeURIComponent(cookie.substring(10));
                break;
            }
        }
    }
    return cookieValue;
}

// 1. Hàm tính khoảng cách thực tế bằng tọa độ (Haversine)
function calcDistance(lat1, lon1, lat2, lon2) {
    if (!lat1 || !lon1 || !lat2 || !lon2) return 10.0;
    var R = 6371; 
    var dLat = (lat2 - lat1) * Math.PI / 180;
    var dLon = (lon2 - lon1) * Math.PI / 180;
    var a = Math.sin(dLat/2) * Math.sin(dLat/2) +
            Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) * Math.sin(dLon/2) * Math.sin(dLon/2);
    var c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
    return Math.round((R * c) * 10) / 10;
}

// 2. Ghi đè hàm kiểm tra món ăn
window.isAv = function(bid, did) { 
    return true; 
};

// 3. Ghi đè hàm tính điểm sử dụng tọa độ thực tế
window.evalBranches = function(items, order, R) {
    R = R || RULES;
    var out = [];
    var realBranches = BR.filter(function(b) { return b.id !== 'ALL'; });
    if (!order) order = { lat: 21.0285, lng: 105.8542 };

    realBranches.forEach(function(b) {
        var dist = calcDistance(order.lat || 21.0285, order.lng || 105.8542, b.lat || 21.0285, b.lng || 105.8542);
        var load = b.base || 0;
        var cap = b.cap || 20;
        var pct = cap > 0 ? (load / cap) : 0;
        var prep = (b.prep || 15) + Math.round(load * 1.5);

        var miss = items.filter(function(i) { return !isAv(b.id, i[0]); }).map(function(i) { return DM[i[0]] ? DM[i[0]].n : 'Món'; });

        var gates = {
            open: b.open && b.accepting,
            area: dist <= (b.radius || 10),
            items: !miss.length,
            load: (pct * 100) <= R.maxLoad
        };

        var why = [];
        if (!b.open) why.push('Đang đóng cửa');
        else if (!b.accepting) why.push('Tạm ngưng nhận đơn');
        if (!gates.area) why.push('Ngoài vùng giao (' + (b.radius || 10) + ' km)');
        if (!gates.items) why.push('Hết ' + miss[0] + (miss.length > 1 ? ' +' + (miss.length - 1) : ''));
        if (!gates.load) why.push('Quá tải ' + Math.round(pct * 100) + '%');

        var sd = clamp(1 - dist / R.maxKm, 0, 1);
        var sl = clamp(1 - pct, 0, 1);
        var sp = clamp(1 - prep / R.maxPrep, 0, 1);
        var W = (R.wd + R.wl + R.wp) || 1;
        var score = Math.round(100 * (R.wd * sd + R.wl * sl + R.wp * sp) / W);

        out.push({ b: b, dist: dist, load: load, pct: pct, prep: prep, miss: miss, gates: gates, reasons: why, ok: !why.length, sd: sd, sl: sl, sp: sp, score: score });
    });

    out.sort(function(x, y) { return (y.ok - x.ok) || (y.score - x.score) || (x.dist - y.dist); });
    return out;
};

// 4. Ghi đè hàm vẽ bảng so sánh
window.gateMatrix = function(res) {
  if (!res || !res.length) return '<div class="empty">Không có dữ liệu chi nhánh.</div>';
  var win = res.filter(function(r) { return r.ok; })[0];
  var g = function(v) { return '<span class="g' + (v ? '' : ' n') + '">' + (v ? '✓' : '×') + '</span>'; };
  
  return '<div class="tw"><table class="gm"><thead><tr><th>Chi nhánh</th><th>Mở cửa</th><th>Trong vùng giao</th><th>Đủ món</th><th>Không quá tải</th><th>Điểm điều phối</th></tr></thead><tbody>' +
  res.map(function(r) {
    var scoreBreakdown = '';
    if (r.ok) {
        scoreBreakdown = '<div style="font-size:10px; color:#666; margin-top:4px; line-height:1.2">' +
            'KC: ' + Math.round(r.sd*100) + ' · Tải: ' + Math.round(r.sl*100) + ' · CB: ' + Math.round(r.sp*100) + 
            '</div>';
    }
    return '<tr class="' + (r.ok ? (r === win ? 'win' : '') : 'x') + '">' +
        '<td><b class="nm">' + esc(r.b.n) + '</b><br>' +
        '<span class="mono dim" style="font-size:11px">' + dec(r.dist) + ' km · tải ' + Math.round(r.pct * 100) + '% · ~' + r.prep + ' phút</span>' + 
        (r.ok ? '' : '<span class="rsn">' + esc(r.reasons[0]) + '</span>') + '</td>' +
        '<td>' + g(r.gates.open) + '</td><td>' + g(r.gates.area) + '</td><td>' + g(r.gates.items) + '</td><td>' + g(r.gates.load) + '</td>' +
        '<td>' + (r.ok ? '<div class="sc"><div class="meter ' + (r === win ? 'terra' : '') + '"><i style="width:' + r.score + '%"></i></div><b>' + r.score + '</b>' + scoreBreakdown + '</div>' : '<span class="dim">—</span>') + '</td></tr>';
  }).join('') + '</tbody></table></div>';
};

// 5. Ghi đè giao diện tab Điều phối
var originalDispHtml = V['a-disp'].html;
V['a-disp'].html = function() {
    var pendingOrders = window.orders.filter(function(o) { return o.st === 0 || o.br === 'ALL'; });
    var originalOrders = window.orders;
    window.orders = pendingOrders;
    
    var wait = pendingOrders;
    var sel = oBy(S.aDisp) || wait[0] || pendingOrders[0];
    var res = sel ? evalBranches(sel.items, sel) : []; 
    
    var html = ph('Điều phối đơn · ' + wait.length + ' đơn chưa vào bếp', 'Hàng đợi <span class="it">điều phối</span>', '<button class="btn terra" data-act="sim">+ Mô phỏng đơn mới</button>') +
    '<div class="split"><section class="plate tight"><div class="cap" style="padding:8px 10px">Đơn chờ xác nhận hoặc vừa xác nhận</div><div class="tw"><table class="tbl"><thead><tr><th>Đơn</th><th>Bếp hiện tại</th><th>Trạng thái</th></tr></thead><tbody>' +
    (wait.length ? wait.map(function(o) { 
        return '<tr data-act="adsel" data-no="' + o.no + '" class="' + (sel && sel.no === o.no ? 'sel' : '') + '"><td class="nm mono">' + o.no.slice(-4) + '<div class="sub">' + esc(o.cust) + '</div></td><td>' + esc(BM[o.br] ? BM[o.br].n : 'Chưa gán') + '</td><td>' + stPill(o.st) + '</td></tr>'; 
    }).join('') : '<tr><td colspan="3"><div class="empty">Không có đơn chờ.</div></td></tr>') + '</tbody></table></div></section>' +
    '<section class="plate">' + (sel ? '<div class="row"><b class="num" style="font-size:22px">' + sel.no + '</b>' + stPill(sel.st) + '</div><div class="dim" style="font-size:13.5px;margin:6px 0 14px">' + esc(itemsText(sel.items)) + ' · giao tới: ' + (sel.address || 'Địa chỉ khách hàng') + '</div>' + gateMatrix(res) +
    '<div class="cap" style="margin:16px 0 8px">Chuyển bếp thủ công</div>' + (sel.st <= 1 ? '<div class="acts">' + res.filter(function(r) { return r.ok && r.b.id !== sel.br }).map(function(r) { return '<button class="btn sm ghost" data-act="reassign" data-no="' + sel.no + '" data-b="' + r.b.id + '">Chuyển sang ' + esc(r.b.n) + ' (' + r.score + ' điểm)</button>'; }).join('') + (res.filter(function(r) { return r.ok && r.b.id !== sel.br }).length ? '' : '<span class="dim">Không còn chi nhánh đủ điều kiện khác.</span>') + '</div>' : '<p class="dim" style="font-size:13.5px">Chỉ chuyển được khi bếp chưa bắt đầu chế biến.</p>') : '<div class="empty">Chưa có đơn.</div>') + '</section></div>';

    window.orders = originalOrders;
    return html;
};

// 6. Kết nối API Database
function loadBranches() {
    return fetch('/api/admin/branches/', { credentials: 'same-origin' })
        .then(r => r.json())
        .then(data => {
            if (data.branches && data.branches.length > 0) {
                window.BR = data.branches.map(function(b, index) {
                    return {
                        id: b.id, n: b.name, addr: b.address, open: b.is_active, accepting: b.is_accepting_orders,
                        cap: b.max_capacity, base: b.active_orders, radius: 10, mgr: "Quản lý", tel: b.phone,
                        staff: b.staff_count, x: 130 + (index * 70), y: 120 + (index % 2 === 0 ? 0 : 80), prep: 15,
                        lat: b.lat, lng: b.lng
                    };
                });
                window.BM = {};
                window.BR.forEach(function(b) { 
                    window.BM[b.id] = b; 
                });
                
                if (!window.BM[window.S.aSel]) window.S.aSel = window.BR[0].id;
                if (!window.BM[window.S.br]) window.S.br = window.BR[0].id;
            }
        });
}

function loadUsers() {
    return fetch('/api/admin/users/', { credentials: 'same-origin' })
        .then(r => r.json())
        .then(data => {
            if (data.users) {
                window.USERS = data.users.map(function(u) {
                    return { id: u.id, n: u.full_name, role: u.role, br: u.branch, mail: u.email, st: u.is_active ? 'Hoạt động' : 'Tạm khóa', at: u.date_joined };
                });
            }
        });
}

function loadProducts() {
    return fetch('/api/products/', { credentials: 'same-origin' })
        .then(r => r.json())
        .then(data => {
            if (data.products) {
                window.D = []; 
                data.products.forEach(function(p) {
                    var dish = { id: p.code, n: p.name, p: p.price, c: p.category, image_url: p.image_url };
                    window.D.push(dish);
                    window.DM[p.code] = dish; 
                });
            }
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
Promise.all([loadBranches(), loadUsers(), loadProducts(), loadAdminOverview(), loadAdminReports()])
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
    var b = BM[d.id]; var newStatus = !b.open;
    fetch('/api/admin/branches/', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ branch_id: b.id, is_active: newStatus })
    }).then(r => r.json()).then(data => {
        if(data.success) { b.open = newStatus; toast(b.n + (b.open ? ': đã mở cửa' : ': đã đóng cửa')); render(); } 
        else { toast('Lỗi: ' + data.error); }
    });
};

ACT.accept = function(d) {
    var b = BM[d.id]; var newStatus = !b.accepting;
    fetch('/api/admin/branches/', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ branch_id: b.id, is_accepting_orders: newStatus })
    }).then(r => r.json()).then(data => {
        if(data.success) { b.accepting = newStatus; toast(b.n + (b.accepting ? ': đang nhận đơn' : ': tạm ngưng nhận đơn')); render(); } 
        else { toast('Lỗi: ' + data.error); }
    });
};

ACT.utog = function(d) {
    var u = USERS.filter(function(x){return x.id===d.id})[0]; var newStatus = u.st !== 'Hoạt động';
    fetch('/api/admin/users/', {
        method: 'PATCH', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ user_id: u.id, is_active: newStatus })
    }).then(r => r.json()).then(data => {
        if(data.success) { u.st = newStatus ? 'Hoạt động' : 'Tạm khóa'; toast(u.n + ': ' + u.st); render(); } 
        else { toast('Lỗi: ' + data.error); }
    });
};

ACT.reassign = function(d) {
    var o = oBy(d.no), from = BM[o.br], to = BM[d.b];
    fetch('/api/admin/reassign/', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
        body: JSON.stringify({ order_code: o.no, branch_id: to.id })
    }).then(r => r.json()).then(data => {
        if (data.success) {
            o.br = to.id;
            o.dist = calcDistance(o.lat, o.lng, to.lat, to.lng);
            o.manual = true; S.manual++;
            o.audit.push({ t: "Vừa xong", who: 'Quản trị', ev: 'Chuyển bếp sang ' + to.n });
            toast('Đã chuyển đơn ' + o.no.slice(-4) + ' sang ' + to.n);
            syncAdminOrders();
        } else { toast('Lỗi: ' + data.error); }
    }).catch(err => toast('Lỗi kết nối API chuyển bếp.'));
};

// 9. Tự động cập nhật
setInterval(function() {
    if (window.S && window.S.key === 'a-ctrl') {
        loadAdminOverview();
    } else if (window.S && window.S.key === 'a-rep') {
        loadAdminReports();
    } else if (window.S && (window.S.key === 'a-ord' || window.S.key === 'a-disp')) {
        syncAdminOrders();
    }
}, 10000);
