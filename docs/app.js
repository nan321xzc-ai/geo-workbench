
(function(){
'use strict';
var $=function(s,r){return (r||document).querySelector(s);};
var $$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));};
var RM=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
var body=document.body,BRAND=body.getAttribute('data-brand')||'',STATIC=body.classList.contains('static');
var SS={get:function(k){try{return sessionStorage.getItem(k);}catch(e){return null;}},
        set:function(k,v){try{sessionStorage.setItem(k,v);}catch(e){}},
        del:function(k){try{sessionStorage.removeItem(k);}catch(e){}}};
var DIRTY=false;

/* ---------- 提示 ---------- */
var TT=null;
function toast(text,kind,href,label){
  var t=$('#toast');if(!t||!text)return;
  t.className='toast '+(kind||'');
  $('#toastMsg').textContent=text;
  var a=$('#toastAct');
  if(href){a.style.display='';a.textContent=label||'查看';a.onclick=function(){location.href=href;};}
  else a.style.display='none';
  requestAnimationFrame(function(){t.classList.add('show');});
  clearTimeout(TT);TT=setTimeout(function(){t.classList.remove('show');},href?6500:3800);
}
window.geoToast=toast;
try{var fl=JSON.parse(body.getAttribute('data-flash')||'null');if(fl)toast(fl.text,fl.kind,fl.href,fl.label);}catch(e){}
try{var st=SS.get('geo_toast');if(st){SS.del('geo_toast');var o=JSON.parse(st);setTimeout(function(){toast(o.text,o.kind,o.href,o.label);},150);}}catch(e){}

/* ---------- 导航指示条：从上一页的位置滑过来 ---------- */
function slide(ind,el,key,horizontal){
  if(!ind||!el)return;
  var cur=horizontal?{a:el.offsetLeft,b:el.offsetWidth}:{a:el.offsetTop+7,b:el.offsetHeight-14};
  var prev=null;try{prev=JSON.parse(SS.get(key)||'null');}catch(e){}
  function put(p){if(horizontal){ind.style.left=p.a+'px';ind.style.width=p.b+'px';}else{ind.style.top=p.a+'px';ind.style.height=p.b+'px';}}
  if(prev&&!RM){put(prev);void ind.offsetWidth;ind.classList.add('anim');}
  requestAnimationFrame(function(){put(cur);});
  SS.set(key,JSON.stringify(cur));
}
slide($('#navInd'),$('#nav a.on'),'geo_nav',false);
$$('.tabs').forEach(function(t){slide($('.tind',t),$('.tab.on',t),'geo_tab_'+(t.getAttribute('data-tabs')||''),true);});
window.addEventListener('resize',function(){
  var on=$('#nav a.on'),ind=$('#navInd');if(on&&ind){ind.classList.remove('anim');ind.style.top=(on.offsetTop+7)+'px';ind.style.height=(on.offsetHeight-14)+'px';}
  $$('.tabs').forEach(function(t){var o=$('.tab.on',t),i=$('.tind',t);if(o&&i){i.classList.remove('anim');i.style.left=o.offsetLeft+'px';i.style.width=o.offsetWidth+'px';}});
});

/* ---------- 数字滚动 ---------- */
$$('[data-count]').forEach(function(el){
  var to=parseFloat(el.getAttribute('data-count')),dec=+(el.getAttribute('data-dec')||0);
  if(isNaN(to)||RM)return;
  var t0=performance.now(),D=750;el.textContent=(0).toFixed(dec);
  (function f(t){var k=Math.min(1,(t-t0)/D),e=1-Math.pow(1-k,3);el.textContent=(to*e).toFixed(dec);if(k<1)requestAnimationFrame(f);else el.textContent=to.toFixed(dec);})(t0);
});

/* ---------- 整行可点 ---------- */
document.addEventListener('click',function(e){
  var tr=e.target.closest('[data-href]');
  if(tr&&!e.target.closest('a,button,input,select,label,textarea,form')){go(tr.getAttribute('data-href'));}
});

