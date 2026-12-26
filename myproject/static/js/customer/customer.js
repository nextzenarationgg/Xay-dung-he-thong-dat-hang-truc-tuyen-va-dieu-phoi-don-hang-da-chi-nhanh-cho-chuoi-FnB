'use strict';
/* ================= CUSTOMER MODULE ================= */
var dbOrders=[];
var customerReviews=[];
var dishReviewCache={};
var dishReviewLoading={};
var cartSummary={count:0,subtotal:0};

function apiRequest(url,method,data){
  var options={method:method,credentials:'same-origin',headers:{Accept:'application/json'}};
  if(method!=='GET'){
    var csrf=$('#customer-logout-form input[name="csrfmiddlewaretoken"]');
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
        try{payload=JSON.parse(text)}catch(error){
          throw new Error(response.ok?'Máy chủ trả về dữ liệu không đọc được.':'Máy chủ trả lỗi ('+response.status+').');
        }
      }
      if(!response.ok)throw new Error(payload.error||'Yêu cầu thất bại ('+response.status+').');
      return payload;
    });
  });
}

function syncSavedAddresses(payload){
  Object.keys(ADDR).filter(function(key){return key.indexOf('db-')===0}).forEach(function(key){delete ADDR[key]});
  var rows=payload&&Array.isArray(payload.addresses)?payload.addresses:[];
  S.saved=rows.map(function(item){
    var key='db-'+item.id,lat=item.latitude==null?null:Number(item.latitude),lng=item.longitude==null?null:Number(item.longitude);
    ADDR[key]={id:item.id,l:item.label,a:item.address,lat:lat,lng:lng};
    return key;
  });
  var defaultRow=rows.filter(function(item){return item.is_default})[0];
  S.defAddr=defaultRow?'db-'+defaultRow.id:(S.saved[0]||null);
  if(S.saved.indexOf(S.addr)<0)S.addr=S.defAddr;
}
S.nearBranches=[];S.nearForAddress=null;S.nearLoading=false;S.nearError=false;
function nearbyRequestKey(key){
  var address=ADDR[key];
  return address&&Number.isFinite(address.lat)&&Number.isFinite(address.lng)?key+'|'+address.lat+'|'+address.lng:null;
}
function loadNearbyBranches(key,rerender){
  var address=ADDR[key],requestKey=nearbyRequestKey(key);
  if(!requestKey||!address)return Promise.resolve();
  if(S.nearForAddress===requestKey&&!S.nearError)return Promise.resolve();
  S.nearForAddress=requestKey;S.nearBranches=[];S.nearLoading=true;S.nearError=false;
  var url='/api/customer/nearby-branches/?lat='+encodeURIComponent(address.lat)+'&lng='+encodeURIComponent(address.lng);
  return apiRequest(url,'GET').then(function(payload){
    if(S.nearForAddress!==requestKey)return;
    S.nearBranches=Array.isArray(payload.branches)?payload.branches:[];S.nearLoading=false;
    if(rerender&&S.key==='home')render();
  }).catch(function(){
    if(S.nearForAddress!==requestKey)return;
    S.nearLoading=false;S.nearError=true;
    if(rerender&&S.key==='home')render();
  });
}

var cartQueue=Promise.resolve();
function cartRequest(url,method,data){
  var operation=cartQueue.then(function(){return apiRequest(url,method,data)});
  cartQueue=operation.then(function(){},function(){});
  return operation;
}
function syncCart(payload){
  S.cart=payload.items.map(function(item){return [item.product_code,item.quantity]});
  cartSummary.count=payload.count;
  cartSummary.subtotal=payload.subtotal;
  S.inote={};
  payload.items.forEach(function(item){if(item.note)S.inote[item.product_code]=item.note});
}
var homeCatalog=[];
var catalogError=false;
function applyCatalog(products){
  setProductCatalog(products);
  homeCatalog=D.map(function(dish){return {code:dish.id,name:dish.n,category:dish.c,price:dish.p,description:dish.sub,image_url:dish.image_url}});
  catalogError=false;
}
function homeDishCard(product){
  var dish=DM[product.code];
  if(!dish)return '';
  var image=productImageSrc(dish.image_url);
  var artHtml=image?'<img src="'+image+'" style="width:100%;height:100%;object-fit:cover">':art(dish.id);
  var availableCount=dishBranches(dish.id),off=availableCount===0;
  var total=dish.total_branches==null?availableCount:Number(dish.total_branches);
  return '<article class="dish'+(off?' off':'')+'" data-act="dish" data-id="'+dish.id+'" tabindex="0"><div class="art">'+artHtml+'</div><div class="db"><div class="dn">'+esc(dish.n)+'</div><div class="ds">'+esc(dish.sub)+'</div><div class="dr"><span class="price">'+money(dish.p)+'</span>'+(off?pill('Tạm hết','bad'):'<button class="btn sm" data-act="add" data-id="'+dish.id+'">+ Thêm</button>')+'</div><div class="av"><span class="dot'+(total>0&&availableCount<total?' warn':'')+(off?' bad':'')+'"></span>'+(off?'Hết ở mọi chi nhánh':'Còn tại '+availableCount+'/'+total+' chi nhánh')+'</div></div></article>';
}
function dishReviewsHtml(code){
  var reviews=dishReviewCache[code];
  var content;
  if(reviews===undefined){
    content='<div class="empty">Đang tải đánh giá...</div>';
  }else if(!reviews.length){
    content='<div class="empty">Món này chưa có đánh giá.</div>';
  }else{
    content='<div class="col" style="gap:12px">'+reviews.map(function(review){
      var items=(review.items||[]).map(function(item){return esc(item.name)+' × '+item.quantity}).join(' · ');
      return '<article class="plate"><b>'+esc(review.reviewer)+'</b><div class="mono dim" style="font-size:12px;margin-top:5px">'+items+'</div><div class="stars" aria-label="'+review.rating+' trên 5 sao" style="margin-top:8px">'+'★'.repeat(review.rating)+'<span style="opacity:.25">'+'★'.repeat(5-review.rating)+'</span></div><p style="margin-top:7px;white-space:pre-wrap">'+esc(review.comment)+'</p><div class="mono dim" style="font-size:11px;margin-top:8px">'+esc(new Date(review.created_at).toLocaleDateString('vi-VN'))+'</div></article>';
    }).join('')+'</div>';
  }
  return '<section class="sec"><div class="sech"><h2 class="h2">Đánh giá <span class="it">món ăn</span></h2><hr class="foil"></div>'+content+'</section>';
}
function loadDishReviews(code){
  if(dishReviewCache[code]!==undefined||dishReviewLoading[code])return;
  dishReviewLoading[code]=true;
  apiRequest('/api/products/'+encodeURIComponent(code)+'/reviews/','GET').then(function(payload){
    dishReviewCache[code]=Array.isArray(payload.reviews)?payload.reviews:[];
    delete dishReviewLoading[code];
    if(S.key==='dish'&&S.par===code)render();
  }).catch(function(){
    dishReviewCache[code]=[];
    delete dishReviewLoading[code];
    if(S.key==='dish'&&S.par===code)render();
  });
}
function reportApiError(error){toast(error.message||'Không thể kết nối máy chủ. Vui lòng thử lại.')}
function submitSePayCheckout(checkout){
  if(!checkout||!checkout.action||!checkout.fields)throw new Error('Không nhận được dữ liệu thanh toán QR.');
  var form=document.createElement('form');
  form.method=checkout.method||'POST';form.action=checkout.action;
  Object.keys(checkout.fields).forEach(function(key){
    var input=document.createElement('input');
    input.type='hidden';input.name=key;input.value=String(checkout.fields[key]);form.appendChild(input);
  });
  document.body.appendChild(form);form.submit();
}
function startSePayPayment(orderCode){
  return apiRequest('/api/orders/'+encodeURIComponent(orderCode)+'/payment/','POST')
    .then(function(payload){submitSePayCheckout(payload.checkout)});
}
function custNav(){
  var g={dish:'menu',cart:'cart',checkout:'cart'}[S.key]||S.key;
  var it=[['home','Trang chủ'],['menu','Thực đơn'],['orders','Đơn hàng của tôi'],['account','Tài khoản']];
  var authenticated=isCustomerAuthenticated();
  if(!authenticated)it=it.filter(function(x){return x[0]!=='orders'});
  return '<nav class="cnav" aria-label="Điều hướng khách hàng">'+it.map(function(x){return '<button class="'+(g===x[0]?'on':'')+'" data-act="go" data-k="'+x[0]+'">'+x[1]+'</button>'}).join('')+(authenticated?'<button class="cartb'+(g==='cart'?' on':'')+'" data-act="go" data-k="cart">Giỏ hàng <span class="badge">'+cartSummary.count+'</span></button>':'')+'</nav>';
}

ACT.add=function(d){
  if(!isCustomerAuthenticated()){go('account');return}
  cartRequest('/api/cart/items/'+encodeURIComponent(d.id)+'/','POST',{quantity:1}).then(function(payload){syncCart(payload);toast('Đã thêm '+DM[d.id].n);render()}).catch(reportApiError);
};
ACT.inc=function(d){
  cartRequest('/api/cart/items/'+encodeURIComponent(d.id)+'/','POST',{quantity:1}).then(function(payload){syncCart(payload);render()}).catch(reportApiError);
};
ACT.dec=function(d){
  var line=S.cart.filter(function(i){return i[0]===d.id})[0];
  if(!line)return;
  var quantity=line[1]-1;
  var method=quantity<1?'DELETE':'PATCH';
  cartRequest('/api/cart/items/'+encodeURIComponent(d.id)+'/',method,quantity<1?undefined:{quantity:quantity}).then(function(payload){syncCart(payload);render()}).catch(reportApiError);
};
ACT.rm=function(d){
  cartRequest('/api/cart/items/'+encodeURIComponent(d.id)+'/','DELETE').then(function(payload){syncCart(payload);render()}).catch(reportApiError);
};
ACT.dish=function(d){go('dish',d.id)};
INP.addr=function(v){S.addr=v;loadNearbyBranches(v,true);render()};
ACT.reloadNearby=function(){loadNearbyBranches(S.addr,true)};

