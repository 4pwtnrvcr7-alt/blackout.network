// BLACKOUT.NETWORK /crime native charts (Matt t468u, Dec 3 2026).
// Plain inline SVG + DOM, no chart library, no boxes: lines, arcs and bars sit straight on the page.
// Data comes only from <script class="cv-json"> blocks the server wrote from crime.db / the FBI rates; a module without data has no slot.
(function(){"use strict";
if(window.BNCrimeViz)return;
var NS="http://www.w3.org/2000/svg",RM=window.matchMedia&&matchMedia("(prefers-reduced-motion: reduce)").matches;
function h(tag,cls,txt){var e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e}
function s(tag,at){var e=document.createElementNS(NS,tag);for(var k in at)e.setAttribute(k,at[k]);return e}
function fmt(v,d){if(v==null||isNaN(v))return "—";if(d==null)d=v<100?1:0;return Number(v).toLocaleString("en-US",{minimumFractionDigits:d,maximumFractionDigits:d})}
function pctTxt(c){return c==null?null:(c>0?"up ":c<0?"down ":"flat")+(c===0?"":Math.abs(c)+"%")}
function dir(c){return c>0?"up":c<0?"dn":"eq"}
function sharePct(x){return x>0&&x<.005?"<1%":Math.round(x*100)+"%"}
function grey(i,n){var L=n<2?90:92-i*(52/(n-1));return "hsl(220,6%,"+L.toFixed(0)+"%)"}
var uid=0;
// ---- reveal + count-up when a block scrolls into view
var io=("IntersectionObserver" in window)?new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){io.unobserve(e.target);e.target.classList.add("in");var f=e.target.__cvIn;if(f)f.forEach(function(g){g()})}})},{rootMargin:"0px 0px -8% 0px",threshold:.08}):null;
function whenIn(el,fn){if(!io||RM){el.classList.add("in");fn&&fn();return}if(el.classList.contains("in")){fn&&fn();return}if(fn)(el.__cvIn=el.__cvIn||[]).push(fn);io.observe(el)}
function countUp(el){var to=+el.dataset.to,d=+el.dataset.dec||0;if(isNaN(to))return;if(RM){el.textContent=fmt(to,d);return}
 var t0=performance.now(),D=900;el.textContent=fmt(0,d);(function f(t){var k=Math.min(1,(t-t0)/D),e=1-Math.pow(1-k,3);el.textContent=fmt(to*e,d);if(k<1)requestAnimationFrame(f)})(t0)}
function deltas(root){[].forEach.call(root.querySelectorAll(".cv-d[data-d]"),function(e){var c=+e.dataset.d;e.textContent="";var a=h("i","cv-ar "+dir(c));e.appendChild(a);e.appendChild(document.createTextNode(Math.abs(c)+"% "+(e.dataset.t||"")))})}
// ---- monotone cubic path (no overshoot between points)
function mono(p){var n=p.length;if(n<2)return "";if(n===2)return "M"+p[0][0]+","+p[0][1]+"L"+p[1][0]+","+p[1][1];
 var dx=[],dy=[],m=[],t=[],i;for(i=0;i<n-1;i++){dx[i]=p[i+1][0]-p[i][0];dy[i]=p[i+1][1]-p[i][1];m[i]=dy[i]/dx[i]}
 t[0]=m[0];t[n-1]=m[n-2];for(i=1;i<n-1;i++)t[i]=m[i-1]*m[i]<=0?0:(m[i-1]+m[i])/2;
 for(i=0;i<n-1;i++){if(m[i]===0){t[i]=t[i+1]=0}else{var a=t[i]/m[i],b=t[i+1]/m[i],q=a*a+b*b;if(q>9){var k=3/Math.sqrt(q);t[i]=k*a*m[i];t[i+1]=k*b*m[i]}}}
 var d="M"+p[0][0]+","+p[0][1];for(i=0;i<n-1;i++){var x1=p[i][0]+dx[i]/3,y1=p[i][1]+t[i]*dx[i]/3,x2=p[i+1][0]-dx[i]/3,y2=p[i+1][1]-t[i+1]*dx[i]/3;d+="C"+x1+","+y1+","+x2+","+y2+","+p[i+1][0]+","+p[i+1][1]}return d}
