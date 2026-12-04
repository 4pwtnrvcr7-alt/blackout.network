/* Wire timeline (/wire). Windowed list, two-way paging, dim-in-place filters, anchored Condense (FLIP), live poll + refresh. */
(function(){"use strict";
var d=document,W=window,CFG=W.BN_TL||{cats:[],regions:[]};
var RM=W.matchMedia&&matchMedia("(prefers-reduced-motion: reduce)").matches;
var DUR=RM?0:460,EASE="cubic-bezier(.22,.8,.24,1)";
var $=function(id){return d.getElementById(id)};
var list=$("tl_list"),foot=$("tl_foot"),ctl=$("tl_ctl"),pill=$("tl_now"),stat=$("tl_stat"),qIn=$("tl_q"),qX=$("tl_qx"),
    bCond=$("tl_cond"),bWhen=$("tl_when"),jump=$("tl_jump"),jq=$("tl_jq"),dIn=$("tl_date"),bTop=$("tl_top"),bClear=$("tl_clear"),
    bFilt=$("tl_filt"),sheet=$("tl_sheet"),chipsC=$("tl_chips_c"),chipsR=$("tl_chips_r"),badge=$("tl_fbadge"),
    locF=$("tl_locf"),locIn=$("tl_loc"),locLab=$("tl_loclab"),radBox=$("tl_rad"),timeBox=$("tl_time"),
    bar=$("w2_bar"),bRef=$("tl_ref"),bNew=$("tl_new"),elUpd=$("tl_upd");
if(!list)return;
var CAT={},REG={};CFG.cats.forEach(function(c){CAT[c.k]=c});CFG.regions.forEach(function(r){REG[r.k]=r});
var DAYH=60,BUF=1.25,DBG={};
/* ---------- state */
var items=[],seen={},rows=[],rendered=new Map(),Hc={},He={},exp=new Set();
var topCur=null,topEnd=true,botCur=null,botEnd=false,loading={o:0,n:0},gen=0;
/* Dec 2 2026 (Matt pt338u): every shared filter (Type, Region, Time, Rank) restores from the page URL, same keys as the Heat Map. */
var U0=W.BNFilterURL?W.BNFilterURL.read():{types:[],regions:[],time:"",ranks:[]},okC={},okR={};
(CFG.cats||[]).forEach(function(c){okC[c.k]=1});(CFG.regions||[]).forEach(function(r){okR[r.k]=1});
var F={cats:new Set(U0.types.filter(function(k){return okC[k]})),regs:new Set(U0.regions.filter(function(k){return okR[k]})),time:U0.time==="all"?"":U0.time,sev:U0.ranks.join(","),loc:null,r:25},condensed=false,Q="",meta=null,total=0,tlTop=0,listH=0,padX=0,anim=false,crimeItems=[];
var NEW={},UPD={},GLOW={},SCANMSG="",pending=0,pollT=0,POLL=12000;
var SEEN_KEY="bn.wire.ref.v1";
/* Nov 27 2026 (Matt 11:09 PM ET: NEW on stories he had already seen). NEW now means: the id is not one this browser has already
   shown (kept in localStorage, survives reloads) AND the Wire first saw it after the previous page load. A story the server
   re-releases after a restart or re-check is added to the list quietly, never tagged NEW. */
var VIEW_KEY="bn.wire.view.v1",VIEW={ids:{},ord:[]},VIEW_THR=Date.now(),VIEW_AT=Date.now(),viewT=0;
(function(){try{var s=JSON.parse(localStorage.getItem(VIEW_KEY)||"");if(s&&typeof s==="object"){if(s.at>0)VIEW_THR=s.at;(s.ids||[]).forEach(function(id){if(!VIEW.ids[id]){VIEW.ids[id]=1;VIEW.ord.push(id)}})}}catch(e){}})();
function viewSave(){clearTimeout(viewT);viewT=0;try{if(VIEW.ord.length>1500){VIEW.ord.slice(0,VIEW.ord.length-1500).forEach(function(k){delete VIEW.ids[k]});VIEW.ord=VIEW.ord.slice(-1500)}
  localStorage.setItem(VIEW_KEY,JSON.stringify({at:VIEW_AT,ids:VIEW.ord}))}catch(e){}}
function viewKnow(id){if(VIEW.ids[id])return;VIEW.ids[id]=1;VIEW.ord.push(id);if(!viewT)viewT=setTimeout(viewSave,1200)}
function trulyNew(it){if(!it||VIEW.ids[it.id])return false;var f=it.fs?Date.parse(it.fs):NaN;return !isNaN(f)&&f>VIEW_THR}
viewSave();
var fS=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",hour:"numeric",minute:"2-digit",second:"2-digit"});
/* ---------- time (ET) */
var fD=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit"});
var fT=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",hour:"numeric",minute:"2-digit"});
var fL=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",month:"short",day:"numeric",year:"numeric"});
var fF=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"long",month:"long",day:"numeric",year:"numeric",hour:"numeric",minute:"2-digit"});
function dt(s){return new Date(s)}
function dayKey(s){var p=fD.formatToParts(dt(s)),o={};p.forEach(function(x){o[x.type]=x.value});return o.year+"-"+o.month+"-"+o.day}
var todayK=dayKey(new Date().toISOString()),yK=dayKey(new Date(Date.now()-864e5).toISOString());
function dayLabel(k,s){return k===todayK?"Today":k===yK?"Yesterday":fL.format(dt(s))}
var fU=new Intl.DateTimeFormat("en-US",{timeZone:"UTC",weekday:"long",month:"long",day:"numeric",year:"numeric"}),fUs=new Intl.DateTimeFormat("en-US",{timeZone:"UTC",weekday:"short",month:"short",day:"numeric",year:"numeric"});
function tm(s){return fT.format(dt(s))}
function seenAt(it){return it.t}
/* ---------- helpers */
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]})}
var qRx=null;
function hl(s){s=esc(s);return qRx?s.replace(qRx,"<mark>$1</mark>"):s}
function rkc(r){var n=rkDisp(r);if(n==null)return"rn";return n>=7?"rh":"r"+n}
var RN={0:"Noise",1:"Low",2:"Low",3:"Minor",4:"Elevated",5:"Notable",6:"Serious",7:"Major",8:"Severe",9:"Critical",10:"Catastrophic"};
function ticks(r){var n=rkDisp(r),h="";for(var i=1;i<=10;i++)h+='<i class="'+(n!=null&&i<=n?(n>=7?"on hot":"on"):"")+'"></i>';return'<span class="tl-ticks" aria-hidden="true">'+h+"</span>"}
/* Dec 2 2026 (Matt pt328u): F.sev is the 0-10 multi-select as a canonical list ("2,8,10"), "" = every rank. */
var RKS={},RKK=null;function rkSet(){if(RKK!==F.sev){RKK=F.sev;RKS={};String(F.sev||"").split(",").forEach(function(x){if(x!=="")RKS[+x]=1})}return RKS}
function rkArr(){return F.sev?String(F.sev).split(",").map(Number):[]}
/* time chip token -> earliest allowed ms: 1h, 6h, 24h, 7d, 30d (a bare number is days) */
function tCut(t){var m=String(t).match(/^(\d+(?:\.\d+)?)([hd])?$/);if(!m)return 0;return Date.now()-(+m[1])*(m[2]==="h"?36e5:864e5)}
var TLAB={"1h":"1 hour","6h":"6 hours","today":"Today","24h":"24 hours","7d":"7 days","30d":"30 days","1":"24 hours","7":"7 days","30":"30 days"};
function writeURL(){if(W.BNFilterURL)W.BNFilterURL.write({types:Array.from(F.cats),regions:Array.from(F.regs),time:F.time||"all",ranks:rkArr()},"all")}
function nFilt(){return F.cats.size+F.regs.size+(F.time?1:0)+(F.sev?1:0)+(F.loc?1:0)}
function active(){return nFilt()>0}
function miles(a,b,c,d){var p=Math.PI/180,x=0.5-Math.cos((c-a)*p)/2+Math.cos(a*p)*Math.cos(c*p)*(1-Math.cos((d-b)*p))/2;return 3958.8*2*Math.asin(Math.sqrt(Math.max(0,x)))}
function match(it){
  if(F.cats.size&&!F.cats.has(it.k))return false;
  if(F.regs.size&&!F.regs.has(it.g))return false;
  if(F.sev){var r=rkDisp(it.r);if(r==null||!rkSet()[r])return false}
  if(F.time){var tw=seenAt(it);if(F.time==="today"){if(dayKey(tw)!==todayK)return false}else if(new Date(tw).getTime()<tCut(F.time))return false}
  if(F.loc){if(it.crime)return true;if(it.lat==null||it.lon==null)return false;if(miles(F.loc.lat,F.loc.lon,it.lat,it.lon)>F.loc.r)return false}
  return true;
}
/* ---------- row html */
function itemHTML(it,open){
  var c=CAT[it.k]||CAT.other||{color:"#777",label:"Other"},T=tv(it),nt=T!==it?' notranslate" translate="no':"";
  var h='<button type="button" class="tl-hd" aria-expanded="'+(open?"true":"false")+'"><span class="tl-tm">'+(it["do"]?'<abbr title="Dated by day only">&mdash;</abbr>':esc(tm(seenAt(it))))+'</span><span class="tl-nd" aria-hidden="true"></span>'+
    '<span class="tl-tx"><span class="tl-h'+nt+'">'+hl(T.h)+'</span><span class="tl-s'+(it.a?" tl-sa":"")+'"><b class="tl-k">'+esc(c.label)+"</b>"+(it.a?'<b class="tl-ar">Archive</b>':"")+(T.s?'<span class="tl-st'+(TRL!=="en"?' notranslate" translate="no':"")+'">'+hl(T.s)+"</span>":"")+"</span></span>"+
    '<span class="tl-rk '+rkc(it.r)+'" title="Rank '+((rkDisp(it.r)==null)?"n/a":rkDisp(it.r))+'">'+((rkDisp(it.r)==null)?"&ndash;":rkDisp(it.r))+"</span></button>";
  if(open)h+=drawerHTML(it);
  return h;
}
function xIntent(it){
  /* Nov 30 2026 (Matt pt93u): Post on X always opens X's compose window (headline + story link); lazyXu upgrades it to the tagged URL */
  return"https://x.com/intent/post?text="+encodeURIComponent(String(it.h||"").slice(0,240))+"&url="+encodeURIComponent("https://blackout.network/wire/"+it.id+"?s=x")}
function lazyXu(it){
  /* rows the server has not pre-warmed arrive with no xu: fetch the 5-tag Post-on-X URL once, then fix the link */
  if(!it._xp){it._xp=1;fetch("/api/wire_tl/xu?id="+encodeURIComponent(it.id),{credentials:"same-origin"}).then(function(r){return r.ok?r.json():null}).then(function(j){
    if(!j||!j.xu)return;it.xu=j.xu;var a=document.querySelectorAll('a[data-xid="'+it.id+'"]');for(var i=0;i<a.length;i++)a[i].href=j.xu}).catch(function(){it._xp=0})}
  return""}
function warmShare(it){
  /* Dec 3 2026 (Matt t447u/t448u): X's crawler hit a cold story page / card and posted the link with no image. Opening the drawer (or touching Post on X)
     builds the share page + card on the server while the visitor is still typing, so X's own crawl is a cache hit. Fire and forget, once per story. */
  if(it&&!it.a&&it.id&&!it._xw){it._xw=1;try{fetch("/api/wire_tl/xwarm?id="+encodeURIComponent(it.id),{credentials:"omit",keepalive:true}).catch(function(){it._xw=0})}catch(e){}}
  return""}
function drawerHTML(it){
  var r=rkDisp(it.r),cnt={},src=(it.l||[]).map(function(l){var nm=l.s||l.u.replace(/^https?:\/\/(www\.)?/,"").split("/")[0];cnt[nm]=(cnt[nm]||0)+1;if(cnt[nm]>1)nm+=" ("+cnt[nm]+")";return'<li><a href="'+esc(l.u)+'" target="_blank" rel="noopener nofollow">'+esc(nm)+'<span aria-hidden="true"> &#8599;</span></a></li>'}).join("");
  var when=it["do"]?fU.format(dt(seenAt(it)))+" (date only)":fF.format(dt(seenAt(it)))+" ET";
  var go=!it.a?'<a class="w2-btn tl-go" href="/wire/'+esc(it.id)+'">Full story <span aria-hidden="true">&rarr;</span></a>':
        ((it.l&&it.l[0])?'<a class="w2-btn tl-go" href="'+esc(it.l[0].u)+'" target="_blank" rel="noopener nofollow">View source record <span aria-hidden="true">&#8599;</span></a>':"");
  var xshare=(!it.a&&it.xu)?'<a class="w2-btn tl-go" href="'+esc(it.xu)+'" target="_blank" rel="noopener noreferrer">Post on X</a>':
    (!it.a?'<a class="w2-btn tl-go" data-xid="'+esc(it.id)+'" href="'+esc(it.xu||xIntent(it))+'" target="_blank" rel="noopener noreferrer">Post on X</a>'+lazyXu(it):"");
  /* Dec 4 2026 (Matt t545u): Show on map beside Full story and Post on X when the story has coordinates or a resolved Where. Same /map?story=<id>&s=x deep link x7 uses. */
  var mapBtn=it.ml?'<a class="w2-btn tl-go" href="'+esc(it.ml)+'">Show on map</a>':"";
  warmShare(it);
  var T=tv(it),nt=T!==it?' notranslate" translate="no':"";
  return'<div class="tl-dr"><div class="tl-dri">'+(T.d?'<p class="tl-d'+nt+'">'+hl(T.d)+"</p>":"")+
    '<dl class="tl-facts"><div><dt>'+(it.a?"Archive rank":"Rank")+'</dt><dd class="tl-rkf '+rkc(r)+'">'+ticks(r)+"<b>"+(r==null?"&ndash;":r)+"</b><span>"+(r==null?"":esc(RN[r]||""))+"</span></dd></div>"+
    (it.c?"<div><dt>Confidence</dt><dd>"+esc(it.c)+"</dd></div>":"")+
    "<div><dt>"+(it.a?"Recorded":"Seen")+"</dt><dd>"+esc(when)+"</dd></div>"+
    (it.loc?"<div><dt>Where</dt><dd>"+esc(it.loc)+"</dd></div>":"<div><dt>Region</dt><dd>"+esc((REG[it.g]||{}).label||"")+"</dd></div>")+
    (it.a?"":"<div><dt>Reports</dt><dd>"+(it.n||1)+" report"+((it.n||1)===1?"":"s")+(it.f?" &middot; "+it.f+" source famil"+(it.f===1?"y":"ies"):"")+"</dd></div>")+"</dl>"+
    (it.tg&&it.tg.length?'<ul class="tl-tg" aria-label="Tags">'+it.tg.slice(0,7).map(function(t){return"<li>"+esc(t)+"</li>"}).join("")+"</ul>":"")+
    (src?'<p class="tl-sl">Sources</p><ul class="tl-src">'+src+"</ul>":"")+
    '<div class="tl-act">'+go+mapBtn+xshare+(it.a?'<span class="tl-arch">Archive record</span>':"")+"</div></div></div>";
}
/* ---------- Dec 2 2026 (Matt t295u): every story in the visitor's global site language.
   The server already sends non-English stories in English (o = original, ol = source language, tp = English still being made).
   For any other site language (localStorage / cookie "bn_lang", set by the site-wide picker) the stories on the page are sent to
   /api/translate/wire in small batches; cached ones come back at once, the rest are polled. Item objects are never changed: the
   translation lives in TRC and only the row html reads it, so refresh / "updated" checks keep comparing the server's text.
   Picking a language anywhere on the site (picker, another tab) re-translates the list live. If the translator is down the
   headline is shown as sent (the site-wide translator may still translate it, since it is not marked notranslate). The summary
   span is notranslate outside English: Google's page translator otherwise merges it with the category label. When the server
   answers {browser:1} (Google refuses the server and its paid engine is English-only) the page translates the stories itself for
   10 minutes (TRW): the visitor's browser calls Google's public translate endpoint (already allowed by the site CSP; Google's
   page translator does not pick up rows added later), at most ~1.5 requests/s, 12 strings per request, cached in localStorage. */
var TRA={zh:"zh-CN",zt:"zh-TW",pb:"pt",nb:"no",he:"iw",jv:"jw"},TRW={},TRC={},TRQ=[],TRQd={},TRN={},TRT=0,TRB=0,TRR=0,TRL=trLang();
function trLang(){var l="";try{l=localStorage.getItem("bn_lang")||""}catch(e){}
  if(!l){var m=d.cookie.match(/(?:^|; )bn_lang=([^;]*)/);l=m?decodeURIComponent(m[1]):""}
  l=TRA[l]||l||"en";return /^[a-z]{2,3}(-[A-Z]{2})?$/.test(l)?l:"en"}
function trBase(l){l=String(l||"").split("-")[0].toLowerCase();return TRA[l]||l}
function trOrig(it){var o=it.o||{};return{h:o.h||it.h||"",s:(o.s!=null&&o.s!=="")?o.s:(it.s||""),d:(o.d!=null&&o.d!=="")?o.d:(it.d||"")}}
/* source text: the server's English for every other language (one known source language, so batches never mix languages);
   the original only while the server's English is still pending (tp) */
function trSrc(it){return(TRL==="en"||it.tp)?trOrig(it):{h:it.h||"",s:it.s||"",d:it.d||""}}
function trKey(it,S){return TRL+"|"+it.id+"|"+S.h.length+":"+S.h.slice(0,60)+"|"+S.s.length+"|"+S.d.length}
function tv(it){
  if(!it||it.crime)return it;
  if(TRL==="en"&&!it.tp)return it;
  if(TRL!=="en"&&it.o&&it.ol&&trBase(it.ol)===trBase(TRL))return trOrig(it);   /* the story was written in the visitor's language */
  var S=trSrc(it),k=trKey(it,S),v=TRC[k];if(v)return v;
  if(!TRQd[k]&&(TRN[k]||0)<8){TRQd[k]=1;TRQ.push({k:k,it:it,S:S,auto:!!it.tp});if(!TRT)TRT=setTimeout(trFlush,120)}
  return it}
function trFlush(){TRT=0;if(TRB||!TRQ.length)return;
  if(TRL!=="en"&&TRW[TRL]){trBrowser();return}
  var lang=TRL,batch=[],sz=0;  /* the server reads at most 64 KB of body; stay well under it */
  while(TRQ.length&&batch.length<40){var n=JSON.stringify(TRQ[0].S).length+24;if(batch.length&&sz+n>30000)break;sz+=n;batch.push(TRQ.shift())}
  var body={to:lang,items:batch.map(function(x,i){return{id:"i"+i,h:x.S.h,s:x.S.s,d:x.S.d}})};
  TRB=1;fetch("/api/translate/wire",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})
  .then(function(r){if(r.status===429)throw 429;if(!r.ok)throw r.status;return r.json()}).then(function(j){
    if(!j||lang!==TRL)return;var ch=[],retry=[];
    if(j.browser){TRW[lang]=Date.now();setTimeout(function(){delete TRW[lang]},6e5)}
    batch.forEach(function(x,i){var o=j.out&&j.out["i"+i];
      if(o){TRC[x.k]={h:o.h||x.S.h,s:o.s!=null?o.s:x.S.s,d:o.d!=null?o.d:x.S.d};ch.push(x.it)}
      else if(j.browser)TRQ.push(x);                 /* the browser engine takes it from here */
      else{TRN[x.k]=(TRN[x.k]||0)+1;retry.push(x)}});
    if(ch.length)trPaint(ch);
    if(retry.length)setTimeout(function(){if(lang!==TRL)return;retry.forEach(function(x){if((TRN[x.k]||0)<8)TRQ.push(x)});if(TRQ.length&&!TRT)TRT=setTimeout(trFlush,60)},2500);
  }).catch(function(e){batch.forEach(function(x){TRN[x.k]=(TRN[x.k]||0)+(e===429?3:1)});setTimeout(function(){if(lang!==TRL)return;batch.forEach(function(x){if((TRN[x.k]||0)<8)TRQ.push(x);else delete TRQd[x.k]});if(TRQ.length&&!TRT)TRT=setTimeout(trFlush,60)},e===429?60000:4000)})
  .then(function(){TRB=0;if(TRQ.length&&!TRT)TRT=setTimeout(trFlush,60)})}