/* ---------- 离开页面：淡出再跳 ---------- */
function go(href){
  if(DIRTY&&!confirm('有未保存的修改，确定离开吗？'))return;
  DIRTY=false;
  if(RM||STATIC){location.href=href;return;}
  // 浏览器支持跨页过渡时交给它做，不再人为延迟，切换更跟手
  if(window.CSSViewTransitionRule){location.href=href;return;}
  body.classList.add('leaving');setTimeout(function(){location.href=href;},140);
}
document.addEventListener('click',function(e){
  var a=e.target.closest('a[href]');
  if(!a||e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  if(a.target||a.hasAttribute('download')||a.getAttribute('href').charAt(0)==='#')return;
  var u;try{u=new URL(a.href,location.href);}catch(x){return;}
  if(u.origin!==location.origin)return;
  if(u.pathname===location.pathname&&u.search===location.search&&u.hash)return;
  e.preventDefault();go(a.href);
});
window.addEventListener('pageshow',function(e){body.classList.remove('leaving');if(e.persisted)location.reload();});
if(STATIC)return;

/* ---------- 主题：就地切换，从点击的位置圆形展开 ---------- */
var THEMES={dark:'深色',light:'浅色',system:'跟随系统'},HTML=document.documentElement;
function setTheme(t,ev){
  if(!THEMES[t]||HTML.getAttribute('data-theme')===t)return;
  try{document.cookie='geo_theme='+t+'; Path=/; Max-Age=31536000; SameSite=Lax';}catch(e){}
  $$('.themesw button').forEach(function(b){b.setAttribute('aria-pressed',b.value===t?'true':'false');});
  var apply=function(){HTML.setAttribute('data-theme',t);};
  if(RM){apply();return;}
  if(document.startViewTransition){
    var x=(ev&&ev.clientX)||innerWidth-40,y=(ev&&ev.clientY)||40;
    var r=Math.hypot(Math.max(x,innerWidth-x),Math.max(y,innerHeight-y));
    HTML.classList.add('theme-vt');
    var vt=document.startViewTransition(apply);
    vt.ready.then(function(){
      HTML.animate({clipPath:['circle(0px at '+x+'px '+y+'px)','circle('+r+'px at '+x+'px '+y+'px)']},
        {duration:680,easing:'cubic-bezier(.65,0,.35,1)',pseudoElement:'::view-transition-new(root)'});
    }).catch(function(){});
    vt.finished.then(function(){HTML.classList.remove('theme-vt');},function(){HTML.classList.remove('theme-vt');});
  }else{
    HTML.classList.add('theme-anim');requestAnimationFrame(apply);setTimeout(function(){HTML.classList.remove('theme-anim');},520);
  }
}
window.geoSetTheme=setTheme;
$$('.themesw button').forEach(function(b){b.addEventListener('click',function(e){e.preventDefault();setTheme(b.value,e);});});

/* ---------- 侧栏 / 品牌 / 定时 ---------- */
function toggleSide(force){var s=$('#side'),m=$('#smask');if(!s)return;var on=force===undefined?!s.classList.contains('open'):force;s.classList.toggle('open',on);m.classList.toggle('show',on);}
$$('[data-act=menu]').forEach(function(b){b.addEventListener('click',function(){toggleSide();});});
var bs=$('#brandSel');
if(bs)bs.addEventListener('change',function(){
  var p=body.getAttribute('data-parent')||location.pathname;
  go(p+(p.indexOf('?')>=0?'&':'?')+'brand='+encodeURIComponent(this.value));
});
var sp=$('#schedPop');
$$('[data-act=sched-open]').forEach(function(b){b.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();sp.classList.toggle('show');});});
$$('[data-act=sched-cancel]').forEach(function(b){b.addEventListener('click',function(e){e.preventDefault();sp.classList.remove('show');});});
document.addEventListener('click',function(e){if(sp&&!e.target.closest('#sched'))sp.classList.remove('show');});

/* ---------- 确认框 ---------- */
var cm=$('#confirmMask'),pendingForm=null,pendingBtn=null;
function ask(text,form,btn){
  pendingForm=form;pendingBtn=btn;$('#confirmText').textContent=text;cm.classList.add('show');setTimeout(function(){$('#confirmOk').focus();},30);
}
if(cm){
  $('#confirmOk').addEventListener('click',function(){cm.classList.remove('show');if(pendingForm){pendingForm.setAttribute('data-confirmed','1');
    if(pendingForm.requestSubmit)pendingForm.requestSubmit(pendingBtn||undefined);else pendingForm.submit();}});
  $('#confirmNo').addEventListener('click',function(){cm.classList.remove('show');pendingForm=null;});
  cm.addEventListener('click',function(e){if(e.target===cm){cm.classList.remove('show');pendingForm=null;}});
}