function pills(host,opts,cur,on,cls){var w=h("div","cv-pills"+(cls?" "+cls:""));w.setAttribute("role","group");opts.forEach(function(o){var b=h("button","cv-pill"+(o.id===cur?" on":""),o.label);b.type="button";b.setAttribute("aria-pressed",o.id===cur?"true":"false");
 b.onclick=function(){[].forEach.call(w.children,function(x){x.classList.remove("on");x.setAttribute("aria-pressed","false")});b.classList.add("on");b.setAttribute("aria-pressed","true");on(o.id)};w.appendChild(b)});host.appendChild(w);return w}
// ======================================================================================= LINE CHART (scrub)
// cfg: {xs:[labels], series:[{id,name,vals:[..|null],style:"main|alt|dot",hollow:[bool]}], fmt(v), unitLabel, readout(i)->{label,main,sub[]}, height}
function LineChart(host,cfg){
 var wrap=h("div","cv-lc"),ro=h("div","cv-ro"),box=h("div","cv-svgw"),hint=h("p","cv-hint","Drag across the chart");
 wrap.appendChild(ro);wrap.appendChild(box);wrap.appendChild(hint);host.appendChild(wrap);
 var svg,W=0,H=0,sel=-1,pts=[],drawn=false,P={l:2,r:2,t:14,b:26};
 function X(i){var n=cfg.xs.length;return n<2?W/2:P.l+(W-P.l-P.r)*i/(n-1)}
 function draw(animate){
  W=Math.max(260,box.clientWidth||320);H=cfg.height||(W<520?270:360);box.innerHTML="";
  svg=s("svg",{viewBox:"0 0 "+W+" "+H,width:W,height:H,"class":"cv-svg",role:"img","aria-label":cfg.aria||"Trend chart","tabindex":"0"});
  var all=[];cfg.series.forEach(function(se){se.vals.forEach(function(v){if(v!=null)all.push(v)})});
  var mx=Math.max.apply(null,all.concat([1])),top=niceMax(mx),y0=H-P.b,y1=P.t;
  function Y(v){return y0-(y0-y1)*(v/top)}
  // faint guides + inline labels (no axis lines, no frame)
  [0,.5,1].forEach(function(f){var y=Y(top*f);svg.appendChild(s("line",{x1:P.l,x2:W-P.r,y1:y,y2:y,"class":"cv-g"+(f===0?" z":"")}));
   var t=s("text",{x:P.l,y:y-6,"class":"cv-gl"});t.textContent=(cfg.fmtAxis||function(v){return fmt(v,top>=20?0:1)})(top*f);svg.appendChild(t)});
  // x labels
  var n=cfg.xs.length,kt=Math.min(n,W<520?4:8),tk={};for(var q=0;q<kt;q++)tk[Math.round(q*(n-1)/Math.max(1,kt-1))]=1;
  cfg.xs.forEach(function(x,i){if(!tk[i])return;
   var t=s("text",{x:X(i),y:H-6,"class":"cv-xl","text-anchor":i===0?"start":i===n-1?"end":"middle"});t.textContent=cfg.xlab?cfg.xlab(x,i):x;svg.appendChild(t)});
  var defs=s("defs",{}),gid="cvg"+(++uid),g=s("linearGradient",{id:gid,x1:0,y1:0,x2:0,y2:1});
  g.appendChild(s("stop",{offset:"0%","stop-color":"#fff","stop-opacity":".20"}));g.appendChild(s("stop",{offset:"100%","stop-color":"#fff","stop-opacity":"0"}));defs.appendChild(g);svg.appendChild(defs);
  pts=[];
  cfg.series.slice().reverse().forEach(function(se){
   var pp=[];se.vals.forEach(function(v,i){if(v!=null)pp.push([X(i),Y(v),i])});if(pp.length<1)return;
   pts.push({se:se,pp:pp});
   var d=mono(pp.map(function(q){return [q[0],q[1]]}));
   if(se.style==="main"&&pp.length>1){var ar=s("path",{d:d+"L"+pp[pp.length-1][0]+","+y0+"L"+pp[0][0]+","+y0+"Z",fill:"url(#"+gid+")","class":"cv-area"});svg.appendChild(ar)}
   var ln=s("path",{d:d,"class":"cv-ln "+se.style,fill:"none"});svg.appendChild(ln);
   if(animate&&!RM&&se.style==="main"){var L=ln.getTotalLength?ln.getTotalLength():600;ln.style.strokeDasharray=L;ln.style.strokeDashoffset=L;ln.getBoundingClientRect();ln.style.transition="stroke-dashoffset 1.1s cubic-bezier(.2,.7,.2,1)";requestAnimationFrame(function(){ln.style.strokeDashoffset=0});setTimeout(function(){ln.style.strokeDasharray="";ln.style.transition=""},1300)}
   if(se.style==="main"){pp.forEach(function(q){var ho=se.hollow&&se.hollow[q[2]];svg.appendChild(s("circle",{cx:q[0],cy:q[1],r:ho?4.5:3.2,"class":"cv-pt"+(ho?" hollow":"")}))})}
  });
  var guide=s("line",{y1:P.t,y2:y0,"class":"cv-guide"}),dots=s("g",{"class":"cv-dots"});svg.appendChild(guide);svg.appendChild(dots);
  svg.__g=guide;svg.__d=dots;box.appendChild(svg);
  var cap=cfg.cap;if(cap){var c=h("p","cv-fine",cap);box.appendChild(c)}
  function pick(cx){var r=svg.getBoundingClientRect(),x=(cx-r.left)*(W/r.width),best=0,bd=1e9;for(var i=0;i<n;i++){var d=Math.abs(X(i)-x);if(d<bd){bd=d;best=i}}return best}
  var down=false;
  svg.addEventListener("pointerdown",function(e){down=true;try{svg.setPointerCapture(e.pointerId)}catch(_){ }set(pick(e.clientX),true)});
  svg.addEventListener("pointermove",function(e){if(down||e.pointerType==="mouse")set(pick(e.clientX),true)});
  svg.addEventListener("pointerup",function(){down=false});svg.addEventListener("pointercancel",function(){down=false});
  svg.addEventListener("keydown",function(e){if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();set(Math.max(0,Math.min(n-1,(sel<0?n-1:sel)+(e.key==="ArrowLeft"?-1:1))),true)}});
  function set(i,user,force){if(i===sel&&!user&&!force)return;sel=i;if(user)hint.style.opacity=0;
   var x=X(i);guide.setAttribute("x1",x);guide.setAttribute("x2",x);dots.innerHTML="";
   pts.forEach(function(o){var q=o.pp.filter(function(a){return a[2]===i})[0];if(q)dots.appendChild(s("circle",{cx:q[0],cy:q[1],r:o.se.style==="main"?6:4.5,"class":"cv-dot "+o.se.style}))});
   var r=cfg.readout(i);ro.innerHTML="";var a=h("div","cv-ro-a");a.appendChild(h("small","",r.label));a.appendChild(h("b","",r.main));if(r.delta!=null){var dd=h("em","cv-d "+(r.delta>0?"up":r.delta<0?"dn":"eq"));dd.appendChild(h("i","cv-ar "+dir(r.delta)));dd.appendChild(document.createTextNode(Math.abs(r.delta)+"% "+(r.dnote||"")));a.appendChild(dd)}ro.appendChild(a);
   var sub=h("div","cv-ro-b");(r.sub||[]).forEach(function(x){var li=h("span","cv-ro-s");var k=h("i","cv-sw "+x.style);if(x.style)li.appendChild(k);li.appendChild(h("span","",x.name+" "));li.appendChild(h("b","",x.val));sub.appendChild(li)});ro.appendChild(sub);
   if(r.note){ro.appendChild(h("p","cv-fine cv-ro-n",r.note))}}
  if(sel<0||sel>=n)sel=n-1;set(sel,false,true);
 }
 function niceMax(m){var e=Math.pow(10,Math.floor(Math.log10(m))),f=m/e,nf=f<=1?1:f<=2?2:f<=2.5?2.5:f<=5?5:10;return nf*e*(m/(nf*e)>0.92?1.25:1)}
 var rt;window.addEventListener("resize",function(){clearTimeout(rt);rt=setTimeout(function(){if(host.isConnected&&Math.abs((box.clientWidth||0)-W)>2)draw(false)},120)});
 return {draw:draw,set:function(c,keep){cfg=c;if(!keep)sel=-1;draw(false)},first:function(){draw(true)}}
}
// ======================================================================================= TREND (place / state / US, metric toggle, start-year slider)
function Trend(host,D,single){
 var lines=D.lines,main=lines[0],y0=main.pts[0][0],y1=main.pts[main.pts.length-1][0],years=[],metric="v",from=0,show={},ch;for(var yy=y0;yy<=y1;yy++)years.push(yy);
 lines.slice(1).forEach(function(l){show[l.id]=true});
 var top=h("div","cv-ctl");host.appendChild(top);
 var lede=h("p","cv-lede");host.appendChild(lede);
 var cbox=h("div");host.appendChild(cbox);
 if(!single)pills(top,[{id:"v",label:"Violent"},{id:"p",label:"Property"}],"v",function(m){metric=m;update(true)});
 if(lines.length>1){var cw=h("div","cv-pills cv-cmpp");cw.setAttribute("role","group");lines.slice(1).forEach(function(l){var b=h("button","cv-pill sm on",l.name);b.type="button";b.setAttribute("aria-pressed","true");b.onclick=function(){show[l.id]=!show[l.id];b.classList.toggle("on",show[l.id]);b.setAttribute("aria-pressed",show[l.id]?"true":"false");update(true)};cw.appendChild(b)});top.appendChild(cw)}
 var rg=null,rl=null;
 if(years.length>2){var rw=h("div","cv-range");rl=h("label","");rl.htmlFor="cv-r"+(++uid);rg=h("input","");rg.type="range";rg.id=rl.htmlFor;rg.min=0;rg.max=years.length-2;rg.step=1;rg.value=0;rg.setAttribute("aria-label","Start year");
  rw.appendChild(rl);rw.appendChild(rg);host.appendChild(rw);rg.oninput=function(){from=+rg.value;rg.style.setProperty("--p",(rg.max>0?from/rg.max*100:0)+"%");update(true)};rg.style.setProperty("--p","0%")}
 function cfgFor(){
  var ys=years.slice(from),idx={};ys.forEach(function(y,i){idx[y]=i});
  var sers=lines.filter(function(l,i){return i===0||show[l.id]}).map(function(l,i){var vals=ys.map(function(){return null}),hol=[];
   l.pts.forEach(function(p){if(idx[p[0]]!=null){vals[idx[p[0]]]=metric==="v"?p[1]:p[2];hol[idx[p[0]]]=p[3]!=null&&p[3]<.6}});
   return {id:l.id,name:l.name,vals:vals,hollow:hol,style:l.id==="place"?"main":l.id==="us"?"dot":"alt"}});
  var anyHol=sers[0].hollow.some(Boolean);
  return {xs:ys,series:sers,aria:(single?"Homicides":(metric==="v"?"Violent":"Property")+" crime")+" per 100,000, "+ys[0]+" to "+ys[ys.length-1],
   cap:anyHol?"Hollow dot: agencies covering under 60% of residents reported that year, so it is a partial figure.":null,
   readout:function(i){var m=sers[0],v=m.vals[i],pv=i>0?m.vals[i-1]:null,prow=main.pts.filter(function(p){return p[0]===ys[i]})[0];
    var d=(v!=null&&pv)?Math.round((v-pv)/pv*100):null;if(prow&&prow[3]!=null&&prow[3]<.6)d=null;
    var pr=i>0?main.pts.filter(function(p){return p[0]===ys[i-1]})[0]:null;if(pr&&pr[3]!=null&&pr[3]<.6)d=null;
    return {label:ys[i]+" · "+(single?"homicides":(metric==="v"?"violent":"property"))+" per 100,000",main:fmt(v),delta:d,dnote:d==null?"":"vs "+ys[i-1],
     sub:sers.slice(1).map(function(x){return {name:x.name,val:fmt(x.vals[i]),style:x.style}}).filter(function(x){return x.val!=="—"}),
     note:(prow&&prow[3]!=null&&prow[3]<.6)?"Partial year: reporting agencies covered "+Math.round(prow[3]*100)+"% of residents.":""}}}
 }
 function ledeTxt(){var a=main.pts.filter(function(p){return p[0]>=years[from]})[0],b=main.pts[main.pts.length-1],k=metric==="v"?1:2;
  if(!a||!b||a===b||!a[k])return "";if(!((a[3]==null||a[3]>=.6)&&(b[3]==null||b[3]>=.6)))return "Coverage changed between "+a[0]+" and "+b[0]+", so the two ends are not directly comparable.";
  var c=Math.round((b[k]-a[k])/a[k]*100);return (single?"The homicide rate in ":(metric==="v"?"Violent":"Property")+" crime in ")+main.name+" is "+(c===0?"flat":(c>0?"up ":"down ")+Math.abs(c)+"%")+" from "+a[0]+" to "+b[0]+"."}
 function update(keep){lede.textContent=ledeTxt();if(rl)rl.textContent="Showing from "+years[from];if(!ch){ch=LineChart(cbox,cfgFor());whenIn(host,function(){ch.first()});return}ch.set(cfgFor(),keep)}
 lede.textContent=ledeTxt();if(rl)rl.textContent="Showing from "+years[0];
 ch=LineChart(cbox,cfgFor());whenIn(host,function(){ch.first()});
}
// ======================================================================================= BARS (animated, tap a row)
function Bars(host,D,opt){
 opt=opt||{};var metrics=opt.metrics||[{id:"v",label:"Violent"},{id:"p",label:"Property"}],cur=metrics[0].id,note=h("p","cv-lede"),list=h("div","cv-bars"),vis=false;
 if(metrics.length>1)pills(host,metrics,cur,function(m){cur=m;paint(true)},"cv-ctl");
 host.appendChild(list);host.appendChild(note);
 function rows(){return D.rows.map(function(r){return {name:r.name,v:r[cur]!=null?r[cur]:r.v,hi:r.hi,year:r.year}}).filter(function(r){return r.v!=null})}
 function msg(sel){var R=rows(),us=R.filter(function(r){return r.name==="United States"||r.name==="World median"})[0],me=sel||R[0];
  if(!us||!me||me===us)return opt.base?opt.base(cur):"";var c=Math.round((me.v-us.v)/us.v*100);
  return me.name+" is "+(c===0?"level with":Math.abs(c)+"% "+(c>0?"above":"below"))+" "+(us.name==="United States"?"the US rate":"the world median")+" ("+fmt(me.v)+" against "+fmt(us.v)+")."}
 function paint(animate){var R=rows(),mx=Math.max.apply(null,R.map(function(r){return r.v}).concat([1]));list.innerHTML="";
  R.forEach(function(r,i){var li=h("button","cv-bar"+(r.hi?" hi":""));li.type="button";var top=h("span","cv-bar-t");top.appendChild(h("span","cv-bar-n",r.name));top.appendChild(h("b","cv-bar-v",fmt(r.v)));li.appendChild(top);
   var tr=h("span","cv-bar-tr"),f=h("i","cv-bar-f");tr.appendChild(f);li.appendChild(tr);list.appendChild(li);
   var w=Math.max(1.5,r.v/mx*100);if(RM||(!animate&&vis)){f.style.width=w+"%"}else if(animate){f.style.width="0%";setTimeout(function(){f.style.width=w+"%"},60+i*90)}else{f.style.width="0%"}
   li.onclick=function(){[].forEach.call(list.children,function(x){x.classList.remove("sel")});li.classList.add("sel");note.textContent=msg(r);note.classList.remove("pop");void note.offsetWidth;note.classList.add("pop")}});
  note.textContent=msg()}
 if(RM){vis=true;paint(false)}else{paint(false);whenIn(host,function(){vis=true;paint(true)})}
}
// ======================================================================================= DONUT (tap a slice)
function Donut(host,D,opt){
 var items=D.items,flt="all",selId=null,wrap=h("div","cv-dn"),left=h("div","cv-dn-l"),right=h("div","cv-dn-r"),svgHost=h("div","cv-dn-s"),legend=h("div","cv-leg"),pop=h("div","cv-pop");
 var groups=opt.groups;
 if(groups){var ctl=h("div","cv-ctl");host.appendChild(ctl);pills(ctl,groups,"all",function(g){flt=g;selId=null;paint(true)})}
 left.appendChild(svgHost);right.appendChild(pop);right.appendChild(legend);wrap.appendChild(left);wrap.appendChild(right);host.appendChild(wrap);
 var R=104,SW=34,C=150,paintedOnce=false;
 function vis(){return items.filter(function(i){return flt==="all"||i.grp===flt})}
 function paint(animate){
  var V=vis(),tot=V.reduce(function(a,i){return a+(i[opt.size]||0)},0);svgHost.innerHTML="";legend.innerHTML="";
  var svg=s("svg",{viewBox:"0 0 300 300","class":"cv-dsvg",role:"group","aria-label":opt.aria}),ctr=s("g",{"class":"cv-ctr"}),gs=s("g",{});svg.appendChild(gs);svg.appendChild(ctr);
  var ct1=s("text",{x:C,y:C-6,"text-anchor":"middle","class":"cv-c1"}),ct2=s("text",{x:C,y:C+22,"text-anchor":"middle","class":"cv-c2"}),ct3=s("text",{x:C,y:C+44,"text-anchor":"middle","class":"cv-c3"});ctr.appendChild(ct1);ctr.appendChild(ct2);ctr.appendChild(ct3);
  var a0=-Math.PI/2,GAP=V.length>1?0.035:0,els={};
  V.forEach(function(it,i){var share=(it[opt.size]||0)/tot,a1=a0+share*2*Math.PI,mid=(a0+a1)/2,col=grey(i,V.length);it.__c=col;it.__share=share;it.__mid=mid;
   var aa=a0+GAP/2,bb=Math.max(aa+0.01,a1-GAP/2),big=bb-aa>Math.PI?1:0,d="M"+(C+R*Math.cos(aa))+","+(C+R*Math.sin(aa))+"A"+R+","+R+" 0 "+big+" 1 "+(C+R*Math.cos(bb))+","+(C+R*Math.sin(bb));
   var g=s("g",{"class":"cv-sl",tabindex:"0",role:"button","aria-label":it.label+", "+sharePct(share)}),hit=s("path",{d:d,"class":"cv-hit"}),p=s("path",{d:d,"class":"cv-arc",stroke:col});
   g.appendChild(p);g.appendChild(hit);gs.appendChild(g);els[it.id]=g;
   if(animate&&!RM){var L=p.getTotalLength?p.getTotalLength():300;p.style.strokeDasharray=L+" "+L;p.style.strokeDashoffset=L;p.style.transition="stroke-dashoffset .8s cubic-bezier(.2,.7,.2,1) "+(i*70)+"ms";requestAnimationFrame(function(){requestAnimationFrame(function(){p.style.strokeDashoffset=0})});setTimeout(function(){p.style.strokeDasharray="";p.style.transition=""},1100+i*70)}
   g.onclick=function(){choose(it.id,true)};g.onkeydown=function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();choose(it.id,true)}};
   var b=h("button","cv-lg");b.type="button";b.dataset.id=it.id;var sw=h("i","cv-lg-sw");sw.style.background=col;b.appendChild(sw);b.appendChild(h("span","cv-lg-n",it.label));b.appendChild(h("b","cv-lg-p",sharePct(share)));b.onclick=function(){choose(it.id,true)};legend.appendChild(b);
   a0=a1});
  svgHost.appendChild(svg);
  function choose(id,user){selId=id;V.forEach(function(it){var g=els[it.id],on=it.id===id;g.classList.toggle("sel",on);g.classList.toggle("dim",!on);
    var dx=on?Math.cos(it.__mid)*11:0,dy=on?Math.sin(it.__mid)*11:0;g.style.transform="translate("+dx+"px,"+dy+"px)"});
   [].forEach.call(legend.children,function(b){b.classList.toggle("on",b.dataset.id===id)});
   var it=V.filter(function(x){return x.id===id})[0];if(!it)return;
   ct1.textContent=sharePct(it.__share);ct2.textContent=it.label;ct2.setAttribute("class","cv-c2"+(it.label.length>12?" sm":""));ct3.textContent=opt.centerSub||"";
   pop.innerHTML="";pop.classList.remove("pop");void pop.offsetWidth;pop.classList.add("pop");pop.appendChild(h("h4","",it.label));
   var g=h("div","cv-pop-g");opt.detail(it).forEach(function(r){var c=h("div","cv-pop-c");c.appendChild(h("small","",r.k));var b=h("b","",r.v);if(r.ar)b.insertBefore(h("i","cv-ar "+r.ar),b.firstChild);if(r.cls)b.className=r.cls;c.appendChild(b);if(r.s)c.appendChild(h("span","",r.s));g.appendChild(c)});pop.appendChild(g);
   if(user&&matchMedia("(max-width: 760px)").matches){try{if(pop.getBoundingClientRect().bottom>innerHeight)pop.scrollIntoView({block:"nearest",behavior:RM?"auto":"smooth"})}catch(_){}}}
  var first=V.slice().sort(function(a,b){return (b[opt.size]||0)-(a[opt.size]||0)})[0];if(first)choose(first.id,false);
 }
 whenIn(host,function(){paint(true)});paint(false);
}
// ======================================================================================= module wiring
function offenseDetail(D){return function(it){var chg=it.chg;return [
  {k:"Reported offenses",v:fmt(it.count,0),s:"in "+D.year+", reporting agencies"},
  {k:"Rate per 100,000",v:fmt(it.rate),s:"residents covered"},
  chg==null?{k:"Change",v:"\u2014",s:"not comparable: coverage changed"}:{k:"Change vs "+(D.year-1),v:Math.abs(chg)+"%",ar:dir(chg),s:"rate per 100,000",cls:"cv-d "+dir(chg)}]}}