var TRLS="bn.wire.tr.v1",TRS=null,TRX=0;
function trH(s){var h=5381;for(var i=0;i<s.length;i++)h=((h<<5)+h+s.charCodeAt(i))|0;return(h>>>0).toString(36)+s.length}
function trStore(){if(TRS)return TRS;try{TRS=JSON.parse(localStorage.getItem(TRLS)||"{}")||{}}catch(e){TRS={}}return TRS}
function trStoreSave(){try{var k=Object.keys(TRS);if(k.length>2500)k.slice(0,k.length-2000).forEach(function(x){delete TRS[x]});localStorage.setItem(TRLS,JSON.stringify(TRS))}catch(e){}}
function trBrowser(){ /* visitor-side Google translate for the queued stories (see TRW above) */
  if(TRB)return;var lang=TRL;if(Date.now()<TRX){TRQ=[];return}
  var batch=TRQ.splice(0,8),S=trStore(),need=[],own=[],seenS={};
  batch.forEach(function(x){var mine=[];["h","s","d"].forEach(function(f){var t=(x.S[f]||"").replace(/\s+/g," ").trim();if(t&&S[lang+"|"+trH(t)]==null&&!seenS[t]){seenS[t]=1;(x.auto?mine:need).push(t)}});if(mine.length)own.push(mine)});
  function done(){var ch=[];batch.forEach(function(x){var o={},ok=true;["h","s","d"].forEach(function(f){var t=(x.S[f]||"").replace(/\s+/g," ").trim();
      if(!t){o[f]="";return}var v=S[lang+"|"+trH(t)];if(v==null)ok=false;else o[f]=v});
      if(ok&&lang===TRL){TRC[x.k]=o;ch.push(x.it)}else delete TRQd[x.k]});
    trStoreSave();if(ch.length)trPaint(ch)}
  var chunks=[],cur=[],len=0;need.forEach(function(t){if(cur.length>=12||len+t.length>3500){chunks.push(cur);cur=[];len=0}cur.push(t);len+=t.length+1});if(cur.length)chunks.push(cur);
  chunks.forEach(function(c){c.sl="en"});own.forEach(function(c){c.sl="auto";chunks.push(c)});
  TRB=1;(function next(i){
    if(i>=chunks.length||lang!==TRL){TRB=0;done();if(TRQ.length&&!TRT)TRT=setTimeout(trFlush,250);return}
    var c=chunks[i];
    fetch("https://translate.googleapis.com/translate_a/single?client=gtx&dt=t&sl="+c.sl+"&tl="+encodeURIComponent(lang),{method:"POST",body:new URLSearchParams({q:c.join("\n")})})
    .then(function(r){if(r.status===429||r.status===403)throw 429;if(!r.ok)throw r.status;return r.json()}).then(function(j){
      var out=((j&&j[0])||[]).map(function(x){return x&&typeof x[0]==="string"?x[0]:""}).join("").split("\n");
      if(out.length===c.length)c.forEach(function(t,n){S[lang+"|"+trH(t)]=out[n].trim()||t});
      setTimeout(function(){next(i+1)},700)})
    .catch(function(e){if(e===429)TRX=Date.now()+6e5;TRB=0;done()})})(0)}
function trPaint(arr){ /* re-measure the changed rows and redraw what is on screen */
  var seenI={};arr=arr.filter(function(it){if(seenI[it.id])return false;seenI[it.id]=1;delete Hc[it.id];delete He[it.id];return true});try{measure(arr,false)}catch(e){}
  clearTimeout(TRR);TRR=setTimeout(function(){if(rows.length)relabel()},180)}
function trSet(l){l=TRA[l]||l||"en";if(l===TRL)return;TRL=l;TRQ=[];TRQd={};TRN={};Hc={};He={};if(rows.length)relabel()}
W.addEventListener("bn:lang",function(e){trSet((e&&e.detail)||trLang())});
W.addEventListener("storage",function(e){if(!e||e.key==="bn_lang")trSet(trLang())});
setInterval(function(){var l=trLang();if(l!==TRL)trSet(l)},3000);
/* Google's page translator swaps row text after the rows were measured: re-check row heights whenever it touches the list, so
   longer translated rows never overlap the next one (heal() writes the real heights back and lays the list out again). */
if(W.MutationObserver){var trMoT=0;new MutationObserver(function(){if(TRL==="en")return;clearTimeout(trMoT);trMoT=setTimeout(function(){healAt=0;heal()},250)})
  .observe(list,{childList:true,subtree:true,characterData:true})}
W.BNWireTR={get lang(){return TRL},stats:function(){return{cached:Object.keys(TRC).length,queued:TRQ.length}}};
/* ---------- rows model */
function rebuild(){
  var out=[],last=null,day=null,i,it,k,pins=[],rest=[];
  if(SCANMSG)out.push({key:"scan",scan:1,day:0,k:"scan",label:SCANMSG,n:0,m:0,top:0,hid:false});
  for(i=0;i<items.length;i++){if(items[i]._pin)pins.push(items[i]);else rest.push(items[i])}
  if(pins.length){
    day={key:"d:pin",day:1,k:"pin",label:"Updated",n:pins.length,m:0,top:0,hid:false,pin:1};out.push(day);
    for(i=0;i<pins.length;i++){day.n++;out.push({key:pins[i].id,it:pins[i],top:0,hid:false,day:0})}
  }
  for(i=0;i<rest.length;i++){it=rest[i];k=dayKey(seenAt(it));
    if(k!==last){day={key:"d:"+k,day:1,k:k,label:dayLabel(k,seenAt(it)),n:0,m:0,top:0,hid:false};out.push(day);last=k}
    day.n++;out.push({key:it.id,it:it,top:0,hid:false,day:0});}
  rows=out;flags();
}
function flags(){ /* match + hidden */
  var a=active(),day=null;
  for(var i=0;i<rows.length;i++){var r=rows[i];
    if(r.scan){r.hid=false;r.mt=true;continue}
    if(r.day){day=r;r.m=0;continue}
    r.mt=!a||match(r.it);if(day&&r.mt)day.m++;r.hid=condensed&&a&&!r.mt;}
  for(i=0;i<rows.length;i++){r=rows[i];if(r.day)r.hid=condensed&&a&&r.m===0}
}
function hOf(r){if(r.scan)return 48;if(r.day)return DAYH;return exp.has(r.key)?(He[r.key]||Hc[r.key]||96):(Hc[r.key]||est(r.it))}
var cw=360;
function est(it){var cpl=Math.max(18,(cw-130)/8.6);return 34+Math.min(2,Math.ceil(it.h.length/cpl))*22+20}
function layout(){var y=0;for(var i=0;i<rows.length;i++){var r=rows[i];r.top=y;if(!r.hid)y+=hOf(r)}listH=y;setH()}
function setH(){list.style.height=(listH+padX)+"px"}
function measureTop(){tlTop=list.getBoundingClientRect().top+W.scrollY}
/* measurer: exact heights before rows are ever shown */
var meas=d.createElement("div");meas.className="tl-list tl-meas";meas.setAttribute("aria-hidden","true");list.parentNode.appendChild(meas);
function measure(arr,open){
  if(!arr.length)return;meas.style.width=list.clientWidth+"px";
  meas.innerHTML=arr.map(function(it){return'<div class="tl-it'+(open?" open":"")+'">'+itemHTML(it,open)+"</div>"}).join("");
  var ch=meas.children;for(var i=0;i<ch.length;i++){var h=ch[i].offsetHeight;if(open)He[arr[i].id]=h;else Hc[arr[i].id]=h}
  meas.innerHTML="";
}
/* ---------- window rendering */
function idxAt(y){var lo=0,hi=rows.length-1,a=0;while(lo<=hi){var m=(lo+hi)>>1;if(rows[m].top<=y){a=m;lo=m+1}else hi=m-1}
  while(a>0&&rows[a].hid)a--;return a}
function rowAt(y){var i=idxAt(y);while(i<rows.length&&rows[i].hid)i++;return i}
function nodeFor(r){
  var n=rendered.get(r.key);if(n)return n;
  n=d.createElement("div");
  if(r.scan){n.className="tl-scanline";n.setAttribute("role","status");n.innerHTML="<span>"+esc(r.label)+"</span>"}
  else if(r.day){n.className="tl-day";n.innerHTML='<span>'+esc(r.label)+"</span>"}
  else{var c=CAT[r.it.k]||{color:"#777"};n.className="tl-it"+(exp.has(r.key)?" open":"")+(rkDisp(r.it.r)>=7?" major":"");n.setAttribute("role","listitem");n.style.setProperty("--c",c.color);
    n.innerHTML=itemHTML(r.it,exp.has(r.key));n._r=r}
  n._k=r.key;list.appendChild(n);rendered.set(r.key,n);return n;
}
function isNew(id){return !!(NEW[id]&&Date.now()-NEW[id]<90000)}
function isUpdated(id){return !!(UPD[id]&&Date.now()-UPD[id]<90000)}
function isGlow(id){return !!(GLOW[id]&&Date.now()-GLOW[id]<2600)}
function paint(n,r){n.style.top=r.top+"px";n._r=r;if(r.scan)return;if(!r.day){var dim=!condensed&&!r.mt;if(n._dim!==dim){n._dim=dim;n.classList.toggle("dim",dim)}
    var nw=isNew(r.it.id),up=!nw&&isUpdated(r.it.id),gl=isGlow(r.it.id),hi=rkDisp(r.it.r)>=7;
    if(n._new!==nw){n._new=nw;n.classList.toggle("fresh",nw)}
    if(n._upd!==up){n._upd=up;n.classList.toggle("updated",up)}
    if(n._glow!==gl){n._glow=gl;n.classList.toggle("glow",gl)}
    if(n._major!==hi){n._major=hi;n.classList.toggle("major",hi)}}else{var dd=active()&&!condensed&&r.m===0;if(n._dim!==dd){n._dim=dd;n.classList.toggle("dim",dd)}}}
function render(keep){
  var sy=W.scrollY,vh=W.innerHeight,y0=sy-tlTop-vh*BUF,y1=sy-tlTop+vh*(1+BUF),want=new Set();
  if(rows.length){for(var i=idxAt(Math.max(0,y0));i<rows.length&&rows[i].top<=y1;i++){var r=rows[i];if(r.hid)continue;want.add(r.key);paint(nodeFor(r),r)}}
  var gone=[];rendered.forEach(function(n,k){if(!want.has(k)){rendered.delete(k);if(keep)gone.push(n);else n.remove()}});
  heal();
  return gone;
}
/* Nov 27 2026 (Matt 11:30 PM ET: rows stacked on each other). Rows are absolutely placed from measured heights; a height measured at
   the wrong width / before fonts / without the New tag drifts from the real one and the rows below overlap it. After every render
   the real height of each shown row is compared with the model; any drift is written back and the list is laid out again. */
var healT=0,healN=0,healAt=0;
function heal(){if(healT)return;healT=requestAnimationFrame(function(){healT=0;if(d.hidden)return;
  var nw=Date.now();if(nw-healAt>3000){healAt=nw;healN=0}if(++healN>10)return;
  var fix=0;rendered.forEach(function(n,k){var r=n._r;if(!r||r.scan||r.day||r.hid||exp.has(k))return;
    var h=n.offsetHeight;if(h<24)return;if(Math.abs(h-hOf(r))>1.5){Hc[k]=h;fix++}});
  if(fix)keepAnchor(function(){})})}
/* ---------- scroll anchoring */
function anchorRow(){ /* row at the viewport centre that is shown */
  var c=W.scrollY+W.innerHeight/2-tlTop;if(!rows.length)return null;var i=rowAt(c);if(i>=rows.length)i=rows.length-1;
  while(i>0&&(rows[i].hid||rows[i].top>c))i--;return rows[i]||null;
}
function keepAnchor(fn){ /* run fn (which rebuilds rows) and keep the first visible row's screen position */
  var sy=W.scrollY,a=null,off=0;
  if(rows.length&&sy+W.innerHeight>tlTop){var i=rowAt(Math.max(0,sy-tlTop+ctlH()));a=rows[i];if(a)off=a.top+tlTop-sy}
  var ak=a&&a.key;fn();layout();
  if(ak){for(var j=0;j<rows.length;j++)if(rows[j].key===ak){var ny=rows[j].top+tlTop-off;if(Math.abs(ny-sy)>.5)W.scrollTo(0,ny);break}}
  render();
}
function ctlH(){return ctl.getBoundingClientRect().bottom>0?ctl.getBoundingClientRect().bottom:0}
/* ---------- FLIP transition: change hidden/expanded state while one row stays put on screen */
function transition(mut,pin){
  measureTop();
  var sy=W.scrollY,vh=W.innerHeight,old=new Map(),cY=sy+vh/2-tlTop;
  rows.forEach(function(r){old.set(r.key,{top:r.top,hid:r.hid,h:r.hid?0:hOf(r)})});
  var before=new Map(rendered);
  mut();flags();layout();
  var a=null,target=null;
  if(pin){for(var i=0;i<rows.length;i++)if(rows[i].key===pin){a=rows[i];break}}
  if(!a){ /* the row under the viewport centre; if Condense removes it, the nearest surviving row (in time) takes its place */
    var ci=-1;for(i=0;i<rows.length;i++){var o0=old.get(rows[i].key);if(o0.hid)continue;if(o0.top<=cY)ci=i;else break}
    if(ci>=0&&!rows[ci].hid)a=rows[ci];
    else if(ci>=0){var c0=old.get(rows[ci].key);target=c0.top+tlTop-sy;
      for(var dd=1;dd<rows.length&&!a;dd++){var up=rows[ci-dd],dn=rows[ci+dd];
        if(dn&&!dn.hid&&!dn.day&&!old.get(dn.key).hid){a=dn;break}if(up&&!up.hid&&!up.day&&!old.get(up.key).hid){a=up;break}}}
  }
  var ny=sy;DBG.pin=a&&a.key;DBG.moved=target!=null;
  if(a){var o=old.get(a.key);ny=target!=null?a.top+tlTop-target:a.top-o.top+sy}
  var need=ny+vh-(tlTop+listH+foot.offsetHeight);padX=need>0?Math.ceil(need)+2:0;setH();
  if(ny<0)ny=0;
  if(Math.abs(ny-W.scrollY)>.5)W.scrollTo(0,ny);
  var gone=render(true),dy0=ny-sy;
  if(!DUR){gone.forEach(function(n){n.remove()});return}
  anim=true;var done=0,fin=function(){if(--done<=0){anim=false;trimPad()}};
  rendered.forEach(function(n,k){var r=n._r,o=old.get(k);if(!r)return;
    if(!o||o.hid){done++;n.animate([{opacity:0},{opacity:1}],{duration:DUR,easing:EASE}).onfinish=fin;return}
    var dy=(o.top+tlTop-sy)-(r.top+tlTop-ny);
    if(Math.abs(dy)<.5)return;
    if(dy>vh*1.15)dy=vh*1.15;if(dy<-vh*1.15)dy=-vh*1.15;
    done++;n.animate([{transform:"translateY("+dy+"px)"},{transform:"translateY(0)"}],{duration:DUR,easing:EASE}).onfinish=fin;
  });
  gone.forEach(function(n){var o=old.get(n._k);if(!o){n.remove();return}
    var r=null;for(var i=0;i<rows.length;i++)if(rows[i].key===n._k){r=rows[i];break}
    if(r&&!r.hid){ /* still shown, just moved out of the window: slide it along, then drop it */
      var dy=(o.top+tlTop-sy)-(r.top+tlTop-ny);n.style.top=r.top+"px";done++;
      n.animate([{transform:"translateY("+dy+"px)"},{transform:"translateY(0)"}],{duration:DUR,easing:EASE}).onfinish=function(){n.remove();fin()};return}
    /* removed by Condense: fade where it was on screen */
    n.style.top=(o.top+dy0)+"px";n.style.pointerEvents="none";done++;
    n.animate([{opacity:1,transform:"scale(1)"},{opacity:0,transform:"scale(.985)"}],{duration:DUR*.7,easing:"ease-out",fill:"forwards"}).onfinish=function(){n.remove();fin()};
  });
  if(!done){anim=false;trimPad()}
}
function trimPad(){if(!padX)return;var need=W.scrollY+W.innerHeight-(tlTop+listH+foot.offsetHeight);var p=need>0?Math.ceil(need)+2:0;if(p<padX){padX=p;setH()}}
/* ---------- expand / collapse */
function toggle(key){
  var r=null;for(var i=0;i<rows.length;i++)if(rows[i].key===key){r=rows[i];break}if(!r||anim)return;
  var n=rendered.get(key),opening=!exp.has(key),hd=n&&n.querySelector(".tl-hd");
  if(opening){
    if(!He[key])measure([r.it],true);
    if(!r.it.a&&!r.it._pf){r.it._pf=1;try{var pl=d.createElement("link");pl.rel="prefetch";pl.href="/wire/"+r.it.id;d.head.appendChild(pl)}catch(e){}}
    transition(function(){exp.add(key);if(n){n.classList.add("open");n.insertAdjacentHTML("beforeend",drawerHTML(r.it));hd&&hd.setAttribute("aria-expanded","true");var dr=n.querySelector(".tl-dr");
      if(DUR&&dr)dr.animate([{clipPath:"inset(0 0 100% 0)",opacity:.3},{clipPath:"inset(0 0 0 0)",opacity:1}],{duration:DUR,easing:EASE});}},key);
    /* if the drawer runs below the fold, glide it into view */
    setTimeout(function(){var nn=rendered.get(key);if(!nn)return;var b=nn.getBoundingClientRect();var over=b.bottom-(W.innerHeight-16);
      if(over>0)W.scrollBy({top:Math.min(over,b.top-ctlH()-12),behavior:RM?"auto":"smooth"})},DUR+20);
  }else{
    transition(function(){var dr2=n&&n.querySelector(".tl-dr");exp.delete(key);hd&&hd.setAttribute("aria-expanded","false");
      if(n&&dr2&&DUR){dr2.style.position="absolute";dr2.style.left="0";dr2.style.right="0";dr2.style.top=(hd?hd.offsetHeight:0)+"px";
        dr2.animate([{clipPath:"inset(0 0 0 0)",opacity:1},{clipPath:"inset(0 0 100% 0)",opacity:.2}],{duration:DUR,easing:EASE,fill:"forwards"}).onfinish=function(){dr2.remove();n.classList.remove("open")};}
      else if(n){dr2&&dr2.remove();n.classList.remove("open")}},key);
  }
}
list.addEventListener("click",function(e){if(e.target.closest("a,.tl-src,.tl-act,.tl-dr"))return;var hd=e.target.closest(".tl-hd");if(!hd)return;var n=hd.parentNode;if(n&&n._k)toggle(n._k)});
/* ---------- data */
/* Dec 1 2026 (Matt t140u): a hung /api/wire_tl left "LOADING OLDER SIGNALS" spinning forever.
   Abort after 8 s and retry once; the footer then offers a Retry button instead of spinning. */
