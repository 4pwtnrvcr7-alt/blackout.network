/* BLACKOUT.NETWORK Comms 2.0 — iOS 26 Messages sandbox. State stays in this browser only (localStorage bn_comms2_state_v1). */
(function(){"use strict";
var KEY="bn_comms2_state_v1",D=document,W=window,$=function(id){return D.getElementById(id)};
var MIN=60000,HOUR=3600000,DAY=86400000;
var FINE=W.matchMedia&&W.matchMedia("(pointer:fine)").matches;
var RMQ=W.matchMedia&&W.matchMedia("(prefers-reduced-motion: reduce)"),REDUCED=!!(RMQ&&RMQ.matches);
if(RMQ){var rmf=function(){REDUCED=RMQ.matches};if(RMQ.addEventListener)RMQ.addEventListener("change",rmf);else if(RMQ.addListener)RMQ.addListener(rmf)}
/* real iOS/iPadOS WebKit bounces overflow scrollers natively; everywhere else we draw the rubber band ourselves */
var IOS_NATIVE_BOUNCE=!!(W.CSS&&CSS.supports&&CSS.supports("-webkit-touch-callout","none")&&navigator.maxTouchPoints>0);
/* UIKit-style spring: response .40s, damping fraction .72 (k = (2pi/response)^2, c = 2*zeta*sqrt(k)) */
var SPR={k:246.7,c:22.6,crit:31.4};
function springAnim(from,v0,set,o){o=o||{};var k=o.k||SPR.k,c=o.c||SPR.c,x=from,v=v0||0,last=0,h={stop:false};
 if(REDUCED||(!x&&!v)){set(0);if(o.done)o.done();h.done=true;return h}
 function f(ts){if(h.stop)return;if(!last)last=ts-16;var dt=Math.min((ts-last)/1000,.05);last=ts;var n=Math.ceil(dt*240)||1,st=dt/n;
  for(var i=0;i<n;i++){var a=-k*x-c*v;v+=a*st;x+=v*st}
  if(Math.abs(x)<.08&&Math.abs(v)<4){set(0);h.done=true;if(o.done)o.done();return}set(x);requestAnimationFrame(f)}
 requestAnimationFrame(f);return h}
function isPhone(){return W.innerWidth<768}
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
function uid(p){return(p||"x")+Date.now().toString(36)+Math.random().toString(36).slice(2,7)}
function clamp(v,a,b){return v<a?a:v>b?b:v}
function now(){return Date.now()}

/* ---------------------------------------------------------------- icons (inline SVG, currentColor) */
var I={
 pinslash:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 4h6l-1 5 3 3v2H7v-2l3-3-1-5zM12 14v6"/><path d="M4 4l16 16"/></svg>',
 bellslash:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 16V11a6 6 0 0 1 9.5-4.9M18 11v5l1.5 2H8M10 20.5a2 2 0 0 0 4 0"/><path d="M4 4l16 16"/></svg>',
 bell20:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0"/></svg>',
 unread20:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M11.6 5C6.9 5 3.4 8.1 3.4 11.9c0 2 1 3.8 2.6 5.1l-.8 2.9 3.4-1.5c.9.3 2 .4 3 .4 4.7 0 8.2-3.1 8.2-6.9"/><circle cx="18.2" cy="6.2" r="3.1" fill="currentColor" stroke="none"/></svg>',
 msgs20:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M12 4.4C7 4.4 3.2 7.8 3.2 12c0 2.2 1 4.1 2.7 5.5L5 20.6l3.6-1.6c1 .3 2.2.5 3.4.5 5 0 8.8-3.4 8.8-7.5S17 4.4 12 4.4z"/></svg>',
 unknownp:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="8" r="3.6"/><path d="M3.5 20c.6-3.6 3.2-5.6 6.5-5.6 1.2 0 2.3.3 3.2.8"/><path d="M16.4 15.2a2 2 0 1 1 2.6 1.9c-.5.2-.8.6-.8 1.1v.4M18.2 20.6v.1"/></svg>',
 cart:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 4h2.4l2.2 10.6h10.2L20 7.4H6.4"/><circle cx="9" cy="19" r="1.4"/><circle cx="17" cy="19" r="1.4"/></svg>',
 tag:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.8 12.6V4.5a.7.7 0 0 1 .7-.7h8.1l7.6 7.6a1.2 1.2 0 0 1 0 1.7l-6.7 6.7a1.2 1.2 0 0 1-1.7 0z"/><circle cx="8.4" cy="8.4" r="1.5"/></svg>',
 spam:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.6l9 15.6H3z"/><path d="M12 9.6v4.6M12 16.8v.2"/></svg>',
 trash20:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 6.5h15M9.5 6.5V4.6h5v1.9M6.5 6.5l.9 13h9.2l.9-13M10.2 10.2v6M13.8 10.2v6"/></svg>',
 translate:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 5.5h9M8 3.5v2M10.6 5.5c-.8 4-3.4 6.9-6.6 8.4M5.8 8.6c1.2 2.2 3 3.9 5 4.8"/><path d="M12.4 20.5l4-9.5 4 9.5M13.8 17.4h5.2"/></svg>',
 save:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7.5 10.6L12 15l4.5-4.4M5 19.5h14"/></svg>',
 share:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 14.5V3.6M8.2 7.2L12 3.4l3.8 3.8M8.4 10H6.6A1.6 1.6 0 0 0 5 11.6v7.3a1.6 1.6 0 0 0 1.6 1.6h10.8a1.6 1.6 0 0 0 1.6-1.6v-7.3a1.6 1.6 0 0 0-1.6-1.6h-1.8"/></svg>',
 more:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8.6"/><circle cx="8" cy="12" r="1.1" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none"/><circle cx="16" cy="12" r="1.1" fill="currentColor" stroke="none"/></svg>',
 sticker:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20.4 11.2A8.6 8.6 0 1 0 12.8 20.6"/><path d="M8.6 14.2c.9 1.1 2 1.7 3.4 1.7M9 9.6v.3M15 9.6v.3M18.4 14.6v6M15.4 17.6h6"/></svg>',
 compass:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.6"/><path d="M15.6 8.4l-2.2 5-5 2.2 2.2-5z"/></svg>',
 link:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
 phone:'<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M6.6 3.5c.5-.1 1 .1 1.3.6l1.8 3c.3.5.2 1.1-.2 1.5l-1.4 1.3a12 12 0 0 0 6 6l1.3-1.4c.4-.4 1-.5 1.5-.2l3 1.8c.5.3.7.8.6 1.3l-.5 2.4c-.1.6-.7 1.1-1.3 1.1C10.6 20.9 3.1 13.4 3.1 5.3c0-.6.4-1.2 1.1-1.3z"/></svg>',
 video:'<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><rect x="2.6" y="6.2" width="13.4" height="11.6" rx="2.8"/><path d="M17.4 10.6l4-2.6v8l-4-2.6z"/></svg>',
 mail:'<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M4.6 5.4h14.8c1 0 1.8.8 1.8 1.8v.4L12 13 2.8 7.6v-.4c0-1 .8-1.8 1.8-1.8zM2.8 9.6l9.2 5.4 9.2-5.4v7.2c0 1-.8 1.8-1.8 1.8H4.6c-1 0-1.8-.8-1.8-1.8z"/></svg>',
 sound:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9.4h3.4L12 5.6v12.8l-4.6-3.8H4z"/><path d="M15.6 9a4.4 4.4 0 0 1 0 6M18.2 6.4a8 8 0 0 1 0 11.2"/></svg>',
 soundoff:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9.4h3.4L12 5.6v12.8l-4.6-3.8H4z"/><path d="M16 9.6l4.8 4.8M20.8 9.6L16 14.4"/></svg>',
 gear:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.6M12 18.6v2.6M2.8 12h2.6M18.6 12h2.6M5.5 5.5l1.8 1.8M16.7 16.7l1.8 1.8M5.5 18.5l1.8-1.8M16.7 7.3l1.8-1.8"/></svg>',
 recover:'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12a7 7 0 1 0 2.1-5L5 9M5 4.5V9h4.5"/></svg>',
 filter:'<svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 7h16M7 12h10M10 17h4" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>',
 menu:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M5 7h14M5 12h14M5 17h14" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>',
 search:'<svg viewBox="0 0 24 24" width="18" height="18"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M16 16l4.5 4.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
 compose:'<svg viewBox="0 0 24 24" width="22" height="22"><path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M11 4H7a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-4"/><path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" d="M17.5 3.5l3 3L12 15l-4 1 1-4z"/></svg>',
 back:'<svg viewBox="0 0 24 24" width="22" height="22"><path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 chev:'<svg viewBox="0 0 24 24" width="12" height="12"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 chevs:'<svg viewBox="0 0 24 24" width="13" height="13"><path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 plus:'<svg viewBox="0 0 24 24" width="22" height="22"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
 up:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M12 19V6M6 11.5L12 5.5l6 6" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 down:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M12 5v13M6 12.5l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 caretup:'<svg viewBox="0 0 24 24" width="16" height="16"><path d="M6 15l6-6 6 6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 caretdn:'<svg viewBox="0 0 24 24" width="16" height="16"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 x:'<svg viewBox="0 0 24 24" width="16" height="16"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
 xs:'<svg viewBox="0 0 24 24" width="12" height="12"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>',
 mic:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M4 12h1.5M7.5 8.5v7M11 5v14M14.5 8v8M18 10.5v3M20.5 12h-.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>',
 bellx:'<svg viewBox="0 0 24 24" width="14" height="14"><path d="M6 16V11a6 6 0 0 1 9.5-4.9M18 11v5l1.5 2H8M10 20.5a2 2 0 0 0 4 0M4 4l16 16" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 bell:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 pin:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M9 4h6l-1 6 3 3v1H7v-1l3-3zM12 14v6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 trash:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 unread:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M20 12a8 8 0 1 1-4.7-7.3" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" fill="none"/><circle cx="19" cy="5" r="2.6" fill="currentColor"/></svg>',
 msg:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M12 4c4.7 0 8.5 3.1 8.5 7s-3.8 7-8.5 7c-1 0-2-.1-2.9-.4L5 19.5l1.2-3.6C4.8 14.6 3.5 12.9 3.5 11c0-3.9 3.8-7 8.5-7z" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" fill="none"/></svg>',
 edit:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 reply:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M10 8L5 12.5 10 17M5.5 12.5H14a5 5 0 0 1 5 5V19" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 copy:'<svg viewBox="0 0 24 24" width="20" height="20"><rect x="8" y="8" width="11" height="12" rx="3" stroke="currentColor" stroke-width="1.9" fill="none"/><path d="M5 15V7a3 3 0 0 1 3-3h7" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" fill="none"/></svg>',
 undo:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M9 7L4.5 11.5 9 16M5 11.5h9a5.5 5.5 0 0 1 0 11h-2" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 fwd:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M14 7l4.5 4.5L14 16M18 11.5H10a5.5 5.5 0 0 0-5.5 5.5v1" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
 sel:'<svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="12" r="8" stroke="currentColor" stroke-width="1.9" fill="none"/><path d="M8.5 12.2l2.4 2.4 4.6-5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 check:'<svg viewBox="0 0 24 24" width="16" height="16"><path d="M5.5 12.5l4 4 9-9.5" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 poll:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M5 19V11M12 19V5M19 19v-6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
 photo:'<svg viewBox="0 0 24 24" width="20" height="20"><rect x="3.5" y="5" width="17" height="14" rx="3" stroke="currentColor" stroke-width="1.9" fill="none"/><circle cx="9" cy="10" r="1.7" fill="currentColor"/><path d="M4 17l5-4.5 3.5 3 3-2.5L20 17" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" fill="none"/></svg>',
 clock:'<svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="12" r="8.2" stroke="currentColor" stroke-width="1.9" fill="none"/><path d="M12 7.5V12l3 2" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" fill="none"/></svg>',
 loc:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z" stroke="currentColor" stroke-width="1.9" fill="none"/><circle cx="12" cy="10" r="2.3" fill="currentColor"/></svg>',
 wave:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M4 12h1.5M7.5 8.5v7M11 5v14M14.5 8v8M18 10.5v3" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>',
 play:'<svg viewBox="0 0 24 24" width="14" height="14"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>',
 pause:'<svg viewBox="0 0 24 24" width="14" height="14"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor"/></svg>',
 cam:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l1.6-2.4h6.8L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.4"/></svg>',person:'<svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="8.5" r="3.6" stroke="currentColor" stroke-width="1.9" fill="none"/><path d="M5 20c1.2-3.6 3.8-5.4 7-5.4s5.8 1.8 7 5.4" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" fill="none"/></svg>',
 grid:'<svg viewBox="0 0 24 24" width="20" height="20"><rect x="4" y="4" width="6.5" height="6.5" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="2" stroke="currentColor" stroke-width="1.8" fill="none"/></svg>',
 reset:'<svg viewBox="0 0 24 24" width="20" height="20"><path d="M5 12a7 7 0 1 0 2.1-5L5 9M5 4.5V9h4.5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>',
 block:'<svg viewBox="0 0 24 24" width="20" height="20"><circle cx="12" cy="12" r="8" stroke="currentColor" stroke-width="1.9" fill="none"/><path d="M6.5 6.5l11 11" stroke="currentColor" stroke-width="1.9"/></svg>',
 star:'<svg viewBox="0 0 24 24" width="18" height="18"><path d="M12 4l2.4 5 5.4.6-4 3.7 1.1 5.3L12 16l-4.9 2.6 1.1-5.3-4-3.7 5.4-.6z" fill="currentColor"/></svg>',
 tail:'<svg class="im2-tail" viewBox="0 0 17 21" aria-hidden="true"><path fill="currentColor" d="M0 0h6v11.2C6.4 15.6 9.4 18.6 16.6 20.4 11.3 21.6 6 20.8 2.2 18 1.4 18.6.7 19.1 0 19.4z"/></svg>'
};

/* ---------------------------------------------------------------- sample monochrome images */
function sampleImg(kind){
 var H='<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300" viewBox="0 0 400 300">',s,stars='';
 for(var k=0;k<38;k++){stars+='<circle cx="'+((k*97)%400)+'" cy="'+((k*53)%150)+'" r="'+(k%5?0.9:1.6)+'" fill="#fff" opacity="'+(0.4+(k%4)*0.15)+'"/>'}
 if(kind==="lantern")s=H+'<defs><linearGradient id="a" x2="0" y2="1"><stop offset="0" stop-color="#070b24"/><stop offset=".6" stop-color="#1a1650"/><stop offset="1" stop-color="#0c1a2e"/></linearGradient><radialGradient id="g" cx=".5" cy=".55" r=".55"><stop offset="0" stop-color="#ffe29a" stop-opacity=".95"/><stop offset=".25" stop-color="#ffa43c" stop-opacity=".6"/><stop offset="1" stop-color="#ff6a00" stop-opacity="0"/></radialGradient><linearGradient id="b" x2="0" y2="1"><stop offset="0" stop-color="#ffd978"/><stop offset="1" stop-color="#ff8a1f"/></linearGradient></defs><rect width="400" height="300" fill="url(#a)"/>'+stars+'<path d="M-10 250l70-75 55 60 60-95 80 100 60-55 85 70v45H-10z" fill="#0e2a4a"/><path d="M0 300V238c60-12 120-6 200-14s150 8 200 4v72z" fill="#10231c"/><rect width="400" height="300" fill="url(#g)"/><path d="M186 104c0-30 28-30 28 0" fill="none" stroke="#c9a14a" stroke-width="5"/><rect x="176" y="100" width="48" height="12" rx="5" fill="#b5832c"/><path d="M180 112h40l7 86h-54z" fill="url(#b)" stroke="#fff3c4" stroke-width="3"/><path d="M193 130c4 10-6 14-3 24 3 8 14 6 14-6 0-7-5-9-5-16-3 2-4 2-6-2z" fill="#fff6d6"/><rect x="170" y="198" width="60" height="34" rx="7" fill="#8a5a1d"/><rect x="176" y="204" width="48" height="6" rx="3" fill="#c98c33"/></svg>';
 else if(kind==="storm")s=H+'<defs><linearGradient id="a" x2="0" y2="1"><stop offset="0" stop-color="#140f35"/><stop offset=".55" stop-color="#243a86"/><stop offset="1" stop-color="#3b82d9"/></linearGradient><radialGradient id="f" cx=".55" cy=".35" r=".5"><stop offset="0" stop-color="#bfe3ff" stop-opacity=".85"/><stop offset="1" stop-color="#6aa7ff" stop-opacity="0"/></radialGradient></defs><rect width="400" height="300" fill="url(#a)"/><ellipse cx="120" cy="60" rx="150" ry="52" fill="#2b2468"/><ellipse cx="290" cy="46" rx="150" ry="56" fill="#3a2f7e"/><ellipse cx="210" cy="86" rx="120" ry="34" fill="#4c3d99" opacity=".8"/><rect width="400" height="300" fill="url(#f)"/><path d="M226 70l-42 78h32l-24 70 74-102h-36l26-46z" fill="#fff" stroke="#9ad1ff" stroke-width="5" stroke-linejoin="round"/><path d="M0 300V205h28v-30h26v50h22v-70h30v60h24v-40h30v70h26v-90h34v75h26v-30h30v50h28v-60h26v100z" fill="#0a1233"/><g fill="#ffd36a"><rect x="40" y="212" width="5" height="7"/><rect x="92" y="190" width="5" height="7"/><rect x="156" y="226" width="5" height="7"/><rect x="226" y="205" width="5" height="7"/><rect x="300" y="226" width="5" height="7"/><rect x="352" y="214" width="5" height="7"/></g><g fill="#5fb4ff"><rect x="66" y="240" width="5" height="7"/><rect x="118" y="218" width="5" height="7"/><rect x="190" y="248" width="5" height="7"/><rect x="262" y="232" width="5" height="7"/><rect x="326" y="206" width="5" height="7"/></g><g stroke="#8ec5ff" stroke-width="1.6" opacity=".6"><path d="M50 120l-9 24M110 130l-9 24M300 118l-9 24M350 140l-9 24"/></g></svg>';
 else if(kind==="city")s=H+'<defs><linearGradient id="a" x2="0" y2="1"><stop offset="0" stop-color="#3a1c71"/><stop offset=".5" stop-color="#d76d77"/><stop offset="1" stop-color="#ffaf7b"/></linearGradient></defs><rect width="400" height="300" fill="url(#a)"/><circle cx="300" cy="120" r="40" fill="#ffe3b3" opacity=".9"/><path d="M0 300V190h40v-40h30v60h25v-90h40v70h30v-50h35v80h30v-110h45v90h30v-30h40v40h35v100z" fill="#1b1442"/><g fill="#ffc857"><rect x="108" y="140" width="6" height="8"/><rect x="122" y="162" width="6" height="8"/><rect x="236" y="120" width="6" height="8"/><rect x="250" y="150" width="6" height="8"/><rect x="236" y="182" width="6" height="8"/><rect x="60" y="205" width="6" height="8"/><rect x="330" y="212" width="6" height="8"/></g></svg>';
 else s=H+'<defs><linearGradient id="a" x2="0" y2="1"><stop offset="0" stop-color="#4a2c8a"/><stop offset=".45" stop-color="#ff5e7e"/><stop offset=".8" stop-color="#ffb36b"/><stop offset="1" stop-color="#ffd98a"/></linearGradient></defs><rect width="400" height="300" fill="url(#a)"/><circle cx="200" cy="205" r="48" fill="#fff1b8" opacity=".95"/><path d="M-10 255l85-105 55 62 70-110 100 125 70-60v133H-10z" fill="#17536b"/><path d="M-10 285l95-70 70 45 80-65 90 70 85-40v75H-10z" fill="#0b2f45"/><path d="M220 102l20 36-20-10-18 12z" fill="#fff"/></svg>';
 return"data:image/svg+xml;charset=utf-8,"+encodeURIComponent(s)}

/* ---------------------------------------------------------------- seed (purely demo data) */
/* Transactions / Promotions / Spam sample senders (filter lists) */
function catThreads(contacts,th){
 [["u-bank","Harbor Bank","72166"],["u-mkt","Corner Market","88412"],["u-spam","","+1 (555) 017-7700"]].forEach(function(x,i){contacts.push({id:x[0],name:x[1],handle:x[2],fav:false,nick:"",notes:"",blocked:false,known:false,tone:(i+3)%8})});
 th("t-bank",["u-bank"],[[3*60,"u-bank","Harbor Bank: a $42.18 card purchase at Main St Grocery was approved. Not you? Reply NO."],[2*60,"u-bank","Harbor Bank: your statement is ready to view."]],{}).cat="txn";
 th("t-mkt",["u-mkt"],[[1440+60,"u-mkt","Corner Market: batteries and lanterns are 20% off this weekend. Reply STOP to end."]],{}).cat="promo";
 th("t-spam",["u-spam"],[[2*1440,"u-spam","Congrats! You were picked for a $500 gift card. Claim it today before it expires!!"]],{}).cat="spam"}
function seed(){
 var T=now(),C=[
  ["zach","Zach Miller","+1 (555) 201-4471",1],["ava","Ava Chen","ava.chen@example.com",0],["mom","Mom","+1 (555) 330-1188",1],
  ["marcus","Marcus Hill","+1 (555) 404-7712",0],["jenna","Jenna Park","+1 (555) 219-8820",1],["dad","Dad","+1 (555) 330-1190",0],
  ["riley","Riley Brooks","riley.b@example.com",0],["sam","Sam Ortiz","+1 (555) 610-2231",0],["priya","Priya Shah","+1 (555) 712-0045",0],
  ["leo","Leo Grant","+1 (555) 818-3304",0],["nora","Nora Kim","nora.kim@example.com",0],["dan","Dan Webb","+1 (555) 909-1170",0],["eli","Eli Turner","+1 (555) 233-6612",0]];
 var contacts=C.map(function(c,i){return{id:c[0],name:c[1],handle:c[2],fav:!!c[3],nick:c[0]==="dan"?"Coach":"",notes:"",blocked:false,known:true,tone:i%8}});
 contacts.forEach(function(c){if(PHOTOS[c.id])c.photo=c.id});
 contacts.push({id:"u555",name:"",handle:"+1 (555) 014-2290",fav:false,nick:"",notes:"",blocked:false,known:false,tone:7});
 var threads=[],n=0;
 function th(id,members,msgs,o){o=o||{};var t={id:id,members:members,name:o.name||"",pinned:o.pin!=null,pinOrder:o.pin==null?99:o.pin,muted:!!o.muted,unread:!!o.unread,readRcpt:true,bg:o.bg||"none",msgs:[],sched:[],draft:""};
  msgs.forEach(function(m){var x={id:"m"+(n++),from:m[1],t:T-m[0]*MIN,type:"text",text:"",tb:[]};
   if(typeof m[2]==="string")x.text=m[2];else for(var k in m[2])x[k]=m[2][k];
   if(m[3])for(var k2 in m[3])x[k2]=m[3][k2];threads.length;t.msgs.push(x)});
  threads.push(t);return t}
 var y=(function(){var d=new Date(T);d.setDate(d.getDate()-1);d.setHours(14,32,0,0);return Math.round((T-d.getTime())/MIN)})();
 var z=th("t-zach",["zach"],[
  [y,"zach","You see the grid alert for Saturday?"],[y-1,"me","Yeah. Ice storm, right?"],
  [y-2,"zach","Half an inch of ice. They're saying outages could run two or three days"],[y-2,"zach","I'm grabbing a second battery bank tonight"],
  [y-4,"me","Smart. I'll top off the generator and check the fuel cans"],[y-5,"zach","Get the good extension cord too, the orange one"],[y-5,"me","\uD83D\uDC4D"],
  [184,"zach","Forecast just got worse"],[184,"zach","Freezing rain starts Friday at 9 PM now"],[182,"me","Of course it does"],
  [182,"me","Mom has enough meds for a week?"],[176,"zach","Checked yesterday. She's good through the 15th",{tb:[{e:"\u2764\uFE0F",by:"me"}]}],
  [176,"zach","Also she wants everyone at her place if the power drops"],[170,"me","Her place has the wood stove, makes sense"],
  [169,"zach","Exactly. I'll bring cards and the lantern"],[160,"me","I've got water. Two cases plus the big jugs"],[159,"zach","Perfect"],
  [95,"zach",{type:"image",src:"@lantern"}],[95,"zach","Found the old camping lantern in the garage \uD83D\uDE02",{tb:[{e:"\uD83D\uDE02",by:"me"}]}],
  [93,"me","That thing is older than both of us"],[93,"me","Still works though?"],[90,"zach","Like new. Fresh batteries and it's blinding"],
  [42,"zach",{type:"poll",poll:{q:"Where do we meet if the power's out Saturday?",opts:[{t:"Mom's place",v:["zach","jenna","marcus"]},{t:"My apartment",v:["dad"]},{t:"Stay put at home",v:[]}]}}],
  [40,"me","Voted. Mom's place it is"],[31,"zach","Can you grab ice melt on the way?"],
  [30,"me","On it. Two bags",{reply:"@prev"}],[29,"zach","You're the best",{tb:[{e:"\uD83D\uDC4D",by:"me"}]}],
  [7,"me","Leaving work at 6. See you around 7",{status:"read",readAt:T-5*MIN}]],{pin:0});
 var ms=z.msgs;for(var i=0;i<ms.length;i++){if(ms[i].src==="@lantern")ms[i].src=sampleImg("lantern");if(ms[i].reply==="@prev")ms[i].reply=ms[i-1].id}
 th("t-ava",["ava"],[[12,"ava","Hey! Are you still coming to the briefing tomorrow at 10?"]],{pin:1,unread:true});
 th("t-mom",["mom"],[[300,"me","Love you too"],[64,"mom","Did you eat? Call me when you're home \u2764\uFE0F"]],{pin:2,unread:true});
 var g=th("t-crew",["zach","jenna","marcus"],[[230,"jenna","Who has the late shift Thursday?"],[226,"marcus","I can take it"],[225,"zach","Bring snacks this time \uD83D\uDE02"],
  [224,"jenna","Thanks Marcus!!",{tb:[{e:"\u2764\uFE0F",by:"marcus"},{e:"\u203C\uFE0F",by:"zach"}]}],[120,"me","I'll cover Friday if anyone needs it"],[21,"marcus","Road closures are posted for Saturday, check the map"]],{pin:3,name:"Night Shift",unread:true});
 th("t-marcus",["marcus"],[[260,"marcus","Sending you where the closures start"],[259,"marcus",{type:"loc",loc:{name:"Route 9 at Mill Rd",addr:"Closure starts here, 41.0534\u00B0 N, 73.5387\u00B0 W"}}],[250,"me","Got it, thanks"]],{pin:4});
 th("t-jenna",["jenna"],[[400,"jenna",{type:"audio",aud:{dur:14}}],[399,"jenna","Listen when you get a sec"]],{pin:5});
 th("t-dad",["dad"],[[1500,"me","Did you find the tire chains?"],[1440,"dad","Tire chains are in the truck. Drive safe this weekend."]],{pin:6,muted:true});
 th("t-riley",["riley"],[[2*1440+300,"riley","Happy birthday!! \uD83C\uDF89"],[2*1440+200,"me","Thank you!!"]],{pin:7});
 th("t-sam",["sam"],[[3*1440,"sam","Can you send me that article?"],[3*1440-5,"me","Here it is: https://blackout.network/wire"]],{pin:8});
 th("t-priya",["priya"],[[55,"priya","Running 5 min late, save me a seat"]],{unread:true});
 th("t-leo",["leo"],[[1440+120,"leo","Game night Friday?"],[1440+100,"me","If the power's on \uD83D\uDE05"]],{});
 th("t-nora",["nora"],[[2*1440+30,"nora",{type:"image",src:"@city"}],[2*1440+29,"nora","The skyline last night, half the city was dark"]],{});
 th("t-dan",["dan"],[[4*1440,"dan","Practice moved to 6:30 because of the storm"]],{});
 th("t-eli",["eli"],[[6*1440,"eli","Thanks again for the help yesterday"]],{});
 th("t-u555",["u555"],[[5*1440,"u555","Your package is out for delivery. Reply STOP to opt out."]],{});
 catThreads(contacts,th);
 threads.forEach(function(t){t.msgs.forEach(function(m){if(m.src==="@city")m.src=sampleImg("city")})});
 return{v:3,contacts:contacts,threads:threads,filter:"all",trash:[],set:{}};
}

/* ---------------------------------------------------------------- state */
var S,cur=null,ui={q:"",selMode:false,sel:{},pinEdit:false,reply:null,editing:null,tsel:false,tselIds:{},rec:null,pending:{},lastPop:null,openRow:null};
function migrate(j){if(!j||!j.threads||!j.contacts)return null;
 j.contacts.forEach(function(c){if(c.photo===undefined&&PHOTOS[c.id])c.photo=c.id});
 if(j.v===1){j.threads.forEach(function(t){if((t.id==="t-zach"&&t.bg==="sky")||(t.id==="t-crew"&&t.bg==="aura"))t.bg="none"});j.v=2;j._dirty=1}
 if(j.v===2){var sd=seed();sd.contacts.forEach(function(c){if(/^u-/.test(c.id)&&!j.contacts.some(function(x){return x.id===c.id}))j.contacts.push(c)});
  sd.threads.forEach(function(t){if(t.cat&&!j.threads.some(function(x){return x.id===t.id}))j.threads.push(t)});j.trash=j.trash||[];j.set=j.set||{};j.v=3;j._dirty=1}
 if(j.v!==3)return null;var cut=now()-30*1440*MIN;j.trash=(j.trash||[]).filter(function(x){return x&&x.t&&x.at>cut});j.set=j.set||{};return j}
function load(){try{var j=migrate(JSON.parse(localStorage.getItem(KEY)||"null"));if(j){if(j._dirty){delete j._dirty;try{localStorage.setItem(KEY,JSON.stringify(j))}catch(e){}}return j}}catch(e){}return seed()}
var saveT=0;function save(){clearTimeout(saveT);saveT=setTimeout(function(){try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){toast("Storage is full. Some photos may not be kept.")}},120)}
function C(id){for(var i=0;i<S.contacts.length;i++)if(S.contacts[i].id===id)return S.contacts[i];return null}
function TH(id){for(var i=0;i<S.threads.length;i++)if(S.threads[i].id===id)return S.threads[i];return null}
function cname(c,full){if(!c)return"Unknown";if(!full&&c.nick)return c.nick;return c.name||c.handle}
function first(c){if(!c)return"";if(c.nick)return c.nick;return(c.name||c.handle).split(" ")[0]}
function isGroup(t){return t.members.length>1}
function tname(t){if(t.name)return t.name;if(!isGroup(t))return cname(C(t.members[0]));var a=t.members.map(function(id){return first(C(id))});return a.length>3?a.slice(0,3).join(", ")+" & "+(a.length-3)+" more":a.join(", ").replace(/, ([^,]*)$/," & $1")}
function lastMsg(t){for(var i=t.msgs.length-1;i>=0;i--)if(!t.msgs[i].unsent)return t.msgs[i];return t.msgs[t.msgs.length-1]||null}
function lastT(t){var m=t.msgs[t.msgs.length-1];return m?m.t:0}
function preview(m){if(!m)return"No messages";if(m.unsent)return"You unsent a message";var p=m.type==="image"?"Photo":m.type==="poll"?"Poll: "+m.poll.q:m.type==="loc"?"Location":m.type==="audio"?"Audio Message":m.text;return p}
function initials(s){s=String(s||"").replace(/[^A-Za-z0-9 ]/g," ").trim();if(!s)return"#";var p=s.split(/\s+/);return(p[0][0]+(p.length>1?p[p.length-1][0]:"")).toUpperCase()}
var PHOTOS={zach:1,ava:1,mom:1,marcus:1,jenna:1,dad:1,riley:1,priya:1,sam:1,leo:1,nora:1,dan:1,eli:1};
function photoSrc(c){var p=c&&c.photo;if(!p)return"";return/^data:image\//.test(p)?p:"/comms2/avatars/"+encodeURIComponent(p)+".jpg"}
function avSz(sz){return sz?' style="width:'+sz+'px;height:'+sz+'px;font-size:'+Math.round(sz*.4)+'px"':""}
function avInner(c){var src=photoSrc(c);if(src)return'<img src="'+esc(src)+'" alt="" draggable="false" decoding="async">';var lab=c&&!(c.known===false&&!c.name)?initials(c.name||c.handle):"";return lab?esc(lab):I.person}
function avatar(c,cls,sz){return'<span class="im2-av'+(c&&c.photo?" im2-ph":"")+' '+(cls||"")+'"'+avSz(sz)+' aria-hidden="true">'+avInner(c)+'</span>'}
function tavatar(t,sz,cls){if(!isGroup(t))return avatar(C(t.members[0]),cls,sz);var s=sz||48,m=t.members.slice(0,3),o='<span class="im2-av im2-av-grp '+(cls||"")+'" style="width:'+s+'px;height:'+s+'px" aria-hidden="true">';
 var pos=m.length===2?[[0,0,.62],[.38,.38,.62]]:[[.19,0,.56],[0,.44,.5],[.5,.46,.5]];
 m.forEach(function(id,i){var p=pos[i],c=C(id),d=Math.round(s*p[2]);o+='<span class="im2-av'+(c&&c.photo?" im2-ph":"")+'" style="left:'+Math.round(s*p[0])+'px;top:'+Math.round(s*p[1])+'px;width:'+d+'px;height:'+d+'px;font-size:'+Math.round(d*.4)+'px">'+avInner(c)+'</span>'});
 return o+'</span>'}
/* contact photo: pick, center-crop to 256x256 JPEG on an offscreen canvas, keep as a data URL */
function cropPhoto(file,cb){function done(src,w,h){try{var cv=D.createElement("canvas");cv.width=cv.height=256;var x=cv.getContext("2d"),m=Math.min(w,h),sx=(w-m)/2,sy=(h-m)/2;x.fillStyle="#000";x.fillRect(0,0,256,256);x.imageSmoothingQuality="high";x.drawImage(src,sx,sy,m,m,0,0,256,256);cb(cv.toDataURL("image/jpeg",.86))}catch(e){cb("")}}
 if(window.createImageBitmap){createImageBitmap(file,{imageOrientation:"from-image"}).then(function(b){done(b,b.width,b.height)},fallback)}else fallback();
 function fallback(){var u=URL.createObjectURL(file),im=new Image();im.onload=function(){done(im,im.naturalWidth,im.naturalHeight);URL.revokeObjectURL(u)};im.onerror=function(){URL.revokeObjectURL(u);cb("")};im.src=u}}
function pickPhoto(c,after){var inp=D.createElement("input");inp.type="file";inp.accept="image/*";inp.style.cssText="position:fixed;left:-9999px;top:0;opacity:0";D.body.appendChild(inp);
 inp.addEventListener("change",function(){var f=inp.files&&inp.files[0];setTimeout(function(){inp.remove()},0);if(!f)return;cropPhoto(f,function(u){if(!u){toast("That photo could not be read");return}c.photo=u;save();refreshPhotos(c);if(after)after();toast("Photo updated")})});inp.click()}
function removePhoto(c,after){c.photo="";save();refreshPhotos(c);if(after)after();toast("Photo removed")}
function refreshPhotos(c){renderInbox();if(cur){renderHeader();if(isGroup(cur)&&cur.members.indexOf(c.id)>=0)renderChat()}}
function heroAv(c){return'<button class="im2-heroav" type="button" data-photo aria-label="Change contact photo">'+avatar(c)+'<span class="im2-camb">'+I.cam+'</span></button>'}
function photoActions(c,after){sheet({title:"Contact Photo",short:true,render:function(a){
  a.body.innerHTML='<div class="im2-hero">'+avatar(c)+'<p>'+esc(cname(c,true))+'</p></div><button class="im2-cellbtn" type="button" data-p="pick">'+(c.photo?"Choose Another Photo":"Choose Photo")+'</button>'+(c.photo?'<button class="im2-cellbtn im2-danger" type="button" data-p="rm">Remove Photo</button>':"");
  a.body.addEventListener("click",function(e){var b=e.target.closest("[data-p]");if(!b)return;if(b.dataset.p==="pick"){pickPhoto(c,function(){a.close();if(after)after()})}else{removePhoto(c,function(){a.close();if(after)after()})}})}})}
function fmtTime(t){return new Date(t).toLocaleTimeString([],{hour:"numeric",minute:"2-digit"})}
function dayDiff(t){var a=new Date(t),b=new Date();a.setHours(0,0,0,0);b.setHours(0,0,0,0);return Math.round((b-a)/DAY)}
function fmtRow(t){var d=dayDiff(t);if(d===0)return fmtTime(t);if(d===1)return"Yesterday";if(d<7)return new Date(t).toLocaleDateString([],{weekday:"long"});return new Date(t).toLocaleDateString([],{month:"numeric",day:"numeric",year:"2-digit"})}
function fmtDiv(t){var d=dayDiff(t),tm=fmtTime(t);if(d===0)return"<b>Today</b> "+tm;if(d===1)return"<b>Yesterday</b> "+tm;if(d<7)return"<b>"+new Date(t).toLocaleDateString([],{weekday:"long"})+"</b> "+tm;
 return"<b>"+new Date(t).toLocaleDateString([],{weekday:"short",month:"short",day:"numeric"})+"</b> at "+tm}
function fmtWhen(t){var d=dayDiff(t);return(d===0?"Today":d===-1?"Tomorrow":new Date(t).toLocaleDateString([],{weekday:"short",month:"short",day:"numeric"}))+" at "+fmtTime(t)}
var toastT=0;function toast(m){var el=$("im2_toast");el.textContent=m;el.hidden=false;requestAnimationFrame(function(){el.classList.add("im2-show")});clearTimeout(toastT);toastT=setTimeout(function(){el.classList.remove("im2-show");setTimeout(function(){el.hidden=true},300)},1900)}
function linkify(s){return esc(s).replace(/(https?:\/\/[^\s<]+)/g,'<a href="$1" target="_blank" rel="noopener">$1</a>')}
function isEmojiOnly(s){return s&&s.length<=8&&/^(\p{Extended_Pictographic}|\u200D|\uFE0F|\s)+$/u.test(s)}

/* ---------------------------------------------------------------- inbox */
function visibleThreads(){var f=S.filter||"all",q=ui.q.trim().toLowerCase();
 return S.threads.filter(function(t){
  if(q){var hay=(tname(t)+" "+t.members.map(function(id){var c=C(id);return c?(c.name+" "+c.handle+" "+c.nick):""}).join(" ")).toLowerCase();
   if(hay.indexOf(q)>=0)return true;return t.msgs.some(function(m){return!m.unsent&&(m.text||(m.poll&&m.poll.q)||"").toLowerCase().indexOf(q)>=0})}
  var cat=t.cat||"",set=S.set||{};
  if(f==="all")return!cat?!(set.screen&&isUnknownT(t)):(cat==="spam"&&set.fspam===false);
  if(f==="txn"||f==="promo"||f==="spam")return cat===f;if(cat&&f!=="unread"&&f!=="pinned")return false;
  if(f==="unread")return t.unread;if(f==="pinned")return t.pinned;
  if(f==="known")return t.members.every(function(id){var c=C(id);return c&&c.known!==false});
  if(f==="unknown")return t.members.some(function(id){var c=C(id);return c&&c.known===false});
  return true}).sort(function(a,b){return lastT(b)-lastT(a)})}
function searchSnippet(t,q){if(!q)return null;for(var i=t.msgs.length-1;i>=0;i--){var m=t.msgs[i],s=m.text||(m.poll&&m.poll.q)||"";var k=s.toLowerCase().indexOf(q);
 if(!m.unsent&&k>=0){var a=Math.max(0,k-24);return(a?"\u2026":"")+esc(s.slice(a,k))+"<mark>"+esc(s.slice(k,k+q.length))+"</mark>"+esc(s.slice(k+q.length,k+q.length+80))}}return null}
function renderInbox(){
 var q=ui.q.trim().toLowerCase(),f=S.filter||"all",list=visibleThreads(),showPins=!q&&f==="all"&&!ui.selMode;
 var pins=S.threads.filter(function(t){return t.pinned}).sort(function(a,b){return a.pinOrder-b.pinOrder}).slice(0,9);
 var ph="";if(showPins)pins.forEach(function(t){var lm=lastMsg(t),nm=isGroup(t)?tname(t):first(C(t.members[0]))||tname(t);
  ph+='<button class="im2-pin'+(t.unread?" im2-unread":"")+(cur&&cur.id===t.id&&!isPhone()?" im2-cur":"")+'" type="button" data-t="'+t.id+'" aria-label="'+esc(tname(t))+(t.unread?", unread":"")+'">'
   +tavatar(t,82)+(t.unread?'<i class="im2-pin-dot"></i>':"")+'<span class="im2-pin-n">'+esc(nm)+'</span>'
   +(ui.pinEdit?'<span class="im2-unpin" data-unpin="'+t.id+'" role="button" aria-label="Unpin">\u2212</span>':"")+'</button>'});
 var pe=$("im2_pins");pe.innerHTML=ph;pe.classList.toggle("im2-wig",ui.pinEdit);
 var rows=f==="deleted"?(S.trash||[]).map(function(x){return x.t}):list.filter(function(t){return!showPins||!t.pinned}),rh="";
 rows.forEach(function(t){var lm=lastMsg(t),snip=searchSnippet(t,q);
  rh+='<li class="im2-row'+(t.unread?" im2-unread":"")+(ui.sel[t.id]?" im2-checked":"")+(cur&&cur.id===t.id&&!isPhone()?" im2-sel":"")+'" data-t="'+t.id+'">'
   +'<div class="im2-row-acts im2-left"><button class="im2-ract" type="button" data-act="unread">'+I.unread+(t.unread?"Read":"Unread")+'</button></div>'
   +'<div class="im2-row-acts"><button class="im2-ract" type="button" data-act="pin">'+I.pin+(t.pinned?"Unpin":"Pin")+'</button><button class="im2-ract" type="button" data-act="mute">'+I.bell+(t.muted?"Unmute":"Mute")+'</button><button class="im2-ract im2-del" type="button" data-act="del">'+I.trash+'Delete</button></div>'
   +'<button class="im2-row-main" type="button">'+(t.unread?'<i class="im2-udot" aria-label="Unread"></i>':"")+'<span class="im2-check">'+(ui.sel[t.id]?I.check:"")+'</span>'+tavatar(t,48)
   +'<span class="im2-rt"><span class="im2-rl1"><span class="im2-rn">'+esc(tname(t))+'</span><span class="im2-rm">'+(t.muted?I.bellx:"")+esc(fmtRow(lastT(t)))+(ui.pinEdit&&!t.pinned?"":I.chevs)+'</span></span>'
   +'<span class="im2-rp">'+(snip||esc(preview(lm)))+'</span></span>'+(ui.pinEdit&&!t.pinned?'<span class="im2-gcirc im2-sm" data-pinadd="'+t.id+'" role="button" aria-label="Pin">'+I.pin+'</span>':"")+'</button></li>'});
 $("im2_rows").innerHTML=rh;
 var em=$("im2_lempty");em.hidden=!!(rows.length||(showPins&&pins.length));
 em.innerHTML=q?"<b>No Results</b>No conversations match \u201C"+esc(ui.q)+"\u201D.":(f==="deleted"?"<b>No Recently Deleted Messages</b>Deleted conversations stay here for 30 days.":"<b>No Conversations</b>"+(f==="all"?"Tap the compose button to start one.":"Nothing in this filter."));
 var fc=$("im2_fchip");
 fc.hidden=f==="all"||!!q;fc.innerHTML=f!=="all"?'<button class="im2-gpill im2-sm" type="button" id="im2_fclear">'+esc(FL[f]||"")+" "+I.xs+'</button>':"";
 $("im2_ltitle").textContent=ui.selMode?(cnt(ui.sel)?cnt(ui.sel)+" Selected":"Select Messages"):ui.pinEdit?"Edit Pins":f!=="all"?FL[f]||"Messages":"Messages";$("im2_rows").classList.toggle("im2-trashlist",f==="deleted");
 $("im2_edit").textContent=ui.selMode||ui.pinEdit?"Done":"Edit";
 $("im2").classList.toggle("im2-selmode",ui.selMode);$("im2_selbar").hidden=!ui.selMode;$("im2_lbar").hidden=ui.selMode;
 $("im2_sel_del").disabled=!cnt(ui.sel);$("im2_sel_read").textContent=cnt(ui.sel)?"Read":"Read All";
 updBadge();
}
function cnt(o){var n=0;for(var k in o)if(o[k])n++;return n}
function updBadge(){var n=S.threads.filter(function(t){return t.unread&&(!cur||t.id!==cur.id)}).length,b=$("im2_bkn");b.hidden=!n;b.textContent=n>99?"99+":n}

/* row swipe (touch + mouse/trackpad drag) */
function closeOpenRow(except){if(ui.openRow&&ui.openRow!==except){var m=ui.openRow.querySelector(".im2-row-main");m.style.transform="";ui.openRow.querySelectorAll(".im2-row-acts").forEach(function(a){a.style.opacity=0});ui.openRow=null}}
function bindRowSwipe(){var list=$("im2_rows"),st=null;
 list.addEventListener("pointerdown",function(e){var row=e.target.closest(".im2-row");if(!row||e.target.closest(".im2-ract")||ui.selMode||S.filter==="deleted"||(e.pointerType==="mouse"&&e.button!==0))return;
  var mn=row.querySelector(".im2-row-main");if(mn._spr){mn._spr.stop=true;mn._spr=null}st={row:row,main:mn,x:e.clientX,y:e.clientY,dx:0,on:false,base:ui.openRow===row?-184:0,id:e.pointerId,vx:0,lv:ui.openRow===row?-184:0,lt:performance.now()}});
 list.addEventListener("pointermove",function(e){if(!st||e.pointerId!==st.id)return;if((LP.fired||D.querySelector(".im2-peekov"))&&!st.on){st=null;return}var dx=e.clientX-st.x,dy=e.clientY-st.y;
  if(!st.on){if(Math.abs(dx)>10&&Math.abs(dx)>Math.abs(dy)*1.3){st.on=true;closeOpenRow(st.row);try{st.main.setPointerCapture(e.pointerId)}catch(_){}st.main.style.transition="none"}else if(Math.abs(dy)>10){st=null;return}else return}
  var v=st.base+dx;if(v<-184)v=-184+(v+184)*.25;if(v>110)v=110+(v-110)*.25;var tn=performance.now();st.vx=st.vx*.4+(v-st.lv)/Math.max(1,tn-st.lt)*1000*.6;st.lv=v;st.lt=tn;st.dx=v;st.main.style.transform="translate3d("+v+"px,0,0)";
  st.row.querySelector(".im2-row-acts:not(.im2-left)").style.opacity=v<0?clamp(-v/120,0,1):0;st.row.querySelector(".im2-left").style.opacity=v>0?clamp(v/80,0,1):0});
 function settle(s,target,after){var m=s.main;m.style.transition="none";m._spr=springAnim(s.dx-target,clamp(s.vx,-3000,3000),function(x){var p=target+x;m.style.transform=p?"translate3d("+p.toFixed(2)+"px,0,0)":""},{done:function(){m._spr=null;m.style.transition="";if(after)after()}})}
 function end(){if(!st)return;var s=st;st=null;if(!s.on)return;s.main.dataset.swiped="1";setTimeout(function(){delete s.main.dataset.swiped},60);
  var t=TH(s.row.dataset.t);if(s.dx>72){t.unread=!t.unread;save();settle(s,0,renderInbox);return}
  var open=s.dx<-70||(s.dx<-24&&s.vx<-650);if(s.vx>650&&s.dx>-150)open=false;if(open){settle(s,-184);ui.openRow=s.row;s.row.querySelector(".im2-row-acts:not(.im2-left)").style.opacity=1}else{settle(s,0);s.row.querySelectorAll(".im2-row-acts").forEach(function(a){a.style.opacity=0});if(ui.openRow===s.row)ui.openRow=null}}
 list.addEventListener("pointerup",end);list.addEventListener("pointercancel",end);
}
function rowAction(t,act){if(act==="pin"){togglePin(t)}else if(act==="mute"){t.muted=!t.muted;toast(t.muted?"Alerts hidden":"Alerts on")}else if(act==="unread"){t.unread=!t.unread}
 else if(act==="del"){deleteConvAlert(t);ui.openRow=null;return}
 ui.openRow=null;save();renderInbox()}
function togglePin(t){if(t.pinned){t.pinned=false;t.pinOrder=99}else{var p=S.threads.filter(function(x){return x.pinned});if(p.length>=9){pinLimitAlert();return}t.pinned=true;t.pinOrder=p.length?Math.max.apply(null,p.map(function(x){return x.pinOrder}))+1:0}Snd.play("pin");save();renderInbox()}
function deleteThread(t){S.threads=S.threads.filter(function(x){return x!==t});S.trash=S.trash||[];S.trash.unshift({t:t,at:now()});if(S.trash.length>40)S.trash.length=40;t.pinned=false;Snd.play("del");if(cur===t){cur=null;if(isPhone())setPane("list");renderChat()}save();renderInbox()}

function bindInbox(){
 $("im2_pins").addEventListener("click",function(e){var u=e.target.closest("[data-unpin]");if(u){e.stopPropagation();togglePin(TH(u.dataset.unpin));return}
  var p=e.target.closest(".im2-pin");if(!p)return;if(ui.pinEdit)return;openThread(p.dataset.t,true)});
 bindLongPress($("im2_pins"),".im2-pin",function(el){peekThread(TH(el.dataset.t),el.querySelector(".im2-av")||el,"pin")},{up:true,skip:function(){return ui.pinEdit||ui.selMode}});
 bindLongPress($("im2_rows"),".im2-row-main",function(el){var row=el.closest(".im2-row");peekThread(TH(row.dataset.t),el,"row")},{skip:function(el){return ui.selMode||ui.pinEdit||S.filter==="deleted"||!!ui.openRow||!!el.dataset.swiped}});
 $("im2_rows").addEventListener("click",function(e){var a=e.target.closest(".im2-ract");var row=e.target.closest(".im2-row");if(!row)return;
  if(S.filter==="deleted"){var x=(S.trash||[]).filter(function(y){return y.t.id===row.dataset.t})[0];if(x)recoverAlert(x);return}var t=TH(row.dataset.t);if(!t)return;
  if(a){rowAction(t,a.dataset.act);return}var pa=e.target.closest("[data-pinadd]");if(pa){togglePin(t);return}
  var main=e.target.closest(".im2-row-main");if(!main||main.dataset.swiped)return;if(ui.openRow){closeOpenRow();return}
  if(ui.selMode){ui.sel[t.id]=!ui.sel[t.id];renderInbox();return}if(ui.pinEdit){togglePin(t);return}openThread(t.id,true)});
 bindRowSwipe();
 $("im2_lscroll").addEventListener("scroll",function(){closeOpenRow()},{passive:true});
 var q=$("im2_q");q.addEventListener("input",function(){ui.q=q.value;$("im2_qx").hidden=!q.value;renderInbox()});
 q.addEventListener("keydown",function(e){if(e.key==="Escape"){q.value="";ui.q="";$("im2_qx").hidden=true;renderInbox();q.blur()}});
 $("im2_qx").addEventListener("click",function(e){e.preventDefault();q.value="";ui.q="";$("im2_qx").hidden=true;renderInbox();q.focus()});
 $("im2_compose").addEventListener("click",function(){newMessageSheet()});
 $("im2_edit").addEventListener("click",function(e){if(ui.selMode||ui.pinEdit){ui.selMode=false;ui.pinEdit=false;ui.sel={};renderInbox();return}
  popover(e.currentTarget,[{ic:I.sel,t:"Select Messages",fn:function(){ui.selMode=true;ui.sel={};renderInbox()}},{ic:I.pin,t:"Edit Pins",fn:function(){ui.pinEdit=true;renderInbox()}},
   {ic:I.person,t:"Show Contacts",fn:function(){contactsSheet()}},{ic:Snd.on?I.sound:I.soundoff,t:Snd.on?"Sounds: On":"Sounds: Off",fn:function(){Snd.set(!Snd.on);toast(Snd.on?"Sounds on":"Sounds off")}},"-",{ic:I.reset,t:"Reset Demo",danger:true,fn:function(){confirmSheet("Reset the demo?","All conversations go back to the starting sample data.","Reset Demo",function(){try{localStorage.removeItem(KEY)}catch(_){}S=seed();cur=null;ui.sel={};renderInbox();if(!isPhone())openThread(visibleThreads()[0].id,false);else{setPane("list");renderChat()}toast("Demo reset")})}}],"left")});
 $("im2_filter").addEventListener("click",function(e){filterMenu(e.currentTarget)});
 $("im2_fchip").addEventListener("click",function(e){if(e.target.closest("#im2_fclear")){S.filter="all";save();renderInbox()}});
 $("im2_sel_read").addEventListener("click",function(){var any=cnt(ui.sel);S.threads.forEach(function(t){if(!any||ui.sel[t.id])t.unread=false});ui.sel={};ui.selMode=false;save();renderInbox()});
 $("im2_sel_del").addEventListener("click",function(){var n=cnt(ui.sel);confirmSheet("Delete "+n+" conversation"+(n>1?"s":"")+"?","They will be removed from this device.","Delete",function(){S.threads.filter(function(t){return ui.sel[t.id]}).forEach(deleteThread);ui.sel={};ui.selMode=false;renderInbox()})});
}

/* ---------------------------------------------------------------- conversation */
function setPane(p,anim){var a=$("im2");if(anim!==false&&!REDUCED){a.classList.add("im2-anim");clearTimeout(setPane.t);setPane.t=setTimeout(function(){a.classList.remove("im2-anim")},560)}
 $("im2_chat").style.transform="";$("im2_list").style.transform="";$("im2_list").style.filter="";a.dataset.pane=p}
function openThread(id,anim){var t=TH(id);if(!t)return;if(cur&&cur!==t)stashDraft();cur=t;t.unread=false;ui.reply=null;ui.editing=null;ui.tsel=false;ui.tselIds={};closeTSearch();
 $("im2_ta").value=t.draft||"";autoGrow();save();renderChat(true);renderInbox();if(isPhone())setPane("chat",anim);
 try{history.replaceState(null,"","#t="+encodeURIComponent(t.id))}catch(_){}}
function stashDraft(){if(cur){cur.draft=$("im2_ta").value;save()}}
function closeThread(){stashDraft();setPane("list");try{history.replaceState(null,"",location.pathname)}catch(_){}renderInbox()}

function renderHeader(){var t=cur;if(!t)return;$("im2_hav").outerHTML=tavatar(t,46,"im2-av-hd").replace('class="im2-av','id="im2_hav" class="im2-av');
 $("im2_hname").textContent=isGroup(t)?(t.name||t.members.length+" People"):cname(C(t.members[0]));$("im2_hchev").innerHTML=I.chev;
 $("im2_bg").dataset.bg=t.bg||"none";var sms=t.members.some(function(id){var c=C(id);return c&&c.known===false});$("im2_chat").classList.toggle("im2-sms",sms);$("im2_ta").placeholder=sms?"Text Message":"Message";var bl=!isGroup(t)&&C(t.members[0])&&C(t.members[0]).blocked;$("im2_composer").classList.toggle("im2-isblocked",!!bl);$("im2_blocked").hidden=!bl}
function msgBody(m,t){var cls="im2-b",inner="";
 if(m.type==="image"){cls+=" im2-media";inner='<img src="'+esc(m.src)+'" alt="Photo" draggable="false">'}
 else if(m.type==="poll"){cls+=" im2-poll";var tot=0;m.poll.opts.forEach(function(o){tot+=o.v.length});
  inner='<h4>'+esc(m.poll.q)+'</h4><small>Poll \u00B7 '+tot+' vote'+(tot===1?"":"s")+'</small>'+m.poll.opts.map(function(o,i){var mine=o.v.indexOf("me")>=0,p=tot?Math.round(o.v.length/tot*100):0;
   return'<button class="im2-popt'+(mine?" im2-voted":"")+'" type="button" data-vote="'+i+'" style="--p:'+p+'%"><b></b><span>'+esc(o.t)+'</span><em>'+o.v.length+'</em></button>'}).join("")}
 else if(m.type==="loc"){cls+=" im2-loc";inner=mapSvg(m.id)+'<div>'+esc(m.loc.name)+'<span>'+esc(m.loc.addr)+'</span></div>'}
 else if(m.type==="audio"){cls+=" im2-aud";var bars="",seedv=0;for(var k=0;k<m.id.length;k++)seedv+=m.id.charCodeAt(k);for(var b=0;b<26;b++){var h=6+Math.abs(Math.sin(seedv+b*1.7))*20;bars+='<i style="height:'+h.toFixed(0)+'px"></i>'}
  inner='<button class="im2-aplay" type="button" data-play aria-label="Play">'+I.play+'</button><span class="im2-wave">'+bars+'</span><span class="im2-adur">'+fmtDur(m.aud.dur)+'</span>'}
 else{if(isEmojiOnly(m.text))cls+=" im2-emoji";inner=linkify(m.text)}
 return{cls:cls,inner:inner}}
function fmtDur(s){s=Math.round(s);return Math.floor(s/60)+":"+("0"+s%60).slice(-2)}
function mapSvg(id){return'<svg viewBox="0 0 250 130" aria-hidden="true"><rect width="250" height="130" fill="#1b1b1d"/><g stroke="#2e2e31" stroke-width="10" fill="none"><path d="M-10 92L260 40"/><path d="M70-10L120 140"/><path d="M180-10L160 140"/></g><g stroke="#3d3d41" stroke-width="3" fill="none"><path d="M-10 30h270M-10 115h270M30-10v150M215-10v150"/></g><path d="M0 70C60 60 90 100 250 80" stroke="#4a4a4f" stroke-width="16" fill="none" opacity=".5"/><circle cx="125" cy="62" r="20" fill="rgba(255,255,255,.12)"/><path d="M125 74s-11-10-11-18a11 11 0 0 1 22 0c0 8-11 18-11 18z" fill="#fff"/><circle cx="125" cy="56" r="4" fill="#1b1b1d"/></svg>'}
function renderChat(jump){var chat=$("im2_chat"),inner=$("im2_inner");chat.classList.toggle("im2-empty",!cur);if(!cur){inner.innerHTML="";return}
 renderHeader();var t=cur,ms=t.msgs,h="",lastOut=-1,grp=isGroup(t);chat.classList.toggle("im2-grp",grp);chat.classList.toggle("im2-tsel",ui.tsel);
 for(var j=ms.length-1;j>=0;j--)if(ms[j].from==="me"&&!ms[j].unsent){lastOut=j;break}
 if(!ms.length)h+='<div class="im2-note">'+esc(isGroup(t)?"New group conversation":"New conversation with "+tname(t))+'</div>';
 for(var i=0;i<ms.length;i++){var m=ms[i],p=ms[i-1],nx=ms[i+1],div=!p||m.t-p.t>HOUR;
  if(div)h+='<div class="im2-divider">'+fmtDiv(m.t)+'</div>';
  if(m.unsent){h+='<div class="im2-note" data-id="'+m.id+'">'+(m.from==="me"?"You unsent a message.":esc(first(C(m.from)))+" unsent a message.")+'</div>';continue}
  var gap=div||!p||p.from!==m.from||m.t-p.t>2*MIN||p.unsent,tail=!nx||nx.from!==m.from||nx.t-m.t>2*MIN||nx.t-m.t>HOUR||nx.unsent,o=m.from==="me",bd=msgBody(m,t),hastb=m.tb&&m.tb.length;
  h+='<div class="im2-m '+(o?"im2-o":"im2-i")+(gap?" im2-gap":"")+(hastb?" im2-hastb":"")+(ui.tselIds[m.id]?" im2-checked":"")+(m.id===ui.launchId?" im2-launch":"")+(m.id===ui.arriveId?" im2-arrive":"")+'" data-id="'+m.id+'">'
   +'<span class="im2-mck">'+(ui.tselIds[m.id]?I.check:"")+'</span>';
  if(grp&&!o&&gap)h+='<div class="im2-sender">'+esc(first(C(m.from)))+'</div>';
  if(grp&&!o&&tail)h+=avatar(C(m.from),"im2-mav");
  h+='<div class="im2-slide">';
  if(m.reply){var rm=findMsg(m.reply);h+='<button class="im2-qt" type="button" data-jump="'+esc(m.reply)+'"><span>'+esc(rm?preview(rm):"Original message deleted")+'</span><i></i></button>'}
  h+='<div class="'+bd.cls+'" data-b="'+m.id+'">'+bd.inner+(tail&&bd.cls.indexOf("im2-emoji")<0&&m.type!=="image"?I.tail:"");
  if(hastb){h+='<span class="im2-tbs">';m.tb.forEach(function(x){h+='<span class="im2-tb'+(x.by==="me"?" im2-mine":"")+(ui.lastPop===m.id+x.by?" im2-pop":"")+'" title="'+esc(x.by==="me"?"You":first(C(x.by)))+'">'+x.e+'</span>'});h+='</span>'}
  h+='</div>';
  var rc=replyCount(m.id);if(rc)h+='<button class="im2-replycount" type="button" data-jump="'+esc(rc.id)+'">'+rc.n+(rc.n===1?" Reply":" Replies")+'</button>';
  if(m.hist&&m.hist.length){h+='<button class="im2-edited" type="button" data-hist="'+m.id+'">Edited</button>';if(ui.histOpen===m.id)h+='<div class="im2-hist">'+m.hist.map(function(x){return'<span>'+esc(x)+'</span>'}).join("")+'</div>'}
  if(i===lastOut&&o)h+='<div class="im2-rcpt">'+(m.status==="read"&&t.readRcpt!==false||m.status==="read"?"<b>Read</b> "+fmtTime(m.readAt||m.t):m.status==="sending"?"Sending\u2026":"Delivered")+'</div>';
  h+='</div><span class="im2-ts">'+fmtTime(m.t)+'</span></div>'}
 (t.sched||[]).forEach(function(s){h+='<div class="im2-m im2-o im2-gap im2-sched" data-sid="'+s.id+'"><div class="im2-slide"><div class="im2-b">'+linkify(s.text)+'</div>'
  +'<div class="im2-schedmeta"><span>'+I.clock.replace('width="20" height="20"','width="12" height="12" style="display:inline;vertical-align:-2px"')+' Send Later \u00B7 '+esc(fmtWhen(s.at))+'</span>'
  +'<button class="im2-gpill im2-sm" type="button" data-sedit="'+s.id+'">Edit</button><button class="im2-gpill im2-sm" type="button" data-snow="'+s.id+'">Send Now</button><button class="im2-gpill im2-sm im2-danger" type="button" data-scancel="'+s.id+'">Cancel</button></div></div></div>'});
 if(ui.pending[t.id]==="typing"){var who=ui.typingFrom||t.members[0];h+='<div class="im2-m im2-i im2-gap im2-typing im2-arrive">'+(grp?avatar(C(who),"im2-mav"):"")+'<div class="im2-slide"><div class="im2-b"><i></i><i></i><i></i>'+I.tail+'</div></div></div>'}
 var sc=$("im2_scroll"),atBottom=sc.scrollHeight-sc.scrollTop-sc.clientHeight<80,prev=!jump&&atBottom&&!REDUCED?snapRows(inner):null;inner.innerHTML=h;ui.launchId=null;ui.arriveId=null;ui.lastPop=null;
 if(jump||atBottom){if(jump||prev||REDUCED)pinBottom();else scrollBottom(true)}Phys.index();if(prev)Phys.flip(prev);launchFrom();updDown()}
function rowKey(el){return el.getAttribute("data-id")||el.getAttribute("data-sid")||(el.className.indexOf("im2-typing")>=0?"~typing":"~"+el.className+"|"+el.textContent.slice(0,48))}
function snapRows(inner){var m={};for(var i=0;i<inner.children.length;i++){var el=inner.children[i];m[rowKey(el)]=el.getBoundingClientRect().top}return m}
/* instant pin to the bottom (messages stay bottom-anchored; the spring FLIP supplies the motion) */
function pinBottom(){var sc=$("im2_scroll");sc._prog=performance.now();sc.scrollTop=sc.scrollHeight;Phys.lastTop=sc.scrollTop}
/* the sent bubble rises out of the text field and settles into its slot */
function launchFrom(){var row=$("im2_inner").querySelector(".im2-m.im2-launch");if(!row)return;if(REDUCED){row.classList.remove("im2-launch");return}
 var b=row.querySelector(".im2-b"),f=$("im2_field");if(!b||!f)return;var br=b.getBoundingClientRect(),fr=f.getBoundingClientRect();
 var ly=clamp(fr.top-br.top,0,220),lx=clamp((fr.left+14)-br.left,-140,0)*.5;b.style.setProperty("--ly",ly.toFixed(1)+"px");b.style.setProperty("--lx",lx.toFixed(1)+"px");row.classList.add("im2-go")}
function replyCount(id){var n=0,last=null;cur.msgs.forEach(function(m){if(m.reply===id&&!m.unsent){n++;last=m}});return n?{n:n,id:last.id}:null}
function findMsg(id){if(!cur)return null;for(var i=0;i<cur.msgs.length;i++)if(cur.msgs[i].id===id)return cur.msgs[i];return null}
function scrollBottom(smooth){var sc=$("im2_scroll");var go=function(){var top=sc.scrollHeight-sc.clientHeight;if(smooth&&!REDUCED&&sc.scrollTo)sc.scrollTo({top:top,behavior:"smooth"});else sc.scrollTop=top};go();requestAnimationFrame(go)}
function updDown(){var sc=$("im2_scroll");$("im2_down").hidden=sc.scrollHeight-sc.scrollTop-sc.clientHeight<420}

/* ---------------------------------------------------------------- spring physics ("gel" scrolling) */
/* Every message row hangs on its own damped spring (response .40s, damping .72). Scrolling pushes rows
   in the scroll direction in proportion to their distance from the finger, so bubbles fan out a few px (max 11)
   and settle back together, the way Messages feels. Rows near the finger stay glued to it. */
var Phys={k:SPR.k,c:SPR.c,cap:11,gain:.42,rows:[],raf:0,lastTop:0,lastT:0,ay:null,sc:null,frames:0,
 index:function(){var sc=$("im2_scroll");this.sc=sc;this.rows=[].slice.call($("im2_inner").children).map(function(el){return{el:el,x:0,v:0,top:el.offsetTop,h:el.offsetHeight,w:""}});this.lastTop=sc.scrollTop},
 kick:function(delta){if(REDUCED||!this.rows.length||!this.sc)return;var sc=this.sc,r=sc.getBoundingClientRect(),st=sc.scrollTop,vh=sc.clientHeight;delta=clamp(delta,-60,60);
  var ay=this.ay!=null?this.ay-r.top:(delta>0?vh*.12:vh*.88);
  for(var i=0;i<this.rows.length;i++){var o=this.rows[i],cy=o.top+o.h/2-st;if(cy<-300||cy>vh+300)continue;var res=Math.min(Math.abs(cy-ay)/700,1),lim=this.cap*res+.5,nx=o.x+delta*res*this.gain;
   if(Math.abs(nx)>lim)nx=Math.abs(o.x)>lim?o.x:clamp(nx,-lim,lim);o.x=nx}
  this.run()},
 /* FLIP: rows that moved because content changed start at their old screen position and spring home */
 flip:function(prev){if(REDUCED||!prev)return;var r=this.sc.getBoundingClientRect(),vh=this.sc.clientHeight,n=0;
  for(var i=0;i<this.rows.length;i++){var o=this.rows[i],y0=prev[rowKey(o.el)];if(y0==null)continue;var y=o.el.getBoundingClientRect().top,d=y0-y;
   if(Math.abs(d)<.5||y>r.bottom+120||y<r.top-vh)continue;var res=clamp((r.bottom-y)/vh,0,1);o.x=d*(1+.12*res);o.v=0;n++}
  if(n)this.run()},
 run:function(){if(!this.raf){this.lastT=performance.now();this.raf=requestAnimationFrame(this.step)}},
 step:function(ts){var P=Phys,dt=Math.min(Math.max(ts-P.lastT,0)/1000,.05),moving=false;P.lastT=ts;P.frames++;var sub=Math.ceil(dt*240)||1,h=dt/sub;
  for(var i=0;i<P.rows.length;i++){var o=P.rows[i];if(o.x===0&&o.v===0)continue;for(var s=0;s<sub;s++){var a=-P.k*o.x-P.c*o.v;o.v+=a*h;o.x+=o.v*h}
   if(Math.abs(o.x)<.05&&Math.abs(o.v)<.6){o.x=0;o.v=0}else moving=true;var w=o.x?"translate3d(0,"+o.x.toFixed(2)+"px,0)":"";if(w!==o.w){o.el.style.transform=w;o.w=w}}
  P.raf=moving?requestAnimationFrame(P.step):0}
};
/* rubber-band overscroll at both ends of a scroller (thread + inbox). Real iOS uses its native bounce on touch;
   the wheel/trackpad path and non-iOS touch screens get this one (iOS formula: (1 - 1/(d*.55/dim + 1)) * dim). */
function Edge(sc,inner){var e={x:0,raw:0,anim:null,wt:0,touch:false,lastSt:sc.scrollTop,lastT:0,vel:0};
 function set(x){e.x=x;inner.style.transform=x?"translate3d(0,"+x.toFixed(2)+"px,0)":""}
 function rb(d){var dim=sc.clientHeight||600,sg=d<0?-1:1;d=Math.abs(d);return sg*(1-1/(d*.55/dim+1))*dim}
 function stop(){if(e.anim){e.anim.stop=true;e.anim=null}}
 function atTop(){return sc.scrollTop<=0}function atBot(){return sc.scrollTop>=sc.scrollHeight-sc.clientHeight-1}
 e.pull=function(raw){stop();e.raw=raw;set(REDUCED?0:rb(raw))};
 e.release=function(v){stop();e.raw=0;if(!e.x&&!v)return;e.anim=springAnim(e.x,v||0,set,{k:SPR.k,c:SPR.crit,done:function(){e.anim=null}})};
 sc.addEventListener("wheel",function(ev){if(REDUCED||ev.ctrlKey||Math.abs(ev.deltaX)>Math.abs(ev.deltaY))return;var dy=ev.deltaY*(ev.deltaMode===1?16:1)*.6;
  if(!e.raw&&!((atTop()&&dy<0)||(atBot()&&dy>0)))return;var nr=e.raw-dy;if(e.raw&&nr*e.raw<=0){e.release(0);return}
  e.pull(clamp(nr,-900,900));clearTimeout(e.wt);e.wt=setTimeout(function(){e.release(0)},110)},{passive:true});
 if(!IOS_NATIVE_BOUNCE){var org=null,base=0,ly=0,lt=0,tv=0;
  var side=0;
  sc.addEventListener("touchstart",function(ev){if(ev.touches.length!==1)return;e.touch=true;org=null;base=0;side=0;var y=ev.touches[0].clientY;
   if(e.x){side=e.x>0?1:-1;base=side*rb.inv(Math.abs(e.x));stop();org=y}ly=y;lt=performance.now();tv=0},{passive:true});
  sc.addEventListener("touchmove",function(ev){if(!e.touch||REDUCED)return;var y=ev.touches[0].clientY,t=performance.now(),py=ly;tv=(y-ly)/Math.max(1,t-lt)*1000;ly=y;lt=t;
   if(org==null){if(atTop()&&y>py)side=1;else if(atBot()&&y<py)side=-1;else return;org=py;base=0}
   var raw=base+(y-org);if(raw*side<=0){org=null;base=0;e.pull(0);return}e.pull(raw)},{passive:true});
  var tend=function(){if(!e.touch)return;e.touch=false;org=null;if(e.x)e.release(clamp(tv,-2400,2400)*.25)};sc.addEventListener("touchend",tend,{passive:true});sc.addEventListener("touchcancel",tend,{passive:true});
  /* a momentum fling that runs into either end bounces past it and springs back */
  sc.addEventListener("scroll",function(){var t=performance.now(),st=sc.scrollTop,dt=Math.max(1,t-(e.lastT||t-16));var v=(st-e.lastSt)/dt*1000;e.lastSt=st;e.lastT=t;
   if(sc._prog&&t-sc._prog<180){e.vel=0;return}e.vel=v*.4+e.vel*.6;
   if(!e.touch&&!e.x&&Math.abs(e.vel)>500&&(atTop()&&e.vel<0||atBot()&&e.vel>0)){var v0=-clamp(e.vel,-3000,3000)*.12;e.vel=0;e.anim=springAnim(0,v0,set,{k:SPR.k,c:SPR.crit,done:function(){e.anim=null}})}},{passive:true})}
 rb.inv=function(y){var dim=sc.clientHeight||600;y=Math.min(y,dim*.98);return (1/(1-y/dim)-1)*dim/.55};
 return e}
var Edges={};
function bindPhysics(){var sc=$("im2_scroll");
 if(!IOS_NATIVE_BOUNCE)D.documentElement.classList.add("im2-jsbounce");
 Edges.thread=Edge(sc,$("im2_inner"));var ls=$("im2_lscroll");if(ls)Edges.inbox=Edge(ls,ls.querySelector(".im2-linner"));
 sc.addEventListener("scroll",function(){var st=sc.scrollTop,d=st-Phys.lastTop;Phys.lastTop=st;sc._atBot=sc.scrollHeight-st-sc.clientHeight<24;if(d&&!(sc._prog&&performance.now()-sc._prog<180))Phys.kick(d);updDown()},{passive:true});
 /* keyboard / rotation / composer growth: a thread that was at the bottom stays pinned to it */
 sc._atBot=true;if(W.ResizeObserver){var lastH=sc.clientHeight;new ResizeObserver(function(){var h=sc.clientHeight;if(h!==lastH){lastH=h;if(cur&&sc._atBot)pinBottom();Phys.index()}}).observe(sc)}
 sc.addEventListener("pointermove",function(e){if(e.pointerType==="mouse")Phys.ay=e.clientY},{passive:true});
 sc.addEventListener("mouseleave",function(){Phys.ay=null});
 sc.addEventListener("touchstart",function(e){Phys.ay=e.touches[0].clientY},{passive:true});
 sc.addEventListener("touchmove",function(e){Phys.ay=e.touches[0].clientY},{passive:true});
 sc.addEventListener("touchend",function(e){if(!e.touches.length)Phys.ay=null},{passive:true});
 W.addEventListener("resize",function(){if(cur)Phys.index()});
 $("im2_down").addEventListener("click",function(){scrollBottom(true)});
}

/* finger-tracked swipe-left reveals every timestamp; left-edge swipe goes back (phones) */
function bindChatGestures(){var chat=$("im2_chat"),sc=$("im2_scroll"),g=null,hx=0,ht=0;
 function setSw(v){chat.style.setProperty("--im2-sw",v+"px")}
 sc.addEventListener("pointerdown",function(e){if(e.pointerType==="mouse"&&e.button!==0)return;var edge=isPhone()&&e.clientX<28;if(!edge&&e.target.closest("button,a,.im2-popt"))return;g={x:e.clientX,y:e.clientY,id:e.pointerId,mode:null,edge:edge}});
 chat.addEventListener("pointerdown",function(e){if(!isPhone()||e.clientX>=28||e.target.closest("#im2_scroll"))return;g={x:e.clientX,y:e.clientY,id:e.pointerId,mode:null,edge:true}});
 W.addEventListener("pointermove",function(e){if(!g||e.pointerId!==g.id)return;var dx=e.clientX-g.x,dy=e.clientY-g.y;
  if(!g.mode){if(Math.abs(dx)<10||Math.abs(dx)<Math.abs(dy)*1.2){if(Math.abs(dy)>12)g=null;return}
   g.mode=g.edge&&dx>0?"back":dx<0?"ts":null;if(!g.mode){g=null;return}cancelLP();if(g.mode==="ts")chat.classList.add("im2-swiping");else{$("im2").classList.remove("im2-anim")}g.t0=performance.now()}
  if(g.mode==="ts"){var v=-dx;v=v>72?72+(v-72)*.2:Math.max(0,v);setSw(v)}
  else{var w=W.innerWidth,p=clamp(dx,0,w);$("im2_chat").style.transform="translate3d("+p+"px,0,0)";$("im2_list").style.transform="translate3d("+(-28+28*p/w)+"%,0,0)";$("im2_list").style.filter="brightness("+(.55+.45*p/w)+")";g.dx=dx}});
 chat.addEventListener("click",function(e){if(chat._eat&&performance.now()-chat._eat<350){e.stopPropagation();e.preventDefault()}},true);
 function up(e){if(!g||(e&&e.pointerId!==g.id))return;var s=g;g=null;if(s.mode)chat._eat=performance.now();if(s.mode==="ts"){chat.classList.remove("im2-swiping");setSw(0)}
  else if(s.mode==="back"){var vel=s.dx/Math.max(1,performance.now()-s.t0);if(s.dx>W.innerWidth*.35||vel>.6)closeThread();else setPane("chat")}}
 W.addEventListener("pointerup",up);W.addEventListener("pointercancel",up);
 /* trackpad horizontal two-finger swipe */
 sc.addEventListener("wheel",function(e){if(Math.abs(e.deltaX)<=Math.abs(e.deltaY))return;hx=clamp(hx+e.deltaX*.6,0,72);chat.classList.add("im2-swiping");setSw(hx);clearTimeout(ht);ht=setTimeout(function(){hx=0;chat.classList.remove("im2-swiping");setSw(0)},160)},{passive:true});
}

/* long-press / double-click / right-click opens the Tapback + action menu */
/* the finger that long-pressed is still down when the menu opens: its lift must not "click" whatever is now under it */
var lpHold=false,lpLift=0;W.addEventListener("pointerup",function(e){if(lpHold){lpHold=false;lpLift=performance.now()}if(e.pointerType==="mouse")LP.fired=false},true);W.addEventListener("pointercancel",function(){if(lpHold){lpHold=false;lpLift=performance.now()}},true);
function bindMsgPress(){var inner=$("im2_inner");
 bindLongPress(inner,".im2-b[data-b]",function(b,target){var a=target&&target.closest&&target.closest("a[href]");openCtx(b.dataset.b,{link:a?a.href:null})},{skip:function(b,target){return ui.tsel||!!(target&&target.closest&&target.closest("[data-vote],[data-play]"))}});
 inner.addEventListener("dblclick",function(e){var b=e.target.closest(".im2-b[data-b]");if(!b||e.target.closest("[data-vote],[data-play]"))return;e.preventDefault();openCtx(b.dataset.b)});
 inner.addEventListener("click",function(e){var el;
  if(ui.tsel){var row=e.target.closest(".im2-m[data-id]");if(row){var id=row.dataset.id;ui.tselIds[id]=!ui.tselIds[id];renderChat();updTSel()}return}
  if((el=e.target.closest("[data-jump]"))){jumpTo(el.dataset.jump);return}
  if((el=e.target.closest("[data-vote]"))){vote(el.closest("[data-b]").dataset.b,+el.dataset.vote);return}
  if((el=e.target.closest("[data-play]"))){playAudio(el);return}
  if((el=e.target.closest("[data-hist]"))){ui.histOpen=ui.histOpen===el.dataset.hist?null:el.dataset.hist;renderChat();return}
  if((el=e.target.closest("[data-snow]"))){sendScheduled(el.dataset.snow);return}
  if((el=e.target.closest("[data-scancel]"))){cur.sched=cur.sched.filter(function(s){return s.id!==el.dataset.scancel});save();renderChat();toast("Scheduled message canceled");return}
  if((el=e.target.closest("[data-sedit]"))){var s=cur.sched.filter(function(x){return x.id===el.dataset.sedit})[0];if(s)sendLaterSheet(s);return}
  if((el=e.target.closest(".im2-media img"))){viewImage(el.src);return}});
}
function jumpTo(id){var el=$("im2_inner").querySelector('[data-id="'+id+'"]');if(!el)return;var sc=$("im2_scroll");sc.scrollTo({top:Math.max(0,el.offsetTop-sc.clientHeight/2+el.offsetHeight/2),behavior:REDUCED?"auto":"smooth"});
 var b=el.querySelector(".im2-b");if(b){b.classList.remove("im2-flash");void b.offsetWidth;b.classList.add("im2-flash")}}
function vote(mid,i){var m=findMsg(mid);if(!m)return;m.poll.opts.forEach(function(o,k){var j=o.v.indexOf("me");if(k===i){if(j>=0)o.v.splice(j,1);else o.v.push("me")}});save();renderChat()}
function playAudio(btn){var b=btn.closest(".im2-b"),m=findMsg(b.dataset.b),bars=b.querySelectorAll(".im2-wave i"),dur=b.querySelector(".im2-adur");if(ui.audio){var a=ui.audio;clearInterval(a.iv);a.btn.innerHTML=I.play;a.bars.forEach(function(x){x.classList.remove("on")});a.dur.textContent=fmtDur(a.total);ui.audio=null;if(a.btn===btn)return}
 var t0=performance.now(),total=m.aud.dur;btn.innerHTML=I.pause;ui.audio={btn:btn,bars:[].slice.call(bars),dur:dur,total:total,iv:setInterval(function(){var p=(performance.now()-t0)/1000/total;
  if(p>=1){clearInterval(ui.audio.iv);btn.innerHTML=I.play;bars.forEach(function(x){x.classList.remove("on")});dur.textContent=fmtDur(total);ui.audio=null;return}
  var n=Math.floor(p*bars.length);bars.forEach(function(x,k){x.classList.toggle("on",k<=n)});dur.textContent=fmtDur(total*(1-p))},80)}}

/* ---------------------------------------------------------------- composer + sending */
function autoGrow(){var ta=$("im2_ta");ta.style.height="auto";ta.style.height=Math.min(ta.scrollHeight,132)+"px";$("im2_field").classList.toggle("im2-has",!!ta.value.trim()||!!ui.rec)}
function setCtx(html){var c=$("im2_ctx");if(html){c.hidden=false;$("im2_ctxt").innerHTML=html;$("im2_chat").classList.add("im2-ctxon")}else{c.hidden=true;$("im2_chat").classList.remove("im2-ctxon")}}
function startReply(m){ui.editing=null;ui.reply=m.id;setCtx("Replying to <b>"+esc(m.from==="me"?"yourself":first(C(m.from)))+"</b>: "+esc(preview(m)));$("im2_ta").focus()}
function startEdit(m){ui.reply=null;ui.editing=m.id;setCtx("<b>Editing</b> message");var ta=$("im2_ta");ta.value=m.text;autoGrow();ta.focus()}
function pushMsg(t,m,mine){t.msgs.push(m);if(mine){ui.launchId=m.id;if(m.from==="me")Snd.play("send")}else{ui.arriveId=m.id;if(cur!==t)t.unread=true;else if(m.from!=="me"&&(!isPhone()||$("im2").dataset.pane==="chat")&&D.visibilityState!=="hidden")Snd.play("receive")}save();if(cur===t)renderChat();renderInbox()}
function send(){var ta=$("im2_ta"),txt=ta.value.replace(/\s+$/,"");if(ui.rec){finishRec();return}if(!cur||!txt.trim())return;
 if(ui.editing){var m=findMsg(ui.editing);if(m&&m.text!==txt){m.hist=m.hist||[];m.hist.unshift(m.text);m.text=txt}ui.editing=null;setCtx(null);ta.value="";autoGrow();cur.draft="";save();renderChat();return}
 var msg={id:uid("m"),from:"me",t:now(),type:"text",text:txt,tb:[],status:"delivered"};if(ui.reply){msg.reply=ui.reply;ui.reply=null;setCtx(null)}
 ta.value="";cur.draft="";autoGrow();pushMsg(cur,msg,true);scrollBottom(true);autoReply(cur)}
function sendRich(m){if(!cur)return;m.id=uid("m");m.from="me";m.t=now();m.tb=[];m.status="delivered";pushMsg(cur,m,true);scrollBottom(true);autoReply(cur)}
var REPLIES=["Sounds good \uD83D\uDC4D","On my way","Haha yes","Got it, thanks!","Perfect, see you then","Can you call me in 5?","Love that","Wait really? \uD83D\uDE2E","Copy that","I'll check and get back to you","\uD83D\uDE02\uD83D\uDE02","Deal"];
function autoReply(t){if(ui.pending[t.id])return;var who=t.members[Math.floor(Math.random()*t.members.length)],c=C(who);if(!c||c.blocked||c.known===false)return;
 ui.pending[t.id]="wait";setTimeout(function(){var lm=null;for(var i=t.msgs.length-1;i>=0;i--)if(t.msgs[i].from==="me"&&!t.msgs[i].unsent){lm=t.msgs[i];break}
  if(lm&&lm.status!=="read"){lm.status="read";lm.readAt=now()}ui.pending[t.id]="typing";ui.typingFrom=who;if(cur===t)renderChat();
  setTimeout(function(){delete ui.pending[t.id];pushMsg(t,{id:uid("m"),from:who,t:now(),type:"text",text:REPLIES[Math.floor(Math.random()*REPLIES.length)],tb:[]},false)},1500+Math.random()*900)},900)}
/* audio "recording" from the mic button */
function startRec(){if(!cur)return;ui.rec={t0:now()};var ta=$("im2_ta");ta.value="";ta.placeholder="Recording  0:00";ta.readOnly=true;autoGrow();setCtx('<b>Recording</b> \u2014 tap the arrow to send');
 ui.rec.iv=setInterval(function(){$("im2_ta").placeholder="Recording  "+fmtDur((now()-ui.rec.t0)/1000)},250)}
function stopRec(){if(!ui.rec)return;clearInterval(ui.rec.iv);var r=ui.rec;ui.rec=null;var ta=$("im2_ta");ta.placeholder=cur&&$("im2_chat").classList.contains("im2-sms")?"Text Message":"Message";ta.readOnly=false;setCtx(null);autoGrow();return r}
function finishRec(){var r=stopRec();if(!r)return;sendRich({type:"audio",aud:{dur:Math.max(1,Math.round((now()-r.t0)/1000))}})}
/* scheduled (Send Later) */
function sendScheduled(sid){var t=null,s=null;S.threads.forEach(function(th){(th.sched||[]).forEach(function(x){if(x.id===sid){t=th;s=x}})});if(!s)return;
 t.sched=t.sched.filter(function(x){return x!==s});var m={id:uid("m"),from:"me",t:now(),type:"text",text:s.text,tb:[],status:"delivered"};pushMsg(t,m,cur===t);if(cur===t)scrollBottom(true)}
setInterval(function(){if(!S)return;S.threads.forEach(function(t){(t.sched||[]).slice().forEach(function(s){if(s.at<=now())sendScheduled(s.id)})})},10000);

function bindComposer(){var ta=$("im2_ta");$("im2_send").innerHTML=I.up;$("im2_mic").innerHTML=I.mic;$("im2_plus").innerHTML=I.plus;$("im2_ctx_x").innerHTML=I.xs;
 ta.addEventListener("input",function(){autoGrow();if(cur){cur.draft=ta.value;save()}});
 ta.addEventListener("keydown",function(e){if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&FINE){e.preventDefault();send()}if(e.key==="Escape"){if(ui.reply||ui.editing){ui.reply=null;if(ui.editing){ta.value="";autoGrow()}ui.editing=null;setCtx(null)}}});
 $("im2_send").addEventListener("click",function(e){e.preventDefault();send();if(!FINE)ta.focus()});
 $("im2_send").addEventListener("mousedown",function(e){e.preventDefault()});
 $("im2_mic").addEventListener("click",function(){startRec()});
 $("im2_ctx_x").addEventListener("click",function(){if(ui.rec){stopRec();return}if(ui.editing){ta.value="";autoGrow()}ui.reply=null;ui.editing=null;setCtx(null)});
 $("im2_plus").addEventListener("click",function(e){if(D.querySelector(".im2-plusmenu"))return;plusMenu(e.currentTarget)});
 bindLongPress($("im2_composer"),"#im2_plus",function(el){if(!D.querySelector(".im2-plusmenu")){Snd.play("menu");plusMenu(el)}},{});
 ta.addEventListener("keydown",function(e){if(FINE&&!e.metaKey&&!e.ctrlKey&&(e.key.length===1||e.key==="Backspace"))Snd.play("key")});
 $("im2_back").addEventListener("click",closeThread);$("im2_back").insertAdjacentHTML("afterbegin",I.back);
 $("im2_who").addEventListener("click",function(){if(!cur)return;if(isGroup(cur))groupInfoSheet(cur);else contactCard(C(cur.members[0]),cur)});
 $("im2_unblock").addEventListener("click",function(){var c=C(cur.members[0]);c.blocked=false;save();renderHeader();toast("Contact unblocked")});
 $("im2_file").addEventListener("change",function(){var f=this.files&&this.files[0];this.value="";if(!f)return;readImage(f,function(src){sendRich({type:"image",src:src})})});
 $("im2_down").innerHTML=I.down;
}
function readImage(f,cb){var r=new FileReader();r.onload=function(){var img=new Image();img.onload=function(){var s=Math.min(1,900/Math.max(img.width,img.height)),cv=D.createElement("canvas");cv.width=Math.round(img.width*s);cv.height=Math.round(img.height*s);
 cv.getContext("2d").drawImage(img,0,0,cv.width,cv.height);try{cb(cv.toDataURL("image/jpeg",.8))}catch(e){cb(r.result)}};img.onerror=function(){toast("That file is not a photo")};img.src=r.result};r.readAsDataURL(f)}

/* conversation search + select mode */
var tq={hits:[],i:0};
function openTSearch(){var b=$("im2_tsearch");b.hidden=false;var q=$("im2_tq");q.value="";$("im2_tqn").textContent="";setTimeout(function(){q.focus()},50)}
function closeTSearch(){$("im2_tsearch").hidden=true;D.querySelectorAll(".im2-hit").forEach(function(x){x.classList.remove("im2-hit")});tq={hits:[],i:0}}
function runTSearch(){var q=$("im2_tq").value.trim().toLowerCase();D.querySelectorAll(".im2-hit").forEach(function(x){x.classList.remove("im2-hit")});tq.hits=[];
 if(q&&cur)cur.msgs.forEach(function(m){if(!m.unsent&&(m.text||(m.poll&&m.poll.q)||"").toLowerCase().indexOf(q)>=0)tq.hits.push(m.id)});tq.i=tq.hits.length-1;showHit()}
function showHit(){D.querySelectorAll(".im2-hit").forEach(function(x){x.classList.remove("im2-hit")});$("im2_tqn").textContent=tq.hits.length?(tq.i+1)+"/"+tq.hits.length:($("im2_tq").value?"0":"");
 if(!tq.hits.length)return;var id=tq.hits[tq.i],b=$("im2_inner").querySelector('[data-b="'+id+'"]');if(b){b.classList.add("im2-hit");jumpTo(id)}}
function bindTSearch(){$("im2_tq").addEventListener("input",runTSearch);$("im2_tq_up").innerHTML=I.caretup;$("im2_tq_dn").innerHTML=I.caretdn;
 $("im2_tq_up").addEventListener("click",function(){if(tq.hits.length){tq.i=(tq.i-1+tq.hits.length)%tq.hits.length;showHit()}});
 $("im2_tq_dn").addEventListener("click",function(){if(tq.hits.length){tq.i=(tq.i+1)%tq.hits.length;showHit()}});
 $("im2_tq_done").addEventListener("click",closeTSearch);
 D.querySelectorAll("#im2_tsearch .im2-sic").forEach(function(x){x.innerHTML=I.search})}
function enterTSel(id){ui.tsel=true;ui.tselIds={};if(id)ui.tselIds[id]=true;renderChat();var c=$("im2_composer");var bar=D.createElement("div");bar.className="im2-crow im2-tselbar";bar.id="im2_tselbar";
 bar.innerHTML='<button class="im2-gpill" type="button" data-x>Cancel</button><span style="flex:1"></span><button class="im2-gpill" type="button" data-f>Forward</button><button class="im2-gpill im2-danger" type="button" data-d>Delete</button>';
 c.querySelector(".im2-crow").hidden=true;c.appendChild(bar);updTSel();
 bar.addEventListener("click",function(e){var b=e.target.closest("button");if(!b)return;var ids=Object.keys(ui.tselIds).filter(function(k){return ui.tselIds[k]});
  if(b.hasAttribute("data-x")){exitTSel();return}if(!ids.length)return;
  if(b.hasAttribute("data-d")){cur.msgs=cur.msgs.filter(function(m){return ids.indexOf(m.id)<0});save();exitTSel();renderInbox();return}
  var text=cur.msgs.filter(function(m){return ids.indexOf(m.id)>=0}).map(function(m){return m.type==="text"?m.text:"["+preview(m)+"]"}).join("\n");exitTSel();newMessageSheet(null,text)})}
function updTSel(){var bar=$("im2_tselbar");if(!bar)return;var n=cnt(ui.tselIds);bar.querySelector("[data-f]").disabled=!n;bar.querySelector("[data-d]").disabled=!n}
function exitTSel(){ui.tsel=false;ui.tselIds={};var b=$("im2_tselbar");if(b)b.remove();$("im2_composer").querySelector(".im2-crow").hidden=false;renderChat()}


/* ---------------------------------------------------------------- sounds: original Web Audio synthesis (no recorded or copied audio) */
var SKEY="bn_comms2_sounds";
var Snd={on:true,ctx:null,out:null,log:[],played:[],last:{},primed:false,
 init:function(){try{this.on=localStorage.getItem(SKEY)!=="0"}catch(_){}var self=this;
  ["pointerdown","touchend","keydown","click"].forEach(function(n){D.addEventListener(n,function(){self.unlock()},{capture:true,passive:true})})},
 unlock:function(){if(!this.on)return;var AC=W.AudioContext||W.webkitAudioContext;if(!AC)return;
  if(!this.ctx){try{this.ctx=new AC();this.out=this.ctx.createGain();this.out.gain.value=.85;this.out.connect(this.ctx.destination)}catch(_){this.ctx=null;return}}
  if(this.ctx.state!=="running"){try{var pr=this.ctx.resume();if(pr&&pr.catch)pr.catch(function(){})}catch(_){}}
  if(!this.primed){try{var b=this.ctx.createBuffer(1,1,22050),s=this.ctx.createBufferSource();s.buffer=b;s.connect(this.ctx.destination);s.start(0);this.primed=true}catch(_){}}},
 set:function(v){this.on=!!v;try{localStorage.setItem(SKEY,v?"1":"0")}catch(_){}if(v)this.unlock();syncSoundUI()},
 play:function(n){var t=performance.now();if(this.last[n]&&t-this.last[n]<55)return false;this.last[n]=t;this.log.push(n);if(this.log.length>60)this.log.shift();
  if(!this.on||!this.ctx||this.ctx.state!=="running"||!this["_"+n])return false;try{this["_"+n](this.ctx,this.ctx.currentTime+.005);this.played.push(n);if(this.played.length>60)this.played.shift()}catch(_){return false}return true},
 env:function(g,t,a,pk,d){g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(pk,t+a);g.gain.exponentialRampToValueAtTime(.0001,t+d)},
 osc:function(c,t,ty,f0,f1,d,pk,a){var o=c.createOscillator(),g=c.createGain();o.type=ty;o.frequency.setValueAtTime(f0,t);if(f1!==f0)o.frequency.exponentialRampToValueAtTime(f1,t+d);this.env(g,t,a||.004,pk,d);o.connect(g);g.connect(this.out);o.start(t);o.stop(t+d+.03)},
 noise:function(c,t,d,pk,ty,f0,f1,q){var n=Math.max(1,Math.ceil(c.sampleRate*d)),b=c.createBuffer(1,n,c.sampleRate),x=b.getChannelData(0);for(var i=0;i<n;i++)x[i]=Math.random()*2-1;
  var s=c.createBufferSource(),f=c.createBiquadFilter(),g=c.createGain();s.buffer=b;f.type=ty;f.frequency.setValueAtTime(f0,t);if(f1&&f1!==f0)f.frequency.exponentialRampToValueAtTime(f1,t+d);f.Q.value=q||1;this.env(g,t,.003,pk,d);s.connect(f);f.connect(g);g.connect(this.out);s.start(t);s.stop(t+d+.03)},
 /* send: short rising air swoosh */
 _send:function(c,t){this.noise(c,t,.26,.07,"bandpass",420,3800,1.2);this.osc(c,t+.015,"sine",420,980,.2,.035,.02)},
 /* receive: soft two-note glass ding */
 _receive:function(c,t){this.osc(c,t,"sine",1244.5,1244.5,.3,.05,.003);this.osc(c,t,"sine",2489,2489,.14,.012,.003);this.osc(c,t+.1,"sine",1864.7,1864.7,.38,.045,.003)},
 /* button tap: tiny dry tick */
 _tick:function(c,t){this.noise(c,t,.014,.035,"highpass",3600,3600,.7);this.osc(c,t,"triangle",1500,1100,.018,.01,.001)},
 /* typing on a physical keyboard (desktop only; iPhone already clicks its own keyboard) */
 _key:function(c,t){this.noise(c,t,.012,.022,"bandpass",2400,2400,1.6)},
 /* Tapback: bubbly pop */
 _pop:function(c,t){this.osc(c,t,"sine",620,1240,.07,.07,.002);this.osc(c,t+.03,"sine",1400,900,.05,.025,.002)},
 /* long-press menu open: low soft thump + tick */
 _menu:function(c,t){this.osc(c,t,"sine",170,110,.07,.11,.002);this.noise(c,t,.01,.03,"highpass",2600,2600,.7)},
 /* pin: two quick rising notes */
 _pin:function(c,t){this.osc(c,t,"sine",880,880,.07,.045,.003);this.osc(c,t+.065,"sine",1318.5,1318.5,.12,.045,.003)},
 /* delete: falling crumple */
 _del:function(c,t){this.noise(c,t,.22,.06,"lowpass",2400,280,.9);this.osc(c,t,"sine",360,140,.18,.03,.004)}};
function haptic(ms){try{if(navigator.vibrate)navigator.vibrate(ms||10)}catch(_){}}
function syncSoundUI(){var p=$("im2_sndpill");if(p){p.innerHTML=(Snd.on?I.sound:I.soundoff)+"<span>"+(Snd.on?"Sounds: On":"Sounds: Off")+"</span>";p.setAttribute("aria-pressed",String(Snd.on));p.setAttribute("aria-label",Snd.on?"Sounds on. Tap to turn off.":"Sounds off. Tap to turn on.")}
 D.querySelectorAll('[data-sw="snd"]').forEach(function(s){s.setAttribute("aria-checked",String(Snd.on))})}
function injectSoundPill(){var bar=D.querySelector("#bn-menu .bn-mbar");if(!bar||$("im2_sndpill"))return;var b=D.createElement("button");b.type="button";b.id="im2_sndpill";b.className="im2-sndpill";
 b.addEventListener("click",function(e){e.preventDefault();e.stopPropagation();Snd.set(!Snd.on);if(Snd.on)setTimeout(function(){Snd.play("tick")},30)});
 bar.insertBefore(b,bar.querySelector(".bn-close")||null);syncSoundUI()}

/* ---------------------------------------------------------------- long-press engine
 * iOS Safari: pointer-only holds die on pointercancel (fired as soon as Safari's own press recognizers
 * start: link previews, image drag-lift, text selection). Touch events + touch-callout/user-select none
 * + non-draggable images keep the hold alive; we fire at 450 ms, before Safari's ~500 ms recognizer. */
var LP={el:null,fn:null,t:0,pt:0,sx:0,sy:0,t0:0,fired:false,firedAt:0,ms:450,slop:10,
 cancel:function(){clearTimeout(this.t);clearTimeout(this.pt);if(this.el)this.el.classList.remove("im2-press","im2-press-up");this.el=null;this.fn=null}};
function cancelLP(){LP.cancel()}
function lpGo(){if(!LP.el)return;var f=LP.fn,el=LP.el;clearTimeout(LP.t);clearTimeout(LP.pt);el.classList.remove("im2-press","im2-press-up");LP.el=null;LP.fn=null;LP.fired=true;LP.firedAt=performance.now();lpHold=true;haptic(10);f()}
function bindLongPress(root,sel,fire,o){o=o||{};if(!root)return;
 function start(x,y,target){var el=target&&target.closest&&target.closest(sel);if(!el||!root.contains(el)||(o.skip&&o.skip(el,target)))return;LP.cancel();
  LP.el=el;LP.fn=function(){fire(el,target)};LP.sx=x;LP.sy=y;LP.t0=performance.now();LP.fired=false;
  LP.pt=setTimeout(function(){if(LP.el===el&&!REDUCED)el.classList.add(o.up?"im2-press-up":"im2-press")},110);LP.t=setTimeout(lpGo,LP.ms)}
 function moved(x,y){return Math.abs(x-LP.sx)>LP.slop||Math.abs(y-LP.sy)>LP.slop}
 root.addEventListener("touchstart",function(e){if(e.touches.length!==1){LP.cancel();return}var p=e.touches[0];start(p.clientX,p.clientY,e.target)},{passive:true});
 root.addEventListener("touchmove",function(e){if(LP.fired){if(e.cancelable)e.preventDefault();return}if(!LP.el)return;var p=e.touches[0];if(p&&moved(p.clientX,p.clientY))LP.cancel()},{passive:false});
 root.addEventListener("touchend",function(e){if(LP.fired){if(e.cancelable)e.preventDefault();LP.fired=false;lpHold=false;lpLift=performance.now();return}LP.cancel()},{passive:false});
 root.addEventListener("touchcancel",function(){if(LP.el&&performance.now()-LP.t0>=300){lpGo();LP.fired=false;lpHold=false;lpLift=performance.now();return}if(LP.fired){LP.fired=false;lpHold=false;lpLift=performance.now()}LP.cancel()},{passive:true});
 root.addEventListener("pointerdown",function(e){if(e.pointerType!=="mouse"||e.button!==0)return;start(e.clientX,e.clientY,e.target)});
 root.addEventListener("pointermove",function(e){if(e.pointerType==="mouse"&&LP.el&&moved(e.clientX,e.clientY))LP.cancel()});
 root.addEventListener("pointerup",function(e){if(e.pointerType!=="mouse")return;if(LP.fired){LP.fired=false;return}LP.cancel()});
 root.addEventListener("contextmenu",function(e){var el=e.target.closest(sel);if(!el||!root.contains(el))return;e.preventDefault();
  if(LP.fired||D.querySelector(".im2-peekov:not([data-closing]),.im2-ctxov:not([data-closing])")||(o.skip&&o.skip(el,e.target)))return;
  LP.cancel();LP.el=el;var tg=e.target;LP.fn=function(){fire(el,tg)};lpGo();LP.fired=false;lpHold=false;lpLift=performance.now()})}
/* the finger that long-pressed is still down when the menu opens: its lift must not "click" whatever is now under it */
W.addEventListener("click",function(e){if(lpHold||performance.now()-lpLift<350){e.stopPropagation();e.preventDefault()}},true);
D.addEventListener("selectstart",function(e){var t=e.target&&e.target.nodeType===1?e.target:e.target&&e.target.parentElement;if(t&&t.closest&&t.closest(".im2-app,.im2-ov")&&!t.closest("input,textarea,[contenteditable=true]"))e.preventDefault()});
D.addEventListener("dragstart",function(e){var t=e.target;if(t&&t.closest&&t.closest(".im2-app,.im2-ov")&&t.closest("img,a"))e.preventDefault()});
/* soft tick on button taps inside Messages */
D.addEventListener("click",function(e){if(lpHold||performance.now()-lpLift<350)return;var b=e.target.closest&&e.target.closest("button,[role=button],a.im2-gcirc,a.im2-gpill");if(!b||!b.closest(".im2-app,.im2-ov")||b.disabled)return;
 if(b.id==="im2_send"||b.closest(".im2-tbpill,.im2-emojis")||b.hasAttribute("data-nosnd"))return;Snd.play("tick")},true);

/* ---------------------------------------------------------------- iOS-style alert */
function alertBox(title,body,btns){var ov=mountOv("im2-alertov"),a=D.createElement("div");a.className="im2-alert";a.setAttribute("role","alertdialog");a.setAttribute("aria-modal","true");a.setAttribute("aria-label",title);
 a.innerHTML='<b class="im2-al-t">'+esc(title)+'</b>'+(body?'<p class="im2-al-b">'+esc(body)+'</p>':"")+'<div class="im2-al-btns'+(btns.length>2?" im2-col":"")+'"></div>';
 var bx=a.querySelector(".im2-al-btns");function close(){unmountOv(ov)}
 btns.forEach(function(b){var e=D.createElement("button");e.type="button";e.className="im2-al-btn"+(b.pri?" im2-pri":"")+(b.danger?" im2-danger":"");e.textContent=b.t;
  e.addEventListener("click",function(){close();if(b.fn)setTimeout(b.fn,REDUCED?0:160)});bx.appendChild(e)});
 ov.appendChild(a);ov._close=close;syncBody();var f=a.querySelector(".im2-pri")||a.querySelector("button");if(f&&FINE)f.focus();return ov}
function pinLimitAlert(){var n=9;alertBox("Pinned Conversations","You can pin up to "+n+" conversation"+(n===1?"":"s")+". To pin this conversation, unpin another one first.",[{t:"OK",pri:true}])}
function deleteConvAlert(t,done){alertBox("Delete Conversation?","This conversation moves to Recently Deleted. You can recover it there for 30 days.",[{t:"Cancel"},{t:"Delete",danger:true,fn:function(){deleteThread(t);if(done)done()}}])}

/* ---------------------------------------------------------------- long-press preview of a conversation (inbox row or pinned avatar) */
function peekMsgs(t){var ms=t.msgs.filter(function(m){return!m.unsent}).slice(-10),h="",sms=t.members.some(function(id){var c=C(id);return c&&c.known===false});
 ms.forEach(function(m){var o=m.from==="me",img=m.type==="image";
  h+='<div class="im2-pm'+(o?" im2-pmo":"")+(o&&sms?" im2-pmsms":"")+(img?" im2-pmimg":"")+'">'+(isGroup(t)&&!o?'<small>'+esc(first(C(m.from)))+'</small>':"")
   +'<span>'+(img?'<img src="'+esc(m.src)+'" alt="" draggable="false">':esc(preview(m)))+'</span></div>'});
 return h||'<p class="im2-pm-empty">No messages yet</p>'}
function stVar(n){try{return parseFloat(getComputedStyle($("im2")).getPropertyValue(n))||0}catch(_){return 0}}
function peekThread(t,origin,kind){if(!t||!origin||D.querySelector(".im2-peekov"))return;closeOpenRow();
 var r=origin.getBoundingClientRect(),vw=W.innerWidth,vh=W.innerHeight,phone=vw<700,st=stVar("--im2-st"),sb=stVar("--im2-sb");
 var ov=mountOv("im2-peekov");syncBody();Snd.play("menu");
 var card=D.createElement("div");card.className="im2-peek";card.setAttribute("role","group");card.setAttribute("tabindex","0");card.setAttribute("aria-label","Preview of the conversation with "+tname(t)+". Press Enter to open it.");
 card.innerHTML='<div class="im2-peek-hd">'+tavatar(t,44)+'<b>'+esc(tname(t))+'</b></div><div class="im2-peek-body">'+peekMsgs(t)+'</div>';
 var menu=D.createElement("div");menu.className="im2-pop im2-peekmenu";menu.setAttribute("role","menu");
 var items=[t.pinned?{ic:I.pinslash,t:"Unpin",fn:function(){togglePin(t)}}:{ic:I.pin,t:"Pin",fn:function(){togglePin(t)}},
  {ic:I.unread20,t:t.unread?"Mark as Read":"Mark as Unread",fn:function(){t.unread=!t.unread;save();renderInbox()}},
  {ic:t.muted?I.bell20:I.bellslash,t:t.muted?"Show Alerts":"Hide Alerts",fn:function(){t.muted=!t.muted;save();renderInbox();toast(t.muted?"Alerts hidden":"Alerts on")}},
  {ic:I.trash20,t:"Delete",danger:true,fn:function(){deleteConvAlert(t)}}];
 items.forEach(function(it){var b=D.createElement("button");b.type="button";b.className="im2-mi"+(it.danger?" im2-danger":"");b.setAttribute("role","menuitem");
  b.innerHTML='<span>'+esc(it.t)+'</span><span class="im2-mck2">'+it.ic+'</span>';b.addEventListener("click",function(){close(function(){it.fn()})});menu.appendChild(b)});
 ov.appendChild(card);ov.appendChild(menu);
 var mh=menu.offsetHeight,mw=menu.offsetWidth,gap=12,cw=phone?vw-24:Math.min(380,vw-24);
 var ch=Math.round(Math.max(220,Math.min(phone?vh*.56:440,vh-mh-gap-28-st-sb)));
 var top=clamp(r.top+r.height/2-ch/2,12+st,vh-12-sb-mh-gap-ch),left=phone?Math.round((vw-cw)/2):clamp(r.left+r.width/2-cw/2,12,vw-cw-12);
 card.style.left=left+"px";card.style.top=top+"px";card.style.width=cw+"px";card.style.height=ch+"px";
 var alignR=kind==="pin"&&r.left+r.width/2>left+cw*.6;menu.style.left=(alignR?left+cw-mw:left)+"px";menu.style.top=(top+ch+gap)+"px";menu.style.setProperty("--o",alignR?"top right":"top left");
 var rad=kind==="pin"?Math.min(r.width,r.height)/2:16;
 function clipAt(R){var it=Math.max(0,R.top-top),il=Math.max(0,R.left-left),ib=Math.max(0,top+ch-R.bottom),ir=Math.max(0,left+cw-R.right);return"inset("+it+"px "+ir+"px "+ib+"px "+il+"px round "+rad+"px)"}
 var from=clipAt(r);card.style.webkitClipPath=card.style.clipPath=from;void card.offsetWidth;
 requestAnimationFrame(function(){card.classList.add("im2-go");card.style.webkitClipPath=card.style.clipPath="inset(0px 0px 0px 0px round 28px)"});
 var closing=false;function close(after){if(closing)return;closing=true;ov.setAttribute("data-closing","");var o2=D.querySelector('[data-t="'+t.id+'"]'+(kind==="pin"?".im2-pin":" .im2-row-main"));var R=o2&&o2.getBoundingClientRect();
  card.classList.add("im2-back");card.style.webkitClipPath=card.style.clipPath=R&&R.width?clipAt(R):from;menu.style.opacity="0";menu.style.transform="scale(.6)";
  unmountOv(ov);syncBody();if(after)setTimeout(after,REDUCED?0:180)}
 ov._close=function(){close()};ov.querySelector(".im2-scrim").addEventListener("click",function(){close()});
 card.addEventListener("click",function(){close(function(){openThread(t.id,true)})});
 card.addEventListener("keydown",function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();close(function(){openThread(t.id,true)})}});
 var f=menu.querySelector("button");if(f&&FINE)f.focus();return ov}

