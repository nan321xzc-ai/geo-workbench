"""工作台的样式与前端脚本（v2）。

单独放一个文件，render.py 只管结构。零依赖：不引外部字体、不引 CDN，离线可用。
动效全部尊重系统的「减少动画」设置。
"""

CSS = r"""
:root{
  --bg:#0d0f13;--panel:#14171d;--raise:#1a1e26;--hover:#1e232c;--side-bg:#101318;
  --line:#232832;--line2:#2e3441;--row:#1d222a;
  --ink:#eceef2;--ink2:#c3c9d4;--muted:#9aa3b1;--faint:#858e9e;
  --accent:#7f82f4;--accent-bg:rgba(127,130,244,.15);--accent-ink:#bcbdff;
  --ok:#5fd39c;--ok-bg:rgba(63,178,127,.16);
  --warn:#f0b85a;--warn-bg:rgba(224,162,60,.16);
  --bad:#f08a8a;--bad-bg:rgba(224,93,93,.16);
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  --mono:ui-monospace,"SF Mono","Cascadia Mono","JetBrains Mono",Consolas,Menlo,monospace;
  --fs-meta:12px;--fs-label:13px;--fs-dense:14px;--fs-body:15px;
  --fs-h3:15px;--fs-h2:17px;--fs-l3:21px;--fs-h1:26px;--fs-hero:56px;
  --ease:cubic-bezier(.2,.7,.2,1);--side:236px;
  --sunken:#11141a;--chip-bg:#232833;--input-bg:#101318;--tr-hover:#191d24;--bar-track:#1d222b;--code-bg:#1b2029;--btn-hover:#242a35;--primary-hover:#8f92f7;--placeholder:#727b8a;--topic-bg:#20233a;--topic-ink:#c9caff;--bar:#4a5161;--mark-comp:#262b35;--toast-bg:#262c37;--topbar-bg:rgba(13,15,19,.92);--stamp-bg:rgba(20,23,29,.82);--actbar-bg:rgba(16,19,24,.95);--savebar-bg:rgba(26,30,38,.96);--mask:rgba(5,6,8,.6);--shadow-c:rgba(0,0,0,.45);--grid:#20252e;--q-bg:#171b22;--q-on:rgba(127,130,244,.10);--q-line:#2e3441;--spark:#5d6576;--dot-stroke:#6b7383;--on-ok:#0d0f13;--spin-track:rgba(255,255,255,.35);--spin:#fff;
  color-scheme:dark;
}
/* ---------- 浅色主题：data-theme="light"，或 data-theme="system" 且系统是浅色 ---------- */
:root[data-theme="light"]{--bg:#f4f5f7;--panel:#ffffff;--raise:#ffffff;--hover:#eef0f4;--side-bg:#fafbfc;--line:#e3e6eb;--line2:#d3d8e0;--row:#eef0f3;--ink:#161a21;--ink2:#3b414c;--muted:#59616e;--faint:#68707d;--accent:#5457e0;--accent-bg:rgba(84,87,224,.11);--accent-ink:#3d40c2;--ok:#11704a;--ok-bg:rgba(31,154,98,.12);--warn:#8a5200;--warn-bg:rgba(224,162,60,.20);--bad:#b1261f;--bad-bg:rgba(217,59,59,.11);--sunken:#f7f8fa;--chip-bg:#eceef2;--input-bg:#ffffff;--tr-hover:#f6f7f9;--bar-track:#eceef2;--code-bg:#f0f2f5;--btn-hover:#eef0f4;--primary-hover:#6467ea;--placeholder:#7a818d;--topic-bg:rgba(84,87,224,.10);--topic-ink:#3d40c2;--bar:#b4bac5;--mark-comp:#e9ebf0;--toast-bg:#ffffff;--topbar-bg:rgba(244,245,247,.9);--stamp-bg:rgba(255,255,255,.86);--actbar-bg:rgba(255,255,255,.95);--savebar-bg:rgba(255,255,255,.97);--mask:rgba(20,24,32,.32);--shadow-c:rgba(20,24,32,.14);--grid:#e9ecf0;--q-bg:#f4f5f8;--q-on:rgba(84,87,224,.09);--q-line:#c9ced6;--spark:#a3a9b4;--dot-stroke:#8a919c;--on-ok:#ffffff;--spin-track:rgba(20,24,32,.15);--spin:#3b414c;color-scheme:light}
@media (prefers-color-scheme:light){:root[data-theme="system"]{--bg:#f4f5f7;--panel:#ffffff;--raise:#ffffff;--hover:#eef0f4;--side-bg:#fafbfc;--line:#e3e6eb;--line2:#d3d8e0;--row:#eef0f3;--ink:#161a21;--ink2:#3b414c;--muted:#59616e;--faint:#68707d;--accent:#5457e0;--accent-bg:rgba(84,87,224,.11);--accent-ink:#3d40c2;--ok:#11704a;--ok-bg:rgba(31,154,98,.12);--warn:#8a5200;--warn-bg:rgba(224,162,60,.20);--bad:#b1261f;--bad-bg:rgba(217,59,59,.11);--sunken:#f7f8fa;--chip-bg:#eceef2;--input-bg:#ffffff;--tr-hover:#f6f7f9;--bar-track:#eceef2;--code-bg:#f0f2f5;--btn-hover:#eef0f4;--primary-hover:#6467ea;--placeholder:#7a818d;--topic-bg:rgba(84,87,224,.10);--topic-ink:#3d40c2;--bar:#b4bac5;--mark-comp:#e9ebf0;--toast-bg:#ffffff;--topbar-bg:rgba(244,245,247,.9);--stamp-bg:rgba(255,255,255,.86);--actbar-bg:rgba(255,255,255,.95);--savebar-bg:rgba(255,255,255,.97);--mask:rgba(20,24,32,.32);--shadow-c:rgba(20,24,32,.14);--grid:#e9ecf0;--q-bg:#f4f5f8;--q-on:rgba(84,87,224,.09);--q-line:#c9ced6;--spark:#a3a9b4;--dot-stroke:#8a919c;--on-ok:#ffffff;--spin-track:rgba(20,24,32,.15);--spin:#3b414c;color-scheme:light}}
:root[data-theme="light"] body{-webkit-font-smoothing:auto}
@media (prefers-color-scheme:light){:root[data-theme="system"] body{-webkit-font-smoothing:auto}}

*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:var(--fs-body)/1.65 var(--sans);-webkit-font-smoothing:antialiased}
button,input,select,textarea{font:inherit;color:inherit}
a{color:var(--accent-ink);text-decoration:none}
a:hover{text-decoration:underline}
p{margin:0}
code{font:var(--fs-label) var(--mono);background:var(--code-bg);border:1px solid var(--line);border-radius:5px;padding:1px 5px}
.num{font-family:var(--mono);font-variant-numeric:tabular-nums}
.muted{color:var(--muted)}.faint{color:var(--faint)}.bad-t{color:var(--bad)!important}.ok-t{color:var(--ok)!important}

/* ---------- 外框 ---------- */
.app{display:flex;min-height:100vh}
.side{position:fixed;inset:0 auto 0 0;width:var(--side);background:var(--side-bg);border-right:1px solid var(--line);
  display:flex;flex-direction:column;z-index:30;transition:transform .28s var(--ease)}
.logo{display:flex;align-items:center;gap:10px;padding:18px 18px 14px;color:var(--ink)}
.logo:hover{text-decoration:none}
.logo i{width:28px;height:28px;border-radius:8px;background:var(--accent);color:#fff;font:800 13px/28px var(--sans);text-align:center;font-style:normal;flex:0 0 28px}
.logo b{display:block;font-size:15px;line-height:1.2}
.logo small{font-size:var(--fs-meta);color:var(--faint)}
.brandbox{display:block;margin:0 14px 10px;padding:9px 12px;border:1px solid var(--line2);border-radius:10px;background:var(--panel)}
.brandbox span{display:block;font-size:var(--fs-meta);color:var(--faint);margin-bottom:1px}
.brandbox select{width:100%;height:auto;background:transparent;border:0;padding:0;font-size:var(--fs-dense);font-weight:600;cursor:pointer;box-shadow:none!important}
.brandbox select option{background:var(--panel)}
.brandbox b{font-size:var(--fs-dense)}
#nav{position:relative;flex:1;overflow-y:auto;padding:2px 10px 10px}
.ng{font-size:var(--fs-meta);color:var(--faint);padding:14px 10px 4px;letter-spacing:.5px}
#nav a{position:relative;display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:8px;color:var(--ink2);font-size:var(--fs-dense);
  transition:background .15s ease,color .15s ease}
#nav a:hover{background:var(--hover);text-decoration:none}
#nav a.on{background:var(--accent-bg);color:var(--ink);font-weight:600}
#nav a em{margin-left:auto;font:500 var(--fs-meta) var(--mono);color:var(--faint);font-style:normal}
#nav a em.warn{color:var(--warn)}
.ind{position:absolute;left:10px;width:3px;border-radius:3px;background:var(--accent);top:0;height:0;pointer-events:none}
.ind.anim{transition:top .3s var(--ease),height .3s var(--ease)}
.live{width:7px;height:7px;border-radius:99px;background:var(--warn);margin-left:auto;opacity:0;transform:scale(.4);transition:opacity .25s ease,transform .25s ease}
.live.on{opacity:1;transform:none;animation:blink 1.2s ease-in-out infinite}
@keyframes blink{50%{box-shadow:0 0 0 5px rgba(240,184,90,.18)}}
.sched{position:relative;margin:10px 14px 14px;padding:12px;border:1px solid var(--line2);border-radius:10px;background:var(--panel)}
.sc-row{display:flex;align-items:center;gap:8px;font-size:var(--fs-label)}
.sc-row form{margin-left:auto}
.dot{width:8px;height:8px;border-radius:99px;background:var(--faint);flex:0 0 8px}
.dot.on{background:var(--ok);box-shadow:0 0 0 3px rgba(95,211,156,.16)}
.sc-next{font-size:var(--fs-meta);color:var(--faint);margin-top:4px;line-height:1.5}
.pop{position:absolute;left:0;right:0;bottom:calc(100% + 8px);background:var(--raise);border:1px solid var(--line2);border-radius:12px;
  padding:14px;box-shadow:0 16px 40px var(--shadow-c);opacity:0;transform:translateY(6px) scale(.98);pointer-events:none;
  transition:opacity .18s ease-out,transform .18s ease-out;z-index:5}
.pop.show{opacity:1;transform:none;pointer-events:auto}
.pop label{display:block;font-size:var(--fs-label);color:var(--muted);margin:10px 0 4px}
.pop label:first-child{margin-top:0}
.pop select{width:100%}
.pop .note{font-size:var(--fs-meta);color:var(--faint);margin-top:10px;line-height:1.5}
.side-foot{padding:0 18px 14px;font-size:var(--fs-meta);color:var(--faint)}
.main{flex:1;min-width:0;margin-left:var(--side);display:flex;flex-direction:column;min-height:100vh}
.topbar{position:sticky;top:0;z-index:20;height:56px;display:flex;align-items:center;gap:14px;padding:0 28px;
  background:var(--topbar-bg);backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
.menu{display:none!important}
.crumbs{display:flex;align-items:center;gap:8px;font-size:var(--fs-dense);min-width:0;white-space:nowrap;overflow:hidden}
.crumbs .g{color:var(--faint)}
.crumbs a{color:var(--muted)}
.crumbs a:hover{color:var(--ink);text-decoration:none}
.crumbs .sep{color:var(--line2)}
.crumbs .cur{color:var(--ink);font-weight:600;overflow:hidden;text-overflow:ellipsis}
.tb-r{margin-left:auto;display:flex;gap:10px;align-items:center}
.search{display:flex;align-items:center;gap:8px;height:34px;padding:0 10px 0 12px;border:1px solid var(--line2);border-radius:9px;
  background:var(--panel);color:var(--muted);font-size:var(--fs-label);cursor:pointer;transition:border-color .15s ease}
.search:hover{border-color:var(--accent)}
kbd{font:500 11.5px var(--mono);border:1px solid var(--line2);border-radius:5px;padding:1px 5px;color:var(--faint)}
.jobstrip{overflow:hidden;max-height:0;background:var(--sunken);border-bottom:1px solid transparent;transition:max-height .3s var(--ease),border-color .3s ease}
.jobstrip.show{max-height:60px;border-bottom-color:var(--line)}
.jobstrip .in{display:flex;align-items:center;gap:12px;padding:10px 28px;font-size:var(--fs-label)}
.pulse{width:9px;height:9px;border-radius:99px;background:var(--warn);flex:0 0 9px;animation:blink 1.2s ease-in-out infinite}
.jobstrip.done .pulse{background:var(--ok);animation:none}
.jobstrip.err .pulse{background:var(--bad);animation:none}
.jobstrip .msg{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--ink2)}
.pbar{position:relative;width:240px;height:6px;border-radius:99px;background:var(--line);overflow:hidden;flex:0 0 240px}
.pbar i{position:absolute;inset:0 auto 0 0;width:0;background:var(--accent);border-radius:99px;transition:width .45s var(--ease),background .3s ease}
.pbar.indet i{width:35%!important;animation:indet 1.3s ease-in-out infinite}
@keyframes indet{from{left:-35%}to{left:100%}}
.jobstrip.done .pbar i{background:var(--ok);width:100%!important;animation:none;left:0}
.jobstrip.err .pbar i{background:var(--bad);width:100%!important;animation:none;left:0}
#view{flex:1;padding:0 28px 96px;transition:opacity .11s ease,transform .11s ease}
body.leaving #view{opacity:0;transform:translateY(-4px)}
.page{max-width:1180px;margin:0 auto}
#view > .page{animation:pageIn .36s var(--ease) both}
@keyframes pageIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.foot{max-width:1180px;margin:0 auto;padding:0 28px 28px;width:100%;color:var(--faint);font-size:var(--fs-meta)}

/* ---------- 一级 / 三级页头 ---------- */
.ph{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap;padding:30px 0 22px}
.ph-t{min-width:0;max-width:780px}
.eb{font-size:var(--fs-label);color:var(--accent-ink);margin-bottom:6px}
.h1{font-size:var(--fs-h1);line-height:1.3;margin:0;font-weight:700;letter-spacing:-.2px}
.lead{font-size:var(--fs-body);color:var(--muted);margin-top:8px;line-height:1.6}
.ph-a{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.page.l3{max-width:none}
.dh{margin:0 -28px 24px;padding:18px 28px 22px;background:var(--panel);border-bottom:1px solid var(--line)}
.dh-in{max-width:1180px;margin:0 auto}
.back{display:inline-flex;align-items:center;gap:4px;font-size:var(--fs-label);color:var(--muted);margin-bottom:12px;transition:color .15s ease,gap .15s ease}
.back:hover{color:var(--ink);text-decoration:none;gap:8px}
.dh-row{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap}
.h1s{font-size:var(--fs-l3);line-height:1.4;margin:0;font-weight:700;max-width:820px;word-break:break-word}
.metaRow{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px;font-size:var(--fs-label);color:var(--muted)}
.l3body{max-width:1180px;margin:0 auto}
.l3grid{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:20px;align-items:start}
.l3main > .panel + .panel{margin-top:18px}
.l3side{position:sticky;top:76px;display:flex;flex-direction:column;gap:16px}

/* ---------- 面板 ---------- */
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:22px;min-width:0}
.page > .panel,.page > .grid2,.page > .hero,.page > .kstrip,.l3body > .panel,.l3body > .kstrip{margin-bottom:18px}
.h2{font-size:var(--fs-h2);margin:0;font-weight:600;line-height:1.45}
.h3{font-size:var(--fs-h3);margin:0 0 12px;font-weight:600}
.sh{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:16px}
.sh p,.cap{font-size:var(--fs-label);color:var(--muted);margin-top:3px}
.cap{margin:3px 0 16px}
.grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px}
.src{font-size:var(--fs-meta);color:var(--faint);margin-top:14px}
.lbl{font-size:var(--fs-label);color:var(--muted)}
.empty{color:var(--muted);text-align:center;padding:30px 0}
.emptybox{text-align:center;padding:36px 20px}
.emptybox .h2{margin-bottom:6px}
.emptybox p{color:var(--muted);margin-bottom:16px}
.emptybox .ph-a{justify-content:center}

/* ---------- 控件 ---------- */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:36px;padding:0 15px;border-radius:9px;border:1px solid var(--line2);
  background:var(--raise);color:var(--ink2);cursor:pointer;font-size:var(--fs-dense);white-space:nowrap;position:relative;text-decoration:none;
  transition:background .15s ease,border-color .15s ease,transform .1s ease,opacity .15s ease}
.btn:hover{background:var(--btn-hover);text-decoration:none;color:var(--ink)}
.btn:active{transform:scale(.97)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.btn.primary:hover{background:var(--primary-hover)}
.btn:disabled,.btn.is-off{opacity:.42;cursor:not-allowed;transform:none}
.btn.sm{height:30px;padding:0 11px;font-size:var(--fs-label);border-radius:8px}
.btn.icon{padding:0 9px}
.btn.ghost{background:transparent;border-color:transparent}
.btn.ghost:hover{background:var(--hover)}
.btn.danger:hover{background:var(--bad-bg);border-color:rgba(240,138,138,.5);color:var(--bad)}
.btn.wide{width:100%}
.btn.loading{color:transparent!important}
.btn.loading::after{content:"";position:absolute;width:15px;height:15px;border-radius:99px;border:2px solid var(--spin-track);border-top-color:var(--spin);animation:spin .7s linear infinite}
.btn.primary.loading::after{border-color:rgba(255,255,255,.35);border-top-color:#fff}
@keyframes spin{to{transform:rotate(360deg)}}
form{margin:0}
.inline{display:inline-flex;gap:8px;align-items:center;flex-wrap:wrap}
.split{display:inline-flex}
.split select{border-radius:9px 0 0 9px;border-right:0;height:36px}
.split .btn{border-radius:0 9px 9px 0}
select,input[type=text],input[type=password],input[type=number],input[type=url],textarea{background:var(--input-bg);border:1px solid var(--line2);border-radius:8px;
  padding:7px 10px;font-size:var(--fs-dense);transition:border-color .15s ease,box-shadow .15s ease}
select{height:36px;padding:0 10px}
input[type=text],input[type=password],input[type=number],input[type=url]{height:36px}
input::placeholder,textarea::placeholder{color:var(--placeholder)}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(127,130,244,.22)}
input:disabled{opacity:.6}
.badge{display:inline-flex;align-items:center;gap:4px;padding:2px 9px;border-radius:99px;font-size:var(--fs-meta);font-weight:500;background:var(--chip-bg);
  color:var(--ink2);white-space:nowrap;line-height:1.6}
.badge.ok{background:var(--ok-bg);color:var(--ok)}
.badge.warn,.badge.p1{background:var(--warn-bg);color:var(--warn)}
.badge.bad,.badge.p0{background:var(--bad-bg);color:var(--bad)}
.badge.ac,.badge.p2{background:var(--accent-bg);color:var(--accent-ink)}
.chip{display:inline-block;padding:3px 10px;border-radius:99px;background:var(--topic-bg);color:var(--topic-ink);font-size:var(--fs-label);margin:0 6px 8px 0}

/* 二级：页内 Tab */
.tabs{position:relative;display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:16px;overflow-x:auto;scrollbar-width:none}
.tab{display:inline-block;padding:9px 12px 11px;font-size:var(--fs-dense);color:var(--muted);white-space:nowrap;transition:color .15s ease}
.tab:hover{color:var(--ink);text-decoration:none}
.tab.on{color:var(--ink);font-weight:600}
.tab .num{font-size:var(--fs-meta);color:var(--faint);margin-left:4px}
.tab.on .num{color:var(--accent-ink)}
.tind{position:absolute;bottom:0;left:0;width:0;height:2px;border-radius:2px;background:var(--accent)}
.tind.anim{transition:left .28s var(--ease),width .28s var(--ease)}
.toolrow{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
.switch{display:inline-flex;align-items:center;gap:8px;font-size:var(--fs-label);color:var(--ink2);cursor:pointer;user-select:none}
.switch:hover{text-decoration:none;color:var(--ink)}
.switch input{display:none}
.switch i{width:32px;height:18px;border-radius:99px;background:var(--line2);position:relative;transition:background .2s ease;flex:0 0 32px}
.switch i::after{content:"";position:absolute;top:2px;left:2px;width:14px;height:14px;border-radius:99px;background:#fff;transition:transform .2s var(--ease)}
.switch.on i,.switch input:checked + i{background:var(--accent)}
.switch.on i::after,.switch input:checked + i::after{transform:translateX(14px)}

/* 表格 */
.tbl{overflow-x:auto;margin:0 -6px}
table{width:100%;border-collapse:collapse;font-size:var(--fs-dense);min-width:720px}
th{text-align:left;color:var(--muted);font-weight:500;font-size:var(--fs-label);padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
th.r,td.r{text-align:right}
td{padding:12px 10px;border-bottom:1px solid var(--row);vertical-align:middle;transition:background .15s ease}
tbody tr:last-child td{border-bottom:0}
tbody tr:hover td{background:var(--tr-hover)}
tr[data-href]{cursor:pointer}
.go{display:inline-flex;color:var(--faint);transition:transform .15s ease,color .15s ease}
tr[data-href]:hover .go,.dcard:hover .go{transform:translateX(3px);color:var(--accent-ink)}
tr.off td{opacity:.42}
tr.off td.ops{opacity:1}
tr.fresh td{animation:flash 1.8s ease-out}
@keyframes flash{0%,30%{background:rgba(127,130,244,.18)}100%{background:transparent}}
td.idx{color:var(--faint);width:40px;font-size:var(--fs-label)}
.qlink{color:var(--ink)}
.qlink:hover{color:var(--accent-ink)}
.sub2,.note{font-size:var(--fs-meta);color:var(--faint);margin-top:3px}
td.ops{white-space:nowrap}
td.ops form{display:inline-block}
td.ops form + form{margin-left:4px}
.addrow{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 16px;padding:12px;border:1px dashed var(--line2);border-radius:10px}
.addrow form{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.addrow form.grow{flex:1;min-width:300px}
.addrow input[type=text]{flex:1;min-width:200px}
.addrow .or{font-size:var(--fs-label);color:var(--faint);padding:0 4px}

/* 首页 */
.hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:18px}
.metric .big{font:600 var(--fs-hero)/1 var(--mono);letter-spacing:-2px;margin:12px 0 8px}
.metric .big small{font-size:28px;letter-spacing:0;color:var(--muted);margin-left:2px}
.dl{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;font-size:var(--fs-label)}
.delta{font-weight:600;font-size:var(--fs-dense)}
.delta.up{color:var(--ok)}.delta.down{color:var(--bad)}.delta.flat{color:var(--muted)}
.spark{display:block;width:100%;height:auto;margin-top:16px}
.mini{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:18px;padding-top:16px;border-top:1px solid var(--line)}
.mini span{display:block;font-size:var(--fs-meta);color:var(--muted)}
.mini b{display:block;font:600 20px/1.35 var(--mono)}
.todo-i{display:flex;align-items:center;gap:12px;padding:13px 4px;border-bottom:1px solid var(--row);color:var(--ink2);font-size:var(--fs-dense);border-radius:8px;
  transition:background .15s ease,padding .15s ease}
.todo-i:last-child{border-bottom:0}
.todo-i:hover{background:var(--hover);text-decoration:none;padding-left:10px}
.todo-i .badge{flex:0 0 auto;min-width:58px;justify-content:center}
.todo-i span.t{flex:1;min-width:0}
.todo-i em{font-style:normal;font-size:var(--fs-label);color:var(--accent-ink);white-space:nowrap}
.steps{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.step{display:flex;flex-direction:column;gap:6px;padding:16px;border:1px solid var(--line2);border-radius:12px;background:var(--sunken);color:var(--ink2);
  transition:border-color .18s ease,transform .18s var(--ease)}
.step:hover{border-color:var(--accent);transform:translateY(-2px);text-decoration:none}
.step .no{font:600 var(--fs-meta) var(--mono);color:var(--accent-ink)}
.step .nm{font-weight:600;color:var(--ink);font-size:var(--fs-body)}
.step .val{font:600 24px/1.25 var(--mono);color:var(--ink)}
.step .val small{font:400 var(--fs-label) var(--sans);color:var(--muted)}
.step .ds{font-size:var(--fs-label);color:var(--muted);flex:1}
.step .act{font-size:var(--fs-label);color:var(--accent-ink)}
.step.need{border-color:rgba(240,184,90,.5)}
.step.need .act{color:var(--warn)}

/* 指标条 */
.kstrip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));background:var(--panel);border:1px solid var(--line);border-radius:14px}
.kstrip > div{padding:18px 22px;border-left:1px solid var(--line);min-width:0}
.kstrip > div:first-child{border-left:0}
.kstrip span{display:block;font-size:var(--fs-label);color:var(--muted)}
.kstrip b{display:block;font:600 30px/1.3 var(--mono);margin:4px 0 2px;letter-spacing:-.5px}
.kstrip b.txt{font:600 19px/1.5 var(--sans);letter-spacing:0;margin:8px 0 4px}
.kstrip small{display:block;font-size:var(--fs-meta);color:var(--faint);overflow:hidden;text-overflow:ellipsis}

/* 图表 */
.chart{display:block;width:100%;height:auto;overflow:visible}
.chart .ax{font:11.5px var(--mono);fill:var(--faint)}
.chart path.draw{stroke-dasharray:1;stroke-dashoffset:1;animation:draw .95s var(--ease) .1s forwards}
@keyframes draw{to{stroke-dashoffset:0}}
.chart .pop{transform-box:fill-box;transform-origin:center;animation:popin .25s ease-out var(--d,.6s) both}
@keyframes popin{from{opacity:0;transform:scale(.3)}to{opacity:1;transform:none}}
.chart .fade{opacity:.1;animation:fade10 .6s ease .35s both}
@keyframes fade10{from{opacity:0}to{opacity:.1}}
.chart .lbl-pt{font:600 13px var(--mono);fill:var(--accent-ink);animation:fadein .3s ease .9s both}
@keyframes fadein{from{opacity:0}to{opacity:1}}
.qpt{animation:qin .9s var(--ease) .2s both}
@keyframes qin{from{transform:translate(var(--dx),var(--dy))}to{transform:none}}
.halo{transform-box:fill-box;transform-origin:center;animation:halo 1.6s ease-out 1.1s 3 both}
@keyframes halo{from{transform:scale(1);opacity:.35}to{transform:scale(2.6);opacity:0}}
.bars{display:flex;flex-direction:column;gap:12px}
.br{display:grid;grid-template-columns:130px minmax(0,1fr) 64px;gap:12px;align-items:center;font-size:var(--fs-dense)}
.br .bn{color:var(--ink2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.br .bt{height:10px;border-radius:99px;background:var(--bar-track);overflow:hidden}
.br .bt i{display:block;height:100%;border-radius:99px;background:var(--bar);transform-origin:left center;animation:grow .8s var(--ease) both}
.br:nth-child(2) .bt i{animation-delay:.04s}.br:nth-child(3) .bt i{animation-delay:.08s}.br:nth-child(4) .bt i{animation-delay:.12s}
.br:nth-child(5) .bt i{animation-delay:.16s}.br:nth-child(n+6) .bt i{animation-delay:.2s}
@keyframes grow{from{transform:scaleX(0)}}
.br.self .bn{color:var(--ink);font-weight:600}
.br.self .bt i{background:var(--accent)}
.br .bv{text-align:right;color:var(--muted);font-size:var(--fs-label)}
.br.self .bv{color:var(--accent-ink)}
.br.low .bt i{background:var(--warn)}
.meter{height:6px;background:var(--chip-bg);border-radius:99px;overflow:hidden;margin-top:6px}
.meter-fill{height:100%;border-radius:99px;transform-origin:left center;animation:grow .8s var(--ease) both}

/* 缺口 / 诊断 */
.ins{display:flex;gap:14px;padding:14px 0;border-bottom:1px solid var(--row)}
.ins:last-child{border-bottom:0}
.ins .t{font-size:var(--fs-body);color:var(--ink)}
.ins .ev{font-size:var(--fs-label);color:var(--faint);margin-top:4px}
.ins .d{font-size:var(--fs-meta);color:var(--muted);margin-bottom:2px}
.angle{display:flex;gap:14px;align-items:flex-start;padding:16px 0;border-bottom:1px solid var(--row)}
.angle:last-child{border-bottom:0}
.angle .body{flex:1;min-width:0}
.angle .nm{font-weight:600;font-size:var(--fs-body)}
.angle .why{font-size:var(--fs-dense);color:var(--muted);margin-top:3px}
.angle .ev{font-size:var(--fs-meta);color:var(--faint);margin-top:6px}
.crow{display:flex;gap:14px;padding:9px 0;border-bottom:1px solid var(--row);font-size:var(--fs-dense)}
.crow:last-child{border-bottom:0}
.crow .n{flex:0 0 96px;color:var(--ink)}
.crow .l{color:var(--ink2)}
.act-list{counter-reset:a;margin:0;padding:0;list-style:none}
.act-list li{counter-increment:a;display:flex;gap:10px;padding:10px 0;border-bottom:1px solid var(--row);font-size:var(--fs-dense)}
.act-list li:last-child{border-bottom:0}
.act-list li::before{content:counter(a);font:600 var(--fs-meta)/22px var(--mono);width:22px;height:22px;border-radius:6px;background:var(--accent-bg);
  color:var(--accent-ink);text-align:center;flex:0 0 22px}
.bots{display:flex;flex-wrap:wrap;gap:8px}
details summary{font-size:var(--fs-label);color:var(--muted);cursor:pointer}
pre.raw{white-space:pre-wrap;word-break:break-word;font:12.5px/1.7 var(--mono);color:var(--ink2);background:var(--input-bg);border:1px solid var(--line);
  border-radius:10px;padding:14px;max-height:420px;overflow:auto;margin:10px 0 0}

/* 草稿 */
.dcard{display:flex;align-items:center;gap:14px;padding:14px 8px;border-bottom:1px solid var(--row);border-radius:8px;color:var(--ink2);transition:background .15s ease}
.dcard:last-child{border-bottom:0}
.dcard:hover{background:var(--tr-hover);text-decoration:none}
.dcard .tt{flex:1;min-width:0}
.dcard .tt b{display:block;font-weight:500;font-size:var(--fs-body);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--ink)}
.dcard .tt span{font-size:var(--fs-meta);color:var(--faint)}
.gen{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:14px;margin-top:16px;border-radius:10px;background:var(--sunken)}
.chk{display:inline-flex;align-items:center;gap:6px;font-size:var(--fs-label);color:var(--ink2);cursor:pointer}
.chk input{accent-color:var(--accent);width:15px;height:15px}
.editor{position:relative}
.editor label.f{display:block;font-size:var(--fs-label);color:var(--muted);margin:16px 0 6px}
.editor label.f:first-child{margin-top:0}
.editor input[type=text]{width:100%}
.editor input.title{font-size:var(--fs-h2);font-weight:600;height:44px}
.editor textarea{width:100%;min-height:460px;font:14px/1.85 var(--mono);resize:vertical;padding:14px}
.wc{font-size:var(--fs-meta);color:var(--faint);margin-top:6px;display:flex;justify-content:space-between;gap:10px}
.wc.over{color:var(--warn)}
.stamp{position:absolute;inset:0;border-radius:14px;background:var(--stamp-bg);display:flex;align-items:center;justify-content:center;flex-direction:column;
  gap:10px;opacity:0;pointer-events:none;transition:opacity .2s ease;z-index:3}
.stamp i{width:64px;height:64px;border-radius:99px;background:var(--ok);display:flex;align-items:center;justify-content:center;transform:scale(.4);
  transition:transform .35s cubic-bezier(.3,1.5,.5,1)}
.stamp b{font-size:var(--fs-h2)}
.editor.stamped .stamp{opacity:1}
.editor.stamped .stamp i{transform:none}
.kv{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--row);font-size:var(--fs-label)}
.kv:last-child{border-bottom:0}
.kv > span:first-child{color:var(--muted);flex:0 0 auto}
.kv > b,.kv > span:last-child{text-align:right;min-width:0;overflow-wrap:anywhere}
.cklist label{display:flex;gap:10px;align-items:flex-start;padding:7px 0;font-size:var(--fs-label);color:var(--ink2);cursor:pointer}
.cklist input{accent-color:var(--ok);width:15px;height:15px;margin-top:3px}
.ckbar{height:5px;border-radius:99px;background:var(--line);overflow:hidden;margin:6px 0 4px}
.ckbar i{display:block;height:100%;background:var(--ok);width:0;transition:width .3s var(--ease)}
.actbar{position:sticky;bottom:0;z-index:10;margin:18px -28px 0;padding:12px 28px;background:var(--actbar-bg);backdrop-filter:blur(8px);border-top:1px solid var(--line)}
.actbar .in{max-width:1180px;margin:0 auto;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.dirty{font-size:var(--fs-label);color:var(--warn);display:inline-flex;align-items:center;gap:6px;opacity:0;transition:opacity .2s ease}
.dirty::before{content:"";width:7px;height:7px;border-radius:99px;background:var(--warn)}
.dirty.show{opacity:1}
.pager{display:flex;gap:8px;align-items:center}
.pager .pos{font-size:var(--fs-label);color:var(--muted)}

/* 采集详情 */
.answer{white-space:pre-wrap;word-break:break-word;font-size:var(--fs-body);line-height:1.9;color:var(--ink2)}
mark{background:none;color:inherit;border-radius:4px;padding:0 2px;transition:background .2s ease,color .2s ease}
.hl-on mark.self{background:var(--accent-bg);color:var(--accent-ink);font-weight:600}
.hl-on mark.comp{background:var(--mark-comp);color:var(--ink)}
.ment{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-bottom:1px solid var(--row)}
.ment:last-child{border-bottom:0}
.ment .body{flex:1;font-size:var(--fs-dense);min-width:0}
.ment .ctx{font-size:var(--fs-label);color:var(--muted);margin-top:3px}
.srcitem{display:block;padding:10px 0;border-bottom:1px solid var(--row);font-size:var(--fs-label)}
.srcitem:last-of-type{border-bottom:0}
.srcitem b{display:block;font-weight:500;color:var(--ink)}
.srcitem span{display:block;font:var(--fs-meta) var(--mono);color:var(--faint);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hist{display:flex;gap:6px;flex-wrap:wrap}
.hist a{width:26px;height:26px;border-radius:7px;display:inline-flex;align-items:center;justify-content:center;font:600 11px var(--mono);
  background:var(--chip-bg);color:var(--muted)}
.hist a.m{background:var(--ok-bg);color:var(--ok)}
.hist a.e{background:var(--bad-bg);color:var(--bad)}
.hist a.cur{outline:2px solid var(--accent);outline-offset:1px}
.hist a:hover{text-decoration:none;filter:brightness(1.2)}

/* GEOFlow */
.stg{display:flex;gap:16px;align-items:flex-start;padding:14px 0;border-bottom:1px solid var(--row);animation:stgin .35s var(--ease) calc(var(--i)*60ms) both}
@keyframes stgin{from{opacity:0;transform:translateX(-8px)}to{opacity:1;transform:none}}
.stg:last-of-type{border-bottom:0}
.stg .no{width:34px;height:34px;border-radius:10px;flex:0 0 34px;display:flex;align-items:center;justify-content:center;font:600 var(--fs-label) var(--mono);
  background:var(--bar-track);color:var(--muted)}
.stg.mine .no{background:var(--accent-bg);color:var(--accent-ink)}
.stg .body{flex:1;min-width:0}
.stg .nm{font-weight:600;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.stg .ds{font-size:var(--fs-label);color:var(--muted);margin-top:2px}
.loopback{margin-top:14px;font-size:var(--fs-label);color:var(--accent-ink);background:var(--accent-bg);border-radius:9px;padding:10px 14px}
.conn{display:flex;align-items:center;gap:12px;flex-wrap:wrap}

/* 设置 */
.setgrid{display:grid;grid-template-columns:180px minmax(0,1fr);gap:24px;align-items:start}
.subnav{position:sticky;top:80px;display:flex;flex-direction:column;gap:2px}
.subnav a{padding:8px 12px;border-radius:8px;font-size:var(--fs-dense);color:var(--muted);border-left:2px solid transparent;transition:all .15s ease}
.subnav a:hover{color:var(--ink);background:var(--hover);text-decoration:none}
.subnav a.on{color:var(--ink);border-left-color:var(--accent);background:var(--accent-bg);border-radius:0 8px 8px 0}
.setbody .panel{margin-bottom:18px;scroll-margin-top:80px}
.form{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px 20px;margin-top:16px}
.field label{display:block;font-size:var(--fs-label);color:var(--muted);margin-bottom:6px}
.field input,.field select{width:100%}
.field small{display:block;font-size:var(--fs-meta);color:var(--faint);margin-top:5px}
.keyset{display:flex;align-items:center;gap:10px;min-height:36px;flex-wrap:wrap}
.frow{display:flex;gap:12px;align-items:center;margin-top:18px;flex-wrap:wrap}
.cw{width:120px}
.brandedit summary{list-style:none;display:inline-flex}
.brandedit summary::-webkit-details-marker{display:none}
.brandedit[open] summary .btn{background:var(--accent-bg);color:var(--accent-ink)}
.editrow td{background:var(--sunken)!important}
.savebar{position:sticky;bottom:16px;z-index:10;display:flex;justify-content:flex-end;align-items:center;gap:14px;margin-top:4px;padding:12px 14px;border-radius:12px;
  border:1px solid var(--line2);background:var(--savebar-bg);transform:translateY(12px);opacity:.0;pointer-events:none;transition:all .25s var(--ease)}
.savebar.show{transform:none;opacity:1;pointer-events:auto}
.savebar .lbl{margin-right:auto}

/* 弹层 */
.cmask{position:fixed;inset:0;z-index:60;background:var(--mask);display:flex;justify-content:center;align-items:flex-start;padding-top:12vh;
  opacity:0;pointer-events:none;transition:opacity .16s ease}
.cmask.show{opacity:1;pointer-events:auto}
.cmdk{width:min(620px,calc(100% - 32px));background:var(--raise);border:1px solid var(--line2);border-radius:14px;box-shadow:0 24px 60px var(--shadow-c);
  overflow:hidden;transform:scale(.97) translateY(-8px);transition:transform .18s var(--ease)}
.cmask.show .cmdk{transform:none}
.cmdk input{width:100%;height:auto;border:0;border-bottom:1px solid var(--line2);border-radius:0;background:transparent;padding:16px 18px;font-size:16px;box-shadow:none!important}
.clist{max-height:min(420px,55vh);overflow-y:auto;padding:6px}
.cg{font-size:var(--fs-meta);color:var(--faint);padding:10px 12px 4px}
.ci{display:flex;gap:10px;align-items:center;padding:9px 12px;border-radius:8px;font-size:var(--fs-dense);color:var(--ink2);cursor:pointer}
.ci.on{background:var(--accent-bg);color:var(--ink)}
.ci span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ci em{font-style:normal;font-size:var(--fs-meta);color:var(--faint)}
.cfoot{padding:9px 16px;border-top:1px solid var(--line2);font-size:var(--fs-meta);color:var(--faint)}
.dlg{width:min(420px,calc(100% - 32px));background:var(--raise);border:1px solid var(--line2);border-radius:14px;box-shadow:0 24px 60px var(--shadow-c);
  padding:22px;transform:scale(.97);transition:transform .18s var(--ease);margin-top:10vh}
.cmask.show .dlg{transform:none}
.dlg p{margin:6px 0 18px;color:var(--ink2)}
.dlg .row{display:flex;justify-content:flex-end;gap:10px}
.toast{position:fixed;left:50%;bottom:28px;z-index:70;display:flex;align-items:center;gap:14px;max-width:calc(100% - 32px);
  background:var(--toast-bg);border:1px solid var(--line2);border-radius:11px;padding:11px 16px;font-size:var(--fs-dense);box-shadow:0 12px 30px var(--shadow-c);
  transform:translate(-50%,16px);opacity:0;pointer-events:none;transition:transform .22s var(--ease),opacity .22s ease}
.toast.show{transform:translate(-50%,0);opacity:1;pointer-events:auto}
.toast::before{content:"";width:8px;height:8px;border-radius:99px;background:var(--accent);flex:0 0 8px}
.toast.ok::before{background:var(--ok)}.toast.err::before{background:var(--bad)}.toast.warn::before{background:var(--warn)}
.toast a,.toast button{background:none;border:0;color:var(--accent-ink);cursor:pointer;font-weight:600;padding:0;white-space:nowrap}
.smask{display:none}


/* ---------- 主题切换 ---------- */
.themesw{display:flex;align-items:center;gap:8px;margin:0 14px 12px;padding:4px;border:1px solid var(--line2);border-radius:10px;background:var(--panel)}
.themesw span{font-size:var(--fs-meta);color:var(--faint);padding-left:8px;margin-right:auto}
.themesw form{display:flex;gap:2px}
.themesw button{width:30px;height:26px;border:0;border-radius:7px;background:transparent;color:var(--muted);cursor:pointer;display:inline-flex;
  align-items:center;justify-content:center;transition:background .15s ease,color .15s ease}
.themesw button:hover{background:var(--hover);color:var(--ink)}
.themesw button[aria-pressed="true"]{background:var(--accent-bg);color:var(--accent-ink)}
.themesw button svg{transition:transform .35s var(--ease)}
.themesw button[aria-pressed="true"] svg{transform:rotate(-20deg) scale(1.08)}
html.theme-anim,html.theme-anim *,html.theme-anim *::before,html.theme-anim *::after{
  transition:background-color .28s ease,border-color .28s ease,color .28s ease,fill .28s ease,stroke .28s ease,box-shadow .28s ease!important}
::view-transition-old(root),::view-transition-new(root){animation:none;mix-blend-mode:normal}
::view-transition-new(root){z-index:2}

/* ---------- 登录 / 账号 / 只读 ---------- */
.acct{display:flex;align-items:center;gap:8px;margin:0 14px 12px;padding:6px 6px 6px 12px;border:1px solid var(--line2);border-radius:10px;
  background:var(--panel);font-size:var(--fs-label);color:var(--ink2)}
.acct span{margin-right:auto}
.robar{display:flex;gap:12px;align-items:center;padding:9px 28px;background:var(--warn-bg);color:var(--ink2);font-size:var(--fs-label);
  border-bottom:1px solid var(--line)}
.robar b{color:var(--warn)}
body[data-role="guest"] form:not([action="/actions/theme"]):not([action="/logout"]) button:not([type="button"]){opacity:.55}
body.loginpage{display:flex;align-items:center;justify-content:center;min-height:100vh;padding:24px}
.login{width:min(380px,100%);background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:32px 30px;
  animation:pageIn .36s var(--ease) both}
.login label.f{display:block;font-size:var(--fs-label);color:var(--muted);margin-bottom:6px}
.login input[type=password]{width:100%;height:42px;font-size:16px}
.lerr{background:var(--bad-bg);color:var(--bad);border-radius:9px;padding:9px 12px;font-size:var(--fs-label);margin:0 0 14px;animation:shake .3s ease}
@keyframes shake{25%{transform:translateX(-5px)}75%{transform:translateX(5px)}}
@media (max-width:900px){.robar{padding-left:18px;padding-right:18px}}

/* 导出的静态报告 */
body.static .main{margin-left:0}
body.static .rep-h{max-width:1180px;margin:0 auto;padding:24px 28px 0;width:100%;color:var(--faint);font-size:var(--fs-label)}
body.static h2.sec{max-width:1180px;margin:30px auto 0;font-size:var(--fs-h2);padding-top:18px;border-top:1px solid var(--line)}

@media (max-width:1080px){
  .l3grid{grid-template-columns:1fr}.l3side{position:static}
  .hero,.grid2{grid-template-columns:1fr}
  .steps{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media (max-width:900px){
  .side{transform:translateX(-100%)}
  .side.open{transform:none;box-shadow:20px 0 50px var(--shadow-c)}
  .smask{display:block;position:fixed;inset:0;z-index:25;background:var(--mask);opacity:0;pointer-events:none;transition:opacity .2s ease}
  .smask.show{opacity:1;pointer-events:auto}
  .main{margin-left:0}
  .menu{display:inline-flex!important}
  .topbar,#view,.jobstrip .in,.foot{padding-left:18px;padding-right:18px}
  .dh,.actbar{margin-left:-18px;margin-right:-18px;padding-left:18px;padding-right:18px}
  .search .t,.search kbd{display:none}
  .kstrip{grid-template-columns:repeat(2,minmax(0,1fr))}
  .kstrip > div:nth-child(3){border-left:0}
  .kstrip > div:nth-child(n+3){border-top:1px solid var(--line)}
  .setgrid{grid-template-columns:1fr}
  .subnav{position:static;flex-direction:row;overflow-x:auto}
  .pbar{width:110px;flex-basis:110px}
}
@media (max-width:600px){
  :root{--fs-h1:22px;--fs-hero:46px;--fs-l3:19px}
  .form{grid-template-columns:1fr}
  .mini{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:12px}
  .steps{grid-template-columns:1fr}
  .br{grid-template-columns:90px minmax(0,1fr) 50px}
}
/* ---------- v2.3 动效打磨：统一缓动、按压反馈、跨页过渡、Logo 放大 ---------- */
:root{--ease-out:cubic-bezier(.22,1,.36,1);--ease-io:cubic-bezier(.65,0,.35,1);--spring:cubic-bezier(.34,1.56,.64,1)}
@view-transition{navigation:auto}
::view-transition-group(root){animation-duration:.32s;animation-timing-function:var(--ease-out)}
html:not(.theme-vt)::view-transition-old(root){animation:vtOut .22s var(--ease-out) both}
html:not(.theme-vt)::view-transition-new(root){animation:vtIn .32s var(--ease-out) both}
@keyframes vtOut{to{opacity:0;transform:translateY(-4px)}}
@keyframes vtIn{from{opacity:0;transform:translateY(6px)}}
html.theme-vt::view-transition-old(root),html.theme-vt::view-transition-new(root){animation:none;mix-blend-mode:normal}
html.theme-vt::view-transition-old(root){z-index:1}
html.theme-vt::view-transition-new(root){z-index:2;will-change:clip-path}

/* 侧栏 Logo 放大 */
.logo{gap:13px;padding:22px 18px 18px}
.logo i{width:42px;height:42px;flex:0 0 42px;border-radius:12px;font:800 19px/42px var(--sans);
  box-shadow:0 6px 18px -6px var(--accent);transition:transform .35s var(--spring),box-shadow .35s var(--ease-out)}
.logo:hover i{transform:rotate(-6deg) scale(1.06)}
.logo b{font-size:19px;line-height:1.25;letter-spacing:.2px}
.logo small{font-size:12.5px;margin-top:2px;display:block;white-space:nowrap}
.logo div{min-width:0}

/* 可点击元素：统一过渡 + 悬停/按压反馈 */
.btn,button,.tab,.nav a,.side nav a,.subnav a,.dcard,.go,.back,.chip,.badge,select,input,textarea,
.themesw button,.brandbox,.search,.card,.panel a,td{
  transition-property:background-color,border-color,color,box-shadow,transform,opacity;
  transition-duration:.22s;transition-timing-function:var(--ease-out)}
.btn:hover,button:not(:disabled):hover{transform:translateY(-1px)}
.btn:active,button:not(:disabled):active,.tab:active,.themesw button:active{transform:translateY(0) scale(.96);transition-duration:.08s}
.btn.primary:hover{box-shadow:0 6px 16px -8px var(--accent)}
.dcard:hover,.brandbox:hover,.search:hover{transform:translateY(-1px)}
.dcard:active{transform:scale(.99)}
.nav a:active,.side nav a:active,.subnav a:active{transform:scale(.97)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:8px;transition:outline-offset .15s var(--ease-out)}
.ind.anim{transition:top .42s var(--spring),height .42s var(--ease-out)}
.tind.anim{transition:left .42s var(--spring),width .42s var(--ease-out)}
.switch i,.switch i::after{transition-duration:.3s;transition-timing-function:var(--spring)}
.themesw button svg{transition:transform .5s var(--spring)}
.themesw button[aria-pressed="true"] svg{transform:rotate(-25deg) scale(1.12)}
#view{transition:opacity .2s var(--ease-out),transform .2s var(--ease-out)}
#view > .page{animation:pageIn .45s var(--ease-out) both}
body.leaving #view{opacity:0;transform:translateY(-4px)}
html.theme-anim,html.theme-anim *,html.theme-anim *::before,html.theme-anim *::after{
  transition:background-color .45s var(--ease-io),border-color .45s var(--ease-io),color .45s var(--ease-io),
    fill .45s var(--ease-io),stroke .45s var(--ease-io),box-shadow .45s var(--ease-io)!important}

@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}
  .chart path.draw{stroke-dashoffset:0}
  @view-transition{navigation:none}
}
"""

APP_JS = r"""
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
"""