var API_MS=8000,loadErr=0;
function api(qs,tries){
  tries=tries||0;
  var ctl=typeof AbortController!=="undefined"?new AbortController():null;
  var to=0;
  if(ctl)to=setTimeout(function(){try{ctl.abort()}catch(e){}},API_MS);
  return fetch("/api/wire_tl?"+qs+(qs?"&":"")+"_="+Date.now(),{credentials:"same-origin",cache:"no-store",headers:{"Cache-Control":"no-store","Pragma":"no-cache"},signal:ctl?ctl.signal:undefined}).then(function(r){
    if(to)clearTimeout(to);
    if(!r.ok)throw new Error(r.status);
    return r.json();
  },function(err){
    if(to)clearTimeout(to);
    if(tries<1)return new Promise(function(ok,bad){setTimeout(function(){api(qs,tries+1).then(ok,bad)},800)});
    throw err;
  });
}
function qp(){var p=[];if(Q)p.push("q="+encodeURIComponent(Q));if(F.loc){p.push("lat="+F.loc.lat);p.push("lon="+F.loc.lon);p.push("r="+F.loc.r)}if(F.sev)p.push("ranks="+encodeURIComponent(F.sev).replace(/%2C/g,","));if(F.cats.size)p.push("cats="+encodeURIComponent(Array.from(F.cats).join(",")));if(F.regs.size)p.push("regs="+encodeURIComponent(Array.from(F.regs).join(",")));if(F.time)p.push("time="+encodeURIComponent(F.time));return p.join("&")}
function add(arr,where){var fresh=[];arr.forEach(function(it){if(!seen[it.id]){seen[it.id]=1;viewKnow(it.id);fresh.push(it)}if(typeof critRemember==="function")critRemember(it)});measure(fresh,false);
  if(where==="top"){items=fresh.concat(items);items.sort(function(a,b){return a.t<b.t?1:a.t>b.t?-1:a.id<b.id?1:a.id>b.id?-1:0})}else items=items.concat(fresh);return fresh.length}
function lim(){return botCur?40:80}
function firstPayload(){
  var P=W.BN_TL_FIRST;W.BN_TL_FIRST=null;
  if(P&&!botCur&&!Q&&!active())return Promise.resolve(P).then(function(j){return (j&&j.items)?j:api("limit="+lim()+"&"+qp())});
  return api((botCur?"before="+encodeURIComponent(botCur)+"&":"")+"limit="+lim()+"&"+qp());
}
/* COS-75 / Nov 29 2026: the Wire never shows a status panel and never sits empty. An empty or failed first page is retried with a growing pause,
   and the last good first page this browser saw (localStorage) is painted meanwhile. */
var LGK="bn_wire_lg1";
function lgSave(j){try{if(j&&j.items&&j.items.length>=10)localStorage.setItem(LGK,JSON.stringify({at:Date.now(),j:{items:j.items.slice(0,100),next:j.next||null,end:!!j.end}}))}catch(e){}}
function lgLoad(){try{var d=JSON.parse(localStorage.getItem(LGK)||"null");if(d&&d.j&&d.j.items&&d.j.items.length&&Date.now()-d.at<864e5)return d.j}catch(e){}return null}
function lgPaint(){if(items.length)return;var j=lgLoad();if(!j)return;botCur=j.next;botEnd=!!j.end;if(j.items[0]){topCur=j.items[0].t+"|"+j.items[0].id;topEnd=true}add(j.items,"bot");rebuild();layout();render()}
var bootTry=0;function retryBoot(){if(items.length||bootTry>=30)return;bootTry++;setTimeout(function(){if(!items.length&&!loading.o){botEnd=false;loadOlder()}},Math.min(15000,1500*bootTry))}
function loadOlder(){
  if(loading.o||botEnd)return Promise.resolve();loading.o=1;var g=gen;var first0=!botCur&&!Q&&!active();footState();
  return firstPayload().then(function(j){if(g!==gen)return;
    botCur=j.next;botEnd=!!j.end;if(!items.length&&j.items[0]){topCur=j.items[0].t+"|"+j.items[0].id;topEnd=true}
    add(j.items,"bot");rebuild();layout();render();if(!loadSeen()||!loadSeen().top)saveSeen();
    loadErr=0;
    /* Dec 2 2026 (pt328u QA): an empty filtered page (e.g. only Rank 0, scan budget hit before a match) keeps paging via check();
       it must never paint the cached unfiltered last-good page under the filter. */
    if(items.length){if(first0)lgSave(j);dropBoot()}else if(!active()&&!Q){lgPaint();retryBoot()}
    CRIT._page=1;if(CRIT._pool)critArm();
  }).catch(function(){if(!active()&&!Q){lgPaint();retryBoot()}else if(g===gen)setTimeout(function(){if(g===gen&&!items.length){botEnd=false;loadOlder()}},2000);if(items.length)loadErr=1}).then(function(){if(g!==gen)return;loading.o=0;footState();status();stamp();check()});
}
/* Nov 28 2026 (Matt 12:24 AM ET: "greeted with live data, no more loading time"): the server already painted the newest rows into #tl_ssr
   and embedded the same rows as BN_TL_BOOT. They become this list's first page with no request; the flow markup is swapped for the
   windowed rows in one task (same row markup and CSS, so nothing moves), then anything newer is fetched in place. add() records every
   adopted row as already shown, so none of them can ever be tagged New. */
var FLOOR=null; /* "t|id" of the last row the server embedded; rows below it are the rest of the first page, not arrivals */
function adoptBoot(B){
  var j=B&&B.page;if(!j||!j.items||!j.items.length)return false;
  loading.o=1;botCur=j.next;botEnd=!!j.end;topCur=j.items[0].t+"|"+j.items[0].id;topEnd=true;
  if(!botEnd)FLOOR=botCur;
  add(j.items,"bot");rebuild();layout();render();lgSave(j);
  var s=$("tl_ssr");if(s)s.remove();dropBoot();
  if(!loadSeen()||!loadSeen().top)saveSeen();
  loading.o=0;footState();status();stampAt=Date.now()-Math.max(0,B.age||0);paintUpd();check();
  CRIT._page=1;if(CRIT._pool)critArm();
  pollNewer(false);
  return true;
}
function dropSsr(){var s=$("tl_ssr");if(s)s.remove()}
function dropBoot(){W.BN_TL_FIRST=null}
function fmtN(n){return Number(n).toLocaleString("en-US")}
function loadNewer(){
  if(loading.n||topEnd||!topCur)return Promise.resolve();loading.n=1;var g=gen;
  return api("after="+encodeURIComponent(topCur)+"&limit="+lim()+"&"+qp()).then(function(j){if(g!==gen)return;
    topEnd=!!j.end;if(j.items[0])topCur=j.items[0].t+"|"+j.items[0].id;else topEnd=true;
    keepAnchor(function(){add(j.items,"top");rebuild()});}).catch(function(){topEnd=true}).then(function(){if(g!==gen)return;loading.n=0;status();check()});
}
function nearTop(){return W.scrollY<=tlTop+24}
/* ---------- live status: "Live · updated just now", ticking (Nov 21 2026, pt1688u) */
var stampAt=0,noneT=0,liveMode="off",tickT=0,msgUntil=0;
function ago(t){var s=Math.max(0,Math.round((Date.now()-t)/1000));if(s<45)return"just now";var m=Math.round(s/60);if(m<60)return m+" min ago";var h=Math.floor(m/60);return h+" h "+(m%60)+" min ago"}
function paintUpd(){if(!elUpd||!stampAt||Date.now()<msgUntil)return;elUpd.hidden=false;
  elUpd.innerHTML=(liveMode==="live"?'<i class="tl-live" aria-hidden="true"></i>Live &middot; ':"")+"Updated "+ago(stampAt);elUpd.title="Last checked "+fS.format(new Date(stampAt))+" ET"}
function stamp(){stampAt=Date.now();paintUpd()}
function tick(){var k=dayKey(new Date().toISOString());if(k!==todayK){todayK=k;yK=dayKey(new Date(Date.now()-864e5).toISOString());relabel()}paintUpd();paintPipeAgo()}
tickT=setInterval(tick,15000);
W.addEventListener("pagehide",viewSave);d.addEventListener("visibilitychange",function(){if(d.hidden)viewSave()});
function relabel(){ /* re-render on-screen rows so day labels and times are current */
  if(hold()){setTimeout(relabel,2000);return}
  rebuild();layout();rendered.forEach(function(n){n.remove()});rendered.clear();render()}
function sinceLabel(){return items[0]?fT.format(dt(items[0].t)):fT.format(new Date())}
function flash(txt,ms){if(!elUpd)return;elUpd.hidden=false;elUpd.textContent=txt;msgUntil=Date.now()+(ms||3200);
  if(stat)stat.style.visibility="hidden";clearTimeout(noneT);noneT=setTimeout(function(){msgUntil=0;if(stat)stat.style.visibility="";paintUpd()},ms||3200)}
function showNone(){flash("Up to date · nothing new since "+sinceLabel()+" ET")}
function showPill(){if(!bNew)return;bNew.hidden=pending<=0;if(pending>0)bNew.textContent=pending+" new"}
function loadSeen(){try{var s=JSON.parse(localStorage.getItem(SEEN_KEY)||"");return s&&typeof s==="object"?s:null}catch(e){return null}}
function saveSeen(){try{if(!items.length)return;var map={};items.slice(0,120).forEach(function(it){map[it.id]={t:it.t,n:it.n||0,f:it.f||0,h:(it.o&&it.o.h)||it.h||""}});
  localStorage.setItem(SEEN_KEY,JSON.stringify({top:items[0].t+"|"+items[0].id,at:new Date().toISOString(),map:map}))}catch(e){}}
function scanLine(s){
  var r=(s&&s.in_review!=null?s.in_review:0);
  var rs=Number(r).toLocaleString();
  if(s&&s.last_scan){return "Scanned at "+fT.format(dt(s.last_scan))+" ET · "+rs+" new signals in review"}
  return "Scan complete · "+rs+" new signals in review";
}

function pipeOn(){return !!$("tl_pipe")}
var pipeS=null,pipePoll=0,pipeTick=0,pipeHi=0,pipeHs=[],pipeWd=null,pipeWr=0,burstT=0;
function burstNewer(){clearTimeout(burstT);var n=0;(function go(){if(!d.hidden&&topEnd)pollNewer(false);if(++n<14)burstT=setTimeout(go,2500)})()}
function pipeAgo(s){if(s==null||s<0)return "\u2014";if(s<45)return "just now";var m=Math.round(s/60);if(m<60)return m+"m ago";var h=Math.floor(m/60);return h+"h "+(m%60)+"m ago"}
function pipeAge(s){if(!s||!s.last_scan)return s&&s.last_scan_age_s!=null?s.last_scan_age_s:null;try{return Math.max(0,Math.round((Date.now()-dt(s.last_scan).getTime())/1000))}catch(e){return s.last_scan_age_s}}
function paintPipeAgo(){if(!pipeOn()||!pipeS)return;var a=$("tl_pipe_ago");if(a)a.textContent=pipeAgo(pipeAge(pipeS))}
function pipeSummary(s,age){return "Last scan "+pipeAgo(age)+". "+fmtN(s.new_items!=null?s.new_items:s.fetched||0)+" scanned, "+fmtN(s.in_review||0)+" in review, "+fmtN(s.writing||0)+" writing, "+fmtN(s.cleared!=null?s.cleared:s.passed||0)+" cleared, "+fmtN(s.on_wire!=null?s.on_wire:s.published||0)+" on the Wire in the last hour."}
function paintPipeTick(hs){
  var t=$("tl_pipe_tick");if(!t)return;
  pipeHs=hs||[];
  if(!pipeHs.length){t.hidden=true;var z=t.querySelector("span");if(z)z.textContent="";return}
  t.hidden=false;
  if(pipeHi>=pipeHs.length)pipeHi=0;
  var sp=t.querySelector("span");if(sp)sp.textContent=pipeHs[pipeHi].h||"";
}
function stepPipeTick(){
  if(!pipeOn()||d.hidden||pipeHs.length<2)return;
  if(W.matchMedia&&W.matchMedia("(prefers-reduced-motion:reduce)").matches)return;
  pipeHi=(pipeHi+1)%pipeHs.length;
  var t=$("tl_pipe_tick");if(!t)return;
  var sp=t.querySelector("span");
  t.classList.add("swap");
  setTimeout(function(){if(sp)sp.textContent=(pipeHs[pipeHi]&&pipeHs[pipeHi].h)||"";t.classList.remove("swap")},320);
}
function paintPipe(s,fromPoll){
  var el=$("tl_pipe");if(!el||!s)return;
  pipeS=s;
  var age=pipeAge(s),agoEl=$("tl_pipe_ago");if(agoEl)agoEl.textContent=pipeAgo(age);
  var map={scanned:(s.new_items!=null?s.new_items:s.fetched),review:s.in_review,writing:s.writing,cleared:(s.cleared!=null?s.cleared:s.passed),wire:(s.on_wire!=null?s.on_wire:s.published)};
  el.querySelectorAll(".tl-pipe-st").forEach(function(st){
    var k=st.getAttribute("data-k"),n=map[k];if(n==null)return;
    var b=st.querySelector(".tl-pipe-n"),prev=b&&b.getAttribute("data-n");
    st.classList.toggle("on",Number(n)>0);
    /* Nov 29 2026: the fill is real server state only (validator verdicts, writer stage markers, cleared/served counts); Scanned has no signal, so it only pulses */
    var f=s.fill?s.fill[k]:null;
    if(f==null)st.style.removeProperty("--p");else st.style.setProperty("--p",Math.round(Math.max(0,Math.min(1,f))*100)+"%");
    st.classList.toggle("pulse",k==="scanned"&&!!s.scan_active);
    if(b){
      b.setAttribute("data-n",String(n));
      b.textContent=fmtN(n);
      if(fromPoll&&prev!=null&&prev!==String(n)&&!(W.matchMedia&&W.matchMedia("(prefers-reduced-motion:reduce)").matches)){
        st.classList.remove("flash");void st.offsetWidth;st.classList.add("flash");
        setTimeout(function(){st.classList.remove("flash")},900);
      }
    }
  });
  var sc=el.querySelector('.tl-pipe-st[data-k="scanned"]');
  if(sc)sc.title=fmtN(s.new_items!=null?s.new_items:0)+" new items in the last scan"+(s.fetched!=null?" \u00b7 "+fmtN(s.fetched)+" read":"")
  paintPipeTick(s.headlines||[]);
  var wd=s.wdone!=null?Number(s.wdone):null;
  if(fromPoll&&((pipeWd!=null&&wd!=null&&wd>pipeWd)||(pipeWr>0&&Number(s.writing||0)<pipeWr)))burstNewer();   /* a write finished: pull the list now so the released story animates in */
  if(wd!=null)pipeWd=wd;pipeWr=Number(s.writing||0);
  var sr=$("tl_pipe_sr");if(sr)sr.textContent=pipeSummary(s,age);
  el.setAttribute("data-scan",s.last_scan||"");
}
function pollPipe(){
  if(!pipeOn()||d.hidden)return Promise.resolve(null);
  return fetch("/api/wire_tl/scan?_="+Date.now(),{credentials:"same-origin",cache:"no-store"}).then(function(r){return r.ok?r.json():null}).then(function(s){if(s)paintPipe(s,true);return s}).catch(function(){return null});
}
/* polled every 12 s, every 3 s while a stage is active (a scan likely running, a write in flight, a cleared story waiting for its release) */
function pipeLoop(){clearTimeout(pipePoll);pipePoll=setTimeout(function(){pollPipe().then(function(s){pipeLoop.fast=!!(s&&s.active);pipeLoop()})},pipeLoop.fast?3000:12000)}
function startPipe(){
  if(!pipeOn())return;
  if(W.BN_TL_PIPE){paintPipe(W.BN_TL_PIPE,false);W.BN_TL_PIPE=null}
  else pollPipe();
  if(!pipePoll)pipeLoop();
  if(!pipeTick)pipeTick=setInterval(stepPipeTick,4800);
}
/* Nov 30 2026 (Matt pt83u): single bar = the hub publisher's real stage for the next story (/api/wire_tl/pipe, polled every 1.2 s).
   No timers invent progress: the fill and the text are exactly what the server reports. When the server reports a new release
   (seq/last_id changed, stage "pushed" = 100%) the page pulls the top of the Wire right away so that story drops in. */
var hbT=0,hbSeq=null,hbLast=null,hbCur=0,hbTgt=0,hbEta=900,hbScan=0,hbPW="",hbPcW="",hbDurW="";W.BN_HB_LOG=[];
function hbSetText(s){
  var el=$("tl_hb");if(!el||!s||!s.text)return;
  el.setAttribute("data-stage",s.stage||"");
  el.classList.toggle("scanning",!!(s.scanning||(s.stage&&s.stage!=="idle"&&s.stage!=="off"&&s.stage!=="rejected"&&s.stage!=="pushed")));
  var txt=s.text,dot='<i class="tl-hb-live" aria-hidden="true"></i>';
  ["tl_hb_a","tl_hb_b"].forEach(function(id){var x=$(id);if(!x)return;var t=x.querySelector(".tl-hb-t");if(!t)return;
    if((t.getAttribute("data-tx")||"")!==txt){t.setAttribute("data-tx",txt);t.innerHTML=dot+txt.replace(/&/g,"&amp;").replace(/</g,"&lt;");}});
}
/* Dec 2 2026 (Matt t333u: /wire and the Heat Map crashed and reloaded every 20-30 min on iPhone/iPad). The bar used to be eased in JS:
   every animation frame (about 55 a second, all the time, because a poll lands every 0.8-1.2 s) it rewrote --p and the % label. Each write
   restarted the .9 s clip-path transition on three layers and replaced the label's text node, which woke every document-wide
   MutationObserver (link guard x2, growth, report, icons): about 120 timers and 80 frames a second for the life of the tab. WebKit
   could not keep up (memory saw-toothed +100 MB a minute). Now --p, the ease time and the % label are written only when they change
   (once per poll at most) and the fill eases on the compositor: transition clip-path var(--hb-dur) = the server's eta. */