/* ---------------------------------------------------------------- inbox filters (iOS 26 structure) */
var FILT=[["all","Messages","msgs20"],["unknown","Unknown Senders","unknownp"],["txn","Transactions","cart"],["promo","Promotions","tag"],["spam","Spam","spam"],["deleted","Recently Deleted","trash20"]];
var FL={all:"Messages",unread:"Unread",known:"Known Senders",unknown:"Unknown Senders",pinned:"Pinned",txn:"Transactions",promo:"Promotions",spam:"Spam",deleted:"Recently Deleted"};
function filterMenu(anchor){var f=S.filter||"all",items=FILT.map(function(x){return{ic:I[x[2]],t:x[1],on:f===x[0],lead:true,fn:function(){S.filter=x[0];save();renderInbox();$("im2_lscroll").scrollTop=0}}});
 items.push("-");items.push({t:"Manage Filtering",center:true,fn:msgSettings});return popover(anchor,items,"right","im2-filtmenu")}
function isUnknownT(t){return t.members.some(function(id){var c=C(id);return c&&c.known===false})}
function msgSettings(){sheet({title:"Messages",render:function(a){var set=S.set||(S.set={});
 function draw(){a.body.innerHTML='<div class="im2-sec">Sounds</div><div class="im2-card">'+sw(Snd.on,"snd","Sounds")+'</div><p class="im2-fnote">Send, receive, Tapback, pin, delete and button sounds. They play on this device only.</p>'
  +'<div class="im2-sec">Unknown Senders</div><div class="im2-card">'+sw(!!set.screen,"screen","Screen Unknown Senders")+sw(set.fspam!==false,"fspam","Filter Spam")+'</div>'
  +'<p class="im2-fnote">Screening moves messages from people not in your contacts to Unknown Senders. Filter Spam keeps likely spam in its own list.</p>'}
 draw();a.body.addEventListener("click",function(e){var s=e.target.closest("[data-sw]");if(!s)return;var v=s.getAttribute("aria-checked")!=="true";s.setAttribute("aria-checked",String(v));
  if(s.dataset.sw==="snd")Snd.set(v);else{if(s.dataset.sw==="screen")set.screen=v;if(s.dataset.sw==="fspam")set.fspam=v;save();renderInbox()}})}})}