/* ================= CUSTOMER: HOME ================= */
V.home={dj:['/','customer/home.html','HomeView.as_view()'],html:function(){
  var ring='<svg class="ring" viewBox="0 0 200 200" aria-hidden="true"><defs><path id="rp" d="M100 100m-90 0a90 90 0 1 1 180 0a90 90 0 1 1-180 0"/></defs><text><textPath href="#rp" textLength="556" lengthAdjust="spacing">MIÊU QUÁN · ĐÚNG BẾP · ĐÚNG GIỜ · ĐIỀU PHỐI THÔNG MINH ·</textPath></text></svg>';
  var hero='<section class="hero"><div><div class="cap" style="margin-bottom:18px">Miêu Quán</div>'+
   '<h1 class="hero-h"><span class="l1">Miêu Quán <b>–</b></span>Điều phối <span class="it u">thông minh,</span> đúng bếp phù hợp</h1>'+
   '<p class="lead" style="margin:22px 0 26px">Mỗi đơn được kiểm tra vùng giao, món còn hàng, tải bếp và thời gian chuẩn bị trong vài giây, rồi giao cho bếp phù hợp nhất với địa chỉ của bạn.</p>'+
   '<form class="searchbar" data-form="hsearch" role="search"><input id="hq" type="search" placeholder="Tìm món ăn..." aria-label="Tìm món"><button class="btn terra" type="submit" data-act="hsearch">Tìm món<span>&nbsp;→</span></button></form>'+
   '</div>'+
   '<div class="emb"><div class="disc"></div><div class="cat">'+cat()+'</div>'+ring+'<div class="stamp">Điều phối<br>đơn hàng siêu tốc</div></div></section>';
  var categoryKeys=[];homeCatalog.forEach(function(product){if(categoryKeys.indexOf(product.category)<0)categoryKeys.push(product.category)});
  var cats=categoryKeys.length?'<section class="sec"><div class="sech"><h2 class="h2">Chọn theo <span class="it">khẩu vị</span></h2><hr class="foil"></div><div class="catstrip">'+categoryKeys.map(function(key){var products=homeCatalog.filter(function(product){return product.category===key}),first=DM[products[0].code];return '<button data-act="hcat" data-c="'+esc(key)+'"><div class="art">'+art(first.id)+'</div><div class="cl"><b>'+esc(CATN[key]||key)+'</b><span class="cap">'+products.length+' món</span></div></button>'}).join('')+'</div></section>':'';
  var nearH='';
  if(isCustomerAuthenticated()){
    if(S.saved.length){
      var requestKey=nearbyRequestKey(S.addr);
      if(requestKey&&S.nearForAddress!==requestKey&&!S.nearLoading)loadNearbyBranches(S.addr,true);
      var branchRows=S.nearBranches.map(function(branch){
        var distance=branch.distance_km==null?'--':dec(branch.distance_km,2);
        var status;
        if(branch.is_accepting_orders===false)status=['Tạm ngưng nhận đơn','warn'];
        else if(branch.is_overloaded)status=['Đang quá tải','bad'];
        else status=['Đang nhận đơn','ok'];
        return '<div class="brl"><div class="km">'+distance+'<span class="cap" style="display:block">km</span></div><div style="min-width:0"><b>'+esc(branch.name)+'</b><div class="dim" style="font-size:12.5px">'+esc(branch.address)+'</div>'+(branch.pct_load!=null?'<div class="mono dim" style="font-size:11px">Tải bếp '+branch.pct_load+'%</div>':'')+'</div><div class="tr">'+pill(status[0],status[1])+'</div></div>';
      }).join('');
      var branchContent=S.nearLoading?'<div class="empty">Đang tính khoảng cách...</div>':(S.nearError?'<div class="empty">Không tải được danh sách chi nhánh. <button class="btn sm ghost" data-act="reloadNearby">Thử lại</button></div>':(branchRows||'<div class="empty">Không có chi nhánh nào trong bán kính phục vụ 10 km.</div>'));
      nearH='<section class="sec"><div class="sech"><h2 class="h2">Chi nh&#225;nh <span class="it">g&#7847;n b&#7841;n</span></h2><hr class="foil"></div><div class="bento"><div class="plate s5"><div class="fld"><label for="addrsel">Giao &#273;&#7871;n</label><select id="addrsel" class="in" data-in="addr">'+S.saved.map(function(k){var a=ADDR[k];return '<option value="'+k+'"'+(S.addr===k?' selected':'')+'>'+esc(a.l)+' &middot; '+esc(a.a)+'</option>'}).join('')+'</select></div><p class="dim" style="margin-top:14px;font-size:13.5px">Kho&#7843;ng c&#225;ch &#273;&#432;&#7901;ng chim bay t&#237;nh t&#7915; t&#7885;a &#273;&#7897; &#273;&#7883;a ch&#7881; v&#224; chi nh&#225;nh; h&#7879; th&#7889;ng &#273;i&#7873;u ph&#7889;i &#273;&#417;n h&#224;ng c&#361;ng d&#249;ng c&#225;ch t&#237;nh n&#224;y.</p></div><div class="plate s7 flat"><div class="brlist">'+branchContent+'</div></div></div></section>';
    }else{
      nearH='<section class="sec"><div class="sech"><h2 class="h2">Chi nh&#225;nh <span class="it">g&#7847;n b&#7841;n</span></h2><hr class="foil"></div><div class="plate"><p class="dim">L&#432;u &#273;&#7883;a ch&#7881; giao h&#224;ng &#273;&#7875; xem c&#225;c chi nh&#225;nh g&#7847;n b&#7841;n.</p><button class="btn terra sm" data-act="manageAddresses">Th&#234;m &#273;&#7883;a ch&#7881;</button></div></section>';
    }
  }
  var featuredProducts=homeCatalog.slice(0,6);
  var featured='';
  if(featuredProducts.length){
    var featuredCards=featuredProducts.length===6
      ?'<div class="feat"><div class="left-stack">'+featuredProducts.slice(0,2).map(homeDishCard).join('')+'</div><div class="right-grid">'+featuredProducts.slice(2).map(homeDishCard).join('')+'</div></div>'
      :'<div class="dgrid">'+featuredProducts.map(homeDishCard).join('')+'</div>';
    featured='<section class="sec"><div class="sech"><h2 class="h2">M&#243;n <span class="it">trong th&#7921;c &#273;&#417;n</span></h2><hr class="foil"><button class="btn ghost sm" data-act="go" data-k="menu">Xem to&#224;n b&#7897; th&#7921;c &#273;&#417;n</button></div>'+featuredCards+'</section>';
  }else featured='<section class="sec"><div class="empty">'+(catalogError?'Không tải được thực đơn từ máy chủ.':'Chưa có món nào đang bán.')+'</div></section>';
  return hero+cats+nearH+featured;

}};
ACT.hsearch=function(){var i=$('#hq');S.q=i?i.value:'';S.cat='all';go('menu')};
ACT.hcat=function(d){S.cat=d.c;S.q='';go('menu')};
document.addEventListener('submit',function(e){var f=e.target.closest('[data-form]');if(!f)return;e.preventDefault();var n=f.dataset.form;if(n==='hsearch')ACT.hsearch()});

