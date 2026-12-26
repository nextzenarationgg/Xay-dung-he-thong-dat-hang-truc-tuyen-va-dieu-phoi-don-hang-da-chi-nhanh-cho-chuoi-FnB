'use strict';
var PAGE_ROLE='customer',PAGE_HOME='home';
var $=function(s,r){return (r||document).querySelector(s)};
var $$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s))};
var money=function(n){return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g,'.')+'đ'};
var clamp=function(v,a,b){return Math.max(a,Math.min(b,v))};
var esc=function(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})};
function productImageSrc(imageUrl){
  if(!imageUrl)return null;
  var url=new URL(imageUrl,window.location.origin);
  url.searchParams.set('t',String(Date.now()));
  return url.href;
}
var dec=function(n,d){return Number(n).toFixed(d==null?1:d).replace('.',',')};
var ic=function(n){return '<svg class="ic" aria-hidden="true"><use href="#i-'+n+'"/></svg>'};
var cat=function(){return '<svg viewBox="0 0 120 120" aria-hidden="true"><use href="#cat"/></svg>'};

/* ================= DATA FROM API ================= */
var CATEGORY_LABELS={com:'Cơm thố',my:'Mỳ cay',bun:'Bún & nem',bite:'Ăn vặt',drink:'Đồ uống',sweet:'Tráng miệng',other:'Khác / chưa phân loại'};
var CATS=[],CATN={};
var D=[],DM=Object.create(null);
var BR=[],BM=Object.create(null);
var ADDR=Object.create(null);
var ST=['Chờ xác nhận','Đã xác nhận','Đang chuẩn bị','Sẵn sàng giao','Đang giao','Hoàn thành'];
var STC=['warn','terra','terra','ok','ok','mute'];
var orders=[];
var USERS=[];
var INV=Object.create(null);

function setProductCatalog(products){
  var rows=Array.isArray(products)?products:[];
  D=rows.map(function(product){
    product=product||{};
    var id=String(product.code||product.product_code||product.id||product.pk||'').trim();
    var name=String(product.name||product.product_name||product.title||'').trim();
    var categoryValue=product.category||product.category_code||product.category_name||'';
    if(categoryValue&&typeof categoryValue==='object')categoryValue=categoryValue.code||categoryValue.slug||categoryValue.name||categoryValue.id||'';
    var category=String(categoryValue||'other').trim()||'other';
    return {
      id:id,n:name,c:category,p:Number(product.price)||0,
      sub:String(product.description||''),desc:String(product.description||''),
      image_url:product.image_url||null,global:product.is_active!==false,
      is_active:product.is_active!==false,
      available_branches:product.available_branches,
      total_branches:product.total_branches,
      availability:product.availability||{}
    };
  }).filter(function(product){return product.id&&product.n;});
  DM=Object.create(null);
  CATS=[];CATN={};
  D.forEach(function(product){
    DM[product.id]=product;
    if(CATS.every(function(category){return category[0]!==product.c;})){
      var label=CATEGORY_LABELS[product.c]||product.c;
      CATS.push([product.c,label]);
      CATN[product.c]=label;
    }
  });
  return D;
}

/* ================= STATE ================= */
var S={key:PAGE_HOME,par:null,dev:false,cart:[],maxP:0,sort:'name',addr:null,q:'',cat:'all',onlyAvail:false,
 co:{name:'',phone:'',email:'',note:'',pay:'cod'},dq:1,spice:2,dnote:'',accTab:'profile',
 br:null,bq:'',bst:'all',bpay:'all',bsel:null,bmq:'',binvQ:'',
 aSel:null,aq:'',aBr:'all',aSt:'all',aPay:'all',aLayer:null,aPc:'all',aUr:'all',auq:'',apq:'',aRange:'7',aStatsDays:'7',aPayEditId:null,
 saved:[],defAddr:null};

/* ================= ENGINE ================= */
function isAv(bid,did){
  var product=DM[did];
  if(!product||!product.is_active)return false;
  return !product.availability||product.availability[bid]!=='off';
}
function dishBranches(did){
  var product=DM[did];
  if(!product||!product.is_active)return 0;
  if(product.available_branches!=null)return Number(product.available_branches)||0;
  return BR.filter(function(branch){return branch.id!=='ALL'&&branch.open&&branch.accepting&&isAv(branch.id,did)}).length;
}
function liveLoad(branch){return Number(branch.active_orders!=null?branch.active_orders:branch.base)||0}
function itemsText(items){return (items||[]).map(function(item){
  var code=Array.isArray(item)?item[0]:item.product_code;
  var quantity=Array.isArray(item)?item[1]:item.quantity;
  return (DM[code]?DM[code].n:code)+' ×'+quantity;
}).join(', ')}