function recoverAlert(x){alertBox(tname(x.t),"Recover this conversation to Messages, or delete it now.",[{t:"Recover",pri:true,fn:function(){S.trash=S.trash.filter(function(y){return y!==x});x.t.pinned=false;x.t.pinOrder=99;S.threads.push(x.t);save();renderInbox();toast("Conversation recovered")}},
 {t:"Delete Now",danger:true,fn:function(){S.trash=S.trash.filter(function(y){return y!==x});save();Snd.play("del");renderInbox()}},{t:"Cancel"}])}

/* ---------------------------------------------------------------- message actions */
function translateSheet(m){sheet({title:"Translate",short:true,render:function(a){a.body.innerHTML='<div class="im2-card"><div class="im2-cell"><span><small>English (detected)</small>'+esc(m.text)+'</span></div></div>'
 +'<p class="im2-fnote">This message is already in your language. Automatically Translate can be turned on for a contact from their card.</p>'}})}
function photoExt(src){return/^data:image\/svg/.test(src)?"svg":/^data:image\/png/.test(src)?"png":"jpg"}
function savePhoto(m){try{var a=D.createElement("a");a.href=m.src;a.download="photo."+photoExt(m.src);a.rel="noopener";D.body.appendChild(a);a.click();a.remove();toast("Photo saved")}catch(_){toast("Could not save the photo")}}
function sharePhoto(m){var ext=photoExt(m.src);if(!navigator.share){savePhoto(m);return}
 fetch(m.src).then(function(r){return r.blob()}).then(function(b){var f=new File([b],"photo."+ext,{type:b.type||"image/"+ext});
  if(navigator.canShare&&navigator.canShare({files:[f]}))return navigator.share({files:[f]});return navigator.share({title:"Photo"})}).catch(function(e){if(e&&e.name==="AbortError")return;savePhoto(m)})}

