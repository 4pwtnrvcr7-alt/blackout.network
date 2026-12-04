/* BLACKOUT.NETWORK critical alert screen, Breaking Red (Matt t472u / t473u / t483u, Dec 4 2026).
   A full-screen "Serving your story in 5 4 3 2 1" moment on a solid red field with a huge black number and ticker tapes.
   mode "wire" (default): the story is preloaded during the count (data fetched, status verified, hero image decoded, the story
   page loaded in a hidden same-origin frame); at 0 the alert crossfades into that frame INSIDE this page, so the alert tone
   keeps playing (no navigation cuts audio).
   mode "map": nothing is loaded; opts.prepare(item) resolves true when the story's pin is known. At 0 the alert fades away
   and opts.onGo(item) flies the map to the pin and opens its card (the page stays; the tone keeps playing).
   API: BNCrit.show(item,{mode,prepare,onStart,onTick,onGo,onClose}) -> controller {close(),go(),getState()}.
   It never plays audio itself: the host page owns the tone. Kill switch: window.BN_CRIT_OFF. */
(function(W){"use strict";
var d=W.document;if(W.BNCrit)return;
var TOTAL=5000,HOLD_MAX=2000,FADE=750,ACTIVE=null,Z=2147483647;
var CSS=[
/* ---------- base: solid red field ---------- */
"#tl_crit{position:fixed;top:0;right:0;bottom:0;left:0;inset:0;z-index:"+Z+";overflow:hidden;color:#fff;background:#c40d12;box-sizing:border-box;",
" font-family:Inter,'SF Pro Display',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;-webkit-font-smoothing:antialiased;color-scheme:only light;forced-color-adjust:none;",
" touch-action:none;user-select:none;-webkit-user-select:none;-webkit-tap-highlight-color:transparent;isolation:isolate;opacity:1;transform:none;filter:none;",
" height:100vh;height:100dvh;width:100%;--bnc-tape:30px}",
"#tl_crit *{box-sizing:border-box;margin:0}",
"#tl_crit .bnc-layer{position:absolute;top:0;right:0;bottom:0;left:0;inset:0;pointer-events:none}",
"#tl_crit .bnc-bg{background:radial-gradient(110% 80% at 50% 36%,#ff2a2a 0%,#d9161a 38%,#8c070b 100%)}",
"#tl_crit .bnc-img{background-size:cover;background-position:center;opacity:0;filter:blur(26px) saturate(1.2);transform:scale(1.25);transition:opacity 1.1s ease;mix-blend-mode:multiply}",
"#tl_crit.bnc-img-on .bnc-img{opacity:.30}",
"#tl_crit .bnc-vig{background:radial-gradient(130% 100% at 50% 50%,rgba(0,0,0,0) 50%,rgba(40,0,0,.5) 100%)}",
"#tl_crit .bnc-grain{opacity:.14;mix-blend-mode:overlay;background-image:url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .55 0'/></filter><rect width='180' height='180' filter='url(%23n)'/></svg>\")}",
"#tl_crit .bnc-flash{background:#fff;opacity:0}",
"#tl_crit .bnc-flash.bnc-on{animation:bnc-fl4 .5s ease-out}",
"@keyframes bnc-fl4{0%{opacity:.34}100%{opacity:0}}",
/* ---------- ticker tapes (top and bottom, under the safe areas) ---------- */
"#tl_crit .bnc-tape{position:absolute;left:0;right:0;background:#0a0405;color:#fff;display:flex;overflow:hidden;white-space:nowrap;z-index:6;font:800 11px/1 Inter,system-ui,sans-serif;letter-spacing:.3em}",
"#tl_crit .bnc-tape span{display:inline-block;animation:bnc-tape 16s linear infinite;will-change:transform}",
"@keyframes bnc-tape{from{transform:translateX(0)}to{transform:translateX(-50%)}}",
"#tl_crit .bnc-tape.t1{top:0;height:calc(env(safe-area-inset-top,0px) + var(--bnc-tape));align-items:flex-end;padding-bottom:calc((var(--bnc-tape) - 11px)/2)}",
"#tl_crit .bnc-tape.t2{bottom:0;height:calc(env(safe-area-inset-bottom,0px) + var(--bnc-tape));align-items:flex-start;padding-top:calc((var(--bnc-tape) - 11px)/2)}",
/* ---------- layout: a grid. rows = top bar / stage (kicker + number) / info. The number is fitted to its cell by script, so it
   scales with the viewport and can never clip or overflow. ---------- */
"#tl_crit .bnc-wrap{position:absolute;top:0;right:0;bottom:0;left:0;inset:0;z-index:5;margin:0 auto;width:100%;max-width:1240px;display:grid;",
" grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr) auto;grid-template-areas:'top' 'stage' 'info';row-gap:clamp(6px,1.6svh,18px);",
" padding:calc(env(safe-area-inset-top,0px) + var(--bnc-tape) + clamp(10px,1.8svh,20px)) calc(env(safe-area-inset-right,0px) + clamp(16px,3.4vw,44px)) calc(env(safe-area-inset-bottom,0px) + var(--bnc-tape) + clamp(10px,1.8svh,20px)) calc(env(safe-area-inset-left,0px) + clamp(16px,3.4vw,44px))}",
"#tl_crit .bnc-top{grid-area:top;display:flex;align-items:center;justify-content:space-between;gap:10px;pointer-events:auto;min-width:0;width:100%;max-width:980px;justify-self:center}",
"#tl_crit .bnc-tl{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0}",
"#tl_crit .bnc-chip{display:inline-flex;align-items:center;gap:8px;height:34px;padding:0 14px;border-radius:999px;background:#0a0405;border:1px solid #0a0405;",
" font:800 11.5px/1 Inter,system-ui,sans-serif;letter-spacing:.2em;text-transform:uppercase;color:#fff;white-space:nowrap}",
"#tl_crit .bnc-dot{width:8px;height:8px;border-radius:50%;background:#fff}",
"#tl_crit .bnc-rank{display:inline-flex;align-items:baseline;gap:2px;height:34px;padding:0 14px;border-radius:999px;background:#0a0405;color:#fff;font:900 15px/34px Inter,system-ui,sans-serif;letter-spacing:-.01em}",
"#tl_crit .bnc-rank small{font:700 11px/34px Inter,system-ui,sans-serif;opacity:.6}",
"#tl_crit .bnc-x{flex:0 0 auto;width:40px;height:40px;border-radius:999px;border:1px solid rgba(255,255,255,.45);background:rgba(10,4,5,.34);color:#fff;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;padding:0;opacity:.85}",
"#tl_crit .bnc-x:hover,#tl_crit .bnc-x:focus-visible{opacity:1;outline:none;border-color:#fff;background:#0a0405}",
"#tl_crit .bnc-x svg{width:16px;height:16px}",
/* stage: kicker above the number */
"#tl_crit .bnc-stage{grid-area:stage;min-height:0;min-width:0;display:flex;flex-direction:column;align-items:center;pointer-events:none}",
"#tl_crit .bnc-kick{flex:0 0 auto;text-align:center;font:800 clamp(13px,min(3.7vw,2.6svh + 4px),22px)/1.25 Inter,system-ui,sans-serif;letter-spacing:.26em;text-transform:uppercase;color:#fff;text-shadow:0 2px 14px rgba(70,0,0,.5);padding-left:.26em}",
"#tl_crit .bnc-num{flex:1 1 auto;min-height:0;width:100%;display:flex;align-items:center;justify-content:center;position:relative;color:#0a0405;font:900 100px/.82 Inter,'SF Pro Display',system-ui,sans-serif;font-variant-numeric:tabular-nums;letter-spacing:0}",
"#tl_crit .bnc-num span{display:block;will-change:transform,opacity;text-align:center;white-space:nowrap}",
"#tl_crit .bnc-num span.bnc-tick{animation:bnc-pulse4 1s cubic-bezier(.3,.7,.2,1)}",
"@keyframes bnc-pulse4{0%{transform:scale(1.07)}100%{transform:scale(1)}}",
"#tl_crit .bnc-num.bnc-hold span{font:800 clamp(26px,9vw,56px)/1 Inter,system-ui,sans-serif;letter-spacing:.2em;text-transform:uppercase;color:#fff;text-shadow:0 0 30px rgba(70,0,0,.5);animation:bnc-blink .7s ease-in-out infinite alternate;padding-left:.2em}",
"@keyframes bnc-blink{from{opacity:.3}to{opacity:1}}",
/* info block */
"#tl_crit .bnc-info{grid-area:info;position:relative;pointer-events:auto;min-width:0;max-width:980px;width:100%;justify-self:center}",
"#tl_crit .bnc-hl{font:800 clamp(21px,6vw,40px)/1.14 Inter,system-ui,sans-serif;letter-spacing:-.018em;text-wrap:balance;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:5;line-clamp:5;overflow:hidden;padding-bottom:.14em;margin-bottom:-.14em}",
"#tl_crit.bnc-long .bnc-hl{font-size:clamp(18px,5.1vw,32px);line-height:1.18}",
"#tl_crit .bnc-loc{display:flex;align-items:center;gap:8px;margin-top:10px;font:600 clamp(13px,3.6vw,18px)/1.3 Inter,system-ui,sans-serif;color:rgba(255,255,255,.92)}",
"#tl_crit .bnc-loc svg{flex:0 0 auto;width:15px;height:15px;color:#fff}",
"#tl_crit .bnc-loc span{min-width:0;overflow-wrap:anywhere}",
"#tl_crit .bnc-stat{margin-top:12px;display:flex;align-items:center;gap:9px;font:700 11.5px/1.2 Inter,system-ui,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:rgba(255,255,255,.88)}",
"#tl_crit .bnc-stat i{flex:0 0 auto;width:7px;height:7px;border-radius:50%;background:#fff;opacity:.5;animation:bnc-blink .9s ease-in-out infinite alternate}",
"#tl_crit.bnc-ready .bnc-stat i{opacity:1;animation:none;box-shadow:0 0 10px rgba(255,255,255,.85)}",
"#tl_crit .bnc-bar{margin-top:12px;height:4px;border-radius:99px;background:rgba(10,4,5,.34);overflow:hidden}",
"#tl_crit .bnc-bar i{display:block;height:100%;width:100%;transform-origin:0 50%;transform:scaleX(0);background:#fff;border-radius:99px}",
"#tl_crit .bnc-row{margin-top:14px;display:flex;align-items:center;justify-content:flex-end;gap:12px}",
"#tl_crit .bnc-skip{height:44px;padding:0 22px;border-radius:999px;border:1px solid #fff;background:rgba(10,4,5,.28);color:#fff;font:800 13px/1 Inter,system-ui,sans-serif;letter-spacing:.06em;cursor:pointer;display:inline-flex;align-items:center;gap:8px;white-space:nowrap}",
"#tl_crit .bnc-skip:hover,#tl_crit .bnc-skip:focus-visible{background:#fff;color:#0a0405;outline:none}",
/* ---------- transitions + story sheet ---------- */
"#tl_crit{transition:opacity "+FADE+"ms cubic-bezier(.4,0,.2,1),transform "+FADE+"ms cubic-bezier(.4,0,.2,1)}",
"#tl_crit.bnc-out{opacity:0;transform:scale(1.06);pointer-events:none}",
"#tl_crit.bnc-out .bnc-wrap{pointer-events:none}",
"#bnc_sheet{position:fixed;top:0;right:0;bottom:0;left:0;inset:0;z-index:"+(Z-1)+";background:#0a0a0b;opacity:0;transform:scale(.985);transition:opacity "+FADE+"ms cubic-bezier(.4,0,.2,1),transform "+FADE+"ms cubic-bezier(.4,0,.2,1);height:100vh;height:100dvh}",
"#bnc_sheet.bnc-pre{pointer-events:none;visibility:visible}",
"#bnc_sheet.bnc-show{opacity:1;transform:none}",
"#bnc_sheet iframe{position:absolute;top:0;left:0;width:100%;height:100%;border:0;background:#0a0a0b;display:block}",
"#bnc_sheet .bnc-back{position:absolute;left:50%;transform:translateX(-50%);bottom:calc(env(safe-area-inset-bottom,0px) + 16px);height:46px;padding:0 22px;border-radius:999px;border:1px solid rgba(255,255,255,.3);background:rgba(10,10,11,.82);color:#fff;font:800 13px/1 Inter,system-ui,sans-serif;letter-spacing:.06em;cursor:pointer;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);display:inline-flex;align-items:center;gap:8px;opacity:0;pointer-events:none;transition:opacity .4s ease .5s}",
"#bnc_sheet.bnc-show .bnc-back{opacity:1;pointer-events:auto}",
"#bnc_sheet .bnc-back:hover,#bnc_sheet .bnc-back:focus-visible{background:#fff;color:#0a0a0b;outline:none}",
/* ---------- every screen: larger text on wide screens ---------- */
"@media (min-width:700px){#tl_crit .bnc-hl{font-size:clamp(28px,3.2vw,50px);-webkit-line-clamp:4;line-clamp:4}#tl_crit.bnc-long .bnc-hl{font-size:clamp(24px,2.7vw,40px)}",
" #tl_crit .bnc-loc{font-size:clamp(15px,1.5vw,21px)}#tl_crit .bnc-chip,#tl_crit .bnc-rank{height:38px}#tl_crit .bnc-rank{line-height:38px;font-size:17px}#tl_crit .bnc-rank small{line-height:38px}",
" #tl_crit .bnc-stat{font-size:12.5px}#tl_crit .bnc-skip{height:48px;font-size:14px;padding:0 26px}#tl_crit .bnc-x{width:44px;height:44px}}",
/* ---------- short and wide (phones in landscape): two columns. number left, everything else right ---------- */
"@media (orientation:landscape) and (max-height:560px){",
" #tl_crit{--bnc-tape:24px}",
" #tl_crit .bnc-tape{font-size:10px}",
" #tl_crit .bnc-tape.t1{padding-bottom:calc((var(--bnc-tape) - 10px)/2)}#tl_crit .bnc-tape.t2{padding-top:calc((var(--bnc-tape) - 10px)/2)}",
" #tl_crit .bnc-wrap{max-width:none;grid-template-columns:minmax(0,1.08fr) minmax(0,1fr);grid-template-rows:auto minmax(0,1fr);grid-template-areas:'stage top' 'stage info';column-gap:clamp(16px,3vw,40px);row-gap:8px;",
"  padding:calc(env(safe-area-inset-top,0px) + var(--bnc-tape) + 10px) calc(env(safe-area-inset-right,0px) + 20px) calc(env(safe-area-inset-bottom,0px) + var(--bnc-tape) + 10px) calc(env(safe-area-inset-left,0px) + 20px)}",
" #tl_crit .bnc-info{align-self:end;max-width:none}#tl_crit .bnc-top{max-width:none}",
" #tl_crit .bnc-hl,#tl_crit.bnc-long .bnc-hl{font-size:clamp(17px,4.4svh + 2px,30px);line-height:1.16;-webkit-line-clamp:4;line-clamp:4}",
" #tl_crit .bnc-chip,#tl_crit .bnc-rank{height:30px}#tl_crit .bnc-rank{line-height:30px;font-size:14px}#tl_crit .bnc-rank small{line-height:30px}",
" #tl_crit .bnc-chip{font-size:10.5px;padding:0 12px}",
" #tl_crit .bnc-x{width:36px;height:36px}",
" #tl_crit .bnc-kick{font-size:clamp(11px,3.2svh,17px)}",
" #tl_crit .bnc-loc{margin-top:6px;font-size:clamp(12px,3.4svh,16px)}",
" #tl_crit .bnc-stat{margin-top:8px;font-size:10.5px}#tl_crit .bnc-bar{margin-top:8px}#tl_crit .bnc-row{margin-top:8px}",
" #tl_crit .bnc-skip{height:38px;font-size:12.5px;padding:0 18px}",
" #tl_crit .bnc-num.bnc-hold span{font-size:clamp(22px,8svh,44px)}",
"}",
"@media (orientation:landscape) and (max-height:380px){#tl_crit .bnc-stat{display:none}#tl_crit .bnc-kick{letter-spacing:.2em}}",
/* very narrow phones */
"@media (max-width:340px){#tl_crit .bnc-chip{padding:0 10px;letter-spacing:.14em;font-size:10.5px}#tl_crit .bnc-rank{padding:0 10px}}",
/* ---------- reduced motion: no pulse, no flash, no tape scroll; plain crossfade ---------- */
"@media (prefers-reduced-motion:reduce){",
" #tl_crit *,#tl_crit .bnc-num span{animation:none !important}",
" #tl_crit,#tl_crit.bnc-out,#bnc_sheet,#bnc_sheet.bnc-show{transform:none !important;transition-duration:.2s !important}",
" #tl_crit .bnc-tape span{transform:none !important}",
"}"
].join("\n");
var SVG_X='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';
var SVG_PIN='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="10" r="2.6"/></svg>';
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
function reduced(){try{return W.matchMedia&&W.matchMedia("(prefers-reduced-motion: reduce)").matches}catch(e){return false}}
function injectCss(){if(d.getElementById("bnc_css"))return;var s=d.createElement("style");s.id="bnc_css";s.textContent=CSS;(d.head||d.documentElement).appendChild(s)}
function storyUrl(id){return"/wire/"+encodeURIComponent(id)}
function tapeText(){var t="CRITICAL ALERT \u00A0\u00A0\u2022\u00A0\u00A0 BLACKOUT.NETWORK \u00A0\u00A0\u2022\u00A0\u00A0 ",o="";for(var i=0;i<8;i++)o+=t;return o}

function show(it,opts){
  opts=opts||{};
  if(W.BN_CRIT_OFF)return null;
  if(ACTIVE)return ACTIVE;
  injectCss();
  var MAP=opts.mode==="map";
  var id=it&&it.id!=null?String(it.id):"";
  var head=String((it&&it.h)||"Critical alert").replace(/\s+/g," ").trim();
  var loc=String((it&&it.loc)||"").trim();
  var rk=it&&it.r!=null&&isFinite(Number(it.r))?Math.round(Number(it.r)):null;
  var RM=reduced();
  var S={mode:MAP?"map":"wire",id:id,t0:0,n:6,ready:false,htmlOk:null,frameLoaded:false,imgDone:false,closed:false,going:false,hold:0,raf:0,holdT:0,timers:[],sheet:null,frame:null,pushed:false,state:"counting"};
  var el=d.createElement("div");
  el.id="tl_crit";el.className="bnc-v4"+(MAP?" bnc-map":"")+(head.length>78?" bnc-long":"");
  el.setAttribute("role","alertdialog");el.setAttribute("aria-modal","true");el.setAttribute("aria-live","assertive");
  el.setAttribute("aria-label","Critical alert. "+(MAP?"Locating your story in 5 seconds.":"Serving your story in 5 seconds."));
  el.innerHTML=
   '<div class="bnc-layer bnc-bg"></div><div class="bnc-layer bnc-img"></div>'+
   '<div class="bnc-layer bnc-vig"></div><div class="bnc-layer bnc-grain"></div>'+
   '<div class="bnc-layer bnc-flash"></div>'+
   '<div class="bnc-tape t1" aria-hidden="true"><span>'+esc(tapeText())+'</span></div><div class="bnc-tape t2" aria-hidden="true"><span>'+esc(tapeText())+'</span></div>'+
   '<div class="bnc-wrap">'+
    '<div class="bnc-top"><div class="bnc-tl"><span class="bnc-chip"><i class="bnc-dot"></i>Critical alert</span>'+(rk!=null?'<span class="bnc-rank">'+rk+'<small>/10</small></span>':'')+'</div>'+
    '<button type="button" class="bnc-x" aria-label="Dismiss alert">'+SVG_X+'</button></div>'+
    '<div class="bnc-stage"><p class="bnc-kick">'+(MAP?'Locating your story in':'Serving your story in')+'</p><div class="bnc-num" aria-hidden="true"><span>5</span></div></div>'+
    '<div class="bnc-info"><h2 class="bnc-hl">'+esc(head)+'</h2>'+(loc?'<p class="bnc-loc">'+SVG_PIN+'<span>'+esc(loc)+'</span></p>':'')+
    '<p class="bnc-stat"><i></i><span class="bnc-st">'+(MAP?'Locating the pin':'Preparing your story')+'</span></p>'+
    '<div class="bnc-bar"><i></i></div>'+
    '<div class="bnc-row"><button type="button" class="bnc-skip">'+(MAP?'Show on map':'Open now')+' <span aria-hidden="true">&rarr;</span></button></div></div>'+
   '</div>';
  (d.body||d.documentElement).appendChild(el);
  S.el=el;
  var $=function(s){return el.querySelector(s)};
  var numBox=$(".bnc-num"),numSpan=$(".bnc-num span"),flash=$(".bnc-flash"),bar=$(".bnc-bar i"),st=$(".bnc-st");
  var prevOverflow=d.documentElement.style.overflow;d.documentElement.style.overflow="hidden";

  function later(fn,ms){var t=setTimeout(fn,ms);S.timers.push(t);return t}
  function say(t){if(st)st.textContent=t}
  function retrig(node,cls){if(!node)return;node.classList.remove(cls);void node.offsetWidth;node.classList.add(cls)}

  /* ---- fit the number to its cell: it scales with the viewport and never clips or overflows ---- */
  function fit(){
    if(S.closed||numBox.classList.contains("bnc-hold"))return;
    var w=numBox.clientWidth,h=numBox.clientHeight;if(!w||!h)return;
    var fs=Math.floor(Math.min(w*0.92/0.62,h*0.92/0.82));
    fs=Math.max(40,Math.min(fs,1400));
    numBox.style.fontSize=fs+"px";
    var sw=numSpan.offsetWidth,sh=numSpan.offsetHeight,k=1;
    if(sw>w*0.96)k=Math.min(k,w*0.96/sw);
    if(sh>h*0.98)k=Math.min(k,h*0.98/sh);
    if(k<1)numBox.style.fontSize=Math.max(36,Math.floor(fs*k))+"px";
  }
  var fitT=0;function refit(){clearTimeout(fitT);fitT=setTimeout(fit,40)}
  W.addEventListener("resize",refit);W.addEventListener("orientationchange",refit);
  try{if(d.fonts&&d.fonts.ready)d.fonts.ready.then(fit)}catch(e){}
  fit();

  /* ---- preload ---- */
  function checkReady(){
    if(S.ready)return;
    if(S.htmlOk&&S.imgDone&&S.frameLoaded){S.ready=true;el.classList.add("bnc-ready");say(MAP?"Pin located":"Story ready");if(S.state==="holding")finish()}
  }
  function warm(html){
    try{
      var m=html.match(/property="og:image" content="([^"]+)"/i)||html.match(/content="([^"]+)" property="og:image"/i);
      var img=m&&m[1];
      if(img){
        try{var u=new URL(img,W.location.href);if(u.origin===W.location.origin)img=u.pathname+u.search;else if(!/^https:/.test(u.protocol))img=""}catch(e){img=""}
      }
      if(img){
        var im=new Image();im.decoding="async";
        im.onload=function(){var done=function(){var bg=$(".bnc-img");if(bg)bg.style.backgroundImage="url('"+img+"')";el.classList.add("bnc-img-on");S.imgDone=true;checkReady()};
          if(im.decode)im.decode().then(done,done);else done()};
        im.onerror=function(){S.imgDone=true;checkReady()};
        im.src=img;
      }else S.imgDone=true;
      /* same-origin css/js of the story page: pull them into the HTTP cache now */
      var re=/(?:href|src)="(\/[^"#]+\.(?:css|js)[^"]*)"/g,mm,n=0;
      while((mm=re.exec(html))&&n<8){n++;try{fetch(mm[1],{credentials:"same-origin"}).catch(function(){})}catch(e){}}
    }catch(e){S.imgDone=true}
  }
  function startFrame(){
    if(S.frame)return;
    var sh=d.createElement("div");sh.id="bnc_sheet";sh.className="bnc-pre";
    var fr=d.createElement("iframe");fr.title="Story";fr.setAttribute("aria-hidden","true");fr.setAttribute("tabindex","-1");fr.setAttribute("referrerpolicy","same-origin");
    fr.addEventListener("load",function(){S.frameLoaded=true;checkReady()});
    fr.src=storyUrl(id);
    sh.appendChild(fr);
    var back=d.createElement("button");back.type="button";back.className="bnc-back";back.innerHTML='<span aria-hidden="true">&larr;</span> Back to the Wire';
    back.addEventListener("click",function(){closeSheet(true)});
    sh.appendChild(back);
    (d.body||d.documentElement).insertBefore(sh,el);
    S.sheet=sh;S.frame=fr;
  }
  function preloadMap(){
    /* the host resolves the story's pin (true) or says there is none (false); nothing else to load */
    var done=function(ok){if(S.closed)return;S.htmlOk=!!ok;S.imgDone=true;S.frameLoaded=true;
      if(ok){say("Pin located");checkReady()}else say("Opening the map");
      if(S.pending){S.pending=false;finish()}};
    try{
      var r=opts.prepare?opts.prepare(it):true;
      if(r&&typeof r.then==="function")r.then(done,function(){done(false)});else done(r!==false);
    }catch(e){done(false)}
  }
  function preload(){
    if(MAP){preloadMap();return}
    if(!id){S.htmlOk=false;S.imgDone=true;return}
    var ctl=typeof AbortController!=="undefined"?new AbortController():null,to=ctl?setTimeout(function(){try{ctl.abort()}catch(e){}},9000):0;
    S.timers.push(to);
    fetch(storyUrl(id),{credentials:"same-origin",signal:ctl?ctl.signal:undefined}).then(function(r){
      if(!r.ok){S.htmlStatus=r.status;throw new Error("status "+r.status)}
      return r.text();
    }).then(function(html){
      S.htmlOk=true;say("Story found");warm(html);startFrame();
      if(S.pending){S.pending=false;finish()}
      later(function(){if(!S.ready&&!S.closed)say("Loading story")},900);
    }).catch(function(){S.htmlOk=false;S.imgDone=true;say("Opening story");if(S.pending){S.pending=false;finish()}});
  }

  /* ---- countdown clock ---- */
  function setNum(n){
    if(n===S.n)return;S.n=n;
    numSpan.textContent=String(n);
    el.setAttribute("data-n",n);
    if(!RM){numSpan.classList.remove("bnc-tick");void numSpan.offsetWidth;numSpan.classList.add("bnc-tick");retrig(flash,"bnc-on")}
    if(opts.onTick)try{opts.onTick(n)}catch(e){}
  }
  function frame(now){
    if(S.closed||S.going)return;
    if(!S.t0)S.t0=now;
    var el_=now-S.t0,left=Math.max(0,TOTAL-el_),n=Math.max(1,Math.ceil(left/1000));
    if(S.state==="counting"){
      setNum(n);
      var p=Math.min(1,el_/TOTAL);
      if(bar)bar.style.transform="scaleX("+p+")";
      if(el_>=TOTAL){onZero();return}
    }
    S.raf=W.requestAnimationFrame(frame);
  }
  function onZero(){
    if(S.ready||S.htmlOk===false){finish();return}
    S.state="holding";numBox.classList.add("bnc-hold");numSpan.textContent="Loading";numSpan.classList.remove("bnc-tick");
    say(MAP?"Locating the pin":"Loading story");
    S.holdT=later(function(){if(S.state==="holding")finish()},HOLD_MAX);
  }
  function finish(){
    if(S.going||S.closed)return;
    /* "Open now" before the story page (or the pin) has even answered: wait for it (max 2.5 s) instead of going blind */
    if(S.htmlOk===null&&!S.sheet&&!S.waitedOnce){
      S.waitedOnce=true;S.pending=true;say(MAP?"Locating the pin":"Opening story");
      later(function(){S.pending=false;finish()},2500);return}
    S.going=true;S.state="going";
    if(S.raf)W.cancelAnimationFrame(S.raf);
    clearTimeout(S.holdT);
    if(bar)bar.style.transform="scaleX(1)";
    if(MAP){
      /* stay on the map: fade the alert away while the host flies the camera to the pin and opens its card */
      el.classList.add("bnc-out");
      if(S.htmlOk!==false&&opts.onGo)try{opts.onGo(it)}catch(e){}
      later(function(){cleanOverlay();ACTIVE=null;S.closed=true;S.state="closed";if(opts.onClose)try{opts.onClose(S.htmlOk===false?"nopin":"go")}catch(e){}},FADE+80);
      return}
    if(opts.onGo)try{opts.onGo(it)}catch(e){}
    if(S.htmlOk===false||!S.sheet){
      /* the story does not exist (404 and friends): never navigate to an error page, fade back to the Wire.
         a network error or 5xx: plain navigation is the safe fallback */
      var st_=S.htmlStatus||0;
      el.classList.add("bnc-out");
      if(!id||(st_>=400&&st_<500)){later(function(){close("nostory")},FADE);return}
      later(function(){try{W.location.assign(storyUrl(id))}catch(e){}},RM?120:300);return}
    /* in-page crossfade: the story frame is already loaded behind us, so audio keeps playing */
    try{S.frame.removeAttribute("aria-hidden");S.frame.removeAttribute("tabindex")}catch(e){}
    S.sheet.classList.remove("bnc-pre");
    void S.sheet.offsetWidth;
    S.sheet.classList.add("bnc-show");
    el.classList.add("bnc-out");
    try{W.history.pushState({bnCrit:id},"",storyUrl(id));S.pushed=true}catch(e){}
    later(function(){cleanOverlay();ACTIVE=null;if(opts.onClose)try{opts.onClose("go")}catch(e){}},FADE+80);
    /* the story sheet stays; the Back pill and the browser Back button close it */
    W.addEventListener("popstate",onPop);
    S.sheetOpen=true;
  }
  function onPop(){if(S.sheetOpen)closeSheet(false)}
  function closeSheet(viaButton){
    if(!S.sheetOpen)return;
    S.sheetOpen=false;W.removeEventListener("popstate",onPop);
    if(S.sheet&&S.sheet.parentNode)S.sheet.parentNode.removeChild(S.sheet);
    S.sheet=null;
    if(viaButton&&S.pushed){try{W.history.back()}catch(e){}}
    S.pushed=false;
  }
  function cleanOverlay(){
    S.timers.forEach(clearTimeout);S.timers=[];clearTimeout(fitT);
    W.removeEventListener("resize",refit);W.removeEventListener("orientationchange",refit);
    if(S.raf)W.cancelAnimationFrame(S.raf);
    d.removeEventListener("keydown",onKey,true);
    d.documentElement.style.overflow=prevOverflow;
    if(el.parentNode)el.parentNode.removeChild(el);
  }
  function close(reason){
    if(S.closed)return;
    S.closed=true;S.state="closed";
    cleanOverlay();
    if(S.sheet&&!S.sheetOpen&&S.sheet.parentNode)S.sheet.parentNode.removeChild(S.sheet);
    ACTIVE=null;
    if(opts.onClose)try{opts.onClose(reason||"dismiss")}catch(e){}
  }
  function onKey(e){if(e.key==="Escape"){e.preventDefault();close("esc")}}
  $(".bnc-x").addEventListener("click",function(e){e.stopPropagation();close("dismiss")});
  $(".bnc-skip").addEventListener("click",function(e){e.stopPropagation();if(S.state==="counting"){S.state="holding";S.holdT=0}finish()});
  d.addEventListener("keydown",onKey,true);
  /* a tap on the alert itself does nothing: it must not exit by accident */
  el.addEventListener("click",function(e){e.stopPropagation()});

  S.close=close;S.go=function(){finish()};
  S.getState=function(){return{state:S.state,n:S.n,ready:S.ready,htmlOk:S.htmlOk,frameLoaded:S.frameLoaded,imgDone:S.imgDone,sheetOpen:!!S.sheetOpen,mode:S.mode}};
  ACTIVE=S;
  setNum(5);
  preload();
  if(opts.onStart)try{opts.onStart(it)}catch(e){}
  S.raf=W.requestAnimationFrame(frame);
  /* safety: never leave the alert up past countdown + hold + transition */
  later(function(){if(!S.closed&&!S.going)finish()},TOTAL+HOLD_MAX+500);
  return S;
}
W.BNCrit={show:show,active:function(){return ACTIVE},version:3};
})(window);