/* ================= CUSTOMER: MENU ================= */
function filtered(){
  var q=fold(S.q.trim());
  var l=D.filter(function(d){return (S.cat==='all'||d.c===S.cat)&&(!q||fold(d.n+' '+d.sub+' '+(CATN[d.c]||d.c)).indexOf(q)>-1)&&(!S.maxP||d.p<=S.maxP*1000)&&(!S.onlyAvail||dishBranches(d.id)>0)});
  l.sort(function(a,b){return S.sort==='asc'?a.p-b.p:(S.sort==='desc'?b.p-a.p:a.n.localeCompare(b.n,'vi'))});
  return l;
}
function miniCart(){
  return '<aside class="mcart plate" aria-label="Giỏ hàng"><div class="row" style="margin-bottom:6px"><b class="h3">Giỏ hàng</b><span class="badge right">'+cartSummary.count+'</span></div>'+
  (S.cart.length?S.cart.map(function(i){var d=DM[i[0]];return '<div class="ml"><span>'+esc(d.n)+'</span><b class="mono nw">'+money(d.p*i[1])+'</b><div class="q"><button data-act="dec" data-id="'+d.id+'" aria-label="Giảm">−</button><span>'+i[1]+'</span><button data-act="inc" data-id="'+d.id+'" aria-label="Tăng">+</button></div></div>'}).join('')+
   '<div class="tot" style="margin-top:8px"><span class="dim">Tạm tính</span><b class="mono">'+money(cartSummary.subtotal)+'</b></div><div class="mono dim" style="font-size:11.5px;margin-bottom:12px">Phí giao và tổng tiền được máy chủ tính khi đặt hàng</div><button class="btn terra blk" data-act="go" data-k="cart">Xem giỏ hàng →</button>':'<div class="empty" style="margin-top:10px">Chưa có món nào. Chọn món bên trái để bắt đầu.</div>')+'</aside>';
}
V.menu={dj:['/thuc-don/','customer/menu.html','MenuListView'],html:function(){
  var l=filtered(),cnt={all:D.length};CATS.forEach(function(c){cnt[c[0]]=D.filter(function(d){return d.c===c[0]}).length});
  var rail='<div class="rail"><div class="fld"><label for="mq">Tìm món</label><input id="mq" class="in" type="search" data-in="q" value="'+esc(S.q)+'" placeholder="Tìm theo tên món hoặc danh mục"></div>'+
   '<div class="cats">'+[['all','Tất cả']].concat(CATS).map(function(c){return '<button class="'+(S.cat===c[0]?'on':'')+'" data-act="mcat" data-c="'+c[0]+'"><span>'+c[1]+'</span><span class="mono dim">'+cnt[c[0]]+'</span></button>'}).join('')+'</div>'+
   '<div class="row" style="justify-content:space-between"><span style="font-size:13.5px;font-weight:600">Chỉ món còn hàng</span><button class="sw'+(S.onlyAvail?' on':'')+'" data-act="monly" aria-pressed="'+S.onlyAvail+'" aria-label="Chỉ món còn hàng"></button></div>'+
   '<div class="fld"><label for="mp">Giá</label><select id="mp" class="in" data-in="maxp"><option value="0">Mọi mức giá</option>'+[40,60,80].map(function(v){return '<option value="'+v+'"'+(S.maxP===v?' selected':'')+'>Đến '+v+'.000đ</option>'}).join('')+'</select></div>'+
   '<div class="fld"><label for="ms">Sắp xếp</label><select id="ms" class="in" data-in="sort">'+[['name','Tên món'],['asc','Giá tăng dần'],['desc','Giá giảm dần']].map(function(o){return '<option value="'+o[0]+'"'+(S.sort===o[0]?' selected':'')+'>'+o[1]+'</option>'}).join('')+'</select></div></div>';
  return ph('Thực đơn · '+l.length+' món','Chọn món, <span class="it">bếp để chúng tôi lo</span>')+
   '<div class="mg">'+rail+'<section>'+(l.length?'<div class="dgrid">'+l.map(dishCard).join('')+'</div>':'<div class="empty">Không có món khớp bộ lọc. Thử bỏ bớt bộ lọc hoặc đổi từ khóa.</div>')+'</section>'+miniCart()+'</div>'+
   (S.cart.length?'<div class="mbar"><div class="grow"><div class="cap" style="color:inherit;opacity:.7">'+cartSummary.count+' món</div><b class="num" style="font-size:22px">'+money(cartSummary.subtotal)+'</b></div><button class="btn terra" data-act="go" data-k="cart">Xem giỏ hàng →</button></div>':'');
}};
INP.q=function(v){S.q=v;render()};
INP.maxp=function(v){S.maxP=+v;render()};
INP.sort=function(v){S.sort=v;render()};
ACT.mcat=function(d){S.cat=d.c;render()};
ACT.monly=function(){S.onlyAvail=!S.onlyAvail;render()};

/* ================= CUSTOMER: DISH ================= */
V.dish={dj:['/thuc-don/<slug:dish>/','customer/dish_detail.html','DishDetailView'],html:function(){
  var d=DM[S.par];
  if(!d)return ph('Món ăn','Món này <span class="it">không còn trong thực đơn</span>')+'<div class="empty"><button class="btn terra" data-act="go" data-k="menu">Mở thực đơn</button></div>';
  var n=dishBranches(d.id),total=d.total_branches==null?n:Number(d.total_branches),off=n===0;
  var rel=D.filter(function(x){return x.c!==d.c}).sort(function(a,b){return a.n.localeCompare(b.n,'vi')}).slice(0,3);
  
  // KIỂM TRA VÀ LẤY ẢNH THẬT
  var imgSrc = productImageSrc(d.image_url);
  var artHtml = imgSrc ? '<img src="'+imgSrc+'" style="width:100%;height:100%;object-fit:cover;">' : art(d.id);

  return '<div class="row" style="margin-bottom:18px"><button class="btn ghost sm" data-act="go" data-k="menu">← Thực đơn</button><span class="cap">'+CATN[d.c]+'</span></div>'+
  '<div class="dd"><div class="art">'+artHtml+(d.tag?'<span class="tagc pill terra solid"><span>'+d.tag+'</span></span>':'')+'</div>'+
  '<div class="col" style="gap:18px"><div><div class="cap">Món '+CATN[d.c].toLowerCase()+'</div><h1 class="h1" style="margin-top:8px">'+esc(d.n)+'</h1></div>'+
  '<div class="row"><span class="num" style="font-size:40px">'+money(d.p)+'</span>'+(off?pill('Tạm hết','bad'):pill('Còn tại '+n+'/'+total+' chi nhánh','ok'))+'</div>'+
  '<p class="lead">'+esc(d.desc)+'</p>'+
  '<hr class="rule">'+
  (d.c==='my'?'<div class="fld"><label>Cấp độ cay</label><div class="spice">'+[0,1,2,3,4,5,6,7].map(function(i){return '<button class="'+(S.spice===i?'on':'')+'" data-act="spice" data-i="'+i+'">'+i+'</button>'}).join('')+'</div></div>':'')+
  '<div class="fld"><label for="dn">Ghi chú cho bếp</label><textarea id="dn" class="in" data-in="dnote" placeholder="Nhập yêu cầu riêng cho món">'+esc(S.dnote)+'</textarea></div>'+
  '<div class="row"><div class="q"><button data-act="dq" data-v="-1" aria-label="Giảm">−</button><span>'+S.dq+'</span><button data-act="dq" data-v="1" aria-label="Tăng">+</button></div><button class="btn terra grow" data-act="addq" data-id="'+d.id+'"'+(off?' disabled':'')+'>Thêm vào giỏ · '+money(d.p*S.dq)+'</button></div></div></div>'+
   '<section class="sec"><div class="sech"><h2 class="h2">Thường gọi <span class="it">kèm</span></h2><hr class="foil"></div><div class="dgrid" style="max-width:760px">'+rel.map(dishCard).join('')+'</div></section>'+dishReviewsHtml(d.id);
},after:function(){if(DM[S.par])loadDishReviews(S.par)}};
INP.dnote=function(v){S.dnote=v};
ACT.spice=function(d){S.spice=+d.i;render()};
ACT.dq=function(d){S.dq=clamp(S.dq+ +d.v,1,20);render()};
ACT.addq=function(d){if(!isCustomerAuthenticated()){go('account');return}var x=DM[d.id];
  var note=x.c==='my'?'Cấp độ cay '+S.spice+(S.dnote?' · '+S.dnote:''):S.dnote;
  cartRequest('/api/cart/items/'+encodeURIComponent(d.id)+'/','POST',{quantity:S.dq,note:note}).then(function(payload){
    syncCart(payload);toast('Đã thêm '+S.dq+' × '+x.n);S.dq=1;render();
  }).catch(reportApiError)};
S.inote={};

/* ================= CUSTOMER: CART ================= */
V.cart={dj:['/gio-hang/','customer/cart.html','CartView'],html:function(){
  if(!S.cart.length)return ph('Giỏ hàng','Giỏ hàng <span class="it">đang trống</span>')+'<div class="empty">Bạn chưa chọn món nào.<br><br><button class="btn terra" data-act="go" data-k="menu">Chọn món →</button></div>';
  var lines=S.cart.map(function(i){var d=DM[i[0]],image=productImageSrc(d.image_url);var visual=image?'<img src="'+image+'" alt="'+esc(d.n)+'" loading="lazy">':'<span class="cap">Ch&#432;a c&#243; &#7843;nh</span>';return '<div class="cl2"><div class="art">'+visual+'</div><div style="min-width:0"><b>'+esc(d.n)+'</b><div class="dim" style="font-size:12.5px">'+money(d.p)+' / phần'+(S.inote[d.id]?' · '+esc(S.inote[d.id]):'')+'</div></div><div class="q"><button data-act="dec" data-id="'+d.id+'" aria-label="Giảm">−</button><span>'+i[1]+'</span><button data-act="inc" data-id="'+d.id+'" aria-label="Tăng">+</button></div><b class="mono nw">'+money(d.p*i[1])+'</b><button class="chip" data-act="rm" data-id="'+d.id+'">Xóa</button></div>'}).join('');
  return ph('Giỏ hàng · '+cartSummary.count+' món','Kiểm tra lại <span class="it">trước khi đặt</span>')+
  '<div class="two"><section>'+lines+'<div class="row" style="margin-top:18px"><button class="btn ghost sm" data-act="go" data-k="menu">← Chọn thêm món</button></div></section>'+
  '<aside class="plate">'+
  '<div class="tot"><span class="dim">Tạm tính</span><b class="mono">'+money(cartSummary.subtotal)+'</b></div>'+
  '<p class="mono dim" style="font-size:11.5px;margin:10px 0 16px">Phí giao và tổng tiền được máy chủ tính khi tạo đơn.</p><button class="btn terra blk" data-act="go" data-k="checkout">Tiến hành thanh toán →</button></aside></div>';
}};