/* ---------------------------------------------------------------- overlays: always direct children of <body> */
var stack=[];
function mountOv(cls){var ov=D.createElement("div");ov.className="im2-ov "+cls;ov.innerHTML='<div class="im2-scrim"></div>';D.body.appendChild(ov);stack.push(ov);void ov.offsetWidth;requestAnimationFrame(function(){ov.classList.add("im2-in")});return ov}
function unmountOv(ov,cb){if(!ov||ov._closing)return;ov._closing=true;ov.classList.remove("im2-in");stack=stack.filter(function(x){return x!==ov});syncBody();setTimeout(function(){ov.remove();if(cb)cb()},REDUCED?10:420)}
function syncBody(){var sheets=stack.filter(function(x){return x.classList.contains("im2-sheetov")}).length,ctx=stack.some(function(x){return x.classList.contains("im2-ctxov")||x.classList.contains("im2-peekov")});
 D.body.classList.toggle("im2-sheeted",sheets>0&&isPhone());D.body.classList.toggle("im2-dim",ctx)}
D.addEventListener("keydown",function(e){if(e.key==="Escape"&&stack.length){e.preventDefault();var top=stack[stack.length-1];if(top._close)top._close();else unmountOv(top)}});

function popover(anchor,items,side,cls){var ov=mountOv("im2-popov"),pop=D.createElement("div");pop.className="im2-pop "+(cls||"");pop.setAttribute("role","menu");
 items.forEach(function(it){if(it==="-"){pop.insertAdjacentHTML("beforeend",'<div class="im2-msep"></div>');return}var b=D.createElement("button");b.type="button";b.className="im2-mi"+(it.danger?" im2-danger":"");b.setAttribute("role","menuitem");
  if(it.center){b.className+=" im2-mcenter";b.innerHTML='<span>'+esc(it.t)+'</span>'}else if(it.lead){b.className+=" im2-mleadi";b.innerHTML='<span class="im2-mlead">'+(it.on?I.check:"")+'</span><span class="im2-mic2">'+(it.ic||"")+'</span><span>'+esc(it.t)+'</span>';if(it.on)b.setAttribute("aria-checked","true")}
  else b.innerHTML='<span class="im2-mic2"'+(it.bg?' style="background:'+it.bg+'"':"")+'>'+(it.ic||"")+'</span><span>'+esc(it.t)+'</span>'+(it.on?'<span class="im2-mck2 im2-ckon">'+I.check+'</span>':"");b.addEventListener("click",function(){unmountOv(ov);setTimeout(it.fn,REDUCED?0:120)});pop.appendChild(b)});
 ov.appendChild(pop);ov.querySelector(".im2-scrim").style.background="transparent";ov.querySelector(".im2-scrim").addEventListener("click",function(){unmountOv(ov)});
 var r=anchor.getBoundingClientRect(),pw=pop.offsetWidth,ph=pop.offsetHeight,vw=W.innerWidth,vh=W.innerHeight,top=r.bottom+8,left;
 if(side==="up"){top=r.top-ph-10;left=r.left;pop.style.setProperty("--o","bottom left")}else if(side==="left"){left=r.left;pop.style.setProperty("--o","top left")}else{left=r.right-pw;pop.style.setProperty("--o","top right")}
 pop.style.left=clamp(left,12,vw-pw-12)+"px";pop.style.top=clamp(top,12,vh-ph-12)+"px";var f=pop.querySelector("button");if(f&&FINE)f.focus();ov._close=function(){unmountOv(ov)};return ov}