function hbSetP(p01,ms){
  var el=$("tl_hb");if(!el)return;
  var p=Math.max(0,Math.min(1,p01))*100,pv=p.toFixed(1)+"%",pc=Math.round(p)+"%",dur=Math.max(0,Math.round(ms==null?900:ms))+"ms";
  if(dur!==hbDurW){hbDurW=dur;el.style.setProperty("--hb-dur",dur)}
  if(pv!==hbPW){hbPW=pv;el.style.setProperty("--p",pv)}
  if(pc!==hbPcW){hbPcW=pc;["tl_hb_a","tl_hb_b"].forEach(function(id){var x=$(id);if(!x)return;var b=x.querySelector(".tl-hb-pc");if(b&&b.textContent!==pc)b.textContent=pc})}
}
function hbAnim(ms){hbCur=hbTgt;hbSetP(hbTgt,ms==null?hbEta:ms)}   /* one write; the CSS transition does the easing (no per-frame loop) */
function hbPaint(s){
  var el=$("tl_hb");if(!el||!s||!s.text)return;
  var p=Math.max(0,Math.min(1,Number(s.p)||0));
  var nxt=s.p_next!=null?Math.max(0,Math.min(1,Number(s.p_next))):p;
  /* A new cycle restarts near 10%: snap down quickly. Publish stages and a rising fill ease forward over the server's eta. */
  var snap=p+0.04<hbCur&&p<0.35;
  hbTgt=Math.max(p,nxt);
  hbEta=Math.max(700,Math.min(4000,((s.eta_s!=null&&s.eta_s>0)?s.eta_s:1.1)*1000));
  hbSetText(s);hbScan=s.scanning?1:0;
  hbAnim(snap?250:hbEta);
}
function hbPoll(){
  clearTimeout(hbT);
  if(!$("tl_hb"))return;
  if(d.hidden){hbT=setTimeout(hbPoll,4000);return}
  var ac=W.AbortController?new AbortController():null,kill=setTimeout(function(){if(ac)ac.abort()},5000);
  fetch("/api/wire_tl/pipe?_="+Date.now(),{credentials:"same-origin",cache:"no-store",signal:ac?ac.signal:undefined}).then(function(r){return r.ok?r.json():null}).then(function(s){
    if(s&&s.stage&&s.stage!=="off"){
      hbPaint(s);
      if(hbSeq!=null&&s.seq>hbSeq&&s.last_id&&s.last_id!==hbLast){
        var id=s.last_id,ev={seq:s.seq,id:id,at:new Date().toISOString(),stage:s.stage,inserted:false};W.BN_HB_LOG.push(ev);if(W.BN_HB_LOG.length>60)W.BN_HB_LOG.splice(0,W.BN_HB_LOG.length-60);
        if(s.item&&s.item.id===id&&!qp()&&topEnd){arrive([s.item]);ev.direct=true;ev.inserted=!!(seen[id]||queued[id]);ev.inserted_at=new Date().toISOString()}
        var tries=0;if(!ev.inserted)(function pull(){pollNewer(false).then(function(){ev.inserted=!!(seen[id]||queued[id]);ev.inserted_at=new Date().toISOString();ev.tries=++tries;
          if(!seen[id]&&tries<10)setTimeout(pull,1000)})})();
      }
      hbSeq=s.seq;hbLast=s.last_id;
    }
  }).catch(function(){}).then(function(){clearTimeout(kill);hbT=setTimeout(hbPoll,hbScan?800:1200)});
}
function scrollToKey(key){
  var r=null;for(var i=0;i<rows.length;i++)if(rows[i].key===key){r=rows[i];break}
  if(!r)return;var top=r.top+tlTop-Math.max(8,ctlH()+8);
  W.scrollTo({top:Math.max(0,top),behavior:RM?"auto":"smooth"});
}
var refP=0,refTgt=0,refRAF=0,refBusy=0;
function _refBtn(){return bRef}
function refApply(p){if(W.BNRefresh)return BNRefresh.apply(bRef,p);}
function refStage(p){if(W.BNRefresh)return BNRefresh.stage(bRef,p);refTgt=Math.max(refTgt,p)}
function busy(on){if(W.BNRefresh){BNRefresh.busy(bRef,on);refBusy=on?1:0;return} }
function doneBtn(lab){if(W.BNRefresh)return BNRefresh.done(bRef,lab);}
/* ---------- arrivals: near the top, new items slide in one at a time (oldest first, newest ends on top) */
var drip=[],queued={},dripT=0;
/* Nov 25 2026 (pt1918u): Full story needed 3-4 taps on iPhone because arrivals re-laid the list mid-tap. */
var touching=0,touchT=0,heldArr=[];
function hold(){return !!touching||exp.size>0}
function flushHeld(){if(!heldArr.length||hold())return;var a=heldArr;heldArr=[];arrive(a)}
d.addEventListener("touchstart",function(){touching=1;clearTimeout(touchT)},{passive:true,capture:true});
["touchend","touchcancel"].forEach(function(ev){d.addEventListener(ev,function(){clearTimeout(touchT);touchT=setTimeout(function(){touching=0;flushHeld()},450)},{passive:true,capture:true})});
setInterval(flushHeld,2000);
function gap(){return RM?0:Math.max(180,Math.min(700,4000/(drip.length+1)))}   /* a scan's batch streams in over about 4 s */
function flipAdd(it){
  var old=new Map();rendered.forEach(function(n,k){if(n._r)old.set(k,n._r.top)});
  add([it],"top");rebuild();layout();render();
  if(RM)return;
  rendered.forEach(function(n,k){var r=n._r;if(!r)return;
    if(k===it.id){n.animate([{opacity:0,transform:"translateY(-18px)"},{opacity:1,transform:"translateY(0)"}],{duration:520,easing:EASE});return}
    var o=old.get(k);if(o==null||Math.abs(o-r.top)<.5)return;
    n.animate([{transform:"translateY("+(o-r.top)+"px)"},{transform:"translateY(0)"}],{duration:520,easing:EASE})});
}
function dripNext(){dripT=0;
  if(!drip.length)return;
  if(hold()){dripT=setTimeout(dripNext,800);return}
  if(!nearTop()||anim){var rest=drip.splice(0);rest.forEach(function(x){delete queued[x.id]});
    keepAnchor(function(){var n=add(rest.slice().reverse(),"top");rebuild();pending+=n});showPill();return}
  var it=drip.shift();delete queued[it.id];if(seen[it.id])return dripNext();
  NEW[it.id]=Date.now();flipAdd(it);status();
  if(drip.length)dripT=setTimeout(dripNext,gap());
}

/* Dec 1 2026 (Matt t106u, t138u, t139u): a genuinely new live rank 7-10 story flashes the
   screen bright red for 5 s with bold white "Critical Alert Identified". Uses the same 0-10
   displayed rank as the card badge (never a 0-100 raw score). Never fires on boot, pool
   preload, filter/search/sort, or items older than page open. IDs persist in sessionStorage
   so the same story cannot flash twice, including h- / bare id variants. Kill switch: BN_CRIT_OFF. */
var CRIT_KEY="bn.wire.crit.v1",CRIT_SKEW=15000,CRIT_MS=5000,CRIT_BOOT=Date.now();
var CRIT={ids:{},t:0,ready:0,hold:0};
(function(){
  function ingest(raw){try{var a=JSON.parse(raw||"[]");if(Array.isArray(a))a.forEach(function(id){if(id)CRIT.ids[String(id)]=1})}catch(e){}}
  try{ingest(sessionStorage.getItem(CRIT_KEY))}catch(e){}
  try{ingest(localStorage.getItem(CRIT_KEY))}catch(e){}
})();
function critId(it){return it&&it.id!=null&&String(it.id).trim()?String(it.id).trim():""}
function critKeys(it){
  var id=critId(it),out=[];
  if(!id)return out;
  out.push(id);
  if(/^h-/i.test(id)){var alt=id.slice(2);if(alt)out.push(alt)}
  else out.push("h-"+id);
  return out;
}
function critKnown(it){return critKeys(it).some(function(k){return !!CRIT.ids[k]})}
function critSave(){try{var a=JSON.stringify(Object.keys(CRIT.ids));sessionStorage.setItem(CRIT_KEY,a);localStorage.setItem(CRIT_KEY,a)}catch(e){}}
function critArm(){CRIT.ready=1}
function critHold(on){CRIT.hold=Math.max(0,CRIT.hold+(on?1:-1))}
function critRemember(it){
  var keys=critKeys(it),i,ch=0;
  if(!keys.length)return;
  for(i=0;i<keys.length;i++)if(!CRIT.ids[keys[i]]){CRIT.ids[keys[i]]=1;ch=1}
  if(ch)critSave();
}
try{var B=W.BN_TL_BOOT;if(B&&B.page&&B.page.items)B.page.items.forEach(critRemember)}catch(e){}
/* Exact 0-10 rank the card badge renders. Values outside 0-10 (a 0-100 score, etc.) are not a display rank. */
function rkDisp(r){
  if(r==null||r==="")return null;
  var n=Number(r);
  if(!isFinite(n))return null;
  n=Math.round(n);
  if(n<0||n>10)return null;
  return n;
}
function critStamp(it){
  var raw=it&&(it.fs||it.t||it.et||it.u),t=raw?Date.parse(raw):NaN;
  return isFinite(t)?t:0;
}
function critLive(it){return critStamp(it)>=(CRIT_BOOT-CRIT_SKEW)}
/* War Room DEFCON Pulse (tone #14, Matt t145u): play the approved stereo MP3 on a genuine
   Rank 7-10 red screen. Unlock AudioContext on the first touch/click for iPhone/iPad Safari,
   decode the MP3 into an AudioBuffer, fall back to a hidden <audio> element, then to a
   lightweight Web Audio synth of the same brass-fifth + telemetry motif if decode fails.
   Kill switches: BN_CRIT_OFF (overlay + audio), BN_CRIT_MUTE (audio only). Never plays on
   boot, pool preload, filter changes, or Rank <= 6 — only from showCrit / critFlash. */
var CRIT_AUDIO_URL="/audio/crit-alert-defcon.mp3?v=2";
var CRIT_AUD={ac:null,buf:null,ab:null,src:null,el:null,unlocked:0,loading:0,raf:0};
var CRIT_RED_A=[255,30,30],CRIT_RED_B=[224,18,18]; /* #ff1e1e <-> #e01212, always R>=224 */
function critMuted(){try{if(W.BN_CRIT_OFF||W.BN_CRIT_MUTE)return true;
    var a=W.localStorage&&localStorage.getItem("bn_wire_sound");if(a==="0"||a==="off")return true;
    if(W.localStorage&&localStorage.getItem("bn_wire_mute")==="1")return true;}catch(e){}return false}
function critCtx(){
  try{
    if(CRIT_AUD.ac)return CRIT_AUD.ac;
    var AC=W.AudioContext||W.webkitAudioContext;if(!AC)return null;
    CRIT_AUD.ac=new AC();return CRIT_AUD.ac;
  }catch(e){return null}
}
function critDecode(){
  var c=critCtx(),ab=CRIT_AUD.ab;
  if(!c||!ab||CRIT_AUD.buf)return;
  function ok(buf){if(buf)CRIT_AUD.buf=buf}
  try{
    var p=c.decodeAudioData(ab.slice(0),ok,function(){});
    if(p&&p.then)p.then(ok).catch(function(){});
  }catch(e){}
}
function critPrefetch(){
  if(CRIT_AUD.ab||CRIT_AUD.buf||CRIT_AUD.loading)return;
  CRIT_AUD.loading=1;
  try{
    fetch(CRIT_AUDIO_URL).then(function(r){if(!r||!r.ok)throw new Error("tone");return r.arrayBuffer()}).then(function(ab){
      CRIT_AUD.ab=ab;CRIT_AUD.loading=0;
      if(CRIT_AUD.unlocked)critDecode();
    }).catch(function(){CRIT_AUD.loading=0});
  }catch(e){CRIT_AUD.loading=0}
}
function critUnlock(){
  /* iOS/iPad Safari (Matt t150u): NEVER call .play() on an <audio> element that has the
     DEFCON MP3 as its src during unlock. That leaked the real tone on the first tap
     (including the REFRESH button) with no red screen. Unlock only a silent 1-sample
     Web Audio buffer; decode the MP3 into an AudioBuffer in memory. */
  try{
    var c=critCtx();
    if(c){
      if(c.state==="suspended")c.resume();
      if(!CRIT_AUD.silentOk){
        var z=c.createBuffer(1,1,22050),src=c.createBufferSource();
        src.buffer=z;src.connect(c.destination);src.start(0);
        CRIT_AUD.silentOk=1;
      }
    }
  }catch(e){}
  CRIT_AUD.unlocked=1;
  if(CRIT_AUD.ab)critDecode();else critPrefetch();
}
function critEnsureEl(){
  /* Built only at genuine Rank 7-10 trigger time as a last-resort fallback. Never during unlock. */
  if(CRIT_AUD.el)return CRIT_AUD.el;
  try{
    var el=d.createElement("audio");
    el.preload="auto";el.src=CRIT_AUDIO_URL;el.setAttribute("playsinline","");
    el.setAttribute("webkit-playsinline","");el.setAttribute("aria-hidden","true");
    el.style.cssText="position:absolute;width:0;height:0;opacity:0;pointer-events:none";
    (d.body||d.documentElement).appendChild(el);
    CRIT_AUD.el=el;return el;
  }catch(e){return null}
}
function critSynthPlay(){
  /* Fallback of tone #14 v2: deep brass fifth stabs only — no high telemetry beeps. */
  try{
    var c=critCtx();if(!c)return;
    if(c.state==="suspended")c.resume();
    var t=c.currentTime;
    [[0.04,0.42],[0.88,0.42],[1.72,0.42]].forEach(function(st){
      var t0=t+st[0],dur=st[1];
      [98.0,146.83,196.0,293.66].forEach(function(f,j){
        [-5,0,7].forEach(function(cents){
          var o=c.createOscillator();o.type="sawtooth";
          o.frequency.value=f*Math.pow(2,cents/1200);
          var ftr=c.createBiquadFilter();ftr.type="lowpass";
          ftr.frequency.setValueAtTime(420,t0);ftr.frequency.exponentialRampToValueAtTime(180,t0+dur);ftr.Q.value=3.2;
          var g=c.createGain(),amp=(0.22-j*0.03)*0.35;
          g.gain.setValueAtTime(0.0001,t0);g.gain.exponentialRampToValueAtTime(amp,t0+0.02);
          g.gain.exponentialRampToValueAtTime(0.0001,t0+dur);
          o.connect(ftr);ftr.connect(g);g.connect(c.destination);o.start(t0);o.stop(t0+dur+0.02);
        });
      });
    });
  }catch(e){}
}
function critStopTone(){
  try{if(CRIT_AUD.src){CRIT_AUD.src.onended=null;CRIT_AUD.src.stop(0)}}catch(e){}
  CRIT_AUD.src=null;
  try{if(CRIT_AUD.el){CRIT_AUD.el.pause();CRIT_AUD.el.currentTime=0}}catch(e){}
}
function critFallbackPlay(){
  if(critMuted())return;
  var el=critEnsureEl();
  if(el){
    try{
      el.currentTime=0;
      var p=el.play();
      if(p&&p.catch)p.catch(function(){critSynthPlay()});
      return;
    }catch(e){}
  }
  critSynthPlay();
}
function critStartBuffer(){
  var c=critCtx();
  if(!c||!CRIT_AUD.buf||critMuted())return false;
  try{
    var src=c.createBufferSource();src.buffer=CRIT_AUD.buf;src.connect(c.destination);
    src.start(0);CRIT_AUD.src=src;return true;
  }catch(e){return false}
}
function critPlayTone(){
  if(critMuted())return;
  critUnlock();
  critStopTone();
  function go(){
    if(critMuted())return;
    if(critStartBuffer())return;
    var c=critCtx();
    if(c&&CRIT_AUD.ab&&!CRIT_AUD.buf){
      try{
        function ok(buf){
          if(buf)CRIT_AUD.buf=buf;
          if(!critMuted()&&buf){critStopTone();if(!critStartBuffer())critFallbackPlay()}
        }
        var p=c.decodeAudioData(CRIT_AUD.ab.slice(0),ok,function(){critFallbackPlay()});
        if(p&&p.then)p.then(ok).catch(function(){critFallbackPlay()});
        return;
      }catch(e){}
    }
    critFallbackPlay();
  }
  var c=critCtx();
  if(c&&c.state==="suspended"){
    try{
      var rp=c.resume();
      if(rp&&rp.then){rp.then(go).catch(go);return}
    }catch(e){}
  }
  go();
}
["touchstart","touchend","pointerdown","click","keydown"].forEach(function(ev){
  d.addEventListener(ev,critUnlock,{passive:true,capture:true});
});
critPrefetch();
function critStyleOverlay(el){
  /* Inline styles beat a stale cached stylesheet and html color-scheme:dark on Safari. */
  el.style.cssText=[
    "position:fixed","top:0","right:0","bottom:0","left:0","inset:0",
    "z-index:2147483647","display:flex","align-items:center","justify-content:center",
    "margin:0","padding:6vw 5vw","box-sizing:border-box","width:100%","height:100%",
    "min-height:100vh","background:#e01212","background-color:#ff1e1e","opacity:1",
    "pointer-events:none","color-scheme:only light","forced-color-adjust:none",
    "-webkit-filter:none","filter:none","mix-blend-mode:normal","isolation:isolate","transform:none"
  ].join(";");
  var msg=el.querySelector(".tl-crit-msg");
  if(msg){
    msg.style.cssText="margin:0;max-width:92vw;color:#ffffff;-webkit-text-fill-color:#ffffff;font:900 clamp(28px,8.4vw,96px)/1.08 Inter,system-ui,sans-serif;letter-spacing:.01em;text-align:center";
  }
}
function critPulse(el){
  var t0=Date.now();
  function tick(){
    if(!el||!el.isConnected){CRIT_AUD.raf=0;return}
    var p=(Date.now()-t0)/CRIT_MS;
    if(p>=1){CRIT_AUD.raf=0;return}
    var u=0.5-0.5*Math.cos(p*Math.PI*6);
    var r=Math.round(CRIT_RED_A[0]+(CRIT_RED_B[0]-CRIT_RED_A[0])*u);
    var g=Math.round(CRIT_RED_A[1]+(CRIT_RED_B[1]-CRIT_RED_A[1])*u);
    var b=Math.round(CRIT_RED_A[2]+(CRIT_RED_B[2]-CRIT_RED_A[2])*u);
    el.style.backgroundColor="rgb("+r+","+g+","+b+")";
    CRIT_AUD.raf=W.requestAnimationFrame(tick);
  }
  if(CRIT_AUD.raf)W.cancelAnimationFrame(CRIT_AUD.raf);
  tick();
}
function hideCrit(){
  clearTimeout(CRIT.t);CRIT.t=0;
  if(CRIT_AUD.raf){W.cancelAnimationFrame(CRIT_AUD.raf);CRIT_AUD.raf=0}
  var el=$("tl_crit_fb");if(el)el.remove();
  var c=W.BNCrit&&W.BNCrit.active&&W.BNCrit.active();if(c)c.close("hide");
  critStopTone();
}
/* Dec 4 2026 (Matt t483u): the alert is the full-screen Breaking Red "Serving your story in 5-4-3-2-1" screen (crit.js, BNCrit).
   It preloads the story and crossfades into it INSIDE this page, so the tone keeps playing. If crit.js did not load, the
   old plain red screen (#tl_crit_fb) is the fallback. The tone starts with the alert and is never stopped by the hand-off;
   only a dismiss stops it. Swap the file at CRIT_AUDIO_URL (CD-84) to change the sound. Kill switches: BN_CRIT_OFF, BN_CRIT_MUTE. */
/* Matt picked Breaking Red (t483u): real rank 7+ alerts use it. The CD-17 gating in critFlash (rank 7-10 only, seen-ID store,
   live-only, boot/refresh hold) is unchanged. /wire?alertdemo=<id> still previews it on any story without touching the store. */