/* ================= CUSTOMER: CHECKOUT ================= */
V.checkout={dj:['/dat-hang/','customer/checkout.html','POST /api/orders/'],html:function(){
  if(!S.cart.length)return V.cart.html();
  if(!S.co)S.co={};
  if(S.co.address===undefined)S.co.address='';
  if(S.co.searchQuery===undefined)S.co.searchQuery='';
  if(S.co.suggestions===undefined)S.co.suggestions=[];
  if(!S.co.address&&S.defAddr&&ADDR[S.defAddr]){
    S.co.address=ADDR[S.defAddr].a;S.co.lat=ADDR[S.defAddr].lat;S.co.lng=ADDR[S.defAddr].lng;S.co.searchQuery=ADDR[S.defAddr].a;
  }

  var addrs=S.saved.map(function(k){var a=ADDR[k];return '<option value="'+k+'"'+(S.addr===k?' selected':'')+'>'+esc(a.l)+' · '+esc(a.a)+'</option>'}).join('');
  var pay=[['cod','Tiền mặt','Trả khi nhận hàng'],['qr','Chuyển khoản QR','Thanh toán qua cổng SePay']].map(function(p){return '<button class="'+(S.co.pay===p[0]?'on':'')+'" data-act="cpay" data-p2="'+p[0]+'"><b>'+p[1]+'</b><span>'+p[2]+'</span></button>'}).join('');
  return ph('Xác nhận đơn hàng','Giao tới <span class="it">đâu?</span>')+
  '<div class="two"><section class="col" style="gap:26px">'+
  (addrs?'<div class="saved-address-picker"><label class="cap" for="checkout-saved-address">&#272;&#7883;a ch&#7881; &#273;&#227; l&#432;u</label><select id="checkout-saved-address" class="in saved-address-select" data-in="co_saved_addr">'+addrs+'</select><p class="dim" style="font-size:12px;margin-top:6px">Ch&#7885;n &#273;&#7883;a ch&#7881; &#273;&#7875; t&#7921; &#273;i&#7873;n th&#244;ng tin giao h&#224;ng.</p></div>':'')+
  '<div><div class="cap" style="margin-bottom:10px">Người nhận</div><div class="f2"><div class="fld"><label for="cn">Họ và tên</label><input id="cn" class="in" data-in="co_name" value="'+esc(S.co.name)+'" autocomplete="name"></div><div class="fld"><label for="cp">Số điện thoại</label><input id="cp" class="in" data-in="co_phone" value="'+esc(S.co.phone)+'" inputmode="tel" autocomplete="tel"></div></div></div>'+

  '<div><div class="cap" style="margin-bottom:10px">Địa chỉ giao hàng <span style="color:#c0392b">*</span></div>'+
    '<div style="position:relative">'+
      '<span style="position:absolute;left:14px;top:50%;transform:translateY(-50%);color:#999;pointer-events:none;font-size:15px">🔍</span>'+
      '<input id="addr-search" class="in" placeholder="Nhập địa chỉ giao hàng" autocomplete="off" style="padding-left:38px" value="'+esc(S.co.searchQuery||'')+'">'+
      '<span id="addr-search-loading" style="display:none;position:absolute;right:12px;top:50%;transform:translateY(-50%);font-size:11px;color:#999">Đang tìm...</span>'+
      '<div id="addr-suggestions" style="display:none;position:absolute;top:100%;left:0;right:0;background:#fff;border:1px solid rgba(0,0,0,.12);border-radius:8px;margin-top:4px;z-index:2000;max-height:340px;overflow-y:auto;box-shadow:0 4px 16px rgba(0,0,0,.08)"></div>'+
    '</div>'+
    '<div id="addr-display" style="margin-top:10px;padding:10px 12px;background:#f0f9f0;border:1px solid #c8e6c8;border-radius:8px;font-size:13.5px;'+(S.co.address?'':'display:none')+'">'+
      '<div style="display:flex;align-items:flex-start;gap:8px">'+
        '<span style="color:#2e7d32;font-size:16px;flex:none">✓</span>'+
        '<div style="flex:1;min-width:0">'+
          '<div style="font-weight:600;color:#1b5e20;font-size:12px;margin-bottom:2px">Địa chỉ giao hàng</div>'+
          '<div id="checkout-address" style="color:#333">'+esc(S.co.address||'')+'</div>'+
        '</div>'+
      '</div>'+
    '</div>'+
    '<div class="row" style="margin:12px 0 8px;gap:8px;flex-wrap:wrap">'+
      '<span class="dim" style="font-size:12.5px;flex:1;min-width:180px">Hoặc click lên bản đồ / kéo ghim để chọn vị trí chính xác.</span>'+
      '<button class="chip" type="button" data-act="usemylocation">📌 Vị trí hiện tại</button>'+
    '</div>'+
    '<div id="checkout-map" style="height:340px;border-radius:12px;overflow:hidden;border:1px solid rgba(0,0,0,.12);position:relative;z-index:1"></div>'+
  '</div>'+

  '<div class="fld"><label for="cnote">Ghi chú cho đơn</label><textarea id="cnote" class="in" data-in="co_note" placeholder="Nhập ghi chú cho đơn hàng">'+esc(S.co.note)+'</textarea></div>'+
  '<div><div class="cap" style="margin-bottom:10px">Phương thức thanh toán</div><div class="pay">'+pay+'</div></div></section>'+
  '<aside class="col"><div class="plate"><div class="cap" style="margin-bottom:8px">Đơn của bạn</div>'+S.cart.map(function(i){return '<div class="il"><span>'+esc(DM[i[0]].n)+' <span class="dim">× '+i[1]+'</span></span><b class="mono">'+money(DM[i[0]].p*i[1])+'</b></div>'}).join('')+
  '<div class="tot" style="margin-top:8px"><span class="dim">Tạm tính</span><b class="mono">'+money(cartSummary.subtotal)+'</b></div><p class="mono dim" style="font-size:11.5px;margin-top:10px">Phí giao và tổng tiền sẽ do máy chủ xác nhận.</p></div>'+
  '<button class="btn terra blk" data-act="place" style="padding:16px">Xác nhận đặt hàng →</button>'+
  '</aside></div>';
}};
INP.co_name=function(v){S.co.name=v};
INP.co_phone=function(v){S.co.phone=v};
INP.co_note=function(v){S.co.note=v};
INP.co_saved_addr=function(v){
  var a=ADDR[v];if(!a)return;
  S.addr=v;S.co.address=a.a;S.co.lat=a.lat;S.co.lng=a.lng;S.co.searchQuery=a.a;S.co.suggestions=[];render();
};
ACT.cpay=function(d){S.co.pay=d.p2;render()};

/* --- Bind search input --- */
document.addEventListener('input',function(e){
  if(e.target&&e.target.id==='addr-search'){
    _onAddrSearchInput(e.target.value);
  }
});
document.addEventListener('keydown',function(e){
  if(e.target&&e.target.id==='addr-search'){
    if(e.key==='Enter'&&S.co&&S.co.suggestions&&S.co.suggestions.length>0){
      e.preventDefault();
      ACT.mapsugg({i:0});
    }else if(e.key==='Escape'){
      if(S.co){S.co.suggestions=[];_renderSuggestions();}
    }
  }
});
document.addEventListener('click',function(e){
  if(!e.target.closest('#addr-search')&&!e.target.closest('#addr-suggestions')){
    if(S.co&&S.co.suggestions&&S.co.suggestions.length>0){
      S.co.suggestions=[];
      _renderSuggestions();
    }
  }
});

/* --- GoGoDuk: Suggest + Resolve --- */
var _gogodukCache = {};

function _onAddrSearchInput(v){
  if(!S.co)S.co={};
  S.co.searchQuery=v;
  if(S._addrSearchTimeout)clearTimeout(S._addrSearchTimeout);
  if(!v||v.trim().length<2){
    S.co.suggestions=[];
    _updateSearchLoading(false);
    _renderSuggestions();
    return;
  }
  _updateSearchLoading(true);
  var query=v.trim();
  S._addrSearchTimeout=setTimeout(function(){_searchAddressGogoDuk(query)},350);
}

function _updateSearchLoading(loading){
  var el=document.getElementById('addr-search-loading');
  if(el)el.style.display=loading?'inline':'none';
}

function _renderSuggestions(){
  var container=document.getElementById('addr-suggestions');
  if(!container)return;
  if(!S.co||!S.co.suggestions||!S.co.suggestions.length){
    container.style.display='none';
    container.innerHTML='';
    return;
  }
  container.innerHTML=S.co.suggestions.map(function(s,i){
    return '<div data-act="mapsugg" data-i="'+i+'" style="padding:12px 14px;border-bottom:1px solid rgba(0,0,0,.06);cursor:pointer;font-size:13.5px;transition:background .12s" onmouseover="this.style.background=\'#f5f5f5\'" onmouseout="this.style.background=\'\'">'+
        '<div style="display:flex;gap:8px;align-items:flex-start">'+
          '<span style="color:#c0392b;font-size:14px;flex:none;margin-top:1px">📍</span>'+
          '<div style="flex:1;min-width:0">'+
            '<div style="font-weight:600;color:#222;line-height:1.3">'+esc(s.title)+'</div>'+
            (s.subtitle?'<div style="font-size:12px;color:#888;margin-top:3px;line-height:1.3">'+esc(s.subtitle)+'</div>':'')+
          '</div>'+
        '</div>'+
      '</div>';
  }).join('');
  container.style.display='block';
}

function _searchAddressGogoDuk(query){
  var url = '/api/gogoduk/suggest/?input=' + encodeURIComponent(query);
  fetch(url, { credentials: 'same-origin' })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (!S.co || S.co.searchQuery !== query) return;
      var rawPreds = data.predictions || (data.result && data.result.predictions) || [];
      var predictions = rawPreds.map(function (p) {
        return {
          placeId: p.placeId,
          title: p.mainText || p.text,
          subtitle: p.secondaryText || '',
          fullAddress: p.text,
          lat: null,
          lng: null
        };
      });
      S.co.suggestions = predictions;
      _updateSearchLoading(false);
      _renderSuggestions();
      if (predictions.length === 0) {
        toast('Không tìm thấy địa chỉ. Thử nhập tên đường hoặc quận.');
      }
    })
    .catch(function (err) {
      console.error('[GoGoDuk suggest] error:', err);
      if (!S.co || S.co.searchQuery !== query) return;
      S.co.suggestions = [];
      _updateSearchLoading(false);
      _renderSuggestions();
      toast('Lỗi kết nối dịch vụ địa chỉ. Vui lòng chọn trên bản đồ.');
    });
}