function plusMenu(btn){btn.classList.add("im2-open");var ov=popover(btn,[
  {ic:I.poll,t:"Polls",bg:"linear-gradient(135deg,#7D7AFF,#0A84FF)",fn:pollSheet},{ic:I.photo,t:"Photos",bg:"linear-gradient(135deg,#FF9F0A,#FF375F 55%,#BF5AF2)",fn:photoSheet},{ic:I.clock,t:"Send Later",bg:"linear-gradient(135deg,#64D2FF,#0A84FF)",fn:function(){sendLaterSheet()}},
  {ic:I.loc,t:"Location",bg:"linear-gradient(135deg,#5BE585,#30D158)",fn:function(){sendRich({type:"loc",loc:{name:"Pinned Location",addr:(40.70+Math.random()*.08).toFixed(4)+"\u00B0 N, "+(73.95+Math.random()*.08).toFixed(4)+"\u00B0 W"}})}},
  {ic:I.wave,t:"Audio",bg:"linear-gradient(135deg,#FF6961,#FF3B30)",fn:function(){sendRich({type:"audio",aud:{dur:4+Math.round(Math.random()*15)}})}}],"up","im2-plusmenu");
 var mo=new MutationObserver(function(){if(!D.body.contains(ov)||ov._closing){btn.classList.remove("im2-open");mo.disconnect()}});mo.observe(D.body,{childList:true});var oc=ov._close;ov._close=function(){btn.classList.remove("im2-open");oc()};
 ov.querySelector(".im2-scrim").addEventListener("click",function(){btn.classList.remove("im2-open")});ov.querySelectorAll(".im2-mi").forEach(function(b){b.addEventListener("click",function(){btn.classList.remove("im2-open")})})}

