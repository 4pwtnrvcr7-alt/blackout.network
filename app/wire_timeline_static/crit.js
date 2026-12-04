/* BLACKOUT.NETWORK critical alert screen, v2 (Matt t472u / t473u, Dec 3 2026).
   A full-screen "Serving your story in 5 4 3 2 1" moment. While it counts, the story is preloaded (data fetched, status
   verified, hero image decoded, the story page loaded in a hidden same-origin frame). At 0 the alert crossfades into
   that already-loaded story INSIDE THIS PAGE, so the alert tone keeps playing (no navigation cuts audio).
   API: BNCrit.show(item,{v:1-4,demo:bool,onGo,onClose,onTick}) -> controller {close(),go(),state}. Never plays audio itself;
   app.js owns the tone (clean hook: onStart / onTick / onGo). Kill switch: window.BN_CRIT_OFF. */
(function(W){"use strict";
var d=W.document;if(W.BNCrit)return;
var TOTAL=5000,HOLD_MAX=2000,FADE=750,ACTIVE=null,Z=2147483647,DEFAULT_V=1;
var CSS=[
/* ---------- base ---------- */
"#tl_crit{position:fixed;top:0;right:0;bottom:0;left:0;inset:0;z-index:"+Z+";overflow:hidden;color:#fff;background:#0a0405;box-sizing:border-box;",
" font-family:Inter,'SF Pro Display',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;-webkit-font-smoothing:antialiased;color-scheme:only light;forced-color-adjust:none;",
" touch-action:none;user-select:none;-webkit-user-select:none;-webkit-tap-highlight-color:transparent;isolation:isolate;opacity:1;transform:none;filter:none;",
" height:100vh;height:100dvh;width:100%;--bnc-a:255,40,40}",
"#tl_crit *{box-sizing:border-box;margin:0}",
"#tl_crit .bnc-layer{position:absolute;top:0;right:0;bottom:0;left:0;inset:0;pointer-events:none}",
"#tl_crit .bnc-bg{background:radial-gradient(120% 80% at 50% 38%,#5a0709 0%,#2a0305 42%,#0a0405 100%)}",
"#tl_crit .bnc-img{background-size:cover;background-position:center;opacity:0;filter:blur(26px) saturate(1.2);transform:scale(1.25);transition:opacity 1.1s ease}",
"#tl_crit.bnc-img-on .bnc-img{opacity:.34}",
"#tl_crit .bnc-grain{opacity:.16;mix-blend-mode:overlay;background-image:url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .9 0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>\")}",
"#tl_crit .bnc-vig{background:radial-gradient(130% 100% at 50% 50%,rgba(0,0,0,0) 45%,rgba(0,0,0,.62) 100%)}",
"#tl_crit .bnc-fx,#tl_crit .bnc-fx2{overflow:hidden}",
/* content frame */
"#tl_crit .bnc-wrap{position:absolute;top:0;right:0;bottom:0;left:0;inset:0;display:flex;flex-direction:column;justify-content:space-between;",
" padding:calc(env(safe-area-inset-top,0px) + 18px) calc(env(safe-area-inset-right,0px) + 20px) calc(env(safe-area-inset-bottom,0px) + 18px) calc(env(safe-area-inset-left,0px) + 20px);",
" max-width:760px;margin:0 auto;width:100%;z-index:5}",
"#tl_crit .bnc-top{display:flex;align-items:center;justify-content:space-between;gap:10px;pointer-events:auto}",
"#tl_crit .bnc-tl{display:flex;align-items:center;gap:8px;flex-wrap:wrap}",
"#tl_crit .bnc-chip{display:inline-flex;align-items:center;gap:8px;height:34px;padding:0 14px;border-radius:999px;background:rgba(255,40,40,.16);border:1px solid rgba(255,90,90,.55);",
" font:800 11.5px/1 Inter,system-ui,sans-serif;letter-spacing:.2em;text-transform:uppercase;color:#fff;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}",
"#tl_crit .bnc-dot{width:8px;height:8px;border-radius:50%;background:#ff3b3b;box-shadow:0 0 0 0 rgba(255,59,59,.7);animation:bnc-dot 1s ease-out infinite}",
"@keyframes bnc-dot{0%{box-shadow:0 0 0 0 rgba(255,59,59,.7)}100%{box-shadow:0 0 0 10px rgba(255,59,59,0)}}",
"#tl_crit .bnc-rank{display:inline-flex;align-items:baseline;gap:2px;height:34px;padding:0 14px;border-radius:999px;background:#fff;color:#16060a;font:900 15px/34px Inter,system-ui,sans-serif;letter-spacing:-.01em}",
"#tl_crit .bnc-rank small{font:700 11px/34px Inter,system-ui,sans-serif;opacity:.55}",
"#tl_crit .bnc-x{width:40px;height:40px;border-radius:999px;border:1px solid rgba(255,255,255,.22);background:rgba(0,0,0,.28);color:#fff;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;padding:0;opacity:.7;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}",
"#tl_crit .bnc-x:hover,#tl_crit .bnc-x:focus-visible{opacity:1;outline:none;border-color:#fff}",
"#tl_crit .bnc-x svg{width:16px;height:16px}",
"#tl_crit .bnc-kick{text-align:center;font:800 clamp(13px,3.7vw,20px)/1.25 Inter,system-ui,sans-serif;letter-spacing:.26em;text-transform:uppercase;color:#fff;text-shadow:0 2px 18px rgba(0,0,0,.6);margin-top:clamp(14px,3.2svh,34px)}",
"#tl_crit .bnc-kick b{display:block;font-weight:600;letter-spacing:.2em;font-size:.62em;opacity:.7;margin-top:8px}",
"#tl_crit .bnc-mid{flex:1 1 auto;min-height:0}",
/* giant number */
"#tl_crit .bnc-num{position:absolute;top:0;right:0;bottom:0;left:0;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none;z-index:2;",
" font:900 min(150vw,80vh,1100px)/1 Inter,'SF Pro Display',system-ui,sans-serif;letter-spacing:-.05em;font-variant-numeric:tabular-nums;transform:translateY(-3%)}",
"@supports(height:1svh){#tl_crit .bnc-num{font-size:min(150vw,80svh,1100px)}}",
"#tl_crit .bnc-num span{display:block;will-change:transform,opacity;text-align:center}",
"#tl_crit .bnc-num.bnc-hold span{font:800 clamp(26px,9vw,56px)/1 Inter,system-ui,sans-serif;letter-spacing:.2em;text-transform:uppercase;color:#fff !important;-webkit-text-fill-color:#fff !important;-webkit-text-stroke:0 !important;background:none !important;text-shadow:0 0 30px rgba(0,0,0,.6);animation:bnc-blink .7s ease-in-out infinite alternate}",
"#tl_crit .bnc-num.bnc-hold{filter:none !important;color:#fff !important}",
"#tl_crit .bnc-flash{background:rgb(var(--bnc-a));opacity:0}",
/* bottom block */
"#tl_crit .bnc-bot{position:relative;pointer-events:auto;padding-top:56px;margin-top:-56px}",
"#tl_crit .bnc-bot:before{content:'';position:absolute;top:0;right:-30px;bottom:-40px;left:-30px;z-index:-1;background:linear-gradient(180deg,rgba(6,2,3,0) 0%,rgba(6,2,3,.78) 38%,rgba(6,2,3,.92) 100%)}",
"#tl_crit .bnc-hl{font:800 clamp(21px,6vw,40px)/1.14 Inter,system-ui,sans-serif;letter-spacing:-.018em;text-wrap:balance;overflow-wrap:anywhere;text-shadow:0 2px 24px rgba(0,0,0,.7)}",
"#tl_crit.bnc-long .bnc-hl{font-size:clamp(18px,5.1vw,32px);line-height:1.18}",
"#tl_crit .bnc-loc{display:flex;align-items:center;gap:8px;margin-top:12px;font:600 clamp(13px,3.6vw,17px)/1.3 Inter,system-ui,sans-serif;color:rgba(255,255,255,.82)}",
"#tl_crit .bnc-loc svg{flex:0 0 auto;width:15px;height:15px;color:#ff5a5a}",
"#tl_crit .bnc-stat{margin-top:14px;display:flex;align-items:center;gap:9px;font:700 11.5px/1.2 Inter,system-ui,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:rgba(255,255,255,.74)}",
"#tl_crit .bnc-stat i{width:7px;height:7px;border-radius:50%;background:#fff;opacity:.5;animation:bnc-blink .9s ease-in-out infinite alternate}",
"#tl_crit.bnc-ready .bnc-stat i{background:#fff;opacity:1;animation:none;box-shadow:0 0 10px rgba(255,255,255,.85)}",
"@keyframes bnc-blink{from{opacity:.25}to{opacity:.9}}",
"#tl_crit .bnc-bar{margin-top:14px;height:4px;border-radius:99px;background:rgba(255,255,255,.16);overflow:hidden}",
"#tl_crit .bnc-bar i{display:block;height:100%;width:100%;transform-origin:0 50%;transform:scaleX(0);background:linear-gradient(90deg,#ff4d4d,#fff);border-radius:99px}",
"#tl_crit .bnc-row{margin-top:16px;display:flex;align-items:center;justify-content:space-between;gap:12px}",
"#tl_crit .bnc-warn{font:600 12px/1.3 Inter,system-ui,sans-serif;color:rgba(255,255,255,.66);max-width:56%}",
"#tl_crit .bnc-skip{height:44px;padding:0 20px;border-radius:999px;border:1px solid rgba(255,255,255,.4);background:rgba(255,255,255,.1);color:#fff;font:800 13px/1 Inter,system-ui,sans-serif;letter-spacing:.06em;cursor:pointer;display:inline-flex;align-items:center;gap:8px;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);white-space:nowrap}",
"#tl_crit .bnc-skip:hover,#tl_crit .bnc-skip:focus-visible{background:#fff;color:#16060a;outline:none}",
"#tl_crit .bnc-mark{margin-top:16px;text-align:center;font:800 10.5px/1 Inter,system-ui,sans-serif;letter-spacing:.34em;color:rgba(255,255,255,.55)}",
"#tl_crit .bnc-ringsvg{display:none}",
/* ---------- v1 EMBER: deep red-black, breathing glow, light sweep, outlined ghost number ---------- */
"#tl_crit.bnc-v1 .bnc-num{filter:drop-shadow(0 0 34px rgba(255,40,40,.55))}",
"#tl_crit.bnc-v1 .bnc-num span{padding:0 .07em;color:transparent;-webkit-text-fill-color:transparent;-webkit-text-stroke:2px rgba(255,130,120,.7);background:linear-gradient(180deg,rgba(255,86,76,.6) 0%,rgba(255,40,40,.1) 85%);-webkit-background-clip:text;background-clip:text}",
"#tl_crit.bnc-v1 .bnc-glow{background:radial-gradient(60% 46% at 50% 44%,rgba(255,50,40,.55),rgba(255,50,40,0) 70%);animation:bnc-breathe 2.4s ease-in-out infinite}",
"@keyframes bnc-breathe{0%,100%{opacity:.55;transform:scale(.96)}50%{opacity:1;transform:scale(1.06)}}",
"#tl_crit.bnc-v1 .bnc-sweep{background:linear-gradient(105deg,rgba(255,255,255,0) 35%,rgba(255,190,180,.20) 50%,rgba(255,255,255,0) 65%);transform:translateX(-120%);animation:bnc-sweep 2.6s ease-in-out infinite}",
"@keyframes bnc-sweep{0%{transform:translateX(-120%)}70%,100%{transform:translateX(120%)}}",
"#tl_crit.bnc-v1 .bnc-num span.bnc-tick{animation:bnc-tick1 .9s cubic-bezier(.2,.8,.2,1)}",
"@keyframes bnc-tick1{0%{transform:scale(1.14);opacity:.35}100%{transform:scale(1);opacity:1}}",
"#tl_crit.bnc-v1 .bnc-flash.bnc-on{animation:bnc-fl1 .9s ease-out}",
"@keyframes bnc-fl1{0%{opacity:.30}100%{opacity:0}}",
/* ---------- v2 STROBE: near-black, solid white number slams in, red flash on every count ---------- */
"#tl_crit.bnc-v2 .bnc-bg{background:radial-gradient(90% 70% at 50% 45%,#37060a 0%,#120305 55%,#050203 100%)}",
"#tl_crit.bnc-v2 .bnc-num{color:#fff;text-shadow:0 0 70px rgba(255,30,30,.75),0 0 8px rgba(255,255,255,.4)}",
"#tl_crit.bnc-v2 .bnc-beam{background:conic-gradient(from 0deg at 50% 46%,rgba(255,40,40,0) 0deg,rgba(255,40,40,.30) 18deg,rgba(255,40,40,0) 44deg,rgba(255,40,40,0) 180deg,rgba(255,40,40,.22) 198deg,rgba(255,40,40,0) 224deg);animation:bnc-spin 7s linear infinite;transform-origin:50% 46%}",
"@keyframes bnc-spin{to{transform:rotate(360deg)}}",
"#tl_crit.bnc-v2 .bnc-flash.bnc-on{animation:bnc-fl2 .55s cubic-bezier(.2,.7,.2,1)}",
"@keyframes bnc-fl2{0%{opacity:.62}100%{opacity:0}}",
"#tl_crit.bnc-v2 .bnc-num span.bnc-tick{animation:bnc-slam .6s cubic-bezier(.18,1.1,.3,1)}",
"@keyframes bnc-slam{0%{transform:scale(1.35);opacity:0}30%{opacity:1}100%{transform:scale(1);opacity:1}}",
"#tl_crit.bnc-v2 .bnc-chip{background:rgba(255,40,40,.9);border-color:transparent}",
/* ---------- v3 RADAR: concentric pulses, number inside a progress ring, glass headline card ---------- */
"#tl_crit.bnc-v3 .bnc-bg{background:radial-gradient(100% 70% at 50% 42%,#430609 0%,#16040a 52%,#060203 100%)}",
"#tl_crit.bnc-v3 .bnc-num{color:#fff;font-size:min(112vw,58vh,720px);text-shadow:0 0 50px rgba(255,60,60,.6)}",
"@supports(height:1svh){#tl_crit.bnc-v3 .bnc-num{font-size:min(112vw,58svh,720px)}}",
"#tl_crit.bnc-v3 .bnc-ringsvg{display:block;position:absolute;left:50%;top:44%;width:min(94vw,58svh,720px);height:min(94vw,58svh,720px);transform:translate(-50%,-50%) rotate(-90deg);z-index:3;pointer-events:none;overflow:visible}",
"#tl_crit.bnc-v3 .bnc-ringsvg circle{fill:none;stroke-linecap:round}",
"#tl_crit.bnc-v3 .bnc-r-t{stroke:rgba(255,255,255,.14);stroke-width:2.5}",
"#tl_crit.bnc-v3 .bnc-r-p{stroke:#ff4a4a;stroke-width:5;filter:drop-shadow(0 0 10px rgba(255,60,60,.9))}",
"#tl_crit.bnc-v3 .bnc-wave{position:absolute;left:50%;top:44%;width:min(94vw,58svh,720px);height:min(94vw,58svh,720px);margin:calc(min(94vw,58svh,720px)/-2) 0 0 calc(min(94vw,58svh,720px)/-2);border-radius:50%;border:2px solid rgba(255,70,70,.7);opacity:0}",
"#tl_crit.bnc-v3 .bnc-wave.bnc-on{animation:bnc-wave 1.6s cubic-bezier(.2,.6,.3,1)}",
"@keyframes bnc-wave{0%{transform:scale(.35);opacity:.9}100%{transform:scale(1.9);opacity:0}}",
"#tl_crit.bnc-v3 .bnc-num{top:-12%;transform:none;bottom:auto;height:112%}",
"#tl_crit.bnc-v3 .bnc-num span.bnc-tick{animation:bnc-pop3 .7s cubic-bezier(.2,1.2,.3,1)}",
"@keyframes bnc-pop3{0%{transform:scale(.7);opacity:0}40%{opacity:1}100%{transform:scale(1);opacity:1}}",
"#tl_crit.bnc-v3 .bnc-bot .bnc-hl,#tl_crit.bnc-v3 .bnc-bot .bnc-loc{position:relative}",
"#tl_crit.bnc-v3 .bnc-bar{display:none}",
"#tl_crit.bnc-v3 .bnc-bot{padding:18px 18px 16px;margin-top:0;border-radius:26px;background:rgba(20,6,9,.62);border:1px solid rgba(255,255,255,.16);backdrop-filter:blur(18px) saturate(1.3);-webkit-backdrop-filter:blur(18px) saturate(1.3)}",
"#tl_crit.bnc-v3 .bnc-bot:before{display:none}",
/* ---------- v4 BREAKING: full red field, huge black number bleeding off the edges, ticker tapes ---------- */
"#tl_crit.bnc-v4{background:#c40d12;--bnc-a:0,0,0}",
"#tl_crit.bnc-v4 .bnc-bg{background:radial-gradient(110% 80% at 50% 36%,#ff2a2a 0%,#d9161a 38%,#8c070b 100%)}",
"#tl_crit.bnc-v4 .bnc-img{mix-blend-mode:multiply}",
"#tl_crit.bnc-v4.bnc-img-on .bnc-img{opacity:.30}",
"#tl_crit.bnc-v4 .bnc-vig{background:radial-gradient(130% 100% at 50% 50%,rgba(0,0,0,0) 50%,rgba(40,0,0,.5) 100%)}",
"#tl_crit.bnc-v4 .bnc-num{color:#0a0405;font-size:min(200vw,92vh,1200px);letter-spacing:-.07em;transform:translateY(-1%)}",
"@supports(height:1svh){#tl_crit.bnc-v4 .bnc-num{font-size:min(200vw,92svh,1200px)}}",
"#tl_crit.bnc-v4 .bnc-num span.bnc-tick{animation:bnc-pulse4 1s cubic-bezier(.3,.7,.2,1)}",
"@keyframes bnc-pulse4{0%{transform:scale(1.12)}100%{transform:scale(1)}}",
"#tl_crit.bnc-v4 .bnc-flash{background:#fff}",
"#tl_crit.bnc-v4 .bnc-flash.bnc-on{animation:bnc-fl4 .5s ease-out}",
"@keyframes bnc-fl4{0%{opacity:.34}100%{opacity:0}}",
"#tl_crit.bnc-v4 .bnc-chip{background:#0a0405;border-color:#0a0405}",
"#tl_crit.bnc-v4 .bnc-dot{background:#fff;animation:none;box-shadow:none}",
"#tl_crit.bnc-v4 .bnc-rank{background:#0a0405;color:#fff}",
"#tl_crit.bnc-v4 .bnc-loc svg{color:#fff}",
"#tl_crit.bnc-v4 .bnc-bot:before{background:linear-gradient(180deg,rgba(60,0,2,0) 0%,rgba(60,0,2,.82) 36%,rgba(40,0,2,.95) 100%)}",
"#tl_crit.bnc-v4 .bnc-bar i{background:#fff}",
"#tl_crit.bnc-v4 .bnc-tape{position:absolute;left:0;right:0;height:30px;background:#0a0405;color:#fff;display:flex;align-items:center;overflow:hidden;white-space:nowrap;z-index:6;font:800 11px/1 Inter,system-ui,sans-serif;letter-spacing:.3em}",
"#tl_crit.bnc-v4 .bnc-tape span{display:inline-block;animation:bnc-tape 16s linear infinite;will-change:transform}",
"@keyframes bnc-tape{from{transform:translateX(0)}to{transform:translateX(-50%)}}",
"#tl_crit.bnc-v4 .bnc-tape.t1{top:0;height:calc(env(safe-area-inset-top,0px) + 30px);align-items:flex-end;padding-bottom:9px}",
"#tl_crit.bnc-v4 .bnc-tape.t2{bottom:0;height:calc(env(safe-area-inset-bottom,0px) + 30px);align-items:flex-start;padding-top:9px}",
"#tl_crit.bnc-v4 .bnc-wrap{padding-top:calc(env(safe-area-inset-top,0px) + 46px);padding-bottom:calc(env(safe-area-inset-bottom,0px) + 46px)}",
"#tl_crit.bnc-v4 .bnc-mark{display:none}",
"#tl_crit:not(.bnc-v4) .bnc-tape{display:none}",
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
/* ---------- wide screens ---------- */
"@media (min-width:900px){#tl_crit .bnc-wrap{padding-left:36px;padding-right:36px;max-width:980px}#tl_crit .bnc-hl{font-size:clamp(28px,3.4vw,46px)}#tl_crit.bnc-long .bnc-hl{font-size:clamp(24px,2.8vw,38px)}}",
"@media (max-height:620px){#tl_crit .bnc-kick b,#tl_crit .bnc-warn{display:none}#tl_crit .bnc-mark{display:none}}",
/* ---------- reduced motion: no pulse, no flash, no sweep, no spin; plain crossfade ---------- */
"@media (prefers-reduced-motion:reduce){",
" #tl_crit *,#tl_crit .bnc-num span{animation:none !important}",
" #tl_crit,#tl_crit.bnc-out,#bnc_sheet,#bnc_sheet.bnc-show{transform:none !important;transition-duration:.2s !important}",
" #tl_crit .bnc-num span{transition:opacity .2s}",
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
  var v=parseInt(opts.v,10);if(!(v>=1&&v<=4))v=DEFAULT_V;
  var id=it&&it.id!=null?String(it.id):"";
  var head=String((it&&it.h)||"Critical alert").replace(/\s+/g," ").trim();
  var loc=String((it&&it.loc)||"").trim();
  var rk=it&&it.r!=null&&isFinite(Number(it.r))?Math.round(Number(it.r)):null;
  var RM=reduced();
  var S={v:v,id:id,t0:0,n:6,ready:false,htmlOk:null,frameLoaded:false,imgDone:false,closed:false,going:false,hold:0,raf:0,holdT:0,timers:[],sheet:null,frame:null,pushed:false,state:"counting"};
  var el=d.createElement("div");
  el.id="tl_crit";el.className="bnc-v"+v+(head.length>78?" bnc-long":"");
  el.setAttribute("role","alertdialog");el.setAttribute("aria-modal","true");el.setAttribute("aria-live","assertive");
  el.setAttribute("aria-label","Critical alert. Serving your story in 5 seconds.");
  el.innerHTML=
   '<div class="bnc-layer bnc-bg"></div><div class="bnc-layer bnc-img"></div>'+
   '<div class="bnc-layer bnc-fx bnc-glow"></div><div class="bnc-layer bnc-fx bnc-sweep"></div>'+
   '<div class="bnc-layer bnc-fx bnc-beam"></div>'+
   '<div class="bnc-layer bnc-vig"></div><div class="bnc-layer bnc-grain"></div>'+
   '<div class="bnc-layer bnc-flash"></div>'+
   '<div class="bnc-layer bnc-wave"></div><div class="bnc-layer bnc-wave bnc-wave2"></div>'+
   '<svg class="bnc-ringsvg" viewBox="0 0 100 100" aria-hidden="true"><circle class="bnc-r-t" cx="50" cy="50" r="48"/><circle class="bnc-r-p" cx="50" cy="50" r="48" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100"/></svg>'+
   '<div class="bnc-tape t1" aria-hidden="true"><span>'+esc(tapeText())+'</span></div><div class="bnc-tape t2" aria-hidden="true"><span>'+esc(tapeText())+'</span></div>'+
   '<div class="bnc-num" aria-hidden="true"><span>5</span></div>'+
   '<div class="bnc-wrap">'+
    '<div><div class="bnc-top"><div class="bnc-tl"><span class="bnc-chip"><i class="bnc-dot"></i>Critical alert</span>'+(rk!=null?'<span class="bnc-rank">'+rk+'<small>/10</small></span>':'')+'</div>'+
    '<button type="button" class="bnc-x" aria-label="Dismiss alert and stay on the Wire">'+SVG_X+'</button></div>'+
    '<p class="bnc-kick">Serving your story in<b>Please hold. Do not touch</b></p></div>'+
    '<div class="bnc-mid"></div>'+
    '<div class="bnc-bot"><h2 class="bnc-hl">'+esc(head)+'</h2>'+(loc?'<p class="bnc-loc">'+SVG_PIN+'<span>'+esc(loc)+'</span></p>':'')+
    '<p class="bnc-stat"><i></i><span class="bnc-st">Preparing your story</span></p>'+
    '<div class="bnc-bar"><i></i></div>'+
    '<div class="bnc-row"><span class="bnc-warn">Stay on this screen. Your story opens by itself.</span><button type="button" class="bnc-skip">Open now <span aria-hidden="true">&rarr;</span></button></div>'+
    '<p class="bnc-mark">BLACKOUT.NETWORK</p></div>'+
   '</div>';
  (d.body||d.documentElement).appendChild(el);
  S.el=el;
  var $=function(s){return el.querySelector(s)};
  var numBox=$(".bnc-num"),numSpan=$(".bnc-num span"),flash=$(".bnc-flash"),bar=$(".bnc-bar i"),ringP=$(".bnc-r-p"),st=$(".bnc-st"),waves=el.querySelectorAll(".bnc-wave");
  var prevOverflow=d.documentElement.style.overflow;d.documentElement.style.overflow="hidden";

  function later(fn,ms){var t=setTimeout(fn,ms);S.timers.push(t);return t}
  function say(t){if(st)st.textContent=t}
  function retrig(node,cls){if(!node)return;node.classList.remove(cls);void node.offsetWidth;node.classList.add(cls)}

  /* ---- preload: data, status, hero image, route, story frame ---- */
  function checkReady(){
    if(S.ready)return;
    if(S.htmlOk&&S.imgDone&&S.frameLoaded){S.ready=true;el.classList.add("bnc-ready");say("Story ready");if(S.state==="holding")finish()}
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
        im.onload=function(){var done=function(){el.style.setProperty("--bnc-i","url('"+img+"')");var bg=$(".bnc-img");if(bg)bg.style.backgroundImage="url('"+img+"')";el.classList.add("bnc-img-on");S.imgDone=true;checkReady()};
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
  function preload(){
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
    if(!RM){numSpan.classList.remove("bnc-tick");void numSpan.offsetWidth;numSpan.classList.add("bnc-tick");
      retrig(flash,"bnc-on");
      if(v===3){var w=waves[S.wi=(S.wi||0)^1];retrig(w,"bnc-on")}}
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
      if(ringP)ringP.setAttribute("stroke-dashoffset",String(100-100*p));
      if(el_>=TOTAL){onZero();return}
    }
    S.raf=W.requestAnimationFrame(frame);
  }
  function onZero(){
    if(S.ready||S.htmlOk===false){finish();return}
    S.state="holding";numBox.classList.add("bnc-hold");numSpan.textContent="Loading";numSpan.classList.remove("bnc-tick");
    say("Loading story");
    S.holdT=later(function(){if(S.state==="holding")finish()},HOLD_MAX);
  }
  function finish(){
    if(S.going||S.closed)return;
    /* "Open now" before the story page has even answered: wait for it (max 2.5 s) instead of navigating blind */
    if(S.htmlOk===null&&!S.sheet&&!S.waitedOnce){
      S.waitedOnce=true;S.pending=true;say("Opening story");
      later(function(){S.pending=false;finish()},2500);return}
    S.going=true;S.state="going";
    if(S.raf)W.cancelAnimationFrame(S.raf);
    clearTimeout(S.holdT);
    if(bar)bar.style.transform="scaleX(1)";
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
    S.timers.forEach(clearTimeout);S.timers=[];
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
  S.getState=function(){return{state:S.state,n:S.n,ready:S.ready,htmlOk:S.htmlOk,frameLoaded:S.frameLoaded,imgDone:S.imgDone,sheetOpen:!!S.sheetOpen,v:S.v}};
  ACTIVE=S;
  setNum(5);
  preload();
  if(opts.onStart)try{opts.onStart(it)}catch(e){}
  S.raf=W.requestAnimationFrame(frame);
  /* safety: never leave the alert up past countdown + hold + transition */
  later(function(){if(!S.closed&&!S.going)finish()},TOTAL+HOLD_MAX+500);
  return S;
}
W.BNCrit={show:show,active:function(){return ACTIVE},version:2,defaultVariant:DEFAULT_V};
})(window);