function _resolvePlace(placeId) {
  if (_gogodukCache[placeId]) return Promise.resolve(_gogodukCache[placeId]);
  var url = '/api/gogoduk/resolve/?id=' + encodeURIComponent(placeId);
  return fetch(url, { credentials: 'same-origin' })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      var result = data.result || data.data || data;
      var coords = {
        lat: result.lat || result.latitude,
        lon: result.lon || result.lng || result.longitude,
        address: result.address || result.name || ''
      };
      if (coords.lat != null && coords.lon != null) {
        _gogodukCache[placeId] = coords;
      }
      return coords;
    });
}

/* Hàm reverse geocode chuẩn xác (dùng BigDataCloud để không bao giờ lỗi) */
function _reverseGeocode(lat, lng) {
  var key = lat.toFixed(4) + ',' + lng.toFixed(4);
  if (_gogodukCache[key]) return Promise.resolve(_gogodukCache[key]);

  // BigDataCloud: Miễn phí, không cần API key, tốc độ nhanh, hỗ trợ tiếng Việt
  var bdcUrl = 'https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=' + lat + '&longitude=' + lng + '&localityLanguage=vi';
  
  return fetch(bdcUrl)
    .then(function (r) { return r.json(); })
    .then(function (data) {
      var parts = [];
      if (data.locality) parts.push(data.locality);
      if (data.city && data.city !== data.locality) parts.push(data.city);
      if (data.principalSubdivision && data.principalSubdivision !== data.city) parts.push(data.principalSubdivision);
      
      if (parts.length === 0) throw new Error('no bdc address');
      
      var addr = parts.join(', ');
      _gogodukCache[key] = addr;
      return addr;
    })
    .catch(function () {
      // Dự phòng nếu BDC lỗi: Gọi qua proxy Nominatim của Django
      return fetch('/api/nominatim/reverse/?lat=' + lat + '&lon=' + lng, { credentials: 'same-origin' })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (data && data.display_name) {
             _gogodukCache[key] = data.display_name;
             return data.display_name;
          }
          throw new Error('no nominatim address');
        })
        .catch(function () { return null; });
    });
}

ACT.mapsugg=function(d){
  if(!S.co||!S.co.suggestions)return;
  var s=S.co.suggestions[+d.i];
  if(!s)return;
  
  if(s.lat!=null&&s.lng!=null){
    _applySuggestion(s);
    return;
  }

  _updateSearchLoading(true);
  _resolvePlace(s.placeId)
    .then(function(coords){
      if(!coords||coords.lat==null){
        toast('Không lấy được tọa độ. Vui lòng chọn trên bản đồ.');
        _updateSearchLoading(false);
        return;
      }
      s.lat=coords.lat;
      s.lng=coords.lon;
      s.fullAddress=coords.address||s.fullAddress;
      _applySuggestion(s);
      _updateSearchLoading(false);
    })
    .catch(function(){
      toast('Lỗi khi lấy tọa độ. Vui lòng chọn trên bản đồ.');
      _updateSearchLoading(false);
    });
};

function _applySuggestion(s){
  S.co.lat=s.lat;
  S.co.lng=s.lng;
  S.co.address=s.fullAddress;
  S.co.searchQuery=s.title;
  S.co.suggestions=[];
  if(checkoutMapInstance){
    checkoutMapInstance.setView([s.lat,s.lng],16);
    _ensureMarker(s.lat,s.lng);
    setTimeout(function(){checkoutMapInstance.invalidateSize();},150);
  }
  render();
}

function _updateAddressSpan(addr,selected){
  S.co.address=addr;
  var searchInput=document.getElementById('addr-search');
  if(selected){S.co.searchQuery=addr;if(searchInput)searchInput.value=addr}
  var wrapper=document.getElementById('addr-display');
  if(wrapper)wrapper.style.display='block';
  var el=document.getElementById('checkout-address');
  if(el)el.textContent=addr;
}

/* --- Nút Vị trí hiện tại --- */
ACT.usemylocation=function(){
  if(!navigator.geolocation){toast('Trình duyệt không hỗ trợ định vị');return}

  if (location.protocol !== 'https:' && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') {
    toast('Tính năng định vị chỉ hoạt động trên HTTPS hoặc localhost');
    return;
  }

  toast('Đang lấy vị trí...');
  _updateAddressSpan('Đang xác định địa chỉ...');
  var inputEl = document.getElementById('addr-search');
  if (inputEl) inputEl.value = 'Đang lấy vị trí...';

  navigator.geolocation.getCurrentPosition(function(pos){
    var lat=pos.coords.latitude, lng=pos.coords.longitude;
    if(lat<8||lat>24||lng<102||lng>110){
      toast('Vị trí hiện tại nằm ngoài Việt Nam');
      _updateAddressSpan('');
      if (inputEl) inputEl.value = '';
      return;
    }
    S.co.lat=lat; S.co.lng=lng;
    
    if(checkoutMapInstance){
      checkoutMapInstance.setView([lat,lng],16);
      _ensureMarker(lat,lng);
      setTimeout(function(){ checkoutMapInstance.invalidateSize(); }, 150);
    }
    
    _updateAddressSpan('Đang tìm địa chỉ cho vị trí này...');
    if (inputEl) inputEl.value = 'Đang tìm địa chỉ...';
    
    _reverseGeocode(lat,lng).then(function(addr){
      var finalAddr = addr || 'Vị trí trên bản đồ';
      
      S.co.address = finalAddr;
      S.co.searchQuery = finalAddr;
      
      _updateAddressSpan(finalAddr,true);
      if (inputEl) inputEl.value = finalAddr;
      
      toast('Đã chọn vị trí hiện tại');
    }).catch(function(){
      var fallbackAddr = 'Vị trí trên bản đồ';
      S.co.address = fallbackAddr;
      S.co.searchQuery = fallbackAddr;
      _updateAddressSpan(fallbackAddr,true);
      if (inputEl) inputEl.value = fallbackAddr;
    });
  }, function(err){
    var msg = 'Không lấy được vị trí.';
    if(err.code === 1) msg = 'Bạn đã từ chối quyền truy cập vị trí.';
    else if(err.code === 2) msg = 'Không thể xác định vị trí.';
    else if(err.code === 3) msg = 'Hết thời gian chờ.';
    toast(msg);
    _updateAddressSpan('');
    if (inputEl) inputEl.value = '';
  }, {enableHighAccuracy:true, timeout:15000, maximumAge:0});
};

ACT.place=function(){
  if(!S.co.name.trim()){toast('Vui lòng nhập họ và tên người nhận');return}
  if(!/^0\d{9,10}$/.test(S.co.phone.replace(/\s/g,''))){toast('Số điện thoại chưa đúng, cần 10 hoặc 11 chữ số bắt đầu bằng 0');return}
  if(!S.cart.length){toast('Giỏ hàng đang trống');return}
  if(!S.co.address||!S.co.address.trim()){toast('Vui lòng nhập hoặc chọn địa chỉ giao hàng');return}
  if(S.co.lat==null||S.co.lng==null){toast('Vui lòng chọn vị trí giao hàng trên bản đồ');return}
  apiRequest('/api/orders/','POST',{
    recipient_name:S.co.name,recipient_phone:S.co.phone,
    delivery_address:S.co.address,delivery_lat:S.co.lat,delivery_lng:S.co.lng,
    note:S.co.note,payment_method:S.co.pay
  }).then(function(payload){
    dbOrders.unshift(payload.order);
    S.cart=[];cartSummary={count:0,subtotal:0};S.inote={};
    S.co.address='';S.co.searchQuery='';S.co.suggestions=[];
    S.co.lat=null;S.co.lng=null;
    S.layer={k:'dispatch',order:payload.order,breakdown:payload.dispatch_breakdown||{},reason:payload.dispatch_reason||'',branchName:payload.dispatch_chosen_branch_name||payload.order.branch_name||''};
    renderLayer();
  }).catch(reportApiError);
};
ACT.dismissDispatch=function(){
  if(!S.layer||S.layer.k!=='dispatch')return;
  S.layer=null;renderLayer();go('orders');
};
ACT.payAfterDispatch=function(){
  if(!S.layer||S.layer.k!=='dispatch')return;
  var orderCode=S.layer.order.code;
  S.layer=null;renderLayer();
  toast('Đang chuyển tới cổng thanh toán SePay…');
  startSePayPayment(orderCode).catch(function(error){
    toast(error.message||'Không thể khởi tạo thanh toán. Bạn có thể thử lại trong đơn hàng.');
    go('orders');
  });
};
ACT.closeLayer=function(){
  if(S.layer&&S.layer.k==='dispatch'){ACT.dismissDispatch();return}
  S.layer=null;renderLayer();
};