/* Tapback pill + action menu */
var TAPS=["\u2764\uFE0F","\uD83D\uDC4D","\uD83D\uDC4E","\uD83D\uDE02","\u203C\uFE0F","\u2753"];
var MORE=["\uD83D\uDD25","\uD83D\uDE4F","\uD83C\uDF89","\uD83D\uDE2E","\uD83D\uDE22","\uD83D\uDE0D","\uD83D\uDCAF","\uD83D\uDC40","\u2705","\uD83D\uDE4C","\uD83E\uDD1D","\u26A1","\uD83C\uDF27\uFE0F","\uD83D\uDD26","\uD83D\uDE0E","\uD83E\uDD23","\uD83D\uDE2C","\uD83D\uDC4F"];
function setTapback(m,e){m.tb=m.tb||[];var mine=m.tb.filter(function(x){return x.by==="me"})[0];if(mine&&mine.e===e){m.tb=m.tb.filter(function(x){return x!==mine})}else{if(mine)mine.e=e;else m.tb.push({e:e,by:"me"});ui.lastPop=m.id+"me";Snd.play("pop")}save();renderChat()}
function openCtx(mid,opt){opt=opt||{};var m=findMsg(mid);if(!m||!cur||D.querySelector(".im2-ctxov:not([data-closing])"))return;var src=$("im2_inner").querySelector('[data-b="'+mid+'"]');if(!src)return;cancelLP();Snd.play("menu");
 src.style.transition="none";src.classList.remove("im2-press");var r=src.getBoundingClientRect(),o=m.from==="me",ov=mountOv("im2-ctxov");src.style.transition="";syncBody();
 var wrap=D.createElement("div");wrap.className="im2-ghost im2-m "+(o?"im2-o":"im2-i");wrap.style.cssText="left:"+(o?r.left-1:r.left)+"px;top:"+r.top+"px;width:"+(Math.ceil(r.width)+1)+"px;padding:0";var cl=src.cloneNode(true);cl.style.margin="0";src.classList.remove("im2-press");cl.classList.remove("im2-press");if(!REDUCED)cl.classList.add("im2-haptic");wrap.appendChild(cl);ov.appendChild(wrap);
 var mine=(m.tb||[]).filter(function(x){return x.by==="me"})[0];
 var tbp=D.createElement("div");tbp.className="im2-tbpill";tbp.setAttribute("role","group");tbp.setAttribute("aria-label","Tapback");
 tbp.innerHTML=TAPS.map(function(e){return'<button class="im2-tbbtn'+(mine&&mine.e===e?" im2-mine":"")+'" type="button" data-e="'+e+'" aria-label="React '+e+'">'+e+'</button>'}).join("")+'<button class="im2-tbbtn im2-more" type="button" data-more aria-label="Add emoji or sticker">'+I.sticker+'</button>';
 ov.appendChild(tbp);
 var items=[],lk=opt.link;
 if(lk){items.push({ic:I.compass,t:"Open Link",fn:function(){W.open(lk,"_blank","noopener")}});items.push({ic:I.link,t:"Copy Link",fn:function(){copyText(lk)}})}
 items.push({ic:I.reply,t:"Reply",fn:function(){startReply(m)}});
 if(m.type==="text"){items.push({ic:I.copy,t:"Copy",fn:function(){copyText(m.text)}});items.push({ic:I.translate,t:"Translate",fn:function(){translateSheet(m)}})}
 if(m.type==="image"){items.push({ic:I.save,t:"Save",fn:function(){savePhoto(m)}});items.push({ic:I.share,t:"Share",fn:function(){sharePhoto(m)}})}
 if(o&&m.type==="text"&&now()-m.t<15*MIN)items.push({ic:I.edit,t:"Edit",fn:function(){startEdit(m)}});
 if(o&&now()-m.t<2*MIN)items.push({ic:I.undo,t:"Undo Send",fn:function(){undoSend(m)}});
 items.push({ic:I.more,t:"More\u2026",fn:function(){enterTSel(m.id)}});
 items.push({ic:I.trash,t:"Delete",danger:true,fn:function(){deleteMsg(m)}});
 var menu=D.createElement("div");menu.className="im2-pop";menu.setAttribute("role","menu");
 items.forEach(function(it){var b=D.createElement("button");b.type="button";b.className="im2-mi"+(it.danger?" im2-danger":"");b.innerHTML='<span>'+esc(it.t)+'</span><span class="im2-mck2">'+it.ic+'</span>';
  b.addEventListener("click",function(){close();setTimeout(it.fn,REDUCED?0:200)});menu.appendChild(b)});ov.appendChild(menu);
 var vw=W.innerWidth,vh=W.innerHeight,PH=52,mh=menu.offsetHeight,mw=menu.offsetWidth,pw=tbp.offsetWidth,gap=10,h=r.height,sc=1;
 var avail=vh-24-PH-gap*2-mh;if(h>avail){sc=Math.max(.35,avail/h);h=h*sc}
 var top=clamp(r.top,12+PH+gap,vh-12-mh-gap-h);
 wrap.style.transformOrigin=o?"100% 0":"0 0";requestAnimationFrame(function(){wrap.style.transform="translate3d(0,"+(top-r.top)+"px,0) scale("+sc+")"});
 var right=o?r.right:r.left;var pl=o?right-pw:right;pl=clamp(pl,10,vw-pw-10);tbp.style.left=pl+"px";tbp.style.top=(top-PH-gap+4)+"px";tbp.style.transformOrigin=o?"right bottom":"left bottom";
 var ml=o?r.right-mw:r.left;menu.style.left=clamp(ml,10,vw-mw-10)+"px";menu.style.top=(top+h+gap)+"px";menu.style.setProperty("--o",o?"top right":"top left");
 function close(){wrap.style.transform="";ov.setAttribute("data-closing","");unmountOv(ov);syncBody()}
 ov._close=close;ov.querySelector(".im2-scrim").addEventListener("click",close);
 tbp.addEventListener("click",function(e){var b=e.target.closest("button");if(!b)return;if(b.hasAttribute("data-more")){var g=D.createElement("div");g.className="im2-emojis";
   g.innerHTML=MORE.map(function(x){return'<button class="im2-tbbtn" type="button" data-e="'+x+'">'+x+'</button>'}).join("");ov.appendChild(g);var gw=g.offsetWidth;g.style.left=clamp(pl+pw-gw,10,vw-gw-10)+"px";g.style.top=Math.max(10,top-PH-gap-g.offsetHeight-6)+"px";
   g.addEventListener("click",function(ev){var x=ev.target.closest("[data-e]");if(!x)return;close();setTimeout(function(){setTapback(m,x.dataset.e)},120)});return}
  close();setTimeout(function(){setTapback(m,b.dataset.e)},140)})}