/* ---------- 提交：确认 / 转圈 ---------- */
var GUEST=body.getAttribute('data-role')==='guest';
document.addEventListener('submit',function(e){
  var f=e.target,btn=e.submitter||null;
  var act=(f.getAttribute('action')||'');
  if(GUEST&&act!=='/actions/theme'&&act!=='/logout'){e.preventDefault();toast('访客账号只能查看，不能执行操作','warn');return;}
  var msg=(btn&&btn.getAttribute('data-confirm'))||f.getAttribute('data-confirm');
  if(msg&&!f.getAttribute('data-confirmed')){e.preventDefault();ask(msg,f,btn);return;}
  f.removeAttribute('data-confirmed');
  if(f.hasAttribute('data-stamp')&&btn&&/^approve/.test(btn.value||'')&&!RM){
    e.preventDefault();
    var h=document.createElement('input');h.type='hidden';h.name='op';h.value=btn.value;f.appendChild(h);
    DIRTY=false;var ed=$('#editor');if(ed)ed.classList.add('stamped');
    setTimeout(function(){HTMLFormElement.prototype.submit.call(f);},620);return;
  }
  DIRTY=false;
  if(btn){btn.classList.add('loading');}
  setTimeout(function(){$$('button[type=submit],button:not([type])',f).forEach(function(b){b.disabled=true;});},0);
},true);

/* ---------- 有未保存修改的表单 ---------- */
$$('form[data-guard]').forEach(function(f){
  var mark=function(){DIRTY=true;var d=$('.dirty',f.ownerDocument);if(d)d.classList.add('show');var sb=$('#savebar');if(sb)sb.classList.add('show');};
  f.addEventListener('input',mark);f.addEventListener('change',function(e){if(!e.target.closest('.cklist'))mark();});
});
window.addEventListener('beforeunload',function(e){if(DIRTY){e.preventDefault();e.returnValue='';}});

/* ---------- 草稿编辑器 ---------- */
var db_=$('#dBody');
if(db_){
  var wc=$('#wc'),wcTop=$('#wcTop'),lim=+(db_.getAttribute('data-max')||0);
  var cnt=function(){var n=db_.value.replace(/\s/g,'').length;if(wc)wc.textContent=n;if(wcTop)wcTop.textContent=n;
    var box=$('.wc');if(box&&lim)box.classList.toggle('over',n>lim);};
  db_.addEventListener('input',cnt);cnt();
  document.addEventListener('keydown',function(e){
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();var b=$('#btnSave');if(b)b.click();}
  });
}
var cks=$$('.cklist input');
cks.forEach(function(c){c.addEventListener('change',function(){var n=cks.filter(function(x){return x.checked;}).length;
  $('#ckN').textContent=n+' / '+cks.length;$('#ckBar').style.width=(n/cks.length*100)+'%';});});
var hlt=$('#hlToggle');if(hlt)hlt.addEventListener('change',function(){$('#ansPanel').classList.toggle('hl-on',this.checked);});

/* ---------- 设置页 ---------- */
$$('[data-act=key-edit]').forEach(function(b){b.addEventListener('click',function(e){
  e.preventDefault();var box=b.closest('.keyset'),inp=box.parentNode.querySelector('input[type=password]');
  box.style.display='none';inp.style.display='';inp.focus();
});});
$$('[data-act=sub]').forEach(function(a){a.addEventListener('click',function(e){
  e.preventDefault();var s=document.getElementById(a.getAttribute('data-to'));if(s)s.scrollIntoView({behavior:RM?'auto':'smooth',block:'start'});
});});
var secs=$$('.setbody > .panel[id], .setbody > form > .panel[id]');
if(secs.length&&'IntersectionObserver' in window){
  var ob=new IntersectionObserver(function(es){es.forEach(function(en){if(en.isIntersecting){var id=en.target.id;
    $$('.subnav a').forEach(function(a){a.classList.toggle('on',a.getAttribute('data-to')===id);});}});},{rootMargin:'-80px 0px -60% 0px'});
  secs.forEach(function(s){ob.observe(s);});
}