/* ================= CUSTOMER: ORDERS ================= */
V.orders={dj:['/don-hang/','customer/order_list.html','OrderListView'],html:function(){
  var content=dbOrders.length?'<div class="col" style="gap:18px">'+dbOrders.map(function(order){
    var lines=(order.items||[]).map(function(item){return esc(item.name)+' × '+item.quantity+(item.note?' · '+esc(item.note):'')}).join(', ');
    var awaitingQrPayment=order.payment_method==='qr'&&order.payment_status!=='paid';
    var isCancelled=order.status==='cancelled';
    var statusClass=isCancelled?'bad':(order.status==='completed'&&!awaitingQrPayment?'ok':'terra');
    var retryPayment=order.payment_method==='qr'&&order.payment_status!=='paid'&&!isCancelled&&order.status!=='completed'?'<button class="btn ghost sm" data-act="retryPayment" data-code="'+esc(order.code)+'">Thanh toán QR / thử lại</button>':'';
    var cancelButton=(order.status==='pending'||order.status==='confirmed')&&order.payment_status!=='paid'?'<button class="btn ghost sm" type="button" data-act="cancelOrder" data-code="'+esc(order.code)+'">Hủy đơn</button>':'';
    var dispatchNote='';
    if(order.status==='pending'&&!order.branch_id){
      dispatchNote='<div class="dim" style="font-size:12.5px;margin-top:8px">Đơn đang chờ chi nhánh nhận. Hệ thống sẽ tự cập nhật khi chi nhánh xác nhận.</div>';
    }else if(order.branch_name&&(order.status==='confirmed'||order.status==='preparing'||order.status==='ready')){
      dispatchNote='<div class="dim" style="font-size:12.5px;margin-top:8px">Chi nhánh xử lý: <b>'+esc(order.branch_name)+'</b>'+(order.accepted_at?' · đã nhận đơn lúc '+esc(new Date(order.accepted_at).toLocaleTimeString('vi-VN')):'')+'</div>';
    }
    var canReview=order.status==='completed'&&!awaitingQrPayment;
    var reviewButton=canReview?(order.has_review?'<button class="btn ghost sm" type="button" disabled>Đã đánh giá</button>':'<button class="btn terra sm" type="button" data-act="reviewOrder" data-code="'+esc(order.code)+'">Đánh giá</button>'):'';
    var actions=retryPayment+cancelButton+reviewButton;
    return '<article class="plate">'+
      '<div class="row" style="align-items:flex-start"><div class="grow" style="min-width:200px"><div class="row" style="gap:10px"><b class="num" style="font-size:22px">'+esc(order.code)+'</b>'+pill(esc(order.status_label),statusClass)+'</div><div class="mono dim" style="font-size:12px;margin:6px 0 10px">'+esc(new Date(order.created_at).toLocaleString('vi-VN'))+'</div><div style="font-size:14px">'+lines+'</div><div class="dim" style="font-size:13px;margin-top:8px">'+esc(order.delivery_address)+'</div></div><div class="tr"><div class="num" style="font-size:26px">'+money(order.total)+'</div><div class="mono dim" style="font-size:12px;margin-top:4px">'+esc(order.payment_method_label)+'</div></div></div>'+
      '<div class="mono dim" style="font-size:12px;margin-top:12px">Phí giao '+money(order.delivery_fee)+' · Thanh toán: '+esc(order.payment_status_label||order.payment_status||'Chờ thanh toán')+'</div>'+dispatchNote+
      (actions?'<div class="row" style="justify-content:flex-end;margin-top:12px;gap:8px;flex-wrap:wrap">'+actions+'</div>':'')+'</article>';
  }).join('')+'</div>':'<div class="empty">Bạn chưa có đơn hàng nào.<br><br><button class="btn terra" data-act="go" data-k="menu">Chọn món →</button></div>';
  return ph('Lịch sử · '+dbOrders.length+' đơn','Đơn hàng <span class="it">của tôi</span>')+content;
},after:function(){refreshOrdersList();}};
ACT.retryPayment=function(d){startSePayPayment(d.code).catch(reportApiError)};
ACT.cancelOrder=function(d){
  var order=dbOrders.filter(function(item){return item.code===d.code})[0];
  if(!order)return;
  if(typeof window.confirm==='function'&&!window.confirm('Bạn có chắc muốn hủy đơn '+order.code+' không?'))return;
  apiRequest('/api/orders/'+encodeURIComponent(order.code)+'/cancel/','POST').then(function(payload){
    upsertCustomerOrder(payload.order);
    toast('Đã hủy đơn '+order.code);
    render();
  }).catch(reportApiError);
};
var lastOrdersRefresh=0,ordersRefreshing=false;
function refreshOrdersList(force){
  if(!isCustomerAuthenticated()||ordersRefreshing)return;
  var now=Date.now();
  if(!force&&now-lastOrdersRefresh<5000)return;
  ordersRefreshing=true;lastOrdersRefresh=now;
  apiRequest('/api/orders/','GET').then(function(payload){
    ordersRefreshing=false;
    var rows=Array.isArray(payload.orders)?payload.orders:[];
    rows.forEach(function(order){
      var previous=dbOrders.filter(function(item){return item.code===order.code})[0];
      if(previous&&!previous.branch_id&&order.branch_id&&order.status==='confirmed'){
        toast('Chi nhánh '+(order.branch_name||'')+' đã nhận đơn '+order.code);
      }
    });
    dbOrders=rows;
    if(S.key==='orders'&&!S.layer)render();
  },function(){ordersRefreshing=false;});
}
if(isCustomerAuthenticated()){
  setInterval(function(){
    if(document.visibilityState==='visible'&&S.key==='orders')refreshOrdersList(true);
  },10000);
  document.addEventListener('visibilitychange',function(){
    if(document.visibilityState==='visible'&&S.key==='orders')refreshOrdersList(true);
  });
}
ACT.reviewOrder=function(d){
  var order=dbOrders.filter(function(item){return item.code===d.code})[0];
  if(!order||order.has_review)return;
  S.layer={k:'review',order:order,rating:5,comment:'',saving:false};
  renderLayer();
};
ACT.reviewStar=function(d){if(S.layer&&S.layer.k==='review'){S.layer.rating=+d.i;renderLayer()}};
INP.reviewComment=function(v){if(S.layer&&S.layer.k==='review')S.layer.comment=v};
ACT.submitReview=function(){
  var layer=S.layer;
  if(!layer||layer.k!=='review'||layer.saving)return;
  var comment=String(layer.comment||'').trim();
  if(!comment){toast('Hãy nhập nhận xét cho đơn hàng');return}
  layer.saving=true;renderLayer();
  apiRequest('/api/customer/reviews/','POST',{
    order_code:layer.order.code,rating:layer.rating,comment:comment
  }).then(function(payload){
    var review=payload.review;
    customerReviews.unshift(review);
    var savedOrder=dbOrders.filter(function(item){return item.code===layer.order.code})[0];
    if(savedOrder)savedOrder.has_review=true;
    (review.items||[]).forEach(function(item){
      delete dishReviewCache[item.product_code];
      delete dishReviewLoading[item.product_code];
    });
    S.layer=null;renderLayer();render();toast('Cảm ơn bạn đã gửi đánh giá');
  }).catch(function(error){
    if(S.layer===layer){layer.saving=false;renderLayer()}
    reportApiError(error);
  });
};