function copyText(t){var ok=function(){toast("Copied")};try{navigator.clipboard.writeText(t).then(ok,function(){fallbackCopy(t);ok()})}catch(e){fallbackCopy(t);ok()}}
function fallbackCopy(t){var a=D.createElement("textarea");a.value=t;a.className="im2-ov";a.style.opacity=0;D.body.appendChild(a);a.select();try{D.execCommand("copy")}catch(_){}a.remove()}
function undoSend(m){var el=$("im2_inner").querySelector('[data-b="'+m.id+'"]');if(el)el.classList.add("im2-poof");setTimeout(function(){m.unsent=true;m.text="";save();renderChat();renderInbox()},REDUCED?0:430)}
function deleteMsg(m){Snd.play("del");var el=$("im2_inner").querySelector('[data-id="'+m.id+'"]');if(el)el.querySelector(".im2-b").classList.add("im2-poof");setTimeout(function(){cur.msgs=cur.msgs.filter(function(x){return x!==m});save();renderChat();renderInbox()},REDUCED?0:420)}

/* generic sheet */
function sheet(o){var ov=mountOv("im2-sheetov"),sh=D.createElement("div");sh.className="im2-sheet"+(o.short?" im2-short":"");sh.setAttribute("role","dialog");sh.setAttribute("aria-modal","true");sh.setAttribute("aria-label",o.title||"");
 sh.innerHTML='<div class="im2-sh-head"><i class="im2-sh-grab" aria-hidden="true"></i>'+(o.left?'<button class="im2-gcirc im2-sh-l" type="button" aria-label="'+esc(o.left.label)+'">'+o.left.html+'</button>':"")+'<h2>'+esc(o.title||"")+'</h2>'
  +(o.right?'<button class="im2-gpill im2-sh-x'+(o.right.pri?" im2-pri":"")+'" type="button">'+esc(o.right.t)+'</button>':'<button class="im2-gcirc im2-sh-x" type="button" aria-label="Close">'+I.x+'</button>')+'</div><div class="im2-sh-body"></div>'+(o.foot?'<div class="im2-sh-foot"></div>':"");
 ov.appendChild(sh);var api={ov:ov,el:sh,body:sh.querySelector(".im2-sh-body"),foot:sh.querySelector(".im2-sh-foot"),close:function(cb){unmountOv(ov,cb);if(o.onClose)o.onClose()}};
 ov._close=function(){api.close()};syncBody();
 ov.querySelector(".im2-scrim").addEventListener("click",function(){api.close()});
 if(o.right)sh.querySelector(".im2-sh-x").addEventListener("click",function(){o.right.fn(api)});else sh.querySelector(".im2-sh-x").addEventListener("click",function(){api.close()});
 if(o.left)sh.querySelector(".im2-sh-l").addEventListener("click",function(){o.left.fn(api)});
 /* drag the grabber area down to dismiss (phones) */
 var hd=sh.querySelector(".im2-sh-head"),dy0=null;hd.addEventListener("pointerdown",function(e){if(!isPhone()||e.target.closest("button"))return;dy0=e.clientY;sh.style.transition="none";try{hd.setPointerCapture(e.pointerId)}catch(_){}});
 var dv=0,dl=0,dt0=0;hd.addEventListener("pointermove",function(e){if(dy0==null)return;var d=Math.max(0,e.clientY-dy0),tn=performance.now();dv=(d-dl)/Math.max(1,tn-dt0)*1000;dl=d;dt0=tn;sh.style.transform="translate3d(0,"+d+"px,0)"});
 hd.addEventListener("pointerup",function(e){if(dy0==null)return;var d=e.clientY-dy0;dy0=null;sh.style.transition="";sh.style.transform="";if(d>120||(d>30&&dv>700))api.close()});
 if(o.render)o.render(api);return api}
function confirmSheet(title,sub,label,fn){var ov=mountOv("im2-popov"),pop=D.createElement("div");pop.className="im2-pop";pop.setAttribute("role","alertdialog");
 pop.style.cssText="left:50%;top:auto;bottom:calc(16px + env(safe-area-inset-bottom));width:min(360px,calc(100vw - 24px));max-width:none;margin-left:calc(min(360px,calc(100vw - 24px)) / -2);--o:bottom center;text-align:center";
 pop.innerHTML='<div style="padding:14px 16px 10px"><b style="display:block;font-size:15px">'+esc(title)+'</b><span style="display:block;color:#8e8e93;font-size:13px;margin-top:4px">'+esc(sub||"")+'</span></div>'
  +'<button class="im2-cellbtn im2-danger" type="button" data-ok>'+esc(label)+'</button><button class="im2-cellbtn" type="button" data-no>Cancel</button>';
 ov.appendChild(pop);ov.querySelector(".im2-scrim").addEventListener("click",function(){unmountOv(ov)});
 pop.querySelector("[data-no]").addEventListener("click",function(){unmountOv(ov)});pop.querySelector("[data-ok]").addEventListener("click",function(){unmountOv(ov);fn()});ov._close=function(){unmountOv(ov)}}
function viewImage(src){var ov=mountOv("im2-popov");ov.querySelector(".im2-scrim").style.background="rgba(0,0,0,.92)";var im=D.createElement("img");im.src=src;im.alt="Photo";
 im.style.cssText="position:fixed;left:50%;top:50%;max-width:94vw;max-height:84vh;transform:translate(-50%,-50%);border-radius:14px";ov.appendChild(im);
 var x=D.createElement("button");x.className="im2-gcirc";x.type="button";x.setAttribute("aria-label","Close");x.innerHTML=I.x;x.style.cssText="position:fixed;right:14px;top:calc(12px + env(safe-area-inset-top))";ov.appendChild(x);
 ov.addEventListener("click",function(){unmountOv(ov)})}

/* New Message (Screenshot 2) */
function newMessageSheet(pre,text){var chosen=pre?pre.slice():[];var api=sheet({title:"New Message",render:function(a){
  a.body.innerHTML='<div class="im2-to" id="im2_nm_to"><label for="im2_nm_in">To:</label><span id="im2_nm_chips" style="display:contents"></span><input id="im2_nm_in" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="To">'
   +'<button class="im2-gcirc im2-sm" type="button" id="im2_nm_add" aria-label="Add from Contacts" style="margin-left:auto">'+I.plus+'</button></div><ul class="im2-sug" id="im2_nm_sug" role="listbox"></ul>';
  a.el.insertAdjacentHTML("beforeend",'<div class="im2-sh-foot"><div class="im2-crow"><button class="im2-gcirc im2-plus" type="button" id="im2_nm_plus" aria-label="More">'+I.plus+'</button>'
   +'<div class="im2-field" id="im2_nm_field"><textarea id="im2_nm_ta" rows="1" placeholder="Message" aria-label="Message"></textarea><button class="im2-send" type="button" id="im2_nm_send" aria-label="Send">'+I.up+'</button><span class="im2-mic">'+I.mic+'</span></div></div></div>');
  var inp=a.el.querySelector("#im2_nm_in"),ta=a.el.querySelector("#im2_nm_ta"),fld=a.el.querySelector("#im2_nm_field");if(text){ta.value=text}
  function upd(){fld.classList.toggle("im2-has",!!ta.value.trim()&&chosen.length>0);ta.style.height="auto";ta.style.height=Math.min(ta.scrollHeight,132)+"px"}
  function chips(){a.el.querySelector("#im2_nm_chips").innerHTML=chosen.map(function(id){return'<button class="im2-chip" type="button" data-rm="'+id+'">'+esc(cname(C(id)))+'<i>'+I.xs+'</i></button>'}).join("");inp.placeholder=chosen.length?"":"";upd()}
  function sug(){var q=inp.value.trim().toLowerCase(),L=a.el.querySelector("#im2_nm_sug");if(!q){L.innerHTML=chosen.length?"":'<li class="im2-sec" style="list-style:none">Suggested</li>'+S.contacts.filter(function(c){return c.fav&&!c.blocked}).map(row).join("");return}
   var m=S.contacts.filter(function(c){return chosen.indexOf(c.id)<0&&(c.name+" "+c.handle+" "+c.nick).toLowerCase().indexOf(q)>=0});
   L.innerHTML=m.map(row).join("")+(m.length?"":'<li><button type="button" data-new="1">'+avatar({name:q,tone:3})+'<span><b>'+esc(inp.value.trim())+'</b><small>Send to this address</small></span></button></li>')}
  function row(c){return'<li><button type="button" data-c="'+c.id+'">'+avatar(c)+'<span><b>'+esc(cname(c,true))+'</b><small>'+esc(c.handle)+'</small></span></button></li>'}
  function add(id){if(chosen.indexOf(id)<0)chosen.push(id);inp.value="";chips();sug();inp.focus()}
  a.el.addEventListener("click",function(e){var b;if((b=e.target.closest("[data-rm]"))){chosen=chosen.filter(function(x){return x!==b.dataset.rm});chips();sug();return}
   if((b=e.target.closest("[data-c]"))){add(b.dataset.c);return}
   if((b=e.target.closest("[data-new]"))){var v=inp.value.trim();var c={id:uid("c"),name:/@|\d{3}/.test(v)?"":v,handle:v,fav:false,nick:"",notes:"",blocked:false,known:!/\d{3}/.test(v)||false,tone:Math.floor(Math.random()*8)};S.contacts.push(c);save();add(c.id);return}});
  inp.addEventListener("input",sug);inp.addEventListener("keydown",function(e){if(e.key==="Enter"){e.preventDefault();var f=a.el.querySelector("#im2_nm_sug button");if(f)f.click()}if(e.key==="Backspace"&&!inp.value&&chosen.length){chosen.pop();chips();sug()}});
  ta.addEventListener("input",upd);ta.addEventListener("keydown",function(e){if(e.key==="Enter"&&!e.shiftKey&&FINE){e.preventDefault();go()}});
  a.el.querySelector("#im2_nm_add").addEventListener("click",function(){contactsSheet(function(id){add(id)})});
  a.el.querySelector("#im2_nm_plus").addEventListener("click",function(){toast("Pick who to send to first")});
  a.el.querySelector("#im2_nm_send").addEventListener("click",go);
  function go(){var txt=ta.value.trim();if(!chosen.length){toast("Add someone in To:");inp.focus();return}if(!txt){ta.focus();return}
   var key=chosen.slice().sort().join("|"),t=S.threads.filter(function(x){return x.members.slice().sort().join("|")===key})[0];
   if(!t){t={id:uid("t"),members:chosen.slice(),name:"",pinned:false,pinOrder:99,muted:false,unread:false,readRcpt:true,bg:"none",msgs:[],sched:[],draft:""};S.threads.push(t)}
   a.close();openThread(t.id,true);setTimeout(function(){var m={id:uid("m"),from:"me",t:now(),type:"text",text:txt,tb:[],status:"delivered"};pushMsg(t,m,true);scrollBottom(true);autoReply(t)},REDUCED?0:280)}
  chips();sug();setTimeout(function(){(chosen.length?ta:inp).focus()},380)}})}

/* Contacts directory (and picker) */
function contactsSheet(pick){var api=null;api=sheet({title:pick?"Add Recipient":"Contacts",left:pick?null:{label:"New Contact",html:I.plus,fn:function(){contactForm(null,function(){draw()})}},render:function(a){
  a.body.innerHTML='<label class="im2-search im2-search-sm" style="margin:2px 0 6px;background:rgba(118,118,128,.22)"><span class="im2-sic">'+I.search+'</span><input type="search" placeholder="Search" aria-label="Search Contacts" autocomplete="off"></label><div data-list></div>';
  api=a;a.body.querySelector("input").addEventListener("input",draw);draw();
  a.body.addEventListener("click",function(e){var b=e.target.closest("[data-c]");if(!b)return;if(pick){a.close();pick(b.dataset.c);return}contactCard(C(b.dataset.c),threadFor(b.dataset.c),function(){draw()})})}});
 function draw(){var q=(api.body.querySelector("input").value||"").trim().toLowerCase(),L=S.contacts.filter(function(c){return(c.name||c.handle)&&(!q||(c.name+" "+c.handle+" "+c.nick).toLowerCase().indexOf(q)>=0)})
   .sort(function(x,y){return(x.name||x.handle).localeCompare(y.name||y.handle)}),h="";
  var fav=L.filter(function(c){return c.fav});if(fav.length&&!q){h+='<div class="im2-sec">Favorites</div><div class="im2-favs">'+fav.map(function(c){return'<button class="im2-fav" type="button" data-c="'+c.id+'">'+avatar(c)+'<span>'+esc(first(c))+'</span></button>'}).join("")+'</div>'}
  var cur2="";L.forEach(function(c){var k=(c.name||"#")[0].toUpperCase();if(!/[A-Z]/.test(k))k="#";if(k!==cur2){cur2=k;h+='<div class="im2-sec" id="im2_az_'+k+'">'+k+'</div>'}
   h+='<button class="im2-crow2" type="button" data-c="'+c.id+'">'+avatar(c)+'<span style="flex:1;min-width:0"><b>'+esc(cname(c,true))+(c.nick?' <small style="display:inline;color:#8e8e93">\u201C'+esc(c.nick)+'\u201D</small>':"")+'</b><small>'+esc(c.handle)+(c.blocked?" \u00B7 Blocked":"")+'</small></span>'+(c.fav?'<span style="color:#aeaeb2">'+I.star+'</span>':"")+'</button>'});
  api.body.querySelector("[data-list]").innerHTML=h||'<div class="im2-empty2">No contacts</div>'}
 return api}
function threadFor(cid){return S.threads.filter(function(t){return t.members.length===1&&t.members[0]===cid})[0]||null}
function contactForm(c,done){var isNew=!c;c=c||{id:uid("c"),name:"",handle:"",nick:"",notes:"",fav:false,blocked:false,known:true,tone:Math.floor(Math.random()*8)};
 sheet({title:isNew?"New Contact":"Edit Contact",short:true,right:{t:"Done",pri:true,fn:function(a){var f=a.body;var nm=f.querySelector("[name=n]").value.trim(),hd=f.querySelector("[name=h]").value.trim();
   if(!nm&&!hd){toast("Add a name or a handle");return}c.name=nm;c.handle=hd||nm;c.nick=f.querySelector("[name=k]").value.trim();c.notes=f.querySelector("[name=o]").value;c.fav=f.querySelector("[data-fav]").getAttribute("aria-checked")==="true";c.known=true;
   if(isNew)S.contacts.push(c);save();renderInbox();if(cur)renderHeader();a.close();toast(isNew?"Contact added":"Contact saved");if(done)done(c)}},render:function(a){
  a.body.innerHTML='<div class="im2-hero"><div data-hero>'+heroAv(c)+'</div><div class="im2-photoacts"><button class="im2-gpill im2-sm" type="button" data-p="pick">'+(c.photo?"Change Photo":"Add Photo")+'</button>'+(c.photo?'<button class="im2-gpill im2-sm im2-danger" type="button" data-p="rm">Remove Photo</button>':"")+'</div></div><div class="im2-form"><label>Name</label><input name="n" value="'+esc(c.name)+'" placeholder="First and last name" autocomplete="off">'
   +'<label>Phone or Email</label><input name="h" value="'+esc(c.handle)+'" placeholder="+1 (555) 000-0000" autocomplete="off"><label>Nickname</label><input name="k" value="'+esc(c.nick)+'" placeholder="Shown in Messages" autocomplete="off">'
   +'<label>Notes</label><textarea name="o" placeholder="Private notes">'+esc(c.notes)+'</textarea></div><div class="im2-card"><div class="im2-cell"><span>Favorite</span><button class="im2-sw" type="button" role="switch" data-fav aria-checked="'+!!c.fav+'" aria-label="Favorite"></button></div></div>';
  a.body.querySelector("[data-fav]").addEventListener("click",function(){this.setAttribute("aria-checked",this.getAttribute("aria-checked")!=="true")});
  function hero(){var h=a.body.querySelector(".im2-hero");h.querySelector("[data-hero]").innerHTML=heroAv(c);h.querySelector(".im2-photoacts").innerHTML='<button class="im2-gpill im2-sm" type="button" data-p="pick">'+(c.photo?"Change Photo":"Add Photo")+'</button>'+(c.photo?'<button class="im2-gpill im2-sm im2-danger" type="button" data-p="rm">Remove Photo</button>':"")}
  a.body.querySelector(".im2-hero").addEventListener("click",function(e){var b=e.target.closest("[data-p],[data-photo]");if(!b)return;if(b.dataset.p==="rm")removePhoto(c,hero);else pickPhoto(c,hero)});
  setTimeout(function(){if(isNew)a.body.querySelector("[name=n]").focus()},400)}})}
