/* BLACKOUT.NETWORK global page-aware radial menu (preview prototype). Declarative BN_MENU_MANIFEST per page; pages may set window.BN_MENU_MANIFEST. */
(function(){
if(window.__bnRM)return;window.__bnRM=1;
var NS='http://www.w3.org/2000/svg',LS=window.localStorage,D=document;
function sv(n,a,p){var e=D.createElementNS(NS,n);for(var k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
function lget(k,d){try{var v=LS.getItem(k);return v==null?d:JSON.parse(v)}catch(e){return d}}
function lset(k,v){try{LS.setItem(k,JSON.stringify(v))}catch(e){}}
var HUB=36,IN0=40,IN1=80,OR0=83,OR1=88,TB0=92,TB1=120,WG0=124,WG1=176,RIM0=179,RIM1=184,RC=OR1+3,RE=RIM1+4;
var SPEC=['#38bdf8','#facc15','#f97316','#ef4444'];
function mix(a,b,t){var h=function(s){return[1,3,5].map(function(i){return parseInt(s.substr(i,2),16)})},x=h(a),y=h(b);return'#'+x.map(function(v,i){var c=Math.round(v+(y[i]-v)*t);return(c<16?'0':'')+c.toString(16)}).join('')}
function spec(t){t=Math.max(0,Math.min(1,t))*3;var i=Math.min(2,Math.floor(t));return mix(SPEC[i],SPEC[i+1],t-i)}
function sector(r0,r1,a0,a1){var R=Math.PI/180,p=function(r,a){return(r*Math.cos(a*R)).toFixed(2)+' '+(r*Math.sin(a*R)).toFixed(2)},big=(a1-a0)>180?1:0;
return'M'+p(r1,a0)+'A'+r1+' '+r1+' 0 '+big+' 1 '+p(r1,a1)+'L'+p(r0,a1)+'A'+r0+' '+r0+' 0 '+big+' 0 '+p(r0,a0)+'Z'}
function lum(h){var c=[1,3,5].map(function(i){return parseInt(h.substr(i,2),16)/255});return .299*c[0]+.587*c[1]+.114*c[2]}

/* ---------- data ---------- */
var TYPES=[['QUAKE','#ef4444'],['STORM','#38bdf8'],['FIRE','#f97316'],['FLOOD','#3b82f6'],['WEATHR','#60a5fa'],['CYBER','#a855f7'],['OUTAGE','#facc15'],['WAR','#dc2626'],['TERROR','#be123c'],['CRIME','#fb7185'],['POLITIC','#818cf8'],['MARKET','#22c55e'],['CRYPTO','#f59e0b'],['HEALTH','#2dd4bf'],['SPACE','#c084fc'],['UFO','#a3e635'],['AIR','#7dd3fc'],['SEA','#06b6d4'],['ENERGY','#fde047'],['UNREST','#fb923c']].map(function(t){return{id:t[0].toLowerCase(),label:t[0],color:t[1]}});
var RANKS=[];for(var i=0;i<=10;i++)RANKS.push({id:String(i),label:String(i),color:spec(i/10)});
var TIMES=['1h','6h','24h','7d','30d','All'].map(function(t,i){return{id:t,label:t.toUpperCase(),color:mix('#38bdf8','#ef4444',i/5)}});
var PAGES=[['Home','/'],['Wire','/wire'],['Heat Map','/map'],['Grid','/grid'],['Newsletter','/newsletter']].map(function(p,i){return{id:p[1],label:p[0].toUpperCase().replace('HEAT MAP','MAP').replace('NEWSLETTER','NEWS'),href:p[1],color:spec(i/4)}});
var REGIONS=['Global','N.Amer','Europe','Asia','Africa','S.Amer','Oceania','Mid-East'].map(function(t,i){return{id:t.toLowerCase(),label:t.toUpperCase(),color:spec(i/7)}});
var LAYERS=['Cables','Power','Comms','Landing','Cut-Imp','Legend'].map(function(t,i){return{id:t.toLowerCase(),label:t.toUpperCase(),color:spec(i/5)}});
var JUMP=['Critical','Breaking','Quakes','Weather','Cyber','Crime','Markets','Conflict'].map(function(t,i){return{id:t.toLowerCase(),label:t.toUpperCase(),href:'/wire?topic='+t.toLowerCase(),color:spec(i/7)}});
var M_PAGES={id:'pages',label:'PAGES',kind:'nav',items:PAGES};
var MAN={
 wire:{cap:'WIRE',slots:[['pages','PAGES','mode','pages'],['refresh','REFRESH','action'],['rank','RANK','mode','rank'],['types','TYPES','mode','types'],['zip','ZIP','drawer'],['search','SEARCH','search'],['sound','SOUND','toggle'],['lang','LANG','drawer']],
  modes:[{id:'types',label:'TYPES',kind:'multi',items:TYPES},{id:'rank',label:'RANK',kind:'min',items:RANKS},{id:'time',label:'TIME',kind:'single',items:TIMES},M_PAGES]},
 map:{cap:'MAP',slots:[['pages','PAGES','mode','pages'],['refresh','REFRESH','action'],['follow','FOLLOW','toggle'],['hideall','HIDE ALL','action'],['zip','ZIP','drawer'],['time','TIME','mode','time'],['rank','SEVER','mode','rank'],['globe','GLOBE','action']],
  modes:[{id:'types',label:'TYPES',kind:'multi',items:TYPES},{id:'rank',label:'RANK',kind:'min',items:RANKS},{id:'time',label:'TIME',kind:'single',items:TIMES},M_PAGES]},
 grid:{cap:'GRID',slots:[['pages','PAGES','mode','pages'],['cables','CABLES','toggle'],['power','POWER','toggle'],['cut','CUT','toggle'],['region','REGION','mode','region'],['legend','LEGEND','toggle'],['search','SEARCH','search'],['reset','RESET','action']],
  modes:[{id:'layers',label:'LAYERS',kind:'multi',items:LAYERS},{id:'region',label:'REGION',kind:'single',items:REGIONS},M_PAGES]},
 home:{cap:'HOME',slots:[['wire','WIRE','nav','/wire'],['map','MAP','nav','/map'],['grid','GRID','nav','/grid'],['news','NEWS','nav','/newsletter'],['lang','LANG','drawer'],['sound','SOUND','toggle'],['search','SEARCH','search'],['jump','JUMP','mode','jump']],
  modes:[{id:'pages',label:'PAGES',kind:'nav',items:PAGES},{id:'jump',label:'JUMP',kind:'nav',items:JUMP}]}
};
function pageKey(){var p=location.pathname.replace(/\/+$/,'')||'/';if(p==='/')return'home';if(/^\/(map|heatmap|heat)/.test(p))return'map';if(p.indexOf('/grid')===0)return'grid';return'wire'}
var KEY=pageKey();
var M=(window.BN_MENU_MANIFEST&&window.BN_MENU_MANIFEST[KEY])||MAN[KEY];

/* ---------- state ---------- */
var S=lget('bn_rm_state',null)||{};
S.types=S.types||{};TYPES.forEach(function(t){if(S.types[t.id]==null)S.types[t.id]=true});
S.layers=S.layers||{cables:true,power:true,comms:true,landing:false,'cut-imp':false,legend:true};
if(S.rank==null)S.rank=0;S.time=S.time||'24h';S.region=S.region||'global';S.sound=S.sound!==false;S.zip=S.zip||50;S.lang=S.lang||'en';S.follow=!!S.follow;S.globe=S.globe||0;S.tog=S.tog||{};
function save(){lset('bn_rm_state',S)}
var pos=lget('bn_rm_pos',null),savedPos=!!pos,autoPos=false,open=false,mode=null,e=0,ev=0,rot=0,spin=0,raf=0,lastT=0,lastMode={};
var VW=function(){return window.innerWidth},VH=function(){return window.innerHeight};
var base=function(){return VW()>=700?1.12:1};

/* ---------- DOM ---------- */
var root=D.createElement('div');root.id='bn-rm';root.setAttribute('role','navigation');root.setAttribute('aria-label','Radial menu');
var svg=sv('svg',{width:RE*2,height:RE*2,viewBox:-RE+' '+-RE+' '+RE*2+' '+RE*2},root);svg.style.left=-RE+'px';svg.style.top=-RE+'px';
var outer=sv('g',{},svg),ringG=sv('g',{},svg),slotG=sv('g',{},svg),hubG=sv('g',{},svg);
var tabG=sv('g',{},outer),wedgeG=sv('g',{'class':'wh'},outer),rimG=sv('g',{},outer);
// accent ring (tap to expand)
var ring=sv('g',{'class':'hit'},ringG);
for(var a=0;a<60;a++){var t=a*6,q=t<=180?t/180:(360-t)/180;sv('path',{d:sector(OR0,OR1,t-90-.2,t-90+6.2),fill:spec(q)},ring)}
sv('path',{d:sector(OR0,OR1,0,359.9),fill:'none',stroke:'rgba(255,255,255,.12)','stroke-width':1},ring);
ring.addEventListener('click',function(){if(open)setOpen(false);else{setOpen(true,lastMode[KEY]||M.modes[0].id)}});
// rim of the expanded wheel (thin accent, tap closes)
var rim=sv('g',{'class':'hit'},rimG);for(var a2=0;a2<60;a2++){var t2=a2*6,q2=t2<=180?t2/180:(360-t2)/180;sv('path',{d:sector(RIM0,RIM1,t2-90-.2,t2-90+6.2),fill:spec(q2)},rim)}
rim.addEventListener('click',function(){setOpen(false)});
// hub
var hub=sv('g',{'class':'hit'},hubG);var hubC=sv('circle',{r:HUB,'class':'hub'},hub);
var hubB=sv('text',{y:-5,'class':'hubb'},hub);hubB.textContent='b';var cap=sv('text',{y:19,'class':'cap'},hub);cap.textContent=M.cap;
var bdgG=sv('g',{transform:'translate(25,-25)'},hub);sv('circle',{r:11,'class':'bdg'},bdgG);var bdgT=sv('text',{'class':'bdgt'},bdgG);
D.body.appendChild(root);
var toast=D.createElement('div');toast.id='bn-toast';D.body.appendChild(toast);var tto;
function say(m){toast.textContent=m;toast.classList.add('show');clearTimeout(tto);tto=setTimeout(function(){toast.classList.remove('show')},1900)}

/* ---------- inner slots ---------- */
var slotEls=[];
M.slots.forEach(function(s,i){var c=-90+i*45,g=sv('g',{'class':'hit'},slotG),p=sv('path',{d:sector(IN0,IN1,c-22.5+1,c+22.5-1),'class':'seg'},g),R=(IN0+IN1)/2,tx=sv('text',{x:(R*Math.cos(c*Math.PI/180)).toFixed(1),y:(R*Math.sin(c*Math.PI/180)).toFixed(1)},g);tx.textContent=s[1];if(s[1].length>6)tx.style.fontSize='7px';
 g.addEventListener('click',function(){slot(s,i)});slotEls.push({p:p,s:s})});
function slotOn(s){var k=s[2],id=s[0];if(k==='mode')return open&&mode===s[3];if(k==='toggle'){if(id==='sound')return S.sound;if(id==='follow')return S.follow;return!!S.tog[id]}if(k==='drawer')return drawerOpen&&((id==='zip'&&dwFocus==='zip')||(id==='lang'&&dwFocus==='lang'));return false}
function refreshSlots(){slotEls.forEach(function(o){o.p.setAttribute('class','seg'+(slotOn(o.s)?' on':''))})}
function slot(s,i){var k=s[2],id=s[0];
 if(k==='mode'){if(open&&mode===s[3])setOpen(false);else setOpen(true,s[3])}
 else if(k==='nav'){say('Opening '+s[1]+'…');location.href=s[3]}
 else if(k==='toggle'){if(id==='sound')S.sound=!S.sound;else if(id==='follow')S.follow=!S.follow;else S.tog[id]=!S.tog[id];if(KEY==='grid'){var lk={cables:'cables',power:'power',cut:'cut-imp',legend:'legend'}[id];if(lk)S.layers[lk]=S.tog[id]}say(s[1]+' '+(slotOn(s)?'ON':'OFF'));sync()}
 else if(k==='action'){if(id==='refresh'){say('Refreshing…');setTimeout(function(){location.reload()},350)}
  else if(id==='hideall'){var any=TYPES.some(function(t){return S.types[t.id]});TYPES.forEach(function(t){S.types[t.id]=!any});say(any?'All types hidden':'All types shown');sync();if(open&&mode==='types')renderMode()}
  else if(id==='globe'){S.globe=(S.globe+1)%3;say('Globe style: '+['DARK','SATELLITE','NIGHT'][S.globe]);sync()}
  else if(id==='reset'){S.layers={cables:true,power:true,comms:true,landing:false,'cut-imp':false,legend:true};S.tog={};S.region='global';say('Grid reset');sync();if(open)renderMode()}}
 else if(k==='search')openSearch();
 else if(k==='drawer')toggleDrawer(id==='lang'?'lang':'zip');
 refreshSlots()}

/* ---------- outer sunburst ---------- */
function curMode(){return M.modes.filter(function(m){return m.id===mode})[0]||M.modes[0]}
function renderTabs(){tabG.textContent='';var n=M.modes.length,st=360/n;M.modes.forEach(function(m,i){var c=-90+i*st,g=sv('g',{'class':'hit tab'+(m.id===mode?' on':'')},tabG);sv('path',{d:sector(TB0,TB1,c-st/2+1.2,c+st/2-1.2),'class':'seg'},g);var R=(TB0+TB1)/2,tx=sv('text',{x:(R*Math.cos(c*Math.PI/180)).toFixed(1),y:(R*Math.sin(c*Math.PI/180)).toFixed(1)},g);tx.textContent=m.label;g.addEventListener('click',function(){mode=m.id;lastMode[KEY]=mode;rot=0;spin=.16;renderTabs();renderMode();refreshSlots();kick()})})}
var wedges=[],step=36;
function itemOn(m,it){if(m.kind==='multi')return m.id==='layers'?!!S.layers[it.id]:!!S.types[it.id];if(m.kind==='min')return+it.id>=S.rank;if(m.kind==='single')return m.id==='time'?S.time===it.id:S.region===it.id;if(m.kind==='nav')return it.href===location.pathname||(it.href==='/wire'&&KEY==='wire'&&location.pathname!=='/')||false;return false}
function renderMode(){wedgeG.textContent='';wedges=[];var m=curMode(),n=m.items.length;step=n>=10?360/n:36;
 m.items.forEach(function(it,i){var g=sv('g',{'data-i':i},wedgeG),half=step/2-1.1;sv('path',{d:sector(WG0,WG1,-half,half),fill:'#1C1F26',stroke:'rgba(255,255,255,.12)','stroke-width':1},g);var c=sv('path',{d:sector(WG0+1,WG1-1,-half+.6,half-.6),fill:it.color},g);var tx=sv('text',{x:(WG0+WG1)/2,y:0,'class':'wl'},g);tx.textContent=it.label;if(it.label.length>5)tx.style.fontSize='7px';wedges.push({g:g,c:c,tx:tx,it:it})});
 paintWedges();placeWedges()}
function paintWedges(){var m=curMode();wedges.forEach(function(w){var on=itemOn(m,w.it);w.c.setAttribute('fill-opacity',on?1:.2);w.tx.style.fill=on&&lum(w.it.color)>.55?'#0b0d11':(on?'#fff':'#9aa3b2')})}
function placeWedges(){wedges.forEach(function(w,i){var th=-90+i*step+rot;w.g.setAttribute('transform','rotate('+th.toFixed(2)+')');var n=((th%360)+360)%360,flip=(n>90&&n<270)?180:0;w.tx.setAttribute('transform','rotate('+flip+' '+((WG0+WG1)/2)+' 0)')})}
function setOpen(o,m){if(o){mode=m||M.modes[0].id;lastMode[KEY]=mode;renderTabs();renderMode();clampOpenPos()}open=o;if(!o)spin=0;kick();refreshSlots()}
function clampOpenPos(){place(true)}

/* wheel spin (pointer drag with inertia) */
var drag=null,hdrag=null;
function ang(x,y){var c=center();return Math.atan2(y-c.y,x-c.x)*180/Math.PI}
wedgeG.addEventListener('pointerdown',function(ev2){drag={id:ev2.pointerId,a:ang(ev2.clientX,ev2.clientY),sx:ev2.clientX,sy:ev2.clientY,t:performance.now(),moved:0,tgt:ev2.target.closest('[data-i]'),v:0};spin=0;try{wedgeG.setPointerCapture(ev2.pointerId)}catch(x){}wedgeG.classList.add('spin');ev2.preventDefault()});
wedgeG.addEventListener('pointermove',function(ev2){if(!drag||ev2.pointerId!==drag.id)return;var a=ang(ev2.clientX,ev2.clientY),da=a-drag.a;if(da>180)da-=360;if(da<-180)da+=360;drag.a=a;drag.moved=Math.max(drag.moved,Math.hypot(ev2.clientX-drag.sx,ev2.clientY-drag.sy));var now=performance.now(),dt=Math.max(1,now-drag.t);drag.t=now;var v=da/dt;drag.v=drag.v*.6+v*.4;rot+=da;placeWedges();ev2.preventDefault()});
function endSpin(ev2){if(!drag||(ev2&&ev2.pointerId!==drag.id))return;var d=drag;drag=null;wedgeG.classList.remove('spin');if(d.moved<9){if(d.tgt)pick(+d.tgt.getAttribute('data-i'))}else{if(performance.now()-d.t>90)d.v=0;spin=Math.max(-.9,Math.min(.9,d.v));kick()}}
wedgeG.addEventListener('pointerup',endSpin);wedgeG.addEventListener('pointercancel',endSpin);
function pick(i){var m=curMode(),it=m.items[i];if(!it)return;
 if(m.kind==='nav'){say('Opening '+it.label+'…');location.href=it.href;return}
 if(m.kind==='multi'){if(m.id==='layers')S.layers[it.id]=!S.layers[it.id];else S.types[it.id]=!S.types[it.id]}
 else if(m.kind==='min')S.rank=+it.id;else if(m.kind==='single'){if(m.id==='time')S.time=it.id;else S.region=it.id}
 sync();paintWedges();say(summary())}
function summary(){if(KEY==='grid')return'LAYERS '+Object.keys(S.layers).filter(function(k){return S.layers[k]}).length+' · '+S.region.toUpperCase();var n=TYPES.filter(function(t){return S.types[t.id]}).length;return n+' TYPES · RANK '+S.rank+'+ · '+S.time.toUpperCase()}
function badge(){var v=KEY==='grid'?Object.keys(S.layers).filter(function(k){return S.layers[k]}).length:KEY==='home'?'':TYPES.filter(function(t){return S.types[t.id]}).length;bdgG.style.display=v===''?'none':'';bdgT.textContent=v}
function sync(){save();badge();refreshSlots();try{window.BN_RADIAL_STATE=S;D.dispatchEvent(new CustomEvent('bn:radial',{detail:S}))}catch(x){}}

/* ---------- hub drag + tap ---------- */
hub.addEventListener('pointerdown',function(ev2){var c=center();hdrag={id:ev2.pointerId,ox:ev2.clientX-c.x,oy:ev2.clientY-c.y,sx:ev2.clientX,sy:ev2.clientY,moved:0};try{hub.setPointerCapture(ev2.pointerId)}catch(x){}ev2.preventDefault()});
hub.addEventListener('pointermove',function(ev2){if(!hdrag||ev2.pointerId!==hdrag.id)return;hdrag.moved=Math.max(hdrag.moved,Math.hypot(ev2.clientX-hdrag.sx,ev2.clientY-hdrag.sy));if(hdrag.moved>5){hubC.classList.add('drag');pos={x:ev2.clientX-hdrag.ox,y:ev2.clientY-hdrag.oy};place(true)}ev2.preventDefault()});
function hubEnd(ev2){if(!hdrag||ev2.pointerId!==hdrag.id)return;var d=hdrag;hdrag=null;hubC.classList.remove('drag');if(d.moved>5){lset('bn_rm_pos',pos)}else{if(open)setOpen(false);else setOpen(true,'pages')}}
hub.addEventListener('pointerup',hubEnd);hub.addEventListener('pointercancel',hubEnd);

/* ---------- placement + animation ---------- */
function curScale(){var b=base(),cap=Math.min(b,(Math.min(VW(),VH())-10)/(2*RE)),k=Math.max(0,Math.min(1,e));return b+(cap-b)*k}
function footprint(){var k=Math.max(0,Math.min(1,e));return(RC+(RE-RC)*k)*curScale()}
function center(){return{x:pos.x,y:pos.y}}
function defBottom(){var m=18;try{var n=D.querySelector('#m3_jump,.m3-jump');if(n){var r=n.getBoundingClientRect();if(r.height>0&&r.top>VH()*.4)m=Math.round(VH()-r.top)+8}}catch(x){}return m}
function place(){if(!pos){pos={x:VW()-RC*base()-14,y:VH()-RC*base()-defBottom()};if(!savedPos)autoPos=true}var f=footprint(),m=4;
 pos.x=VW()<=2*f+2*m?VW()/2:Math.max(f+m,Math.min(VW()-f-m,pos.x));pos.y=VH()<=2*f+2*m?VH()/2:Math.max(f+m,Math.min(VH()-f-m,pos.y));
 root.style.transform='translate('+pos.x.toFixed(1)+'px,'+pos.y.toFixed(1)+'px) scale('+curScale().toFixed(4)+')'}
function frame(now){var dt=Math.min(.034,(now-lastT)/1000||.016);lastT=now;var tgt=open?1:0,go=false;
 var a2=320*(tgt-e)-23*ev;ev+=a2*dt;e+=ev*dt;if(Math.abs(e-tgt)>.002||Math.abs(ev)>.01)go=true;else{e=tgt;ev=0}
 var k=Math.max(0,e);outer.style.display=(k<.01&&!open)?'none':'';outer.setAttribute('transform','scale('+Math.max(k,.001).toFixed(4)+')');outer.style.opacity=Math.min(1,k*1.6);
 if(!drag&&Math.abs(spin)>.004){rot+=spin*dt*1000;spin*=Math.pow(.012,dt);placeWedges();go=true}else if(!drag)spin=0;
 place();if(go||drag)raf=requestAnimationFrame(frame);else raf=0}
function kick(){if(!raf){lastT=performance.now();raf=requestAnimationFrame(frame)}}

/* ---------- search ---------- */
var sb=D.createElement('form');sb.id='bn-rm-search';sb.innerHTML='<input type="search" enterkeyhint="search" placeholder="Search…" aria-label="Search"><button type="submit">GO</button>';D.body.appendChild(sb);
function openSearch(){setOpen(false);sb.classList.add('show');sb.querySelector('input').focus()}
sb.addEventListener('submit',function(x){x.preventDefault();var q=sb.querySelector('input').value.trim();sb.classList.remove('show');if(q)location.href='/wire?q='+encodeURIComponent(q)});
sb.querySelector('input').addEventListener('blur',function(){setTimeout(function(){sb.classList.remove('show')},180)});

/* ---------- settings drawer (right edge) ---------- */
var dw=D.createElement('div');dw.id='bn-rm-drawer';
dw.innerHTML='<div class="di"><button class="dt" type="button" aria-label="Settings"><span>SETTINGS</span></button><div class="dp"><h4>SETTINGS</h4><div class="row"><label>Language</label><select id="bnrm-lang"><option value="en">English</option><option value="es">Español</option><option value="fr">Français</option><option value="de">Deutsch</option><option value="pt">Português</option><option value="ar">العربية</option><option value="zh">中文</option><option value="ru">Русский</option></select></div><div class="row"><label>Sound</label><button class="pill" id="bnrm-snd" type="button"></button></div><div class="row" style="display:block"><div style="display:flex;justify-content:space-between;margin-bottom:6px"><label>ZIP radius</label><span class="zv" id="bnrm-zv"></span></div><input type="range" id="bnrm-zip" min="5" max="250" step="5"></div></div></div>';
D.body.appendChild(dw);var drawerOpen=false,dwFocus='';
var selL=dw.querySelector('#bnrm-lang'),btnS=dw.querySelector('#bnrm-snd'),rz=dw.querySelector('#bnrm-zip'),zv=dw.querySelector('#bnrm-zv');
function paintDrawer(){selL.value=S.lang;btnS.textContent=S.sound?'ON':'MUTED';btnS.className='pill'+(S.sound?' on':'');rz.value=S.zip;zv.textContent=S.zip+' mi'}
function toggleDrawer(f){if(drawerOpen&&(!f||dwFocus===f||!dwFocus)){drawerOpen=false;dwFocus=''}else{drawerOpen=true;dwFocus=f||''}dw.classList.toggle('open',drawerOpen);if(drawerOpen)setOpen(false);paintDrawer();refreshSlots()}
dw.querySelector('.dt').addEventListener('click',function(){toggleDrawer('')});
selL.addEventListener('change',function(){S.lang=selL.value;sync();say('Language: '+selL.options[selL.selectedIndex].text)});
btnS.addEventListener('click',function(){S.sound=!S.sound;sync();paintDrawer();say('Sound '+(S.sound?'ON':'MUTED'))});
rz.addEventListener('input',function(){S.zip=+rz.value;zv.textContent=S.zip+' mi';sync()});
D.addEventListener('keydown',function(k){if(k.key==='Escape'){setOpen(false);if(drawerOpen)toggleDrawer('')}});
window.addEventListener('resize',function(){place();kick()});
window.addEventListener('orientationchange',function(){setTimeout(function(){place();kick()},250)});

setTimeout(function(){if(autoPos&&!lget('bn_rm_pos',null)){pos=null;place();kick()}},1200);setTimeout(function(){if(autoPos&&!lget('bn_rm_pos',null)){pos=null;place();kick()}},3500);
mode=(M.modes[0]||{}).id;paintDrawer();badge();refreshSlots();outer.style.display='none';place();
window.bnRadialMenu={open:function(m){setOpen(true,m)},close:function(){setOpen(false)},state:S,key:KEY};
})();