function upsertCustomerOrder(order){
  var index=dbOrders.findIndex(function(item){return item.code===order.code});
  if(index<0)dbOrders.unshift(order);else dbOrders[index]=order;
}
function refreshSePayOrder(orderCode,attempt){
  apiRequest('/api/orders/'+encodeURIComponent(orderCode)+'/','GET').then(function(payload){
    upsertCustomerOrder(payload.order);
    if(S.key==='orders'&&!S.layer)render();
    if(payload.order.status==='cancelled')toast('Đơn '+orderCode+' đã bị hủy.');
    else if(payload.order.payment_status==='paid')toast('Đã xác nhận thanh toán cho đơn '+orderCode);
    else if(attempt<8)setTimeout(function(){refreshSePayOrder(orderCode,attempt+1)},1500);
    else toast('Đang chờ SePay xác nhận. Trạng thái đơn sẽ tự cập nhật.');
  }).catch(function(){});
}
var sepayReturnParams=new URLSearchParams(window.location.search);
var sepayReturnResult=sepayReturnParams.get('payment_result');
var sepayReturnOrder=sepayReturnParams.get('order_code');
function handleSePayReturn(){
  if(!sepayReturnResult||!sepayReturnOrder)return;
  go('orders');
  if(sepayReturnResult==='success'){
    toast('Đang kiểm tra xác nhận thanh toán…');
    refreshSePayOrder(sepayReturnOrder,0);
  }else{
    toast(sepayReturnResult==='cancel'?'Bạn đã hủy thanh toán. Có thể thử lại từ đơn hàng.':'Thanh toán chưa hoàn tất. Bạn có thể thử lại từ đơn hàng.');
  }
}
/* ================= CUSTOMER: ACCOUNT ================= */
V.account={dj:['/tai-khoan/','customer/account.html','AccountView (tabs: ?tab=profile|addresses|reviews)'],html:function(){
  var tabs=[['profile','Hồ sơ'],['addr','Địa chỉ đã lưu'],['reviews','Đã đánh giá']];
  var body='';
  if(S.accTab==='profile'){
    body='<div class="bento"><div class="plate s12"><div class="f2"><div class="fld"><label for="pn">Họ và tên</label><input id="pn" class="in" value="'+esc(S.co.name)+'" data-in="co_name"></div><div class="fld"><label for="pp">Số điện thoại</label><input id="pp" class="in" value="'+esc(S.co.phone)+'" data-in="co_phone"></div><div class="fld" style="grid-column:1/-1"><label for="pe">Email</label><input id="pe" class="in" value="'+esc(S.co.email)+'"></div></div><div class="row" style="margin-top:18px;justify-content:space-between"><button class="btn terra" data-act="saveprof">Lưu thay đổi</button><button class="btn terra" type="submit" form="customer-logout-form">Đăng xuất</button></div></div></div>';
  }else if(S.accTab==='addr'){
    if(S.co.address===undefined)S.co.address='';
    if(S.co.searchQuery===undefined)S.co.searchQuery='';
    if(S.co.suggestions===undefined)S.co.suggestions=[];
    var addressRows=S.saved.map(function(k){var a=ADDR[k];return '<div class="plate"><div class="row"><div class="grow"><b>'+esc(a.l)+'</b> '+(S.defAddr===k?pill('M&#7863;c &#273;&#7883;nh','terra'):'')+'<div class="dim" style="font-size:13.5px;margin-top:4px">'+esc(a.a)+'</div></div><div class="acts">'+(S.defAddr===k?'':'<button class="btn sm ghost" data-act="defaddr" data-k2="'+k+'">&#272;&#7863;t m&#7863;c &#273;&#7883;nh</button>')+'<button class="btn sm ghost" data-act="rmaddr" data-k2="'+k+'">X&#243;a</button></div></div></div>'}).join('');
    body='<div class="bento"><div class="s7 col">'+(addressRows||'<div class="empty">B&#7841;n ch&#432;a l&#432;u &#273;&#7883;a ch&#7881; n&#224;o.</div>')+'</div>'+
     '<div class="plate s5"><div class="cap" style="margin-bottom:12px">Th&#234;m &#273;&#7883;a ch&#7881;</div><div class="col"><div class="fld"><label for="address-label">T&#234;n g&#7885;i</label><input id="address-label" class="in" placeholder="T&#234;n &#273;&#7883;a ch&#7881;"></div>'+
     '<div class="fld"><label for="addr-search">&#272;&#7883;a ch&#7881; giao h&#224;ng</label><div style="position:relative"><span style="position:absolute;left:14px;top:50%;transform:translateY(-50%);color:#999;pointer-events:none;font-size:15px">&#128269;</span><input id="addr-search" class="in" placeholder="Nh&#7853;p &#273;&#7883;a ch&#7881; giao h&#224;ng" autocomplete="off" style="padding-left:38px" value="'+esc(S.co.searchQuery||'')+'"><span id="addr-search-loading" style="display:none;position:absolute;right:12px;top:50%;transform:translateY(-50%);font-size:11px;color:#999">&#272;ang t&#236;m...</span><div id="addr-suggestions" style="display:none;position:absolute;top:100%;left:0;right:0;background:#fff;border:1px solid rgba(0,0,0,.12);border-radius:8px;margin-top:4px;z-index:2000;max-height:340px;overflow-y:auto;box-shadow:0 4px 16px rgba(0,0,0,.08)"></div></div></div>'+
     '<div id="addr-display" style="margin-top:0;padding:10px 12px;background:#f0f9f0;border:1px solid #c8e6c8;border-radius:8px;font-size:13.5px;'+(S.co.address?'':'display:none')+'"><div style="display:flex;align-items:flex-start;gap:8px"><span style="color:#2e7d32;font-size:16px;flex:none">&#10003;</span><div style="flex:1;min-width:0"><div style="font-weight:600;color:#1b5e20;font-size:12px;margin-bottom:2px">&#272;&#7883;a ch&#7881; &#273;&#227; ch&#7885;n</div><div id="checkout-address" style="color:#333">'+esc(S.co.address||'')+'</div></div></div></div>'+
     '<button class="chip" type="button" data-act="usemylocation">&#128205; V&#7883; tr&#237; hi&#7879;n t&#7841;i</button><div id="checkout-map" style="height:300px;border-radius:12px;overflow:hidden;border:1px solid rgba(0,0,0,.12);position:relative;z-index:1"></div><button class="btn terra" data-act="addaddr">L&#432;u &#273;&#7883;a ch&#7881;</button></div></div></div>';
  }else if(S.accTab==='reviews'){
    body=customerReviews.length?'<div class="col" style="gap:14px">'+customerReviews.map(function(review){
      var items=(review.items||[]).map(function(item){return esc(item.name)+' × '+item.quantity}).join(' · ');
      return '<article class="plate"><div class="row"><b>Đơn '+esc(review.order_code)+'</b><span class="stars">'+'★'.repeat(review.rating)+'<span style="opacity:.25">'+'★'.repeat(5-review.rating)+'</span></span></div><div class="mono dim" style="font-size:12px;margin-top:7px">'+items+'</div><p style="margin-top:8px;white-space:pre-wrap">'+esc(review.comment)+'</p><div class="mono dim" style="font-size:11px;margin-top:8px">'+esc(new Date(review.created_at).toLocaleDateString('vi-VN'))+'</div></article>';
    }).join('')+'</div>':'<div class="empty">Bạn chưa gửi đánh giá nào.</div>';
  }
  return ph('Tài khoản · '+esc(S.co.name),'Của <span class="it">bạn</span>')+'<div class="tabs" role="tablist">'+tabs.map(function(t){return '<button class="'+(S.accTab===t[0]?'on':'')+'" role="tab" data-act="acctab" data-t="'+t[0]+'">'+t[1]+'</button>'}).join('')+'</div>'+body;
}};
ACT.acctab=function(d){S.accTab=d.t;render()};
ACT.saveprof=function(){toast('Đã lưu hồ sơ')};
ACT.caddr=function(d){
  var a=ADDR[d.k2];if(!a)return;
  S.addr=d.k2;S.co.address=a.a;S.co.lat=a.lat;S.co.lng=a.lng;S.co.searchQuery=a.a;S.co.suggestions=[];render();
};
ACT.defaddr=function(d){
  var a=ADDR[d.k2];if(!a)return;
  apiRequest('/api/customer/addresses/'+a.id+'/','PATCH',{is_default:true}).then(function(payload){S.addr=d.k2;syncSavedAddresses(payload);toast('\u0110\u00e3 \u0111\u1eb7t l\u00e0m \u0111\u1ecba ch\u1ec9 m\u1eb7c \u0111\u1ecbnh');render()}).catch(reportApiError);
};
ACT.rmaddr=function(d){
  var a=ADDR[d.k2];if(!a)return;
  var wasCurrent=S.addr===d.k2;
  apiRequest('/api/customer/addresses/'+a.id+'/','DELETE').then(function(payload){
    syncSavedAddresses(payload);
    if(wasCurrent&&ADDR[S.addr]){S.co.address=ADDR[S.addr].a;S.co.lat=ADDR[S.addr].lat;S.co.lng=ADDR[S.addr].lng;S.co.searchQuery=ADDR[S.addr].a}
    toast('\u0110\u00e3 x\u00f3a \u0111\u1ecba ch\u1ec9');render();
  }).catch(reportApiError);
};
ACT.addaddr=function(){
  var label=$('#address-label'),a=S.co&&S.co.address;
  if(!label||!label.value.trim()){toast('H\u00e3y nh\u1eadp t\u00ean g\u1ecdi cho \u0111\u1ecba ch\u1ec9');return}
  if(!a||!a.trim()||S.co.lat==null||S.co.lng==null){toast('H\u00e3y ch\u1ecdn \u0111\u1ecba ch\u1ec9 t\u1eeb g\u1ee3i \u00fd ho\u1eb7c tr\u00ean b\u1ea3n \u0111\u1ed3');return}
  apiRequest('/api/customer/addresses/','POST',{label:label.value.trim(),address:a.trim(),latitude:S.co.lat,longitude:S.co.lng}).then(function(payload){
    syncSavedAddresses(payload);var created=payload.address;
    if(created)S.addr='db-'+created.id;
    label.value='';S.co.address='';S.co.lat=null;S.co.lng=null;S.co.searchQuery='';S.co.suggestions=[];
    toast('\u0110\u00e3 l\u01b0u \u0111\u1ecba ch\u1ec9');render();
  }).catch(reportApiError);
};
ACT.manageAddresses=function(){S.accTab='addr';go('account')};
var customerDataNode=document.getElementById('customer-data');
if(customerDataNode){
  var customerData=JSON.parse(customerDataNode.textContent);
  if(customerData){
    S.co.name=customerData.name;
    S.co.email=customerData.email;
    S.co.phone=customerData.phone;
  }
}

S.cart=[];
dbOrders=[];
var startupRequests=[apiRequest('/api/products/','GET').then(function(payload){applyCatalog(payload.products);return payload}).catch(function(error){applyCatalog([]);catalogError=true;reportApiError(error);return {products:[]}})];
if(isCustomerAuthenticated()){
  startupRequests.push(apiRequest('/api/customer/addresses/','GET').catch(function(error){reportApiError(error);return {addresses:[]}}));
  startupRequests.push(apiRequest('/api/cart/','GET').catch(function(error){reportApiError(error);return {items:[],count:0,subtotal:0}}));
  startupRequests.push(apiRequest('/api/orders/','GET').catch(function(error){reportApiError(error);return {orders:[]}}));
  startupRequests.push(apiRequest('/api/customer/reviews/','GET').catch(function(error){reportApiError(error);return {reviews:[]}}));
}
Promise.all(startupRequests).then(function(results){
  if(isCustomerAuthenticated()){
    syncSavedAddresses(results[1]);
    syncCart(results[2]);
    dbOrders=results[3].orders;
    customerReviews=results[4].reviews;
  }
  initApp();
  handleSePayReturn();
}).catch(function(error){
  reportApiError(error);
  applyCatalog([]);
  initApp();
  handleSePayReturn();
});

/* ================= LEAFLET MAP PICKER ================= */
var checkoutMapInstance=null;
var checkoutMarkerInstance=null;

function destroyCheckoutMap(){
  checkoutMarkerInstance=null;
  if(checkoutMapInstance){checkoutMapInstance.remove();checkoutMapInstance=null}
}

function _ensureMarker(lat,lng){
  if(!checkoutMapInstance)return;
  if(checkoutMarkerInstance){
    checkoutMarkerInstance.setLatLng([lat,lng]);
  }else{
    checkoutMarkerInstance=L.marker([lat,lng],{draggable:true}).addTo(checkoutMapInstance);
    _bindMarkerEvents();
  }
}