var BGS=[["none","None"],["sky","Sky"],["water","Water"],["aura","Aura"],["sunset","Sunset"]];
function bgSection(t,after){return'<div class="im2-sec">Backgrounds</div><div class="im2-swatches">'+BGS.map(function(b){return'<button class="im2-swatch'+((t.bg||"none")===b[0]?" im2-on":"")+'" type="button" data-bg="'+b[0]+'"><i><span class="im2-bg" data-bg="'+b[0]+'"></span></i><span>'+b[1]+'</span></button>'}).join("")+'</div>'}
function sharedSection(t){return'<div class="im2-sec">Shared in Chat</div><div class="im2-tabs" role="tablist"><button type="button" role="tab" aria-selected="true" data-tab="photos">Photos</button><button type="button" role="tab" aria-selected="false" data-tab="polls">Polls</button><button type="button" role="tab" aria-selected="false" data-tab="links">Links</button></div><div data-shared></div>'}
function drawShared(root,t,tab){var box=root.querySelector("[data-shared]");if(!box)return;var ms=t.msgs.filter(function(m){return!m.unsent}),h="";
 if(tab==="photos"){var p=ms.filter(function(m){return m.type==="image"});h=p.length?'<div class="im2-shared">'+p.map(function(m){return'<img src="'+esc(m.src)+'" alt="Photo">'}).join("")+'</div>':'<div class="im2-empty2">No photos yet</div>'}
 else if(tab==="polls"){var q=ms.filter(function(m){return m.type==="poll"});h=q.length?'<div class="im2-sharedlist">'+q.map(function(m){return'<div>'+I.poll.replace('width="20" height="20"','width="14" height="14" style="display:inline;vertical-align:-2px"')+" "+esc(m.poll.q)+'</div>'}).join("")+'</div>':'<div class="im2-empty2">No polls yet</div>'}
 else{var L=[];ms.forEach(function(m){(m.text||"").replace(/https?:\/\/[^\s]+/g,function(u){L.push(u)})});h=L.length?'<div class="im2-sharedlist">'+L.map(function(u){return'<div><a href="'+esc(u)+'" target="_blank" rel="noopener" style="color:#fff">'+esc(u)+'</a></div>'}).join("")+'</div>':'<div class="im2-empty2">No links yet</div>'}
 box.innerHTML=h;root.querySelectorAll("[data-tab]").forEach(function(b){b.setAttribute("aria-selected",b.dataset.tab===tab)})}
function bindCommon(a,t){a.body.addEventListener("click",function(e){var b;if((b=e.target.closest("[data-bg]"))&&b.classList.contains("im2-swatch")){t.bg=b.dataset.bg;save();a.body.querySelectorAll(".im2-swatch").forEach(function(x){x.classList.toggle("im2-on",x===b)});if(cur===t)renderHeader();return}
  if((b=e.target.closest("[data-tab]"))){drawShared(a.body,t,b.dataset.tab)}});drawShared(a.body,t,"photos")}
function sw(on,key,label){return'<div class="im2-cell"><span>'+label+'</span><button class="im2-sw" type="button" role="switch" data-sw="'+key+'" aria-checked="'+!!on+'" aria-label="'+esc(label)+'"></button></div>'}

/* Contact Card */
function contactCard(c,t,onChange){if(!c)return;sheet({title:"",render:function(a){
  function draw(){var muted=t&&t.muted;
   var unk=c.known===false,em=/@/.test(c.handle||"");
   a.body.innerHTML='<div class="im2-hero">'+heroAv(c)+'<h3>'+esc(cname(c,true))+'</h3>'+(c.nick||c.name?'<p>'+esc(c.nick?"\u201C"+c.nick+"\u201D \u00B7 "+c.handle:c.handle)+'</p>':"")+'</div>'
    +'<div class="im2-cacts"><button class="im2-gcirc im2-cact" type="button" data-a="call" aria-label="Call">'+I.phone+'</button><button class="im2-gcirc im2-cact" type="button" data-a="video" aria-label="Video call">'+I.video+'</button><button class="im2-gcirc im2-cact" type="button" data-a="mail" aria-label="Mail">'+I.mail+'</button></div>'
    +(unk?'<div class="im2-card im2-ccard"><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="newc">Create New Contact</button><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="addc">Add to Existing Contact</button></div>'
     :'<div class="im2-card im2-ccard"><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="msg">Send Message</button><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="edit">Edit Contact</button><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="sharec">Share Contact</button></div>')
    +(t?'<div class="im2-card im2-ccard">'+sw(t.muted,"mute","Hide Alerts")+'</div><div class="im2-card im2-ccard">'+sw(!!t.autoTr,"tr","Automatically Translate")+'</div>':"")
    +'<div class="im2-card im2-ccard"><button class="im2-cellbtn im2-cl im2-danger" type="button" data-a="block">'+(c.blocked?"Unblock Contact":"Block Contact")+'</button></div>'
    +'<p class="im2-fnote">Messages in this demo stay on this device.</p>'
    +(c.notes?'<div class="im2-card"><div class="im2-cell"><span><small>Notes</small>'+esc(c.notes)+'</span></div></div>':"")
    +(t?bgSection(t)+sharedSection(t):"")
    +'<div class="im2-card">'+(t?sw(t.readRcpt!==false,"rcpt","Send Read Receipts"):"")+sw(c.fav,"fav","Favorite")+'</div>'
    +(t?'<button class="im2-cellbtn im2-danger" type="button" data-a="clear">Clear Messages</button><button class="im2-cellbtn im2-danger" type="button" data-a="delc">Delete Conversation</button>':"");
   if(t)drawShared(a.body,t,"photos")}
  draw();if(t)bindCommon(a,t);
  a.body.addEventListener("click",function(e){var s=e.target.closest("[data-sw]");if(s){var v=s.getAttribute("aria-checked")!=="true";s.setAttribute("aria-checked",v);
    if(s.dataset.sw==="mute"){t.muted=v;a.body.querySelector("[data-a=mute]")&&(function(){draw()})()}if(s.dataset.sw==="rcpt")t.readRcpt=v;if(s.dataset.sw==="tr"){t.autoTr=v;toast(v?"Automatically Translate on":"Automatically Translate off")}if(s.dataset.sw==="fav")c.fav=v;save();renderInbox();if(onChange)onChange();return}
   if(e.target.closest("[data-photo]")){photoActions(c,function(){draw();if(onChange)onChange()});return}
   var b=e.target.closest("[data-a]");if(!b)return;var act=b.dataset.a;
   if(act==="call"||act==="video"){var tel=(c.handle||"").replace(/[^\d+]/g,"");if(/@/.test(c.handle||"")||tel.length<5){toast("No phone number for this contact");return}location.href=(act==="video"?"facetime:":"tel:")+tel;return}
   if(act==="mail"){if(/@/.test(c.handle||""))location.href="mailto:"+c.handle;else toast("No email address for this contact");return}
   if(act==="newc"){contactForm(c,function(){draw();renderInbox();if(onChange)onChange()});return}
   if(act==="addc"){contactsSheet();return}
   if(act==="sharec"){var txt=cname(c,true)+"\n"+c.handle;if(navigator.share)navigator.share({title:cname(c,true),text:txt}).catch(function(){});else copyText(txt);return}
   if(act==="msg"){var th=t||threadFor(c.id);if(!th){th={id:uid("t"),members:[c.id],name:"",pinned:false,pinOrder:99,muted:false,unread:false,readRcpt:true,bg:"none",msgs:[],sched:[],draft:""};S.threads.push(th);save()}closeAll();openThread(th.id,true);setTimeout(function(){$("im2_ta").focus()},500)}
   else if(act==="mute"){if(!t){toast("No conversation yet");return}t.muted=!t.muted;save();draw();renderInbox();toast(t.muted?"Alerts hidden":"Alerts on")}
   else if(act==="search"){closeAll();setTimeout(openTSearch,300)}
   else if(act==="edit"){contactForm(c,function(){draw();if(onChange)onChange()})}
   else if(act==="block"){if(c.blocked){c.blocked=false;save();draw();if(cur)renderHeader();toast("Contact unblocked")}else confirmSheet("Block "+cname(c,true)+"?","You will not receive messages from this contact.","Block Contact",function(){c.blocked=true;save();draw();if(cur)renderHeader();toast("Contact blocked")})}
   else if(act==="clear")confirmSheet("Clear all messages?","This conversation stays, but every message is removed.","Clear Messages",function(){t.msgs=[];t.sched=[];save();if(cur===t)renderChat();renderInbox();draw()})
   else if(act==="delc")confirmSheet("Delete this conversation?","Messages will be removed from this device.","Delete",function(){closeAll();deleteThread(t)})})}})}
function closeAll(){stack.slice().forEach(function(o){unmountOv(o)})}

/* Group Info */
function groupInfoSheet(t){sheet({title:"",render:function(a){
  function draw(){var m=t.members.slice(0,3),pos=[[30,0,60],[0,38,56],[64,40,56]];
   a.body.innerHTML='<div class="im2-grpavs">'+m.map(function(id,i){var c=C(id),p=pos[i];return avatar(c,"","").replace('aria-hidden="true"','style="left:'+p[0]+'px;top:'+p[1]+'px;width:'+p[2]+'px;height:'+p[2]+'px;font-size:'+Math.round(p[2]*.4)+'px" aria-hidden="true"')}).join("")+'</div>'
    +'<div class="im2-hero" style="padding-top:0"><h3>'+esc(t.name||tname(t))+'</h3><p>'+t.members.length+' People</p></div>'
    +'<div class="im2-form"><label>Group Name</label><div class="im2-row2"><input data-rn value="'+esc(t.name)+'" placeholder="Name this group" maxlength="60"><button class="im2-gpill im2-sm im2-pri" type="button" data-a="rename">Save</button></div></div>'
    +'<div class="im2-acts"><button class="im2-act'+(t.muted?" im2-on":"")+'" type="button" data-a="mute">'+(t.muted?I.bellx.replace(/14/g,"20"):I.bell)+(t.muted?"Unmute":"Mute")+'</button><button class="im2-act" type="button" data-a="search">'+I.search.replace(/18/g,"20")+'Search</button><button class="im2-act" type="button" data-a="add">'+I.plus.replace(/22/g,"20")+'Add</button></div>'
    +'<div class="im2-sec">'+t.members.length+' Members</div><div class="im2-card">'+t.members.map(function(id){var c=C(id);return'<button class="im2-crow2" type="button" data-mem="'+id+'" style="border-radius:0!important">'+avatar(c)+'<span style="flex:1;min-width:0"><b>'+esc(cname(c,true))+'</b><small>'+esc(c?c.handle:"")+'</small></span><span style="color:#636366">'+I.chevs+'</span></button>'}).join("")
    +'<button class="im2-cellbtn" type="button" data-a="add">+ Add Member</button></div>'
    +bgSection(t)+sharedSection(t)
    +'<div class="im2-card">'+sw(t.muted,"mute","Hide Alerts")+sw(t.readRcpt!==false,"rcpt","Send Read Receipts")+'</div>'
    +'<button class="im2-cellbtn im2-danger" type="button" data-a="leave">Leave this Conversation</button><button class="im2-cellbtn im2-danger" type="button" data-a="delc">Delete Conversation</button>';
   drawShared(a.body,t,"photos")}
  draw();bindCommon(a,t);
  a.body.addEventListener("click",function(e){var s=e.target.closest("[data-sw]");if(s){var v=s.getAttribute("aria-checked")!=="true";s.setAttribute("aria-checked",v);if(s.dataset.sw==="mute")t.muted=v;else t.readRcpt=v;save();renderInbox();return}
   var mm=e.target.closest("[data-mem]");if(mm){contactCard(C(mm.dataset.mem),threadFor(mm.dataset.mem),draw);return}
   var b=e.target.closest("[data-a]");if(!b)return;var act=b.dataset.a;
   if(act==="rename"){t.name=a.body.querySelector("[data-rn]").value.trim();save();renderHeader();renderInbox();draw();toast("Group renamed")}
   else if(act==="mute"){t.muted=!t.muted;save();draw();renderInbox()}
   else if(act==="search"){closeAll();setTimeout(openTSearch,300)}
   else if(act==="add")contactsSheet(function(id){if(t.members.indexOf(id)<0){t.members.push(id);save();draw();renderHeader();if(cur===t)renderChat();renderInbox();toast(cname(C(id))+" added")}})
   else if(act==="leave")confirmSheet("Leave this conversation?","You will stop getting messages from this group.","Leave",function(){closeAll();deleteThread(t);toast("You left the group")})
   else if(act==="delc")confirmSheet("Delete this conversation?","Messages will be removed from this device.","Delete",function(){closeAll();deleteThread(t)})});
  a.body.addEventListener("keydown",function(e){if(e.target.matches("[data-rn]")&&e.key==="Enter"){e.preventDefault();a.body.querySelector("[data-a=rename]").click()}})}})}

/* Poll creator */
function pollSheet(){sheet({title:"New Poll",short:true,right:{t:"Send",pri:true,fn:function(a){var q=a.body.querySelector("[data-q]").value.trim(),opts=[].map.call(a.body.querySelectorAll("[data-o]"),function(x){return x.value.trim()}).filter(Boolean);
   if(!q){toast("Ask a question");return}if(opts.length<2){toast("Add at least two choices");return}a.close();sendRich({type:"poll",poll:{q:q,opts:opts.map(function(t){return{t:t,v:[]}})}})}},render:function(a){
  a.body.innerHTML='<div class="im2-form"><label>Question</label><input data-q placeholder="Ask a question" maxlength="120"><label>Choices</label><div data-opts></div></div><button class="im2-cellbtn" type="button" data-addopt>+ Add Choice</button>';
  var box=a.body.querySelector("[data-opts]");function addOpt(v){if(box.children.length>=6){toast("Up to 6 choices");return}var d=D.createElement("div");d.style.marginBottom="8px";d.innerHTML='<input data-o placeholder="Choice '+(box.children.length+1)+'" maxlength="60" value="'+esc(v||"")+'">';box.appendChild(d)}
  addOpt("Yes");addOpt("No");a.body.querySelector("[data-addopt]").addEventListener("click",function(){addOpt();box.lastChild.querySelector("input").focus()});setTimeout(function(){a.body.querySelector("[data-q]").focus()},400)}})}
/* Photos */
function photoSheet(){sheet({title:"Photos",short:true,render:function(a){var ks=["lantern","storm","city","peak"];
  a.body.innerHTML='<button class="im2-cellbtn" type="button" data-pick>Choose from Device</button><div class="im2-sec">Samples</div><div class="im2-samples">'+ks.map(function(k){return'<button type="button" data-s="'+k+'"><img src="'+sampleImg(k)+'" alt="Sample photo"></button>'}).join("")+'</div>';
  a.body.addEventListener("click",function(e){var b=e.target.closest("button");if(!b)return;if(b.hasAttribute("data-pick")){a.close();$("im2_file").click();return}if(b.dataset.s){a.close();sendRich({type:"image",src:sampleImg(b.dataset.s)})}})}})}
/* Send Later */
function pad(n){return("0"+n).slice(-2)}
function localVal(t){var d=new Date(t);return d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate())+"T"+pad(d.getHours())+":"+pad(d.getMinutes())}
function sendLaterSheet(edit){var ta=$("im2_ta");sheet({title:edit?"Edit Scheduled":"Send Later",short:true,right:{t:edit?"Save":"Schedule",pri:true,fn:function(a){var txt=a.body.querySelector("[data-t]").value.trim(),at=new Date(a.body.querySelector("[data-at]").value).getTime();
   if(!txt){toast("Write a message");return}if(!at||at<=now()){toast("Pick a time in the future");return}
   if(edit){edit.text=txt;edit.at=at}else{cur.sched=cur.sched||[];cur.sched.push({id:uid("s"),text:txt,at:at});if(ta.value.trim()===txt){ta.value="";cur.draft="";autoGrow()}}save();a.close();renderChat();scrollBottom(true);toast("Scheduled for "+fmtWhen(at))}},render:function(a){
  a.body.innerHTML='<div class="im2-form"><label>Message</label><textarea data-t placeholder="Message">'+esc(edit?edit.text:ta.value)+'</textarea><label>Send At</label><input type="datetime-local" data-at value="'+localVal(edit?edit.at:now()+HOUR)+'" min="'+localVal(now())+'"></div>'
   +'<div class="im2-row2" style="flex-wrap:wrap;margin-top:12px;gap:6px">'+[["In 1 Hour",HOUR],["Tonight 9 PM","t9"],["Tomorrow 8 AM","m8"]].map(function(q){return'<button class="im2-gpill im2-sm" type="button" data-q="'+q[1]+'">'+q[0]+'</button>'}).join("")+'</div>';
  a.body.addEventListener("click",function(e){var b=e.target.closest("[data-q]");if(!b)return;var v=b.dataset.q,d=new Date();if(v==="t9"){d.setHours(21,0,0,0);if(d<=new Date())d.setDate(d.getDate()+1)}else if(v==="m8"){d.setDate(d.getDate()+1);d.setHours(8,0,0,0)}else d=new Date(now()+HOUR);a.body.querySelector("[data-at]").value=localVal(d.getTime())})}})}

/* ---------------------------------------------------------------- site menu (#bn-menu, always on the right) */
function bindSiteMenu(){D.querySelectorAll(".im2-sitemenu").forEach(function(a){a.innerHTML=I.menu;a.addEventListener("click",function(e){e.preventDefault();var d=$("bn-menu");if(!d)return;
  if(W.bnMenuOpen&&W.bnMenuClose){(d.classList.contains("bn-open")&&!d.classList.contains("bn-closing"))?W.bnMenuClose():W.bnMenuOpen()}else location.hash="#bn-menu"})})}

/* ---------------------------------------------------------------- boot */
/* iOS keyboard: keep the composer right above the keyboard by sizing the app to the visual viewport */
function bindViewport(){var vv=W.visualViewport;if(!vv)return;var app=$("im2"),f=function(){var kb=W.innerHeight-vv.height>120;app.style.height=kb?vv.height+"px":"";app.style.top=kb?vv.offsetTop+"px":"";app.style.bottom=kb?"auto":"";
 if(kb&&cur&&D.activeElement===$("im2_ta"))scrollBottom(false)};vv.addEventListener("resize",f);vv.addEventListener("scroll",f)}
function init(){S=load();Snd.init();bindViewport();
 $("im2_filter").innerHTML=I.filter;$("im2_compose").innerHTML=I.compose;$("im2_sic").innerHTML=I.search;$("im2_qx").innerHTML=I.xs;
 bindInbox();bindComposer();bindPhysics();bindChatGestures();bindMsgPress();bindTSearch();bindSiteMenu();injectSoundPill();
 var m=/#t=([^&]+)/.exec(location.hash),start=m?TH(decodeURIComponent(m[1])):null;
 renderInbox();if(start){openThread(start.id,false)}else if(!isPhone()){var v=visibleThreads();if(v.length)openThread(v[0].id,false)}else renderChat();
 var wasPhone=isPhone();W.addEventListener("resize",function(){var p=isPhone();if(p!==wasPhone){wasPhone=p;if(!p&&!cur){var v=visibleThreads();if(v.length)openThread(v[0].id,false)}else if(p&&cur)setPane("chat",false);renderInbox()}});
 W.BNComms2={sound:Snd,lp:LP,state:function(){return S},open:openThread,phys:Phys,edges:Edges,send:function(t){var ta=$("im2_ta");ta.value=t;autoGrow();send()},reset:function(){S=seed();save();renderInbox()}};W.BNBooted=true}
if(D.readyState==="loading")D.addEventListener("DOMContentLoaded",init);else init();
})();