var CRIT_V2_LIVE=true;
function showCrit(it,v,demo){
  if(W.BN_CRIT_OFF)return;
  if(W.BNCrit&&W.BNCrit.show&&it&&it.id&&(demo||CRIT_V2_LIVE)){
    if(W.BNCrit.active&&W.BNCrit.active())return;
    var c=W.BNCrit.show(it,{mode:"wire",onClose:function(why){if(why!=="go")critStopTone()}});
    if(c){if(!W.BN_CRIT_MUTE)critPlayTone();return}
  }
  hideCrit();
  var el=d.createElement("div");
  el.id="tl_crit_fb";el.setAttribute("role","alert");el.setAttribute("aria-live","assertive");
  el.innerHTML='<p class="tl-crit-msg">Critical Alert Identified</p>';
  critStyleOverlay(el);
  (d.body||d.documentElement).appendChild(el);
  critPulse(el);
  CRIT.t=setTimeout(hideCrit,CRIT_MS);
  if(!W.BN_CRIT_MUTE)critPlayTone();
}
function critFlash(it){
  var rk=rkDisp(it&&it.r);
  if(!it||rk==null||rk<7||rk>10||critKnown(it)||!critLive(it))return;
  /* Never fire during boot, first paint, pool preload, or a manual refresh / pull-to-refresh.
     QA hooks pass _qa so bnCritTest still works. */
  if((!CRIT.ready||CRIT.hold)&&!it._qa){critRemember(it);return}
  critRemember(it);
  showCrit(it);
}
W.bnCritAlert=function(it,v){return showCrit(it||{id:"crit-demo-"+Date.now(),h:"Critical alert",r:9},v,!!it)};
W.bnCritHide=hideCrit;
W.bnCritPlay=critPlayTone;
W.bnCritAudioState=function(){var el=CRIT_AUD.el,src=CRIT_AUD.src;return{unlocked:!!CRIT_AUD.unlocked,hasBuf:!!CRIT_AUD.buf,hasEl:!!el,playing:!!(src||(el&&!el.paused&&!el.ended)),t:el?el.currentTime:0,muted:critMuted(),url:CRIT_AUDIO_URL,ac:!!CRIT_AUD.ac}};
W.bnCritTest=function(rk,id,extra){var it={id:id||("crit-test-"+Date.now()),r:rk,fs:new Date().toISOString(),_qa:1};if(extra){for(var k in extra)if(Object.prototype.hasOwnProperty.call(extra,k))it[k]=extra[k]}critFlash(it);return!!document.getElementById("tl_crit")};


function arrive(arr,silent){
  if(!arr||!arr.length)return 0;
  if(hold()){heldArr=heldArr.concat(arr);return 0}  /* Nov 25 (pt1918u): never shift rows under a finger or an open drawer */
  var fresh=arr.filter(function(it){return !seen[it.id]&&!queued[it.id]});if(!fresh.length)return 0;
  /* Matt t257u: same 1-2-3 new-content chime as the Heat Map, only on live pushes (poll / SSE / scan-bar), never on first paint or a manual refresh. */
  if(!silent&&W.BNWireSound&&BNWireSound.arriveChime)BNWireSound.arriveChime();
  fresh.forEach(critFlash);
  var quiet=fresh.filter(function(it){return !trulyNew(it)});
  if(quiet.length){fresh=fresh.filter(trulyNew);
    if(nearTop()){add(quiet,"top");rebuild();layout();render()}else keepAnchor(function(){add(quiet,"top");rebuild()});
    if(!fresh.length)return 0}
  var t=Date.now();fresh.forEach(function(it){NEW[it.id]=t});
  if(nearTop()&&!RM){fresh.slice().reverse().forEach(function(it){queued[it.id]=1;drip.push(it)});if(!dripT)dripNext();return fresh.length}
  var n=0;
  if(nearTop()){n=add(fresh,"top");rebuild();layout();render()}
  else{keepAnchor(function(){n=add(fresh,"top");rebuild()});pending+=n;showPill()}
  return n;
}
function pollNewer(manual){
  if(loading.n||!topCur)return Promise.resolve(0);
  if(!manual&&d.hidden)return Promise.resolve(0);
  loading.n=1;var g=gen,got=0;if(manual)busy(true);
  /* Nov 25 2026 (pt1925u): read the top of the Wire, not "after the top row". A story is dated by its event time, so one that
     finished its write-up/card a few minutes later sorts just under the current top and an after= cursor never returned it. */
  return api("limit="+lim()+"&"+qp()).then(function(j){if(g!==gen)return;
    var all=j.items||[];
    if(FLOOR){ /* the first page was embedded in part: its remaining rows join the bottom quietly (never New); only rows above the edge are arrivals */
      var fl=FLOOR,rest=all.filter(function(it){return !seen[it.id]&&it.t+"|"+it.id<=fl});
      all=all.filter(function(it){return it.t+"|"+it.id>fl});
      if(botCur===fl){if(rest.length){add(rest,"bot");botCur=j.next;botEnd=!!j.end;rebuild();layout();render()}FLOOR=null}
      else FLOOR=null;
    }
    var arr=all.filter(function(it){return !seen[it.id]&&!queued[it.id]});
    if(j.items&&j.items[0]&&(!topCur||j.items[0].t+"|"+j.items[0].id>topCur))topCur=j.items[0].t+"|"+j.items[0].id;
    topEnd=true;
    if(arr.length)got=arrive(arr);
    stamp();
  }).catch(function(){}).then(function(){if(g!==gen)return got;loading.n=0;if(manual)busy(false);status();check();return got});
}
/* safety poll: every 12 s without a live connection, every 60 s with one (the stream rings the bell the moment items land) */
function startPoll(){stopPoll();pollT=setInterval(function(){if(!d.hidden&&topEnd)pollNewer(false)},liveMode==="live"?60000:POLL)}
function stopPoll(){if(pollT){clearInterval(pollT);pollT=0}}
if(W.BNRT){
  BNRT.onMode(function(m){var was=liveMode;liveMode=m;if(was!==m&&pollT)startPoll();paintUpd()});
  BNRT.on(function(ev){ /* a scan landed on the server: fetch the new items through the normal API (keeps search/filters exact) */
    if(!(ev.reset||(ev.new&&ev.new.length)||ev.more_new))return;
    if(topEnd)pollNewer(false);else{pending+=(ev.new||[]).length+(ev.more_new||0);showPill()}});
}
function refresh(){
  /* Real refresh: fetch the top of the Wire immediately with fresh=1 (no cache), in parallel with asking the
     scanner for anything newer. Progress (0-100%) tracks real stages: ask scanner, scanner pull, fetch fresh, render.
     Never stuck at 99. Always surface something real: (a) stories newer than the last-seen top, (b) stories
     corroborated or rewritten since the last refresh, marked UPDATED and moved to the top, or (c) a live scan
     line from scanner stats. Never invent a story or bypass the publish gate. */
  if(bRef&&((W.BNRefresh&&BNRefresh.isBusy(bRef))||bRef.classList.contains("busy")||refBusy))return Promise.resolve();
  busy(true);refStage(6);critHold(1);var g=gen,t0=Date.now(),prev=loadSeen()||{};
  function mergeItem(old,nu){["h","s","d","n","f","l","src","u","r","c","loc","o","ol","tp"].forEach(function(k){if(nu[k]!=null)old[k]=nu[k]});if(nu.tp==null)delete old.tp;return old}
  function applyPage(j,res){
    if(g!==gen||!j)return {n:0,u:0,scan:""};
    var arr=j.items||[];
    var lastTop=prev.top||(items[0]?items[0].t+"|"+items[0].id:"");
    var lastMap=prev.map||{};
    items.forEach(function(it){it._pin=0});
    var newer=[],updated=[],seenUp={};
    arr.forEach(function(it){
      critRemember(it);
      var cur=it.t+"|"+it.id;
      if(lastTop&&cur>lastTop){newer.push(it);return}
      if(!lastTop&&!seen[it.id]&&!lastMap[it.id]){newer.push(it);return}
      var was=lastMap[it.id];
      if(was&&((it.n||0)>(was.n||0)||(it.f||0)>(was.f||0)||(it.h&&was.h&&((it.o&&it.o.h)||it.h)!==was.h)))updated.push(it);
    });
    if(arr[0])topCur=arr[0].t+"|"+arr[0].id;
    topEnd=true;todayK=dayKey(new Date().toISOString());yK=dayKey(new Date(Date.now()-864e5).toISOString());
    var n=0;
    var realNew=newer.filter(trulyNew);
    if(newer.length){
      n=arrive(newer,true);
      realNew.forEach(function(it){NEW[it.id]=NEW[it.id]||Date.now();GLOW[it.id]=Date.now()});
      if(n<realNew.length)n=realNew.length;
    }
    if(updated.length){
      var ids={};updated.forEach(function(it){ids[it.id]=1});
      items.forEach(function(it){if(ids[it.id]){var nu=updated.filter(function(u){return u.id===it.id})[0];if(nu)mergeItem(it,nu);it._pin=1;UPD[it.id]=Date.now();GLOW[it.id]=Date.now();seenUp[it.id]=1}});
      var missing=updated.filter(function(u){return !seenUp[u.id]});
      missing.forEach(function(it){it._pin=1;UPD[it.id]=Date.now();GLOW[it.id]=Date.now();if(!seen[it.id]){seen[it.id]=1;items.unshift(it)}});
      var pins=items.filter(function(it){return it._pin}),rest=items.filter(function(it){return !it._pin});
      items=pins.concat(rest);
      measure(updated,false);
    }
    var scan=(j&&j.scan)||(res&&res.scan)||null;
    if(scan&&pipeOn())paintPipe(scan,true);
    SCANMSG=(!pipeOn()&&!realNew.length&&!updated.length)?scanLine(scan):"";
    if(!realNew.length&&!updated.length&&!drip.length)relabel();
    else{rebuild();layout();render()}
    stamp();
    var first=realNew[0]||updated[0];
    if(first)scrollToKey(first.id);else if(SCANMSG)scrollToKey("scan");
    saveSeen();
    var got=0;for(var k in NEW)if(NEW[k]>=t0)got++;
    return {n:got||n,u:updated.length,scan:SCANMSG,obj:scan};
  }
  function loadFresh(){
    if(!topEnd){reset();scrollToList();return loadOlder().then(function(){return {n:-1,u:0,scan:""}})}
    loading.n=1;
    return api("fresh=1&limit="+lim()+"&"+qp()).then(function(j){if(g!==gen)return {n:0,u:0,scan:""};refStage(78);return j});
  }
  function loadMeta(){
    return fetch("/api/wire_tl/meta?_="+Date.now(),{credentials:"same-origin",cache:"no-store",headers:{"Cache-Control":"no-store","Pragma":"no-cache"}}).then(function(r){return r.json()}).then(function(m){if(m&&m.total!=null){meta=m;total=m.total;status()}}).catch(function(){});
  }
  function askScanner(){
    refStage(18);
    var p=W.BNRT?BNRT.refresh():Promise.resolve({});
    return p.then(function(res){refStage(48);return res},function(){refStage(48);return {}});
  }
  loadMeta();
  return Promise.all([loadFresh(),askScanner()]).then(function(pair){
    if(g!==gen)return pair[0];
    var page=pair[0],res=pair[1]||{};
    if(page&&page.items){ /* first fetch resolved to raw page; apply after we know scanner result */ }
    if(res&&res.pulled_new>0){
      refStage(58);
      return api("fresh=1&limit="+lim()+"&"+qp()).then(function(j2){refStage(88);return {j:j2||page,res:res}});
    }
    refStage(88);
    return {j:page,res:res};
  }).then(function(pack){
    if(g!==gen)return;
    refStage(92);
    var j=pack&&pack.j,res=pack&&pack.res||{};
    /* loadFresh may have returned a raw page (has items) or a counted result if we jumped through loadOlder */
    if(j&&j.n===-1)return {n:-1,u:0,scan:""};
    if(j&&j.items)return applyPage(j,res);
    if(j&&(j.n!=null||j.u!=null))return j;
    return applyPage(j,res);
  }).then(function(out){
    if(g!==gen)return;
    refStage(100);
    var wait=RM?0:Math.max(220,320-(Date.now()-t0));
    setTimeout(function(){
      var n=out&&out.n||0,u=out&&out.u||0;
      busy(false);
      if(n===-1){doneBtn("Latest");flash("Showing the latest stories")}
      else if(n){doneBtn(n+" new");flash(n+" new stor"+(n===1?"y":"ies"));}
      else if(u){doneBtn(u+" updated");flash(u+" updated stor"+(u===1?"y":"ies"))}
      else{doneBtn("Scanned");flash(out&&out.scan||scanLine(out&&out.obj),4200)}
    },wait);
  }).catch(function(){flash("Could not reach the server. Try again in a moment.")}).then(function(){critHold(0);if(g!==gen)return;loading.n=0;if(refBusy){refStage(100);setTimeout(function(){busy(false)},RM?0:200)}status();check()});
}
var chk=0;
function check(){if(chk)return;chk=requestAnimationFrame(function(){chk=0;if(anim)return;
  var sy=W.scrollY,vh=W.innerHeight,bottom=tlTop+listH;
  if(!botEnd&&!loading.o&&bottom-(sy+vh)<vh*2.2)loadOlder();
  if(!topEnd&&!loading.n&&sy-tlTop<vh*1.6&&sy+vh>tlTop-vh)loadNewer();})}
function footState(){
  if(loading.o&&!botEnd){foot.className="tl-foot load";foot.innerHTML='<span class="tl-scan" aria-hidden="true"><i></i></span><span>'+(items.length?"Loading older signals":"Loading the timeline")+"</span>";return}
  if(loadErr&&!botEnd){foot.className="tl-foot";foot.innerHTML='<p>Could not load older signals.</p><button type="button" class="tl-retry" id="tl_retry">Retry</button>';
    var rb=$("tl_retry");if(rb)rb.addEventListener("click",function(){loadErr=0;loadOlder()});return}
  if(botEnd&&items.length&&!Q&&!active()){var e=items[items.length-1];foot.className="tl-foot end";
    foot.innerHTML='<svg class="tl-flat" viewBox="0 0 320 40" aria-hidden="true"><path d="M0 20H140l6-12 8 26 6-14H320" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>'+
      "<p class=\"tl-zero\">END OF WIRE</p><p>"+esc((e["do"]?fUs:fL).format(dt(seenAt(e))).replace(/^\w+, /,""))+". The earliest entry on our record.</p>";return}
  if(botEnd&&(Q||active())){var label=Q?("&ldquo;"+esc(Q)+"&rdquo;"):esc(filtNames().join(" + "));foot.className="tl-foot end";foot.innerHTML="<p>"+(items.length?"End of results":"No signals match")+" for "+label+".</p>";return}
  foot.className="tl-foot";foot.innerHTML="";
}
/* ---------- status line + compact Filters sheet */
function loadedMatch(){var n=0,a=0;for(var i=0;i<items.length;i++){a++;if(match(items[i]))n++}return[n,a]}
function filtNames(){
  var names=[];F.cats.forEach(function(k){names.push((CAT[k]||{}).label)});F.regs.forEach(function(k){names.push((REG[k]||{}).label)});
  if(F.loc)names.push(F.loc.label+" · "+F.loc.r+" mi");
  if(F.time)names.push(TLAB[F.time]||F.time);
  if(F.sev)names.push(W.BNRankFilter?W.BNRankFilter.label(rkArr()):"Rank "+F.sev);
  return names;
}
function status(){
  var s,n=nFilt();
  if(badge){if(n){badge.hidden=false;badge.textContent=String(n)}else badge.hidden=true}
  if(bFilt)bFilt.classList.toggle("on",sheet&&!sheet.hidden);
  if(active()){var m=loadedMatch();s=filtNames().join(" + ")+" &middot; "+m[0].toLocaleString()+" of "+m[1].toLocaleString()+" loaded"+(condensed?" &middot; condensed":"")}
  else if(Q)s="&ldquo;"+esc(Q)+"&rdquo; &middot; "+(qCount==null?"searching":qCount.toLocaleString()+" match"+(qCount===1?"":"es"));
  else s="";
  stat.innerHTML=s;bClear.hidden=!active();bCond.disabled=!active()&&!condensed;
}
function chipHTML(k,label,color,grp){return'<button type="button" class="tl-chip" data-g="'+grp+'" data-k="'+k+'" aria-pressed="false"'+(color?' style="--c:'+color+'"':"")+">"+(color?'<i aria-hidden="true"></i>':"")+esc(label)+"</button>"}
if(chipsC)chipsC.innerHTML=CFG.cats.map(function(c){return chipHTML(c.k,c.label,c.color,"c")}).join("");
if(chipsR)chipsR.innerHTML=CFG.regions.map(function(r){return chipHTML(r.k,r.label,"","r")}).join("");

/* Dec 1 2026 (Matt t103u): a compact preloaded union arrives right after first paint.
   Filter clicks (rank, category, search) are applied to it in-process — no "Loading the timeline" spinner. */
var POOL=null,poolLoad=0;
function qMatch(it){
  if(!Q)return true;
  var words=Q.trim().split(/\s+/).filter(Boolean);
  if(!words.length)return true;
  var blob=((it.h||"")+" "+(it.s||"")+" "+(it.loc||"")+" "+((it.src||[]).join(" "))).toLowerCase();
  return words.every(function(w){return blob.indexOf(w.toLowerCase())>=0});
}
function loadPool(){
  if(poolLoad)return;poolLoad=1;
  fetch("/api/wire_tl/pool?_="+Date.now(),{credentials:"same-origin",cache:"no-store"}).then(function(r){return r.ok?r.json():null}).then(function(j){
    if(j&&j.items&&j.items.length){
      POOL=j;
      /* Seed flash-seen with the whole preloaded union so older rank 7+ rows in the pool
         can never be treated as a brand-new critical alert (Matt t138u). */
      (j.items||[]).forEach(critRemember);
      if(active()||Q)applyPool();
    }
    CRIT._pool=1;if(CRIT._page)critArm();
  }).catch(function(){}).then(function(){poolLoad=0;if(!POOL)setTimeout(loadPool,4000);CRIT._pool=1;if(CRIT._page)critArm()});
}
function applyPool(){
  /* Dec 1 2026 (Matt pt157u "It's a ghost town"): Type / Region filters page the server's indexed depth store
     (thousands per filter); the preloaded pool only holds the newest ~300 stories, so slicing it showed 0-8 items and "End of results". */
  if(F.cats.size||F.regs.size)return false;
  if(!POOL||!POOL.items||!POOL.items.length)return false;
  var arr=POOL.items.filter(function(it){return match(it)&&qMatch(it)});
  /* Dec 2 2026 (pt328u): the pool is the newest ~300 rows plus a deeper high-rank scan. A mix like 0 + 9 must stop at the
     "all" scan's edge and keep paging from there, or the rank-0 rows between that edge and the old 9s would be skipped. */
  var hiOnly=!!F.sev&&rkArr().every(function(r){return r>=7}),PE=(hiOnly?POOL.edge_hi:POOL.edge_all)||"";
  if(PE){var pe=PE.split("|"),pt=pe[0],pid=pe[1]||"";arr=arr.filter(function(it){return it.t>pt||(it.t===pt&&String(it.id)>=pid)})}
  if(!arr.length&&!(active()||Q))return false;
  gen++;FLOOR=null;dropSsr();dropBoot();
  items=[];seen={};rows=[];rendered.forEach(function(n){n.remove()});rendered.clear();exp.clear();
  topCur=null;topEnd=true;botCur=null;botEnd=false;loading={o:0,n:0};padX=0;NEW={};pending=0;drip=[];queued={};clearTimeout(dripT);dripT=0;showPill();
  if(arr.length){
    topCur=arr[0].t+"|"+arr[0].id;topEnd=true;
    botCur=arr[arr.length-1].t+"|"+arr[arr.length-1].id;
    add(arr,"bot");
    botEnd=arr.length>=250?false:!!(active()||Q);
  }
  if(PE&&(active()||Q)){botCur=PE;botEnd=false}
  rebuild();layout();render();footState();status();stamp();
  /* If this filter has fewer than 200 in the preloaded union, fetch older archive rows in the background
     without wiping the list (footer then reads "Loading older signals", never "Loading the timeline"). */
  if(arr.length<200&&!botEnd)loadOlder();
  return true;
}
function setFilter(fn){
  fn();writeURL();
  if(!active()&&condensed){condensed=false;bCond.setAttribute("aria-pressed","false");bCond.querySelector(".tl-cl").textContent="Condense"}
  syncChips();
  if(applyPool()){scrollToList();return}
  reset();scrollToList();loadOlder();
}
function syncChips(){
  if(sheet)sheet.querySelectorAll("#tl_chips_c .tl-chip, #tl_chips_r .tl-chip").forEach(function(b){var on=(b.dataset.g==="c"?F.cats:F.regs).has(b.dataset.k);b.setAttribute("aria-pressed",on?"true":"false");b.classList.toggle("on",on)});
  if(timeBox)timeBox.querySelectorAll(".tl-chip").forEach(function(b){var t=b.dataset.t||"all",on=t==="all"?!F.time:t===F.time;b.setAttribute("aria-pressed",on?"true":"false");b.classList.toggle("on",on)});
  var aT=$("tl_alltypes"),aR=$("tl_allregs");if(aT)aT.setAttribute("aria-pressed",F.cats.size?"false":"true");if(aR)aR.setAttribute("aria-pressed",F.regs.size?"false":"true");
  if(chipsC)chipsC.classList.toggle("tl-allon",!F.cats.size);if(chipsR)chipsR.classList.toggle("tl-allon",!F.regs.size);
  if(RKF&&RKF.get().join(",")!==String(F.sev||""))RKF.set(rkArr(),true);
  if(radBox)radBox.querySelectorAll(".tl-chip").forEach(function(b){var on=Number(b.dataset.r)===(F.loc?F.loc.r:F.r);b.setAttribute("aria-pressed",on?"true":"false");b.classList.toggle("on",on)});
}
function openSheet(on){if(!sheet)return;sheet.hidden=!on;bFilt.setAttribute("aria-expanded",on?"true":"false");if(on)openJump(false);status();syncBar()}
function clearFilters(refetch){
  setFilter(function(){F.cats.clear();F.regs.clear();F.time="";F.sev="";F.loc=null});
  if(locIn)locIn.value="";if(locLab){locLab.hidden=true;locLab.textContent=""}
  crimeItems=[];
}
if(sheet)sheet.addEventListener("click",function(e){var mn=e.target.closest(".tl-mini");if(mn){setFilter(function(){(mn.id==="tl_alltypes"?F.cats:F.regs).clear()});return}
  var b=e.target.closest(".tl-chip");if(!b)return;
  if(b.closest("#tl_chips_c")||b.closest("#tl_chips_r")){var S=b.dataset.g==="c"?F.cats:F.regs,k=b.dataset.k;setFilter(function(){S.has(k)?S.delete(k):S.add(k)});return}
  if(b.closest("#tl_time")){var t=b.dataset.t==="all"?"":(b.dataset.t||"");setFilter(function(){F.time=(F.time===t?"":t)});return}
  if(b.closest("#tl_rad")){F.r=Number(b.dataset.r)||25;if(F.loc){F.loc.r=F.r;syncChips();status();reset();scrollToList();loadOlder();loadCrime()}else syncChips()}
});
/* Dec 2 2026 (Matt pt328u): colour-coded 0-10 rank pills (shared with the Heat Map). With All on, tapping 7 shows only 7;
   tap 8 and 9 to add them; tap a lit rank to drop it; the last one off returns to All. Kept in the URL as ?ranks=. */