/* ---------- 后台任务：任何页面都能看到 ---------- */
var strip=$('#jobstrip'),seen={},done={},watch=[];
var w=+(body.getAttribute('data-watch')||0);if(w)watch.push(w);
var KIND={pipeline:'采集',drafts:'出草稿',audit:'站内自检',push:'推送稿件','push-tasks':'建任务',questions:'生成问题',llms:'生成 llms.txt',analyze:'分析'};
function lock(kinds,label){
  $$('[data-kind]').forEach(function(b){
    if(b.hasAttribute('data-off'))return;
    var busy=kinds.indexOf(b.getAttribute('data-kind'))>=0;
    if(busy){b.disabled=true;b.setAttribute('data-locked','1');b.title=label;}
    else if(b.getAttribute('data-locked')){b.disabled=false;b.removeAttribute('data-locked');b.title='';b.classList.remove('loading');}
  });
}
function showStrip(r){
  strip.classList.remove('done','err');strip.classList.add('show');
  $('#jobKind').textContent=KIND[r.kind]||r.kind;$('#jobBrand').textContent=r.brand||r.brand_key||'';
  $('#jobMsg').textContent=r.message||'准备中…';
  var p=Math.round((r.progress||0)*100),bar=$('#jobBar'),pb=bar.parentNode;
  if(p>0&&p<100){pb.classList.remove('indet');bar.style.width=p+'%';$('#jobPct').textContent=p+'%';}
  else{pb.classList.add('indet');$('#jobPct').textContent='';}
}
function finish(r){
  var ok=r.status==='done';
  strip.classList.add('show',ok?'done':'err');strip.classList.remove(ok?'err':'done');
  $('#jobKind').textContent=KIND[r.kind]||r.kind;$('#jobMsg').textContent=r.summary||r.message||'';$('#jobPct').textContent=ok?'完成':'出错';
  var t={text:r.summary||r.message,kind:r.level||(ok?'ok':'err'),href:r.href||'',label:'查看'};
  if(DIRTY){setTimeout(function(){strip.classList.remove('show');},1500);toast(t.text+'（页面有未保存的修改，没有自动刷新）',t.kind);return;}
  SS.set('geo_toast',JSON.stringify(t));
  setTimeout(function(){location.reload();},900);
}
var timer=null;
function tick(){
  clearTimeout(timer);
  if(document.hidden){timer=setTimeout(tick,4000);return;}
  fetch('/api/jobs',{cache:'no-store'}).then(function(r){
    if(r.status===401){location.href='/login?next='+encodeURIComponent(location.pathname+location.search);throw new Error('auth');}
    return r.json();}).then(function(j){
    var run=j.running||[];
    run.forEach(function(r){seen[r.id]=1;});
    var mine=run.filter(function(r){return r.brand_key===BRAND;})[0]||run[0];
    var live=$('#navLive');
    if(mine){showStrip(mine);if(live)live.classList.toggle('on',run.some(function(r){return r.kind==='pipeline';}));}
    else if(!strip.classList.contains('done')&&!strip.classList.contains('err')){strip.classList.remove('show');if(live)live.classList.remove('on');}
    lock(run.map(function(r){return r.kind;}),mine?((mine.brand||'')+' 正在'+(KIND[mine.kind]||mine.kind)+'，跑完再点'):'');
    (j.recent||[]).forEach(function(r){
      if(r.status!=='running'&&(seen[r.id]||watch.indexOf(r.id)>=0)&&!done[r.id]){done[r.id]=1;finish(r);}
    });
    timer=setTimeout(tick,(run.length||watch.some(function(id){return !done[id];}))?1200:4000);
  }).catch(function(){timer=setTimeout(tick,5000);});
}
document.addEventListener('visibilitychange',function(){if(!document.hidden)tick();});
if(strip)tick();