function _bindMarkerEvents(){
  if(!checkoutMarkerInstance)return;
  checkoutMarkerInstance.off('dragend');
  checkoutMarkerInstance.on('dragend',function(e){
    var ll=e.target.getLatLng();
    S.co.lat=ll.lat;S.co.lng=ll.lng;
    _updateAddressSpan('Đang tìm địa chỉ...');
    _reverseGeocode(ll.lat,ll.lng).then(function(addr){
      _updateAddressSpan(addr||('Vị trí đã chọn ('+ll.lat.toFixed(5)+', '+ll.lng.toFixed(5)+')'),true);
    });
  });
}

function initCheckoutMap(){
  destroyCheckoutMap();
  var mapEl=document.getElementById('checkout-map');
  if(!mapEl||typeof L==='undefined')return;
  if(mapEl._leaflet_id)return;

  delete L.Icon.Default.prototype._getIconUrl;
  L.Icon.Default.mergeOptions({
    iconRetinaUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png',
    iconUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png',
    shadowUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png',
  });

  if(!S.co)S.co={};
  var hasCoords=(S.co.lat!=null&&S.co.lng!=null);
  checkoutMapInstance=L.map('checkout-map',{zoomControl:true, attributionControl:false});
  if(hasCoords)checkoutMapInstance.setView([S.co.lat,S.co.lng],16);
  else checkoutMapInstance.fitWorld();
  
  // Máy chủ ảnh OpenStreetMap.DE (Miễn phí, không cần API key, không bị chặn)
  L.tileLayer('https://{s}.tile.openstreetmap.de/{z}/{x}/{y}.png', {
    subdomains: 'abc',
    maxZoom: 19,
    attribution: '© OpenStreetMap'
  }).addTo(checkoutMapInstance);

  L.control.attribution({ prefix: false, position: 'bottomright' }).addTo(checkoutMapInstance);

  if(hasCoords){
    checkoutMarkerInstance=L.marker([S.co.lat,S.co.lng],{draggable:true}).addTo(checkoutMapInstance);
    _bindMarkerEvents();
  }
  
  checkoutMapInstance.on('click',function(e){
    S.co.lat=e.latlng.lat;S.co.lng=e.latlng.lng;
    _ensureMarker(e.latlng.lat,e.latlng.lng);
    _updateAddressSpan('Đang tìm địa chỉ...');
    _reverseGeocode(e.latlng.lat,e.latlng.lng).then(function(addr){
      _updateAddressSpan(addr||('Vị trí đã chọn ('+e.latlng.lat.toFixed(5)+', '+e.latlng.lng.toFixed(5)+')'),true);
    });
  });

  setTimeout(function() {
    if (checkoutMapInstance) {
      checkoutMapInstance.invalidateSize();
    }
  }, 300);
}

function setupMapObserver(){
  var target=document.getElementById('app')||document.body;
  var observer=new MutationObserver(function(){
    var mapEl=document.getElementById('checkout-map');
    if(mapEl&&!mapEl._leaflet_id)initCheckoutMap();
    else if(!mapEl&&checkoutMapInstance)destroyCheckoutMap();
  });
  observer.observe(target,{childList:true,subtree:true});
}

if(document.readyState==='loading'){
  document.addEventListener('DOMContentLoaded',setupMapObserver);
}else{
  setupMapObserver();
}

/* ================= CUSTOMER REVIEW MODAL ================= */
LAY.review=function(layer){
  var order=layer.order;
  var items=(order.items||[]).map(function(item){return esc(item.name)+' × '+item.quantity}).join(' · ');
  var ratingButtons=[1,2,3,4,5].map(function(i){
    return '<button type="button" class="'+(layer.rating>=i?'on':'')+'" data-act="reviewStar" data-i="'+i+'" aria-label="'+i+' sao">★</button>';
  }).join('');
  return '<div class="ovl" data-act="closeLayer"></div>'+
    '<div class="mdl" role="dialog" aria-modal="true" aria-labelledby="review-title">'+
    '<div class="row" style="justify-content:space-between;margin-bottom:14px"><h2 class="h2" id="review-title">Đánh giá đơn '+esc(order.code)+'</h2><button type="button" class="chip" data-act="closeLayer" aria-label="Đóng">×</button></div>'+
    '<div class="plate flat" style="margin-bottom:16px"><div class="cap">Món trong đơn</div><div style="margin-top:6px">'+items+'</div></div>'+
    '<div class="fld"><label>Điểm</label><div class="spice">'+ratingButtons+'</div><div class="mono dim" style="font-size:11px;margin-top:5px">'+layer.rating+' / 5 sao</div></div>'+
    '<div class="fld"><label for="review-comment">Nhận xét</label><textarea id="review-comment" class="in" data-in="reviewComment" maxlength="1000" rows="5" placeholder="Chia sẻ cảm nhận về món ăn">'+esc(layer.comment||'')+'</textarea></div>'+
    '<div class="row" style="justify-content:flex-end;margin-top:16px"><button type="button" class="btn ghost" data-act="closeLayer">Hủy</button><button type="button" class="btn terra" data-act="submitReview"'+(layer.saving?' disabled':'')+'>'+(layer.saving?'Đang gửi…':'Gửi đánh giá')+'</button></div>'+
    '</div>';
};

/* ================= REAL ORDER DISPATCH RESULT ================= */
LAY.dispatch=function(layer){
  var order=layer.order||{},breakdown=layer.breakdown||{},candidates=Array.isArray(breakdown.candidates)?breakdown.candidates:[];
  var chosenId=breakdown.chosen_branch_id;
  var reason=layer.reason||'';
  var emptyReason=reason==='missing_coordinates'?'Đơn hàng chưa có tọa độ giao hàng hợp lệ.':(reason==='invalid_coordinates'?'Tọa độ giao hàng nằm ngoài phạm vi phục vụ.':'Chưa có chi nhánh phù hợp để nhận đơn lúc này (có thể do quá tải, tạm ngưng nhận đơn, ngoài bán kính 10 km hoặc thiếu nguyên liệu).');
  var branchName=layer.branchName||'';
  var chosen=candidates.filter(function(candidate){return candidate.branch_id===chosenId})[0];
  var selectedName=branchName||(chosen&&chosen.branch_name)||'';
  var candidateRows=candidates.map(function(candidate){
    var isChosen=candidate.branch_id===chosenId;
    var status=isChosen?'Chi nhánh được chọn':(candidate.is_valid?'Đủ điều kiện':(candidate.reason||'Không phù hợp'));
    var distance=candidate.distance_km==null?'—':dec(candidate.distance_km,2)+' km';
    var score=candidate.score==null?'—':dec(candidate.score,2);
    var load=candidate.pct_load==null?'—':candidate.pct_load+'%';
    return '<article class="plate tight" style="border-color:'+(isChosen?'var(--terra)':'var(--edge)')+';background:'+(isChosen?'var(--paper-2)':'transparent')+'"><div class="row" style="justify-content:space-between;align-items:flex-start;gap:8px"><div class="grow"><b>'+esc(candidate.branch_name||'Chi nhánh')+'</b><div class="dim" style="font-size:12px;margin-top:3px">'+esc(candidate.address||'')+'</div></div>'+pill(esc(status),isChosen?'terra':(candidate.is_valid?'ok':'mute'))+'</div><div class="mono dim" style="font-size:11px;margin-top:8px">Khoảng cách '+distance+' · Điểm '+score+' · Tải bếp '+load+'</div></article>';
  }).join('');
  var summary=selectedName
    ?'<div class="plate" style="border-color:var(--terra);margin:14px 0"><div class="cap">Bếp tiếp nhận dự kiến</div><h3 class="h3" style="margin-top:5px">'+esc(selectedName)+'</h3><div class="mono dim" style="font-size:11px;margin-top:5px">'+(chosen&&chosen.distance_km!=null?'Cách địa chỉ giao hàng '+dec(chosen.distance_km,2)+' km':'Đã được hệ thống phân công')+'</div></div>'
    :'<div class="plate" style="margin:14px 0"><div class="cap">Kết quả phân công</div><h3 class="h3" style="margin-top:5px">Đơn đang chờ chi nhánh tiếp nhận</h3><p class="dim" style="font-size:13px;margin-top:5px">'+esc(emptyReason)+'</p></div>';
  var nextButton=order.payment_method==='qr'
    ?'<button type="button" class="btn terra" data-act="payAfterDispatch">Tiếp tục thanh toán QR</button>'
    :'<button type="button" class="btn terra" data-act="dismissDispatch">Xem đơn hàng</button>';
  return '<div class="mdl" role="dialog" aria-modal="true" aria-labelledby="dispatch-title">'+
    '<div class="cap" style="margin-bottom:6px">Đơn hàng '+esc(order.code||'')+'</div><h2 class="h2" id="dispatch-title">Kết quả <span class="it">điều phối</span></h2>'+
    '<p class="dim" style="font-size:13px;margin-top:8px">Hệ thống đã chọn bếp dựa trên khoảng cách, khả năng nhận đơn, tải bếp và điều kiện phục vụ.</p>'+summary+
    (candidateRows?'<div class="cap" style="margin-bottom:8px">Các chi nhánh được kiểm tra</div><div class="col" style="gap:8px;max-height:34vh;overflow:auto;padding:1px 5px 5px 1px">'+candidateRows+'</div>':'<div class="empty">Máy chủ chưa trả về danh sách chi nhánh điều phối.</div>')+
    '<div class="row" style="justify-content:flex-end;margin-top:16px">'+(order.payment_method==='qr'?'<button type="button" class="btn ghost" data-act="dismissDispatch">Xem đơn hàng</button>':'')+nextButton+'</div></div>';
};