function Daily(host,D){
 var days=D.days,n=days.length,metric="all",lastN=n,ch;
 var top=h("div","cv-ctl");host.appendChild(top);pills(top,[{id:"all",label:"All reports"},{id:"v",label:"Violent"},{id:"p",label:"Property"}],"all",function(m){metric=m;upd(true)});
 var lede=h("p","cv-lede");host.appendChild(lede);var cb=h("div");host.appendChild(cb);
 var rw=h("div","cv-range"),rl=h("label",""),rg=h("input","");rl.htmlFor="cv-r"+(++uid);rg.id=rl.htmlFor;rg.type="range";rg.min=7;rg.max=n;rg.value=n;rg.step=1;rg.setAttribute("aria-label","Days shown");rg.style.setProperty("--p","100%");rw.appendChild(rl);rw.appendChild(rg);host.appendChild(rw);
 rg.oninput=function(){lastN=+rg.value;rg.style.setProperty("--p",((lastN-7)/(n-7)*100)+"%");upd(true)};
 function val(d){return metric==="v"?d[1]:metric==="p"?d[2]:d[1]+d[2]+(d[3]||0)}
 function dl(x){var t=new Date(x+"T12:00:00");return isNaN(t)?x:t.toLocaleDateString("en-US",{month:"short",day:"numeric"})}
 function cfgFor(){var ds=days.slice(n-lastN);return {xs:ds.map(function(d){return d[0]}),xlab:function(x){return dl(x)},aria:"Reports per day in "+D.city,
  series:[{id:"m",name:"Reports",vals:ds.map(val),style:"main"}],fmtAxis:function(v){return fmt(v,0)},
  readout:function(i){var d=ds[i],v=val(d),pv=i>0?val(ds[i-1]):null;var sub=[];if(metric==="all"){sub=[{name:"Violent",val:fmt(d[1],0),style:""},{name:"Property",val:fmt(d[2],0),style:""}]}
   return {label:new Date(d[0]+"T12:00:00").toLocaleDateString("en-US",{weekday:"short",month:"short",day:"numeric"}),main:fmt(v,0)+" reports",sub:sub}}}}
 function sum(){var ds=days.slice(n-lastN),t=ds.reduce(function(a,d){return a+val(d)},0);lede.textContent=fmt(t,0)+" "+(metric==="v"?"violent ":metric==="p"?"property ":"")+"reports in the last "+lastN+" days of data, about "+fmt(t/lastN,0)+" a day."}
 function upd(keep){sum();rl.textContent="Last "+lastN+" days";ch.set(cfgFor(),keep)}
 sum();rl.textContent="Last "+n+" days";ch=LineChart(cb,cfgFor());whenIn(host,function(){ch.first()});
}
function Rank(host,rows){var wrap=h("div","cv-bars");host.appendChild(wrap);var mx=Math.max.apply(null,rows.map(function(r){return r.v}).concat([1]));
 rows.forEach(function(r,i){var a=h("a","cv-bar link");a.href="/crime?place="+encodeURIComponent(r.name);a.dataset.q=r.name;var t=h("span","cv-bar-t");t.appendChild(h("span","cv-bar-n",r.name));t.appendChild(h("b","cv-bar-v",fmt(r.v)));a.appendChild(t);
  var tr=h("span","cv-bar-tr"),f=h("i","cv-bar-f");tr.appendChild(f);a.appendChild(tr);wrap.appendChild(a);f.style.width="0%";var w=Math.max(1.5,r.v/mx*100);
  var go=function(){setTimeout(function(){f.style.width=w+"%"},40+i*50)};if(RM)f.style.width=w+"%";else whenIn(a,go)})}