/* ================= IMAGE FALLBACK ================= */
function art(id){
  var product=DM[id],label=product?product.n:'Món ăn';
  return '<svg viewBox="0 0 200 200" role="img" aria-label="Chưa có ảnh cho '+esc(label)+'"><rect width="200" height="200" fill="#eadfc9"/><circle cx="100" cy="100" r="64" fill="#f8f3e8" stroke="#c9b99c" stroke-width="4"/><circle cx="100" cy="100" r="38" fill="#ded0b5"/></svg>';
}function fold(s){return String(s).toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g,'').replace(/đ/g,'d')}

/* ================= HELPERS ================= */
var V={},ACT={},INP={},LAY={};
function pill(t,c){return '<span class="pill '+(c||'mute')+'">'+t+'</span>'}
function stPill(st){return st===-1?pill('Đã hủy','bad'):pill(ST[st],STC[st])}
function ph(eye,title,right){return '<div class="ph"><div class="grow"><div class="cap">'+eye+'</div><h1 class="h1">'+title+'</h1></div>'+(right||'')+'</div>'}
function roleOf(k){return k.indexOf('b-')===0?'branch':(k.indexOf('a-')===0?'admin':'customer')}
function isCustomerAuthenticated(){return document.body.dataset.customerAuthenticated==='true'}
function requiresCustomerLogin(k){return ['account','orders','cart','checkout'].indexOf(k)!==-1}
function oBy(no){return orders.filter(function(o){return o.no===no})[0]}
function loadCls(p){return p>=.9?'bad':(p>=.75?'warn':'ok')}
function branchOpt(sel,all){return (all?'<option value="all"'+(sel==='all'?' selected':'')+'>Tất cả chi nhánh</option>':'')+BR.map(function(b){return '<option value="'+b.id+'"'+(sel===b.id?' selected':'')+'>'+b.id+' · '+b.n+'</option>'}).join('')}
var toastT;
function toast(m){var t=$('#toast');t.innerHTML='<div class="toast">'+esc(m)+'</div>';clearTimeout(toastT);toastT=setTimeout(function(){t.innerHTML=''},2600)}
function dishCard(d){
  var n=dishBranches(d.id),off=n===0;
  var imgSrc = productImageSrc(d.image_url);
  var artHtml = imgSrc ? '<img src="'+imgSrc+'" style="width:100%;height:100%;object-fit:cover;">' : art(d.id);
  
  var total=d.total_branches==null?n:Number(d.total_branches);
  return '<article class="dish'+(off?' off':'')+'" data-act="dish" data-id="'+d.id+'" tabindex="0"><div class="art">'+artHtml+(d.tag?'<span class="tagc pill terra solid"><span>'+d.tag+'</span></span>':'')+'</div><div class="db"><div class="dn">'+esc(d.n)+'</div><div class="ds">'+esc(d.sub)+'</div><div class="dr"><span class="price">'+money(d.p)+'</span>'+(off?pill('Tạm hết','bad'):'<button class="btn sm" data-act="add" data-id="'+d.id+'">+ Thêm</button>')+'</div><div class="av"><span class="dot'+(total>0&&n<total?' warn':'')+(off?' bad':'')+'"></span>'+(off?'Hết ở mọi chi nhánh':'Còn tại '+n+'/'+total+' chi nhánh')+'</div></div></article>';
}
/* ================= SHELL ================= */
function topbar(){
  var r=roleOf(S.key),home={customer:'home',branch:'b-dash',admin:'a-ctrl'}[r];
  return '<header class="top"><div class="top-in"><button class="brand" data-act="go" data-k="'+home+'" aria-label="Miêu Quán">'+cat()+'<span><span class="wm">MIÊU QUÁN</span><span class="wm-sub">Điều phối bếp thông minh</span></span></button>'+
  '<button class="tool" data-act="theme">SÁNG / TỐI</button>'+(r==='customer'?custNav():'')+'</div></header>';
}
function sideNav(items,cur){return '<nav class="snav" aria-label="Điều hướng">'+items.map(function(x){return '<button class="'+(cur===x[0]?'on':'')+'" data-act="go" data-k="'+x[0]+'">'+ic(x[2])+'<span>'+x[1]+'</span>'+(x[3]?'<span class="ct">'+x[3]+'</span>':'')+'</button>'}).join('')+'</nav>'}
var app=$('#app');
function render(o){
  o=o||{};var ae=document.activeElement,fid=ae&&ae.id,sp=ae&&ae.selectionStart,y=window.scrollY;
  var v=V[S.key];if(!v||roleOf(S.key)!==PAGE_ROLE){S.key=PAGE_HOME;S.par=null;v=V[PAGE_HOME]}
  var r=roleOf(S.key),h=v.html();
  app.innerHTML=topbar()+(r==='customer'?'<main class="wrap pg">'+h+'</main>':'<div class="console">'+(r==='branch'?sideBranch():sideAdmin())+'<main class="cmain">'+h+'</main></div>');
  renderLayer();devUpd();
  if(v.after)v.after();
  if(fid){var e=document.getElementById(fid);if(e&&e!==document.activeElement){e.focus();try{if(sp!=null&&e.setSelectionRange)e.setSelectionRange(sp,sp)}catch(x){}}}
  window.scrollTo(0,o.top?0:y);
}
function renderLayer(){
  var L=$('#layer'),l=S.layer;
  if(!l){L.innerHTML='';return}
  L.innerHTML='<div class="ovl" data-act="closeLayer"></div>'+LAY[l.k](l);
}
function devUpd(){
  var d=$('#dev'),v=V[S.key];
  if(!S.dev||!v||!v.dj){d.hidden=true;return}
  d.hidden=false;d.innerHTML='<b>URL</b> GET '+v.dj[0]+'<br><b>Template</b> templates/'+v.dj[1]+'<br><b>View</b> '+v.dj[2]+'<br><b>CSS</b> static/css/mq.css (token + Bootstrap override)';
}
function setHash(){try{var h=S.key+(S.par?'.'+S.par:'');if(location.hash!=='#'+h)history.replaceState(null,'','#'+h)}catch(e){}}
function go(k,par){
  if(requiresCustomerLogin(k)&&!isCustomerAuthenticated()){
    window.location.assign(document.body.dataset.signinUrl||'/customer/signin/');
    return;
  }
  if(roleOf(k)!==PAGE_ROLE)return;
  S.key=k;S.par=par==null?null:par;S.layer=null;
  if(k==='dish'){S.dq=1;S.dnote=''}
  render({top:true});setHash();
}