var RKF=W.BNRankFilter?W.BNRankFilter.mount($("tl_rkf"),{value:rkArr(),url:false,onChange:function(a){setFilter(function(){F.sev=a.join(",")})}}):null;
if(bFilt)bFilt.addEventListener("click",function(){openSheet(sheet.hidden)});
bClear.addEventListener("click",function(){clearFilters(false)});
syncChips();
var bFclear=$("tl_fclear");if(bFclear)bFclear.addEventListener("click",function(){clearFilters(false)});
function setLocLab(ok,msg){if(!locLab)return;locLab.hidden=!msg;locLab.textContent=msg||"";locLab.classList.toggle("err",!ok)}
function applyPlace(p,r){
  F.loc={q:locIn.value.trim(),label:p.label,lat:p.lat,lon:p.lon,r:r||F.r||25};
  setLocLab(true,p.label+" · "+F.loc.r+" mi");
  syncChips();status();reset();scrollToList();loadOlder();loadCrime();
}
function loadCrime(){
  crimeItems=[];if(!F.loc)return;
  var q=F.loc.q||F.loc.label;if(!q)return;
  fetch("/api/wire_tl/crime?q="+encodeURIComponent(q),{credentials:"same-origin",cache:"no-store"}).then(function(r){return r.json()}).then(function(j){
    if(!F.loc)return;
    crimeItems=(j.items||[]).map(function(it){it.lat=it.lat==null?F.loc.lat:it.lat;it.lon=it.lon==null?F.loc.lon:it.lon;return it});
    if(crimeItems.length){add(crimeItems,"top");rebuild();layout();render();status()}
  }).catch(function(){});
}
if(locF)locF.addEventListener("submit",function(e){e.preventDefault();var q=(locIn.value||"").trim();if(!q){F.loc=null;crimeItems=[];setLocLab(true,"");syncChips();status();reset();scrollToList();loadOlder();return}
  locF.classList.add("busy");
  fetch("/api/wire_tl/geo?q="+encodeURIComponent(q),{credentials:"same-origin",cache:"no-store"}).then(function(r){return r.json()}).then(function(j){
    if(!j.ok||!j.place||j.place.lat==null){setLocLab(false,j.message||"We couldn't find that place.");return}
    applyPlace(j.place,F.r);
  }).catch(function(){setLocLab(false,"Lookup failed. Try a US ZIP.")}).then(function(){locF.classList.remove("busy")});
});
bCond.addEventListener("click",function(){if(anim)return;var to=!condensed;
  transition(function(){condensed=to});
  bCond.setAttribute("aria-pressed",to?"true":"false");bCond.querySelector(".tl-cl").textContent=to?"Show all":"Condense";status();check()});