function init(root){root=root||document;
 [].forEach.call(root.querySelectorAll(".cv-json"),function(j){var host=j.parentNode;if(j.__done)return;j.__done=1;var D;try{D=JSON.parse(j.textContent)}catch(e){return}
  function slot(n){return host.querySelector('.cv-viz[data-v="'+n+'"]')}
  var el;
  if(D.trend&&(el=slot("trend")))Trend(el,D.trend);
  if(D.compare&&(el=slot("compare")))Bars(el,D.compare,{base:function(m){return ""}});
  if(D.offense&&(el=slot("offense"))){var O=D.offense;Donut(el,O,{size:"rate",aria:"Offense mix, "+O.name,groups:[{id:"all",label:"All"},{id:"v",label:"Violent"},{id:"p",label:"Property"}],centerSub:"of offenses",detail:offenseDetail(O)})}
  if(D.daily&&(el=slot("daily")))Daily(el,D.daily);
  if(D.fcats&&(el=slot("fcats"))){var F=D.fcats;Donut(el,F,{size:"count",aria:"Reports by type in "+F.city,groups:[{id:"all",label:"All"},{id:"v",label:"Violent"},{id:"p",label:"Property"}],centerSub:"of reports",detail:function(it){var c=it.prev?Math.round((it.count-it.prev)/it.prev*100):null;return [
    {k:"Reports, 30 days",v:fmt(it.count,0),s:"police open data"},{k:"Share",v:sharePct(it.__share),s:"of the shown reports"},
    c==null?{k:"Change",v:"\u2014",s:"no prior period"}:{k:"Change",v:Math.abs(c)+"%",ar:dir(c),s:"vs the 30 days before",cls:"cv-d "+dir(c)}]}})}
  if(D.country&&(el=slot("ctrend"))){var Cn=D.country;Trend(el,{lines:[{id:"place",name:Cn.name,pts:Cn.pts.map(function(p){return [p[0],p[1],p[1],null]})}]},true)}
  if(D.ccompare&&(el=slot("ccompare")))Bars(el,D.ccompare,{metrics:[{id:"v",label:"Homicides per 100k"}]});
  if(D.rank){var a=slot("rank-top"),b=slot("rank-low");if(a)Rank(a,D.rank.top);if(b)Rank(b,D.rank.low)}
 });
 [].forEach.call(root.querySelectorAll(".cv-count:not([data-cv])"),function(e){e.dataset.cv=1;e.textContent=fmt(+e.dataset.to,+e.dataset.dec||0);var blk=e.closest(".cv-nums")||e;if(!blk.__cc){blk.__cc=1;whenIn(blk,function(){[].forEach.call(blk.querySelectorAll(".cv-count"),countUp)})}});
 deltas(root);
 [].forEach.call(root.querySelectorAll(".cv-sec,.cv-head,.cv-nums"),function(e){if(!e.__rv){e.__rv=1;e.classList.add("cv-rv");whenIn(e,null)}});
}
document.addEventListener("click",function(e){var b=e.target.closest&&e.target.closest(".cv-more");if(b){var l=b.previousElementSibling;[].forEach.call(l.querySelectorAll(".cv-hid"),function(x){x.hidden=false});b.remove();return}
 var f=e.target.closest&&e.target.closest("[data-focus]");if(f){e.preventDefault();var i=document.getElementById(f.dataset.focus);if(i){i.scrollIntoView({block:"center",behavior:RM?"auto":"smooth"});setTimeout(function(){try{i.focus({preventScroll:true})}catch(_){}},RM?0:450)}}});
window.BNCrimeViz={init:init};
function boot(){init(document)}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",boot);else boot();
})();