/* ---------- 搜索 / 跳转（Ctrl K） ---------- */
var cmask=$('#cmask'),cin=$('#cmdIn'),clist=$('#clist'),ITEMS=null,CI=[],CSEL=0;
var THEME_ITEMS=['dark','light','system'].map(function(k){return {g:'外观',n:'切换到'+THEMES[k]+'主题',k:'主题 外观 '+{dark:'深色 暗色 dark',light:'浅色 亮色 light',system:'跟随系统 auto'}[k],theme:k};});
function openCmd(){
  cmask.classList.add('show');cin.value='';CSEL=0;
  if(!ITEMS){clist.innerHTML='<div class="cg" style="padding:18px 12px">加载中…</div>';
    fetch('/api/palette.json?brand='+encodeURIComponent(BRAND),{cache:'no-store'}).then(function(r){return r.json();})
      .then(function(d){ITEMS=(d.items||[]).concat(THEME_ITEMS);paint();}).catch(function(){ITEMS=THEME_ITEMS.slice();paint();});}
  else paint();
  setTimeout(function(){cin.focus();},30);
}
function closeCmd(){cmask.classList.remove('show');}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function paint(){
  if(!ITEMS)return;
  var q=cin.value.trim().toLowerCase();
  CI=ITEMS.filter(function(i){return q?((i.n||'').toLowerCase().indexOf(q)>=0||(i.g||'').indexOf(q)>=0||(i.k||'').toLowerCase().indexOf(q)>=0):i.top;}).slice(0,50);
  if(CSEL>=CI.length)CSEL=0;
  var h='',g='';
  CI.forEach(function(it,i){if(it.g!==g){h+='<div class="cg">'+esc(it.g)+'</div>';g=it.g;}
    h+='<div class="ci'+(i===CSEL?' on':'')+'" data-ci="'+i+'"><span>'+esc(it.n)+'</span><em>'+esc(it.theme?(HTML.getAttribute('data-theme')===it.theme?'当前':''):(it.k||''))+'</em></div>';});
  clist.innerHTML=h||'<div class="cg" style="padding:20px 12px">没有匹配的结果</div>';
  var on=$('.ci.on',clist);if(on)on.scrollIntoView({block:'nearest'});
}
function pick(i){var it=CI[i];if(!it)return;closeCmd();if(it.theme){setTheme(it.theme);return;}go(it.href);}
if(cmask){
  $$('[data-act=cmdk]').forEach(function(b){b.addEventListener('click',openCmd);});
  cin.addEventListener('input',function(){CSEL=0;paint();});
  cin.addEventListener('keydown',function(e){
    if(e.key==='ArrowDown'){e.preventDefault();CSEL=Math.min(CI.length-1,CSEL+1);paint();}
    else if(e.key==='ArrowUp'){e.preventDefault();CSEL=Math.max(0,CSEL-1);paint();}
    else if(e.key==='Enter'){e.preventDefault();pick(CSEL);}
  });
  clist.addEventListener('mousemove',function(e){var c=e.target.closest('.ci');if(c&&+c.getAttribute('data-ci')!==CSEL){CSEL=+c.getAttribute('data-ci');
    $$('.ci',clist).forEach(function(x){x.classList.toggle('on',+x.getAttribute('data-ci')===CSEL);});}});
  clist.addEventListener('click',function(e){var c=e.target.closest('.ci');if(c)pick(+c.getAttribute('data-ci'));});
  cmask.addEventListener('click',function(e){if(e.target===cmask)closeCmd();});
}
document.addEventListener('keydown',function(e){
  var typing=e.target.closest&&e.target.closest('input,textarea,select,[contenteditable]');
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();cmask.classList.contains('show')?closeCmd():openCmd();}
  else if(e.key==='Escape'){closeCmd();if(cm)cm.classList.remove('show');if(sp)sp.classList.remove('show');toggleSide(false);}
  else if(e.key==='/'&&!typing){e.preventDefault();openCmd();}
});

/* ---------- GEOFlow 质检分数 ---------- */
var qcells=$$('td.q[data-aid]').filter(function(c){return c.getAttribute('data-aid');});
if(qcells.length){
  fetch('/api/quality.json?brand='+encodeURIComponent(BRAND),{cache:'no-store'}).then(function(r){return r.json();}).then(function(d){
    if(d._error){qcells.forEach(function(c){c.textContent='读不到';c.title=d._error;});return;}
    qcells.forEach(function(c){
      var q=d[c.getAttribute('data-aid')]||{},sc=q.score,s=q.status,txt,cls;
      if(sc!==null&&sc!==undefined){txt=sc+' 分';cls=sc>=85?'ok':(sc>=70?'warn':'bad');}
      else if(s==='running'||s==='queued'){txt='质检中';cls='';}
      else if(s==='failed'||s==='stale'||q.error){txt='未完成';cls='bad';}
      else{txt='未质检';cls='';}
      c.innerHTML='<span class="badge '+cls+'">'+txt+'</span>';
      c.title='判定 '+(q.decision||'-')+' · 覆盖 '+(q.coverage||'-')+(q.error?' · '+q.error:'');
    });
  }).catch(function(){});
}
})();