/* ---------- search */
var qCount=null,qT=0,preQ=null;
function setQ(v){v=(v||"").trim().slice(0,80);if(v===Q)return;
  if(!Q&&v){var a=anchorRow();preQ=a&&!a.day?a.it.t:null}
  Q=v;qX.hidden=!v;
  var w=v.split(/\s+/).filter(Boolean).map(function(x){return x.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")});
  qRx=w.length?new RegExp("("+w.join("|")+")","gi"):null;qCount=null;
  if(v){fetch("/api/wire_tl/count?q="+encodeURIComponent(v)).then(function(r){return r.json()}).then(function(j){if(Q===v){qCount=j.count;status()}}).catch(function(){})}
  if(!v&&preQ){var t=preQ;preQ=null;jumpTo(isoPlus(t,1000));return}
  reset();scrollToList();loadOlder();
}
qIn.addEventListener("input",function(){clearTimeout(qT);var v=qIn.value;qT=setTimeout(function(){setQ(v)},380)});
qIn.addEventListener("keydown",function(e){if(e.key==="Enter"){clearTimeout(qT);setQ(qIn.value);qIn.blur()}if(e.key==="Escape"){qIn.value="";setQ("")}});
qX.addEventListener("click",function(){qIn.value="";setQ("")});
d.addEventListener("keydown",function(e){if(e.key==="/"&&d.activeElement!==qIn&&!/input|textarea/i.test((d.activeElement||{}).tagName||"")){e.preventDefault();scrollToList();qIn.focus()}});
/* ---------- jump to date */
function reset(){gen++;FLOOR=null;dropSsr();dropBoot();items=[];seen={};rows=[];rendered.forEach(function(n){n.remove()});rendered.clear();exp.clear();
  topCur=null;topEnd=true;botCur=null;botEnd=false;loading={o:0,n:0};loadErr=0;padX=0;NEW={};pending=0;drip=[];queued={};clearTimeout(dripT);dripT=0;showPill();layout();footState()}
function scrollToList(){measureTop();var tgt=tlTop-(ctl.offsetHeight+barH())-4;if(W.scrollY<tgt-2||W.scrollY>tgt+2)W.scrollTo(0,tgt)}
function barH(){return bar?bar.getBoundingClientRect().height:0}
function endOfDayET(ymd){ /* ET day end in UTC: try both offsets, pick the one that maps back to the same ET day */
  for(var off=4;off<=5;off++){var t=new Date(ymd+"T23:59:59Z");t=new Date(t.getTime()+off*36e5);if(dayKey(t.toISOString())===ymd)return t.toISOString().slice(0,19)+"Z"}
  return ymd+"T23:59:59Z";
}
function jumpTo(cur){ /* cur: ISO UTC; everything at or before it, newest first; then page newer above */
  reset();measureTop();scrollToList();var g=gen;
  loading.o=1;footState();
  api("before="+encodeURIComponent(cur)+"&limit="+lim()+"&"+qp()).then(function(j){if(g!==gen)return;
    botCur=j.next;botEnd=!!j.end;add(j.items,"bot");
    if(j.items[0]){topCur=j.items[0].t+"|"+j.items[0].id;topEnd=false}else topEnd=true;
    rebuild();layout();measureTop();
    var tgt=tlTop+(rows[0]?rows[0].top:0)-(ctl.offsetHeight+barH())-4;padX=Math.max(0,Math.ceil(tgt+W.innerHeight-(tlTop+listH+foot.offsetHeight)));setH();
    W.scrollTo(0,tgt);render();}).catch(function(){}).then(function(){if(g!==gen)return;loading.o=0;footState();status();
      setTimeout(function(){if(g===gen)loadNewer()},250);check()});
}
function isoPlus(t,ms){return new Date(new Date(t).getTime()+ms).toISOString().slice(0,19)+"Z"}
var QJ=[["Latest",0],["24 hours ago",1],["1 week ago",7],["1 month ago",30],["6 months ago",182],["1 year ago",365],["Beginning",-1]];
function buildJump(){
  var h=QJ.map(function(x){return'<button type="button" class="tl-jb" data-d="'+x[1]+'">'+x[0]+"</button>"}).join("");
  if(meta&&meta.months&&meta.months.length){
    /* months before 2023 collapse into one bar per year (the archive reaches back to 2000); a year bar jumps to Dec 31 of that year */
    var bars=[],yr={};meta.months.forEach(function(m){if(m[0]<"2023-01"){var y=m[0].slice(0,4);if(!yr[y]){yr[y]={key:y+"-12",y:y,n:0,year:1};bars.push(yr[y])}yr[y].n+=m[1]}else bars.push({key:m[0],y:m[0].slice(0,4),n:m[1],mo:+m[0].slice(5,7)})});
    var mx=Math.max.apply(null,bars.map(function(b){return b.year?b.n/12:b.n}));
    h+='<div class="tl-hist" role="group" aria-label="Jump to a month or year">'+bars.map(function(b,i){
      var lab=b.year?b.y:new Date(Date.UTC(+b.y,b.mo-1,15)).toLocaleString("en-US",{month:"short",timeZone:"UTC"})+" "+b.y;
      var v=b.year?b.n/12:b.n,show=b.year?(+b.y%5===0||i===0):(b.mo===1);
      return'<button type="button" class="tl-hb" data-m="'+b.key+'" title="'+lab+": "+b.n.toLocaleString()+' signals" aria-label="'+lab+'"><i style="height:'+Math.max(6,Math.round(100*Math.sqrt(v/mx)))+'%"></i>'+(show?"<b>"+b.y+"</b>":"")+"</button>"}).join("")+"</div>";}
  jq.innerHTML=h;
  if(meta&&meta.earliest){dIn.min=dayKey(meta.earliest);dIn.max=todayK}
}
function openJump(on){jump.hidden=!on;bWhen.setAttribute("aria-expanded",on?"true":"false");bWhen.classList.toggle("on",on)}
bWhen.addEventListener("click",function(){openJump(jump.hidden)});
jq.addEventListener("click",function(e){var b=e.target.closest("button");if(!b)return;openJump(false);
  if(b.dataset.m){var p=b.dataset.m.split("-"),last=new Date(Date.UTC(+p[0],+p[1],0)).getUTCDate();jumpTo(endOfDayET(b.dataset.m+"-"+("0"+last).slice(-2)));return}
  var n=+b.dataset.d;if(n===0){goLatest();return}
  if(n<0){if(meta&&meta.earliest)jumpTo(endOfDayET(dayKey(meta.earliest)));return}
  jumpTo(isoPlus(new Date().toISOString(),-n*864e5))});
dIn.addEventListener("change",function(){if(dIn.value){openJump(false);jumpTo(endOfDayET(dIn.value))}});
d.addEventListener("click",function(e){if(!jump.hidden&&!e.target.closest("#tl_jump")&&!e.target.closest("#tl_when"))openJump(false);if(sheet&&!sheet.hidden&&!e.target.closest("#tl_sheet")&&!e.target.closest("#tl_filt"))openSheet(false)});
function goLatest(){if(topEnd&&items.length){scrollToList();pending=0;showPill();return}reset();scrollToList();loadOlder()}
bTop.addEventListener("click",goLatest);
if(bNew)bNew.addEventListener("click",function(){pending=0;showPill();goLatest()});
if(bRef)bRef.addEventListener("click",refresh);
d.addEventListener("visibilitychange",function(){if(d.hidden)stopPoll();else{pollNewer(false);startPoll()}});
pill.addEventListener("click",function(e){e.stopPropagation();openJump(jump.hidden)});
/* ---------- scroll loop: window, pill, background veil */
var ticking=false,veil=d.querySelector(".tl-veil"),lastW=0;
function frame(){ticking=false;var sy=W.scrollY,vh=W.innerHeight;
  if(!anim)render();
  var inTl=sy+ctlH()>tlTop+10&&rows.length;
  if(inTl){var i=rowAt(Math.max(0,sy-tlTop+ctlH()+8));if(i>=rows.length)i=rows.length-1;while(i>0&&(!rows[i].day||rows[i].hid))i--;var dr=rows[i];if(dr&&dr.day&&pill._k!==dr.key){pill._k=dr.key;pill.textContent=dr.label}}
  else if(pill._k){pill._k=null;pill.textContent=""}
  bTop.hidden=!(sy>tlTop+vh*2.5||(!topEnd&&inTl));
  if(veil){var p=Math.max(0,Math.min(1,(sy-vh*.15)/(vh*.7)));veil.style.opacity=(.35+.55*p).toFixed(3)}
  check();
}
W.addEventListener("scroll",function(){if(!ticking){ticking=true;requestAnimationFrame(frame)}},{passive:true});
function onResize(){syncBar();var w=list.clientWidth;if(Math.abs(w-lastW)<1){measureTop();render();return}lastW=w;cw=w;
  keepAnchor(function(){Hc={};He={};measure(items,false);var o=items.filter(function(it){return exp.has(it.id)});if(o.length)measure(o,true);
    rendered.forEach(function(n){n.remove()});rendered.clear()});measureTop();render();}
var rzT=0;W.addEventListener("resize",function(){clearTimeout(rzT);rzT=setTimeout(onResize,120)});
/* ---------- hero video (desktop/tablet only; phones get the still) */
(function(){var v=d.querySelector(".tl-vid"),n=navigator.connection||{};if(!v||W.innerWidth<=700||RM||n.saveData)return;
  setTimeout(function(){[["webm","video/webm"],["mp4","video/mp4"]].forEach(function(a){var s=d.createElement("source");s.src=v.getAttribute("data-"+a[0]);s.type=a[1];v.appendChild(s)});
    v.muted=true;v.autoplay=true;v.preload="auto";v.addEventListener("playing",function(){v.classList.add("on")},{once:true});v.load();var p=v.play();if(p&&p.catch)p.catch(function(){})},300)})();
/* ---------- pull-to-refresh (Matt t164u, t165u, t167u): one gradient banner pushes the whole page down.
   The banner is fixed at the very top (safe area included) and its bottom edge always rides 2px under the moving page edge
   (the site bar's safe-area padding included), so there is no black gap at any pull distance. z-index 2500 keeps feed rows underneath. Same yellow-orange-red stops as the REFRESH button (bn-refresh.css).
   Rubber-band while pulling, spring overshoot into the lock height on release, spring bounce when it closes.
   Motion is transform/opacity only. Kill switches: window.BN_PTR_OFF=true, BN_WIRE_PTR=0.
   Sound: an MP3 decoded into a Web Audio buffer (same pattern as the critical-alert tone: the unlock plays one silent sample, never the
   real file). To swap the sound: replace app/static/audio/ptr-refresh.mp3.b64 and bump PTR_AUDIO_V. Mute: BN_PTR_MUTE=true,
   localStorage bn_wire_sound="0" or bn_wire_mute="1". */
(function(){
  if(W.BN_PTR_OFF||W.BN_WIRE_PTR===0||W.BN_WIRE_PTR==="0")return;
  var main=$("tl_main");if(!main||!bar||!d.body)return;
  var PTR_AUDIO_V=4; /* bump to swap the stems: replace app/static/audio/ptr-womp-*.mp3.b64 */
  var HB=460,OVER=2,RUBBER=340,SLOPE=.8,MIN_BUSY=1100,MAX_BUSY=7000,DONE_MS=+W.BN_PTR_DONE_MS||500; /* BN_PTR_DONE_MS: QA hook to hold the completion state */
  var box=d.createElement("div");
  box.id="tl_ptr";box.className="tl-ptr";box.setAttribute("aria-hidden","true");box.setAttribute("data-state","idle");
  box.innerHTML='<i class="tl-ptr-glow"></i><i class="tl-ptr-sheen"></i>'
    +'<div class="tl-ptr-in" id="tl_ptr_in"><span class="tl-ptr-k"><svg class="tl-ptr-ic" viewBox="0 0 24 24" aria-hidden="true"><path class="tl-ptr-ar" d="M12 5v13M6 12.5l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="square"/><path class="tl-ptr-ok" d="M5 12.5l4.6 4.6L19 7.5" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="square"/></svg><span id="tl_ptr_k">PULL TO REFRESH</span></span>'
    +'<strong class="tl-ptr-h" id="tl_ptr_h">REFRESHING LIVE STREAM</strong></div><i class="tl-ptr-rail"></i><span class="tl-ptr-probe" id="tl_ptr_probe" aria-hidden="true"></span>';
  var sr=d.createElement("div");sr.className="tl-ptr-sr";sr.setAttribute("role","status");sr.setAttribute("aria-live","polite");
  d.body.insertBefore(box,d.body.firstChild);d.body.appendChild(sr);
  var kEl=$("tl_ptr_k"),hEl=$("tl_ptr_h"),inEl=$("tl_ptr_in"),probe=$("tl_ptr_probe");
  var SAFE=0,CH=104,LOCK=104,THR=94;
  function measure(){
    try{SAFE=parseFloat(getComputedStyle(probe).paddingTop)||0}catch(e){SAFE=0}
    CH=112;LOCK=CH;THR=Math.round(CH*.9); /* safe-area is painted by extending the banner over the bar's padding-top; it does not make the pull longer */
    box.style.setProperty("--ptr-ch",CH+"px");box.style.setProperty("--ptr-safe",SAFE+"px");
  }
  measure();W.addEventListener("resize",measure);W.addEventListener("orientationchange",function(){setTimeout(measure,250)});
  /* ----- sound: four stems (#3 Deep Tactile Radar). EVERY stem always exists as a Web Audio AudioBuffer the moment the AudioContext does:
     the exact #3 tones are synthesised in JS (sine + 2nd/3rd harmonic, pitch glide, exponential decay, ~2ms) so a pull never waits on a
     network fetch or decodeAudioData; the real MP3 stems are fetched and decoded in the background and swapped in when ready.
     womp-1 / womp-2 / womp-3 fire as the pull crosses 30% / 65% / 100% of the lock threshold; womp-down fires when the refresh completes.
     A step re-arms only after the pull falls 15% of the threshold below it. Steps skipped by a fast flick are staggered ~95ms apart.
     Reliability (Matt pt177u/t178u): the AudioContext is woken synchronously inside every gesture (touchstart/touchend/pointerdown/mousedown/
     click/keydown/wheel) while it is not "running", a silent 1-sample kick starts with it, "interrupted"/"closed"/stuck contexts are recreated,
     a sound requested while the context is waking is queued and played the instant it runs, a silent keep-alive runs during a refresh so
     womp-down is heard when it ends, and navigator.audioSession is set to "playback" for the length of a pull so the iPhone ringer switch
     does not mute Web Audio. Nothing blocks a new pull: pulling again while the banner is open starts a fresh 1-2-3 + down. */
  var STEMS={w1:"ptr-womp-1",w2:"ptr-womp-2",w3:"ptr-womp-3",dn:"ptr-womp-down"};
  var SYN={w1:[125,185,.20,.73],w2:[160,235,.20,.79],w3:[205,305,.21,.86],dn:[275,135,.34,.85]}; /* from Hz, to Hz, seconds, peak */
  var STEP_AT=[.30,.65,1],STEP_BACK=.15,STAGGER=.095,MAX_VOICES=24,FRESH_RISE=6000,FRESH_DN=15000;
  var AU={ac:null,buf:{},src:{},ab:{},loading:{},voices:[],lastRise:0,stuck:0,lastTry:0,lastRec:0,recreated:0,q:[],keep:null,keepT:0,resuming:0,sessT:0,plays:0,missed:0};
  var fired=[0,0,0];
  function stemUrl(k){return "/audio/"+STEMS[k]+".mp3?v="+PTR_AUDIO_V}
  function muted(){
    try{
      if(W.BN_PTR_OFF||W.BN_PTR_MUTE)return true;
      var a=W.localStorage&&localStorage.getItem("bn_wire_sound");if(a==="0"||a==="off")return true;
      if(W.localStorage&&localStorage.getItem("bn_wire_mute")==="1")return true;
    }catch(e){}
    return false;
  }
  function synth(c,k){
    var p=SYN[k],sr=c.sampleRate||44100,n=Math.round(p[2]*sr),b=c.createBuffer(1,n,sr),o=b.getChannelData(0);
    var dn=k==="dn",tau=dn?.075:.032,pk=dn?.09:.045,dec=dn?.123:.08,ph=0,m=0,i,t,f,a,s;
    for(i=0;i<n;i++){
      t=i/sr;f=p[1]+(p[0]-p[1])*Math.exp(-t/tau);ph+=6.283185307*f/sr;
      a=(1-Math.exp(-t/.008))*(t<pk?1:Math.exp(-(t-pk)/dec))*Math.min(1,(p[2]-t)/.025);
      s=a*(Math.sin(ph)+.3*Math.sin(2*ph)+.1*Math.sin(3*ph));o[i]=s;if(s>m)m=s;else if(-s>m)m=-s;
    }
    if(m>0){var g=p[3]/m;for(i=0;i<n;i++)o[i]*=g}
    return b;
  }
  function synthAll(c){Object.keys(STEMS).forEach(function(k){if(!AU.buf[k]){try{AU.buf[k]=synth(c,k);AU.src[k]="synth"}catch(e){}}})}
  function decode(k){
    var c=AU.ac;if(!c||!AU.ab[k]||AU.src[k]==="mp3")return;
    function ok(b){if(b&&AU.ac===c&&AU.src[k]!=="mp3"){AU.buf[k]=b;AU.src[k]="mp3"}}
    try{var p=c.decodeAudioData(AU.ab[k].slice(0),ok,function(){});if(p&&p.then)p.then(ok).catch(function(){})}catch(e){}
  }
  function prefetch(){
    Object.keys(STEMS).forEach(function(k){
      if(AU.ab[k]||AU.loading[k])return;AU.loading[k]=1;
      try{fetch(stemUrl(k)).then(function(r){if(!r||!r.ok)throw 0;return r.arrayBuffer()}).then(function(ab){AU.ab[k]=ab;AU.loading[k]=0;decode(k)}).catch(function(){AU.loading[k]=0})}catch(e){AU.loading[k]=0}
    });
  }
  function ctx(){
    try{
      if(AU.ac&&AU.ac.state!=="closed")return AU.ac;
      var AC=W.AudioContext||W.webkitAudioContext;if(!AC)return null;
      var c=AU.ac=new AC();AU.buf={};AU.src={};AU.voices=[];AU.lastRise=0;AU.stuck=0;
      synthAll(c);Object.keys(STEMS).forEach(decode);
      try{c.onstatechange=function(){if(AU.ac===c&&c.state==="running")flush()}}catch(e){}
      return c;
    }catch(e){return null}
  }
  function recOk(now){AU.recT=(AU.recT||[]).filter(function(t){return now-t<60000});return AU.recT.length<6} /* iOS caps live AudioContexts: at most 6 rebuilds a minute */
  function recreate(){AU.recT=(AU.recT||[]);AU.recT.push(Date.now());
    var o=AU.ac;AU.ac=null;AU.recreated++;AU.q=[];
    try{if(o&&o.state!=="closed"&&o.close)o.close().catch(function(){})}catch(e){}
    return ctx();
  }
  function kick(c){try{var z=c.createBuffer(1,1,22050),s=c.createBufferSource();s.buffer=z;s.connect(c.destination);s.start(0)}catch(e){}}
  function resume(c){try{var p=c.resume();if(p&&p.then)p.then(flush,function(){})}catch(e){}}
  /* called synchronously inside user gestures (and, best effort, before every sound): wake / re-unlock / recreate the context */
  function wake(){
    var c=ctx();if(!c)return null;
    if(c.state==="running"){AU.stuck=0;AU.lastTry=0;return c}
    if(AU.idle&&c.state==="suspended"){AU.idle=0;AU.stuck=0;AU.lastTry=0;session();resume(c);return c}
    var now=Date.now();
    if(AU.lastTry&&now-AU.lastTry>=700){AU.stuck++;AU.lastTry=now}else if(!AU.lastTry)AU.lastTry=now;
    /* Safari "interrupted", or resume() did not bring it back over several separate gestures: build a new context inside this gesture */
    if(recOk(now)&&((c.state==="interrupted"&&now-AU.lastRec>1500)||AU.stuck>=3)){AU.lastRec=now;AU.stuck=0;AU.lastTry=now;c=recreate();if(!c)return null}
    session();resume(c);kick(c);
    return c;
  }
  ["touchstart","touchend","pointerdown","pointerup","mousedown","click","keydown"].forEach(function(ev){d.addEventListener(ev,wake,{passive:true,capture:true})});
  W.addEventListener("wheel",wake,{passive:true,capture:true});
  function revive(){if(d.visibilityState==="hidden")return;var c=AU.ac;if(!c)return;if(c.state==="closed")ctx();else if(c.state!=="running"&&!AU.idle)resume(c)}
  d.addEventListener("visibilitychange",revive);W.addEventListener("pageshow",revive);W.addEventListener("focus",revive);
  setTimeout(function(){session();ctx();prefetch()},0); /* synth buffers exist from first paint; the context stays suspended until the first gesture */
  /* iPhone ringer switch / Action Button silent mode (Matt t182u, iPhone 15 Pro Max): Safari plays Web Audio in the "ambient" category,
     which the silent switch mutes. navigator.audioSession.type="playback" (Safari 16.4+) moves it to the media channel, audible on silent.
     It must be set BEFORE the AudioContext is created and must stay set: the previous build set it only for a moment and flipped it back
     to "auto" (= ambient) 1.5s after each pull, so on a silenced iPhone every pull after that was muted. Not set at all when muted. */
  function session(){try{var S=navigator.audioSession;if(S&&!muted()&&S.type!=="playback")S.type="playback"}catch(e){}}
  session();
  /* "playback" is exclusive on iOS: while the AudioContext runs, other apps' music stays paused. So the context is suspended after
     a few idle seconds and resumed on the next touch / pointer / wheel / key. Once a context has been unlocked by a tap, WebKit, Chrome and
     Firefox let it resume without a new user activation, so the next pull is not delayed; anything requested while it wakes is queued. */
  var IDLE_MS=+W.BN_PTR_IDLE_MS||8000;
  function idleSoon(){clearTimeout(AU.idleT);AU.idleT=setTimeout(function(){
    var c=AU.ac;if(!c||c.state!=="running")return;
    if(busy||pulling||wOn||AU.voices.length||AU.keep){idleSoon();return}
    AU.idle=1;try{var p=c.suspend();if(p&&p.catch)p.catch(function(){})}catch(e){}
  },IDLE_MS)}
  function keepAlive(on){
    clearInterval(AU.keepT);
    if(!on){if(AU.keep){var k=AU.keep;AU.keep=null;try{k.g.gain.value=0;k.o.stop(0)}catch(e){}}return}
    var c=AU.ac;
    if(c&&!AU.keep){try{var o=c.createOscillator(),g=c.createGain();o.frequency.value=30;g.gain.value=.0002;o.connect(g);g.connect(c.destination);o.start(0);AU.keep={o:o,g:g}}catch(e){}}
    AU.keepT=setInterval(function(){var c=AU.ac;if(!c)return;if(c.state==="closed")ctx();else if(c.state!=="running")resume(c);
      if(AU.keep&&AU.ac!==c)AU.keep=null;if(!AU.keep&&AU.ac&&AU.ac.state==="running")keepAlive(1)},400);
  }
  function log(k,when,c){var L=W.BN_PTR_SOUNDLOG;if(L&&L.push)L.push({stem:k,t:Math.round(performance.now()),y:Math.round(y),thr:THR,at:when||0,src:AU.src[k]||"",st:c?c.state:"",n:AU.recreated})}
  function start(k,c,when){
    try{
      var b=AU.buf[k];if(!b){synthAll(c);b=AU.buf[k]}
      var s=c.createBufferSource(),g=c.createGain();s.buffer=b;s.connect(g);g.connect(c.destination);
      var v={s:s,g:g,k:k};AU.voices.push(v);
      s.onended=function(){var i=AU.voices.indexOf(v);if(i>=0)AU.voices.splice(i,1);try{s.disconnect();g.disconnect()}catch(e){}};
      while(AU.voices.length>MAX_VOICES){var o=AU.voices.shift();try{o.s.stop(0)}catch(e){}}
      s.start(when);AU.plays++;log(k,when,c);idleSoon();return true;
    }catch(e){return false}
  }
  function emit(k,rise,c){
    var t=c.currentTime;
    if(rise){t=Math.max(t,AU.lastRise+STAGGER);AU.lastRise=t}
    return start(k,c,t);
  }
  function flush(){ /* the context just became "running" (the first touchend of a page is what unlocks it): play what was requested while it woke up, rising stems staggered */
    var c=AU.ac;if(!c||c.state!=="running"||!AU.q.length)return;
    var q=AU.q;AU.q=[];var now=Date.now();
    q.forEach(function(e){if(now-e.t0<=(e.k==="dn"?FRESH_DN:FRESH_RISE)&&!muted())emit(e.k,e.rise,c);else AU.missed++});
  }
  function play(k,rise){
    if(muted())return false;
    var c=ctx();if(!c)return false;
    if(c.state!=="running"){
      AU.idle=0;
      try{var p=c.resume();if(p&&p.then)p.then(flush,function(){})}catch(e){}
      if(c.state!=="running"){ /* still waking (async resume): queue it, it is played the instant the context runs */
        AU.q.push({k:k,rise:!!rise,t0:Date.now()});if(AU.q.length>12)AU.q.shift();
        return false;
      }
    }
    return emit(k,rise,c);
  }
  function fadeVoices(rise){ /* a cancelled pull: ease out any rising stem still ringing, never play the completion sound */
    var c=AU.ac;if(!c)return;
    AU.q=AU.q.filter(function(e){return e.k==="dn"});
    AU.voices.slice().forEach(function(v){
      if(rise&&v.k==="dn")return;
      try{v.g.gain.cancelScheduledValues(c.currentTime);v.g.gain.setValueAtTime(v.g.gain.value,c.currentTime);v.g.gain.linearRampToValueAtTime(0,c.currentTime+.08);v.s.stop(c.currentTime+.09)}catch(e){}
    });
  }
  /* gesture sync: called with the live pull distance (past the grab point) on every touch/wheel move */
  function steps(py){
    var any=[];
    for(var i=0;i<3;i++){
      var at=STEP_AT[i]*THR;
      if(!fired[i]&&py>=at){fired[i]=1;any.push(i)}
      else if(fired[i]&&py<at-STEP_BACK*THR){fired[i]=0}
    }
    any.forEach(function(i){play(["w1","w2","w3"][i],true)});
  }
  function resetSteps(){fired=[0,0,0]}
  W.BN_PTR_PLAY=function(k){wake();play(STEMS[k]?k:"dn",false)}; /* swap/test hook: BN_PTR_PLAY("w1"|"w2"|"w3"|"dn") */
  W.BN_PTR_CTX=function(){return AU.ac}; /* QA hook */
  W.BN_PTR_AU=function(){return {state:AU.ac&&AU.ac.state,src:AU.src,recreated:AU.recreated,plays:AU.plays,missed:AU.missed,queued:AU.q.length,voices:AU.voices.length,keep:!!AU.keep,locked:!!(AU.ac&&AU.ac.state!=="running"),idle:!!AU.idle,session:(navigator.audioSession&&navigator.audioSession.type)||"n/a"}};
  /* Matt t257u: one-tap Sound / Mute, same keys the Heat Map writes (bn_wire_sound, bn_wire_mute). Mute stops every playing tone at once, including the critical-alert DEFCON stem. */
  function stopAll(){
    AU.q=[];
    var c=AU.ac;
    AU.voices.slice().forEach(function(v){try{if(c){v.g.gain.cancelScheduledValues(c.currentTime);v.g.gain.value=0;v.s.stop(0)}else v.s.stop(0)}catch(e){}});
    AU.voices=[];
    keepAlive(false);
    try{if(AU.ac&&AU.ac.state==="running")AU.ac.suspend();AU.idle=1}catch(e){}
    if(typeof critStopTone==="function")critStopTone();
  }
  function setMuted(on){
    try{if(on){localStorage.setItem("bn_wire_sound","0");localStorage.setItem("bn_wire_mute","1")}
      else{localStorage.setItem("bn_wire_sound","1");localStorage.setItem("bn_wire_mute","0")}}catch(e){}
    if(on)stopAll();else{AU.idle=0;wake();prefetch()}
  }
  var chimeAt=0;
  function arriveChime(){
    if(muted())return false;
    var now=Date.now();if(now-chimeAt<800)return false;chimeAt=now;
    wake();
    var c=AU.ac;
    if(c&&c.state==="running"){
      ["w1","w2","w3"].forEach(function(k,i){var at=c.currentTime+i*0.14;start(k,c,Math.max(c.currentTime,at))});
      return true;
    }
    ["w1","w2","w3"].forEach(function(k,i){setTimeout(function(){play(k,false)},i*140)});
    return true;
  }
  W.BN_PTR_STOP=stopAll;
  W.BNWireSound={muted:muted,setMuted:setMuted,wake:wake,play:function(k){wake();return play(STEMS[k]?k:"dn",false)},stopAll:stopAll,arriveChime:arriveChime};
  /* ----- state, springs, placement */
  var y=0,v=0,tgt=0,K=190,C=15,FL=0,raf=0,last=0,live=0,busy=0,pulling=0,armed=0,nat=0,state="idle",fingerV=0,sess=0,off=0,rp=null,pend=0;
  function say(t){sr.textContent="";setTimeout(function(){sr.textContent=t},30)}
  function setState(s){
    if(s===state)return;state=s;box.setAttribute("data-state",s);
    if(s==="pull"){kEl.textContent="PULL TO REFRESH";hEl.textContent="REFRESHING LIVE STREAM"}
    else if(s==="armed"){kEl.textContent="RELEASE TO REFRESH";hEl.textContent="REFRESHING LIVE STREAM"}
    else if(s==="busy"){kEl.textContent="SYNCING THE WIRE";hEl.textContent="REFRESHING LIVE STREAM"}
    else if(s==="done"){kEl.textContent="COMPLETE";hEl.textContent="LIVE STREAM UPDATED"}
    box.setAttribute("aria-hidden",s==="idle"?"true":"false");
  }
  function setLive(on){
    live=on?1:0;
    if(on)measure();
    root.classList.toggle("ptr-live",!!on);
    if(on){bar.style.transition="none";main.style.willChange="transform";bar.style.willChange="transform"}
    else{main.style.transform="";bar.style.transform="";main.style.willChange="";bar.style.willChange="";box.style.transform="";
      requestAnimationFrame(function(){if(!live)bar.style.transition=""})}
  }
  var root=d.documentElement;
  function place(py){
    var on=py>.01||busy||pulling;
    if(on!==!!live)setLive(on);
    if(!live){return}
    var t="translate3d(0,"+py.toFixed(2)+"px,0)";
    main.style.transform=t;bar.style.transform=t;
    box.style.transform="translate3d(0,"+(py+OVER+SAFE-HB).toFixed(2)+"px,0)";
    if(state==="pull"||state==="armed"||state==="idle"){box.style.setProperty("--ptr-p",Math.max(0,Math.min(1,py/THR)).toFixed(3))}
  }
  function settled(){
    if(busy||pulling)return;
    setState("idle");box.style.setProperty("--ptr-p","0");place(0);
  }
  function tick(ts){
    raf=0;if(!last)last=ts;
    var dt=Math.min(.05,Math.max(0,(ts-last)/1000));last=ts;
    var n=Math.max(1,Math.ceil(dt*240)),h=dt/n;
    for(var i=0;i<n;i++){
      v+=(-K*(y-tgt)-C*v)*h;y+=v*h;
      if(FL&&y<0){y=0;v=-v*.42;if(v<30)v=0}
    }
    if(y>RUBBER+70){y=RUBBER+70;if(v>0)v=0}
    place(y);
    if(Math.abs(y-tgt)<.2&&Math.abs(v)<10){y=tgt;v=0;place(y);if(tgt===0)settled();return}
    raf=requestAnimationFrame(tick);
  }
  function springTo(t,v0,k,c,floor){
    tgt=t;K=k;C=c;FL=floor?1:0;if(v0!=null)v=v0;
    if(RM){y=t;v=0;place(y);if(t===0)settled();return}
    if(!raf){last=0;raf=requestAnimationFrame(tick)}
  }
  function stopSpring(){if(raf){cancelAnimationFrame(raf);raf=0}}
  function rubber(raw){return raw<=0?0:RUBBER*(1-1/(raw*SLOPE/RUBBER+1))}
  function unrubber(py){py=Math.min(py,RUBBER*.97);return py<=0?0:py*RUBBER/(SLOPE*(RUBBER-py))}
  function home(){return busy?LOCK:0} /* where a released, un-armed pull springs back to: the open banner while a refresh runs, else closed */
  function atTop(){return (W.scrollY||root.scrollTop||0)<=1}
  /* ----- refresh sequence */
  function wait(ms){return new Promise(function(res){setTimeout(res,ms)})}
  function gate(){ /* never close or restyle the banner under a finger that has grabbed it again */
    return new Promise(function(res){(function chk(){if(!pulling&&!wOn)res();else setTimeout(chk,50)})()});
  }
  function trigger(v0){
    /* A new pull always starts a fresh cycle (sess): it shares a refresh already in flight, and supersedes the previous cycle's close,
       so rapid repeated pulls never lock out and never leave a stale "done" behind. womp-down belongs to the cycle that finishes. */
    var my=++sess;wake();
    busy=1;pulling=0;armed=0;off=0;
    setState("busy");say("Refreshing live stream");box.style.setProperty("--ptr-p","1");
    springTo(LOCK,Math.min(Math.max(v0||0,0),500)+360,190,14,0);
    keepAlive(1);session();
    var t0=Date.now();
    if(!rp){
      var p;try{p=refresh()}catch(e){p=null}
      var mine=rp=Promise.race([Promise.resolve(p).catch(function(){}),wait(MAX_BUSY)]).then(function(){if(rp===mine)rp=null});
    }
    return rp.then(function(){
      return wait(RM?0:Math.max(0,MIN_BUSY-(Date.now()-t0)));
    }).then(gate).then(function(){
      if(my!==sess)return;
      setState("done");say("Live stream updated");play("dn",false);return wait(RM?250:DONE_MS).then(gate).then(function(){
        if(my!==sess)return;
        busy=0;keepAlive(0);springTo(0,-260,210,15,1);
        idleSoon();
        if(RM)settled();
      });
    });
  }
  W.bnPullRefreshTrigger=function(){
    wake();if(busy)return Promise.resolve();
    if(!atTop()){try{return refresh()}catch(e){return Promise.resolve()}}
    stopSpring();setState("armed");return trigger(0);
  };
  /* ----- touch */
  var sY=0,sX=0,sOK=0,lastY=0,lastT=0,raw0=0,wd=0;
  /* If the browser stops delivering the touch sequence (a long main-thread stall makes Chrome/Safari drop the rest of it, no touchend),
     treat 1.2s of silence as a release, so the banner never stays stuck half-pulled and the next pull starts clean. */
  function watch(){clearTimeout(wd);wd=setTimeout(function(){if(pulling&&sOK)onEnd()},1200)}
  function skip(t){return !!(t&&t.closest&&t.closest("input,textarea,select,[contenteditable=true],.w2-menu,.tl-sheet,.tl-jump,.tl-chips"))||d.body.classList.contains("w2-lock")}
  function pt(e,k){var t=(e.touches&&e.touches[0])||(e.changedTouches&&e.changedTouches[0]);return t?t[k]:e[k]}
  function onStart(e){
    wake();sOK=0;
    if(e.touches&&e.touches.length!==1)return;
    if(!atTop()||skip(e.target))return;
    stopSpring();nat=0;resetSteps();AU.lastRise=0;
    sY=pt(e,"clientY");sX=pt(e,"clientX");lastY=y;lastT=Date.now();sOK=1;pulling=0;
    /* grabbed again while the banner is open or still closing: keep pulling from where it is */
    if(busy){off=y;raw0=0}else{off=0;raw0=unrubber(y)}
  }
  function onMove(e){
    if(!sOK)return;
    if(e.touches&&e.touches.length!==1){cancelPull();return}
    var dy=pt(e,"clientY")-sY,dx=pt(e,"clientX")-sX;
    if(!pulling){
      if(!atTop()){sOK=0;return}
      if(dy<8||Math.abs(dx)>Math.abs(dy)){if(Math.abs(dx)>14&&Math.abs(dx)>Math.abs(dy))sOK=0;return}
      pulling=1;armed=0;if(!busy)setState("pull");session();
    }
    if(e.cancelable)try{e.preventDefault()}catch(err){}
    var ny=off+rubber(raw0+dy-8),now=Date.now(),dt=Math.max(8,now-lastT);
    fingerV=(ny-lastY)/dt*1000;lastY=ny;lastT=now;
    y=ny;v=0;steps(ny-off);watch();
    var a=ny-off>=THR;
    if(a!==!!armed){armed=a?1:0;if(!busy)setState(a?"armed":"pull");if(a)try{if(navigator.vibrate)navigator.vibrate(10)}catch(err){}}
    place(y);
  }
  function onEnd(){
    clearTimeout(wd);wake();
    if(!sOK&&!pulling)return;
    var was=pulling;sOK=0;
    if(!was)return;
    pulling=0;
    if(armed){resetSteps();trigger(fingerV)}
    else{armed=0;resetSteps();fadeVoices(true);springTo(home(),Math.min(0,fingerV*.5),210,17,!busy);if(!busy)idleSoon()}
  }
  function cancelPull(){sOK=0;if(pulling){pulling=0;armed=0;resetSteps();fadeVoices(true);springTo(home(),0,210,17,!busy)}}
  d.addEventListener("touchstart",onStart,{passive:true,capture:true});
  d.addEventListener("touchmove",onMove,{passive:false,capture:true});
  d.addEventListener("touchend",onEnd,{passive:true,capture:true});
  d.addEventListener("touchcancel",onEnd,{passive:true,capture:true});
  /* ----- trackpad (small wheel steps at the top of the page; a mouse-wheel notch never starts a pull) */
  var wy=0,wT=0,wOn=0,away=0;
  W.addEventListener("scroll",function(){
    var s=W.scrollY||root.scrollTop||0;
    if(s>1)away=Date.now();
    if(busy||pulling||wOn||raf)return;
    if(s<-.5){ /* native rubber-band (iOS momentum): paint the revealed strip with the same gradient so nothing black shows */
      nat=1;if(state==="idle"){state="pull";box.setAttribute("data-state","pull");kEl.textContent="PULL TO REFRESH"}
      box.style.setProperty("--ptr-p","0.6");box.style.transform="translate3d(0,"+(-s+OVER+SAFE-HB).toFixed(2)+"px,0)";
    }else if(nat){nat=0;state="idle";box.setAttribute("data-state","idle");box.style.transform=""}
  },{passive:true});
  function wheelEnd(){wT=0;if(!wOn)return;wOn=0;pulling=0;if(armed){resetSteps();trigger(0)}else{armed=0;resetSteps();fadeVoices(true);springTo(home(),0,210,17,!busy)}}
  W.addEventListener("wheel",function(e){
    if(e.ctrlKey||e.deltaMode!==0||skip(e.target))return;
    if(!wOn){
      if(e.deltaY>=0||e.deltaY<=-60||!atTop()||Date.now()-away<450||Math.abs(e.deltaX)>Math.abs(e.deltaY))return;
      stopSpring();nat=0;wOn=1;pulling=1;armed=0;resetSteps();AU.lastRise=0;session();
      if(busy){off=y;wy=0}else{off=0;wy=unrubber(y);setState("pull")}
    }
    wy=Math.max(0,wy-e.deltaY*.9);
    if(e.cancelable)try{e.preventDefault()}catch(err){}
    if(wy<=0){wOn=0;pulling=0;armed=0;clearTimeout(wT);y=off;resetSteps();fadeVoices(true);place(y);if(!busy)settled();return}
    y=off+rubber(wy);v=0;steps(y-off);
    var a=y-off>=THR;
    if(a!==!!armed){armed=a?1:0;if(!busy)setState(a?"armed":"pull")}
    place(y);
    clearTimeout(wT);wT=setTimeout(wheelEnd,160);
  },{passive:false});
  /* REFRESH button (no pull): silent while it runs, womp-down when it finishes (no 1-2-3 rise without a pull).
     The old click listener was registered on the button AFTER the page's refresh handler; the microtask checkpoint between listeners let
     the MutationObserver see ".busy" while bWait was still 0, so womp-down never played. A capture-phase document listener arms it first. */
  if(bRef){
    var bWait=0,bSaw=0,bT=0;
    d.addEventListener("click",function(e){
      var t=e.target;if(!t||!t.closest||!t.closest("#tl_ref"))return;
      wake();if(busy||(W.BNRefresh&&BNRefresh.isBusy(bRef)))return;
      bWait=1;bSaw=0;clearTimeout(bT);bT=setTimeout(function(){bWait=0},20000);
    },true);
    if(W.MutationObserver)new MutationObserver(function(){
      if(!bWait)return;var on=bRef.classList.contains("busy");
      if(on)bSaw=1;else if(bSaw){bWait=0;bSaw=0;clearTimeout(bT);if(!busy)play("dn",false)}
    }).observe(bRef,{attributes:true,attributeFilter:["class"]});
  }
})();
/* Matt t257u: Sound / Muted pill. Uses the pull-to-refresh audio engine when it is present so /wire shares one AudioContext;
   if PTR is disabled, a slim copy of the same 1-2-3 Deep Tactile Radar stems still powers the pill and live-arrival chime. */
(function(){
  function keysMuted(){
    try{
      if(W.BN_PTR_MUTE)return true;
      var a=W.localStorage&&localStorage.getItem("bn_wire_sound");if(a==="0"||a==="off")return true;
      if(W.localStorage&&localStorage.getItem("bn_wire_mute")==="1")return true;
    }catch(e){}
    return false;
  }
  if(!W.BNWireSound){
    var STEMS={w1:"ptr-womp-1",w2:"ptr-womp-2",w3:"ptr-womp-3",dn:"ptr-womp-down"};
    var SYN={w1:[125,185,.20,.73],w2:[160,235,.20,.79],w3:[205,305,.21,.86],dn:[275,135,.34,.85]};
    var AU={ac:null,buf:{},src:{},voices:[],q:[],idle:0,plays:0,chimeAt:0};
    function muted(){return keysMuted()}
    function synth(c,k){
      var p=SYN[k],sr=c.sampleRate||44100,n=Math.round(p[2]*sr),b=c.createBuffer(1,n,sr),o=b.getChannelData(0);
      var dn=k==="dn",tau=dn?.075:.032,pk=dn?.09:.045,dec=dn?.123:.08,ph=0,m=0,i,t,f,a,s;
      for(i=0;i<n;i++){t=i/sr;f=p[1]+(p[0]-p[1])*Math.exp(-t/tau);ph+=6.283185307*f/sr;
        a=(1-Math.exp(-t/.008))*(t<pk?1:Math.exp(-(t-pk)/dec))*Math.min(1,(p[2]-t)/.025);
        s=a*(Math.sin(ph)+.3*Math.sin(2*ph)+.1*Math.sin(3*ph));o[i]=s;if(s>m)m=s;else if(-s>m)m=-s}
      if(m>0){var g=p[3]/m;for(i=0;i<n;i++)o[i]*=g}return b;
    }
    function synthAll(c){Object.keys(STEMS).forEach(function(k){if(!AU.buf[k]){try{AU.buf[k]=synth(c,k);AU.src[k]="synth"}catch(e){}}})}
    function ctx(){try{if(AU.ac&&AU.ac.state!=="closed")return AU.ac;var AC=W.AudioContext||W.webkitAudioContext;if(!AC)return null;
      var c=AU.ac=new AC();AU.buf={};AU.src={};AU.voices=[];synthAll(c);return c}catch(e){return null}}
    function kick(c){try{var z=c.createBuffer(1,1,22050),s=c.createBufferSource();s.buffer=z;s.connect(c.destination);s.start(0)}catch(e){}}
    function resume(c){try{var p=c.resume();if(p&&p.then)p.catch(function(){})}catch(e){}}
    function wake(){if(muted())return null;var c=ctx();if(!c)return null;if(c.state!=="running"){AU.idle=0;resume(c);kick(c)}return c}
    ["touchstart","touchend","pointerdown","pointerup","mousedown","click","keydown"].forEach(function(ev){d.addEventListener(ev,function(){try{wake()}catch(e){}},{passive:true,capture:true})});
    function start(k,c,when){try{var b=AU.buf[k];if(!b){synthAll(c);b=AU.buf[k]}var s=c.createBufferSource(),g=c.createGain();s.buffer=b;s.connect(g);g.connect(c.destination);
      var v={s:s,g:g,k:k};AU.voices.push(v);s.onended=function(){var i=AU.voices.indexOf(v);if(i>=0)AU.voices.splice(i,1)};s.start(when);AU.plays++;return true}catch(e){return false}}
    function play(k){if(muted())return false;var c=wake()||ctx();if(!c)return false;if(c.state!=="running"){AU.q.push({k:k,t0:Date.now()});return false}return start(k,c,c.currentTime)}
    function stopAll(){AU.q=[];AU.voices.slice().forEach(function(v){try{v.g.gain.value=0;v.s.stop(0)}catch(e){}});AU.voices=[];
      try{if(AU.ac&&AU.ac.state==="running")AU.ac.suspend();AU.idle=1}catch(e){}if(typeof critStopTone==="function")critStopTone()}
    function setMuted(on){try{if(on){localStorage.setItem("bn_wire_sound","0");localStorage.setItem("bn_wire_mute","1")}
      else{localStorage.setItem("bn_wire_sound","1");localStorage.setItem("bn_wire_mute","0")}}catch(e){}
      if(on)stopAll();else{AU.idle=0;wake()}}
    function arriveChime(){if(muted())return false;var now=Date.now();if(now-AU.chimeAt<800)return false;AU.chimeAt=now;wake();
      var c=AU.ac;if(c&&c.state==="running"){["w1","w2","w3"].forEach(function(k,i){start(k,c,c.currentTime+i*0.14)});return true}
      ["w1","w2","w3"].forEach(function(k,i){setTimeout(function(){play(k)},i*140)});return true}
    W.BNWireSound={muted:muted,setMuted:setMuted,wake:wake,play:play,stopAll:stopAll,arriveChime:arriveChime};
  }
  function paintSound(){
    var eng=W.BNWireSound,on=eng?!eng.muted():true,b=$("tl_soundb");if(!b)return;
    b.setAttribute("aria-pressed",String(on));
    b.setAttribute("aria-label",on?"Sound is on. Tap to mute":"Sound is muted. Tap to turn it on");
    var lab=b.querySelector(".tl-snd-lab");if(lab)lab.textContent=on?"Sound":"Muted";
  }
  function setSound(on){if(W.BNWireSound)W.BNWireSound.setMuted(!on);paintSound()}
  if(W.BNWireSound&&!W.BNWireSound._painted){
    var _set=W.BNWireSound.setMuted;
    W.BNWireSound.setMuted=function(on){_set(on);paintSound()};
    W.BNWireSound._painted=1;
  }
  var btn=$("tl_soundb");
  if(btn)btn.addEventListener("click",function(){if(W.BNWireSound&&W.BNWireSound.wake)W.BNWireSound.wake();setSound(W.BNWireSound?W.BNWireSound.muted():false)});
  paintSound();
  W.addEventListener("storage",function(e){if(!e||(e.key!=="bn_wire_sound"&&e.key!=="bn_wire_mute"&&e.key!=null))return;paintSound()});
  W.BN_TL_SOUND=function(){return W.BNWireSound?{muted:W.BNWireSound.muted(),el:$("tl_soundb")&&$("tl_soundb").getAttribute("aria-pressed")}:null};
})();
/* keep the controls under the site bar (the bar stays put on this page) */
function syncBar(){d.documentElement.style.setProperty("--tl-bar",barH()+"px");d.documentElement.style.setProperty("--tl-ctl",ctl.offsetHeight+"px")}
/* The site bar is 56px + its own height of env(safe-area-inset-top) and that inset changes without a window resize (Safari bars collapsing, rotation,
   standalone status bar). --tl-bar is a measured px, so it went stale and parked the toolbar and the first row up to ~59px below the bar (Matt t197u, t220u).
   Re-measure whenever the bar's box changes size, and on the visual viewport / pageshow / orientation events. */
if(W.ResizeObserver)try{new ResizeObserver(function(){syncBar()}).observe(bar,{box:"border-box"})}catch(e){}
if(W.visualViewport)try{W.visualViewport.addEventListener("resize",syncBar)}catch(e){}
W.addEventListener("pageshow",syncBar);W.addEventListener("orientationchange",function(){setTimeout(syncBar,250)});
/* ---------- feed freshness notice (clears on its own when scans resume) */
function feedHealth(){var el=$("tl_stale");if(!el)return;
  fetch("/api/signal/feed-health",{cache:"no-store"}).then(function(r){return r.json()}).then(function(H){
    if(H&&H.stale&&H.notice){el.hidden=false;el.textContent=H.notice;el.classList.toggle("is-severe",!!H.severe)}
    else{el.hidden=true;el.textContent="";el.classList.remove("is-severe")}
  }).catch(function(){})}
setInterval(feedHealth,30000);
/* ---------- boot */
function boot(){syncBar();lastW=list.clientWidth;cw=lastW;measureTop();feedHealth();
  fetch("/api/wire_tl/meta?_="+Date.now(),{credentials:"same-origin",cache:"no-store",headers:{"Cache-Control":"no-store","Pragma":"no-cache"}}).then(function(r){return r.json()}).then(function(m){meta=m;total=m.total||0;buildJump();status()}).catch(function(){buildJump()});
  var hs=(location.hash||"").match(/^#d=(\d{4}-\d{2}-\d{2})$/);
  var B=W.BN_TL_BOOT;W.BN_TL_BOOT=null;
  if(hs){dropSsr();dropBoot();jumpTo(endOfDayET(hs[1]))}else if(active()){dropSsr();dropBoot();loadOlder();status()}else if(!(B&&adoptBoot(B))){dropSsr();loadOlder()}
  loadPool();
  startPipe();hbPoll();
  startPoll();
  frame();
  setTimeout(function(){if(CRIT._page||items.length)critArm();else{CRIT._page=1;if(CRIT._pool)critArm()}},2500);
  critDemo();
}
/* Preview trigger (Matt t472u/t473u/t483u): /wire?alertdemo=<story id> runs the critical alert screen on that real story without
   a real alert. Optional &r=9 shows another rank badge. It calls showCrit directly, so it never touches the seen-ID store
   (critRemember) and cannot change which real alerts flash. */
function critDemo(){
  var q;try{q=new URLSearchParams(W.location.search)}catch(e){return}
  var id=q.get("alertdemo");if(!id||!/^[0-9a-zA-Z_-]{4,60}$/.test(id))return;
  var rr=q.get("r");
  function run(it){if(rr!=null&&rr!==""&&isFinite(+rr))it.r=Math.max(0,Math.min(10,Math.round(+rr)));showCrit(it,0,true)}
  setTimeout(function(){
    var mem=null,k0;for(k0=0;k0<items.length;k0++)if(items[k0].id===id){mem=items[k0];break}
    (mem?Promise.resolve({items:[mem]}):fetch("/api/wire_tl?limit=250&ranks=7,8,9,10",{credentials:"same-origin"}).then(function(r){return r.ok?r.json():null})).then(function(j){
      var a=(j&&j.items)||[],hit=null,i;
      for(i=0;i<a.length;i++)if(a[i].id===id){hit=a[i];break}
      if(hit)return hit;
      return fetch("/wire/"+encodeURIComponent(id),{credentials:"same-origin"}).then(function(r){return r.ok?r.text():""}).then(function(t){
        var m=/<h1[^>]*>([^<]+)<\/h1>/.exec(t||""),k=/Rank (\d+)\/10/.exec(t||"");
        var tmp=d.createElement("textarea");tmp.innerHTML=m?m[1]:"Critical alert";
        return{id:id,h:tmp.value,r:k?+k[1]:9,loc:""}});
    }).then(function(it){run(JSON.parse(JSON.stringify(it)))}).catch(function(){run({id:id,h:"Critical alert",r:9,loc:""})});
  },600);
}
W.BN_TL_DEBUG={dbg:DBG,rows:function(){return rows},items:function(){return items},anchor:anchorRow,rendered:rendered,jumpTo:jumpTo,arrive:arrive,add:add,rkDisp:rkDisp,critFlash:critFlash,CRIT:CRIT,critAudio:W.bnCritAudioState,sound:function(){return W.BNWireSound?{muted:W.BNWireSound.muted()}:null},state:function(){return{condensed:condensed,anim:anim,tlTop:tlTop,listH:listH,padX:padX,topEnd:topEnd,botEnd:botEnd,n:items.length}}};
/* Nov 27 2026 (Matt 11:30 PM ET: the Wire loads slowly): never wait on web fonts for the first request; heal() fixes heights once they land */
var booted=0;function boot1(){if(booted)return;booted=1;boot()}
if(d.fonts&&d.fonts.ready){d.fonts.ready.then(function(){boot1();heal()});setTimeout(boot1,600)}else boot1();
})();