/* ================= SHARED ACTIONS ================= */
ACT.go=function(d){go(d.k,d.p)};
ACT.role=function(d){go({customer:'home',branch:'b-dash',admin:'a-ctrl'}[d.r])};
ACT.dev=function(){S.dev=!S.dev;render()};
ACT.theme=function(){try{var r=document.documentElement,cur=r.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');r.setAttribute('data-theme',cur==='dark'?'light':'dark')}catch(e){}};
ACT.closeLayer=function(){S.layer=null;renderLayer()};
INP.brsel=function(v){S.br=v;S.bsel=null;render()};

/* ================= EVENT DELEGATION ================= */
document.addEventListener('click',function(e){var el=e.target.closest('[data-act]');if(!el)return;var f=ACT[el.dataset.act];if(f){e.preventDefault();f(el.dataset,el,e)}});
document.addEventListener('input',function(e){var el=e.target.closest('[data-in]');if(el&&INP[el.dataset.in])INP[el.dataset.in](el.value,el,e)});
document.addEventListener('keydown',function(e){if(e.key==='Enter'){var el=e.target;if(el&&el.matches&&el.matches('[data-act][tabindex]')){e.preventDefault();el.dispatchEvent(new MouseEvent('click',{bubbles:true}))}}if(e.key==='Escape'&&S.layer){S.layer=null;renderLayer()}});

/* ================= APP INITIALIZATION ================= */
function fromHash(){
  var h=(location.hash||'').slice(1);if(!h)return false;
  var i=h.indexOf('.'),k=i<0?h:h.slice(0,i),p=i<0?null:h.slice(i+1);
  if(requiresCustomerLogin(k)&&!isCustomerAuthenticated()){
    window.location.replace(document.body.dataset.signinUrl||'/customer/signin/');
    return false;
  }
  if(V[k]&&roleOf(k)===PAGE_ROLE){S.key=k;S.par=p;if(k==='dish')S.dq=1;return true}return false;
}
function initApp(){
  S.key=PAGE_HOME;S.par=null;
  if(!fromHash())setHash();render({top:true});
  window.addEventListener('hashchange',function(){var h=(location.hash||'').slice(1),cur=S.key+(S.par?'.'+S.par:'');if(h!==cur){if(fromHash()){S.layer=null;render({top:true})}else setHash()}});
}
