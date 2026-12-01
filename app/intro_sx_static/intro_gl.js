/* Intro 3D backgrounds (preview, Matt t151u widget): one shared WebGL canvas, seven section scenes.
   No CDN. WebGL1 + OES_standard_derivatives, 2D canvas fallback, context-lost recovery.
   Pause off-screen / hidden / menu-open. Cap DPR at 2. Respects prefers-reduced-motion. */
(function(){
"use strict";
var d=document, reduce=window.matchMedia&&matchMedia("(prefers-reduced-motion: reduce)").matches;
var OFF=!!(window.BN_INTRO_GL_OFF);
var qa=window.__sxgl={frames:0,scene:0,blend:0,webgl:false,fallback:"",errors:[],lost:false,w:0,h:0,dpr:1};
function err(m){try{qa.errors.push(String(m).slice(0,180));if(qa.errors.length>12)qa.errors.shift()}catch(e){}}

var VS="attribute vec2 a;void main(){gl_Position=vec4(a,0.0,1.0);}";
var FS="\
#ifdef GL_OES_standard_derivatives\n\
#extension GL_OES_standard_derivatives:enable\n\
#endif\n\
#ifdef GL_FRAGMENT_PRECISION_HIGH\n\
precision highp float;\n\
#else\n\
precision mediump float;\n\
#endif\n\
uniform vec2 uR;uniform float uT,uA,uB,uM,uRed;\n\
float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}\n\
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.0-2.0*f);float a=hash(i),b=hash(i+vec2(1.0,0.0)),c=hash(i+vec2(0.0,1.0)),d=hash(i+vec2(1.0,1.0));return mix(mix(a,b,f.x),mix(c,d,f.x),f.y);}\n\
vec3 amp(float x){return mix(vec3(0.70,0.22,0.05),vec3(1.0,0.86,0.42),clamp(x,0.0,1.0));}\n\
float line(float d,float w){return exp(-d*d/(w*w));}\n\
#ifdef GL_OES_standard_derivatives\n\
float aaline(float v,float s){float fw=max(fwidth(v)*1.2,1e-5);return smoothstep(s+fw,max(s-fw,0.0),abs(v));}\n\
#else\n\
float aaline(float v,float s){return smoothstep(s*2.2,0.0,abs(v));}\n\
#endif\n\
float sph(vec3 ro,vec3 rd,float r){float b=dot(ro,rd),c=dot(ro,ro)-r*r,h=b*b-c;if(h<0.0)return-1.0;float t=-b-sqrt(h);return t>0.0?t:-b+sqrt(h)>0.0?-b+sqrt(h):-1.0;}\n\
vec3 look(vec3 ro,vec3 ta,vec2 uv,float fl){vec3 ww=normalize(ta-ro),uu=normalize(cross(ww,vec3(0.0,1.0,0.0))),vv=cross(uu,ww);return normalize(uv.x*uu+uv.y*vv+fl*ww);}\n\
float lined(vec3 ro,vec3 rd,vec3 a,vec3 b){vec3 ba=b-a,oa=ro-a;float baba=max(dot(ba,ba),1e-5),bard=dot(ba,rd),baoa=dot(ba,oa),rdoa=dot(rd,oa);float d=baba-bard*bard;float h=clamp((baoa*bard-rdoa*baba)/max(d,1e-5),0.0,1.0);float t=max(bard*h-rdoa,0.0);vec3 p=ro+rd*t,q=a+ba*h;return length(p-q);}\n\
float land(vec3 n){\n\
  float d=0.0;\n\
  d=max(d,1.0-8.5*length(n-normalize(vec3(0.22,0.12,0.96))));\n\
  d=max(d,1.0-7.0*length(n-normalize(vec3(0.05,0.55,0.83))));\n\
  d=max(d,1.0-6.2*length(n-normalize(vec3(0.62,0.38,0.68))));\n\
  d=max(d,1.0-7.5*length(n-normalize(vec3(0.85,0.20,0.48))));\n\
  d=max(d,1.0-9.0*length(n-normalize(vec3(-0.22,0.42,0.88))));\n\
  d=max(d,1.0-8.0*length(n-normalize(vec3(-0.32,-0.15,0.93))));\n\
  d=max(d,1.0-14.0*length(n-normalize(vec3(0.72,-0.42,0.55))));\n\
  d=max(d,1.0-16.0*length(n-normalize(vec3(0.15,-0.85,0.5))));\n\
  d=clamp(d,0.0,1.0);\n\
  d*=smoothstep(0.96,0.78,abs(n.y));\n\
  return d;\n\
}\n\
vec3 scWire(vec2 uv,float t){\n\
  vec3 ro=vec3(-0.35+0.06*sin(t*0.11),0.22,2.15),ta=vec3(0.22,0.0,0.0);\n\
  vec3 rd=look(ro,ta,uv,1.55);\n\
  vec3 col=vec3(0.015,0.018,0.03);\n\
  float tp=(-0.95-ro.y)/rd.y;\n\
  if(tp>0.0){vec3 p=ro+rd*tp;float fog=exp(-0.07*dot(p.xz,p.xz));float gv=min(abs(fract(p.x*2.0)-0.5),abs(fract(p.z*2.0)-0.5));col+=vec3(0.45,0.32,0.12)*line(gv,0.02)*fog*0.9;}\n\
  float hit=sph(ro,rd,1.0);\n\
  if(hit>0.0){\n\
    vec3 p=ro+rd*hit,n=normalize(p);\n\
    float fres=pow(1.0-max(dot(n,-rd),0.0),2.0);\n\
    col+=vec3(0.08,0.10,0.16)*fres*0.5;\n\
    float lat=acos(clamp(n.y,-1.0,1.0)),lon=atan(n.z,n.x);\n\
    float mer=abs(fract(lon*3.183)-0.5),par=abs(fract(lat*3.183)-0.5);\n\
    col+=amp(0.55)*max(aaline(mer,0.016),aaline(par,0.014))*1.15;\n\
    for(int i=0;i<9;i++){\n\
      float fi=float(i);\n\
      float a1=fi*2.39996+0.3,a2=0.40+0.32*sin(fi*1.37);\n\
      vec3 q=normalize(vec3(sin(a2)*cos(a1),cos(a2),sin(a2)*sin(a1)));\n\
      float nd=length(n-q);\n\
      col+=amp(0.95)*exp(-nd*nd*260.0)*1.8;\n\
      float pulse=fract(t*0.14+fi*0.13);\n\
      float ring=abs(nd-pulse*0.62);\n\
      col+=amp(0.7)*exp(-ring*ring*900.0)*(1.0-pulse)*1.3;\n\
    }\n\
    for(int i=0;i<6;i++){\n\
      float fi=float(i);\n\
      vec3 ax=normalize(vec3(sin(fi*1.17+0.4),0.25+0.5*cos(fi*0.83),cos(fi*1.41)));\n\
      float d=abs(dot(n,ax));\n\
      float arc=exp(-d*d*280.0)*smoothstep(0.15,-0.2,n.z*0.3+n.x*0.2);\n\
      col+=amp(0.8)*arc*1.1;\n\
    }\n\
    col+=amp(0.55)*fres*0.35;\n\
  }else{\n\
    for(int i=0;i<4;i++){\n\
      float fi=float(i);\n\
      vec3 a=vec3(-0.4,0.55+0.12*fi,-0.2),b=vec3(1.3,-0.05+0.18*fi,0.7-0.15*fi);\n\
      float dd=lined(ro,rd,a,b);\n\
      col+=amp(0.7)*exp(-dd*dd*700.0)*0.85;\n\
    }\n\
  }\n\
  return col;\n\
}\n\
vec3 scHeat(vec2 uv,float t){\n\
  float rot=t*0.12;\n\
  vec3 ro=vec3(sin(rot)*3.45,0.55,cos(rot)*3.45),ta=vec3(0.15,0.0,0.0);\n\
  vec3 rd=look(ro,ta,uv,1.72);\n\
  vec3 col=vec3(0.01,0.012,0.02);\n\
  float hit=sph(ro,rd,1.0);\n\
  if(hit>0.0){\n\
    vec3 p=ro+rd*hit,n=normalize(p);\n\
    vec3 sun=normalize(vec3(0.55,0.2,0.8));\n\
    float night=smoothstep(-0.05,0.4,-dot(n,sun));\n\
    float L=land(n);\n\
    vec3 ocean=vec3(0.02,0.04,0.07);\n\
    vec3 terre=vec3(0.05,0.055,0.07);\n\
    col+=mix(ocean,terre,smoothstep(0.25,0.72,L))*(0.5+0.55*night);col+=vec3(0.12,0.11,0.10)*smoothstep(0.45,0.9,L)*0.45;\n\
    float spark=smoothstep(0.62,0.92,n2(n.xy*36.0+n.z*28.0))*L*night;\n\
    col+=vec3(1.0,0.82,0.5)*spark*0.55;\n\
    vec3 hs[6];\n\
    hs[0]=normalize(vec3(-0.22,0.42,0.88));\n\
    hs[1]=normalize(vec3(0.05,0.55,0.83));\n\
    hs[2]=normalize(vec3(0.62,0.38,0.68));\n\
    hs[3]=normalize(vec3(-0.32,-0.15,0.93));\n\
    hs[4]=normalize(vec3(0.85,0.20,0.48));\n\
    hs[5]=normalize(vec3(0.22,0.12,0.96));\n\
    for(int i=0;i<6;i++){\n\
      float nd=length(n-hs[i]);\n\
      float pulse=0.72+0.28*sin(t*0.65+float(i)*1.2);\n\
      col+=vec3(0.95,0.16,0.04)*exp(-nd*nd*14.0)*pulse*0.7;\n\
      col+=vec3(1.0,0.45,0.08)*exp(-nd*nd*55.0)*pulse*0.95;\n\
      col+=vec3(1.0,0.85,0.4)*exp(-nd*nd*280.0)*1.1;\n\
    }\n\
    float fres=pow(1.0-max(dot(n,-rd),0.0),2.2);\n\
    col+=vec3(0.35,0.22,0.10)*fres*0.55;\n\
    float lon=atan(n.z,n.x);\n\
    col+=vec3(0.55,0.35,0.12)*aaline(abs(fract(lon*1.91)-0.5),0.01)*0.2*night;\n\
  }\n\
  float rim=pow(max(dot(normalize(-ro),rd),0.0),28.0);\n\
  col+=vec3(0.8,0.4,0.12)*rim*0.25;\n\
  return col;\n\
}\n\
vec3 scWx(vec2 uv,float t){\n\
  vec3 ro=vec3(0.0,1.35,2.35),ta=vec3(0.1,-0.05,0.0);\n\
  vec3 rd=look(ro,ta,uv,1.5);\n\
  vec3 col=vec3(0.02,0.03,0.05);\n\
  float tp=-ro.y/rd.y;\n\
  if(tp>0.0){\n\
    vec3 p=ro+rd*tp;\n\
    float r=length(p.xz),th=atan(p.z,p.x);\n\
    float arm=0.5+0.5*sin(th*3.0-log(max(r,0.05))*4.2-t*0.32);\n\
    float dens=smoothstep(0.48,0.95,arm)*exp(-r*0.42)*smoothstep(2.6,0.2,r);\n\
    vec3 c=mix(vec3(0.22,0.34,0.48),vec3(0.82,0.9,1.0),smoothstep(0.5,1.0,arm));\n\
    c=mix(c,amp(0.55),smoothstep(0.8,1.0,arm)*0.4);\n\
    col+=c*dens*1.15;\n\
    /* second tighter arm set */\n\
    float arm2=0.5+0.5*sin(th*3.0-log(max(r,0.05))*4.2-t*0.32+2.1);\n\
    col+=vec3(0.7,0.8,0.95)*smoothstep(0.7,1.0,arm2)*exp(-r*0.5)*0.35*smoothstep(2.4,0.3,r);\n\
    for(int i=0;i<6;i++){\n\
      float rad=0.28+float(i)*0.32;\n\
      col+=vec3(0.65,0.8,1.0)*line(abs(r-rad),0.018)*0.42*exp(-r*0.12);\n\
    }\n\
    col+=vec3(0.12,0.16,0.22)*exp(-r*r*10.0);\n\
    col+=amp(0.75)*exp(-r*r*55.0)*0.55;\n\
    col+=vec3(0.9,0.95,1.0)*exp(-r*r*140.0)*0.35;\n\
  }\n\
  for(int i=0;i<4;i++){\n\
    float fi=float(i),best=99.0;\n\
    for(int k=0;k<12;k++){\n\
      float u=(float(k)+0.5)/12.0;\n\
      float th=u*7.2+fi*1.05+t*0.22;\n\
      float rr=0.16*exp(0.32*th*0.32);\n\
      vec3 q=vec3(cos(th)*rr,0.08+0.06*sin(th*2.0+fi),sin(th)*rr);\n\
      vec3 q2=vec3(cos(th+0.28)*(rr*1.07),q.y+0.01,sin(th+0.28)*(rr*1.07));\n\
      best=min(best,lined(ro,rd,q,q2));\n\
    }\n\
    col+=mix(vec3(0.7,0.85,1.0),amp(0.55),0.3)*exp(-best*best*1400.0)*1.1;\n\
  }\n\
  return col;\n\
}\n\
vec3 scGrid(vec2 uv,float t){\n\
  vec3 ro=vec3(0.0,1.35,-0.6),ta=vec3(0.0,0.55,7.0);\n\
  vec3 rd=look(ro,ta,uv,1.35);\n\
  vec3 col=vec3(0.016,0.018,0.024);\n\
  float tp=-ro.y/rd.y;\n\
  if(tp>0.0 && tp<50.0){\n\
    vec3 p=ro+rd*tp;\n\
    float fog=exp(-0.038*tp);\n\
    float gx=abs(fract(p.x*0.42+0.5)-0.5),gz=abs(fract(p.z*0.42+0.5)-0.5);\n\
    col+=vec3(0.4,0.28,0.1)*line(min(gx,gz),0.014)*fog*0.85;\n\
    float pulse=abs(fract(p.z*0.18-t*0.16)-0.5);\n\
    col+=amp(0.85)*line(gx,0.012)*exp(-pulse*18.0)*fog;\n\
  }\n\
  for(int i=0;i<12;i++){\n\
    float fi=float(i);\n\
    float z=0.9+fi*1.15;\n\
    float fog=exp(-0.055*z);\n\
    float ht=1.35-0.035*fi;\n\
    for(int k=0;k<5;k++){\n\
      float x=(float(k)-2.0)*1.35;\n\
      vec3 a=vec3(x,0.0,z),b=vec3(x,ht,z);\n\
      float dd=lined(ro,rd,a,b);\n\
      col+=vec3(0.9,0.7,0.3)*exp(-dd*dd*380.0)*fog*1.35;\n\
      vec3 c1=vec3(x-0.38,ht*0.82,z),c2=vec3(x+0.38,ht*0.82,z);\n\
      col+=amp(0.7)*exp(-lined(ro,rd,c1,c2)*lined(ro,rd,c1,c2)*1100.0)*fog;\n\
      vec3 d1=vec3(x-0.28,ht*0.62,z),d2=vec3(x+0.28,ht*0.62,z);\n\
      col+=amp(0.55)*exp(-lined(ro,rd,d1,d2)*lined(ro,rd,d1,d2)*1100.0)*fog*0.7;\n\
    }\n\
    if(i<11){\n\
      for(int k=0;k<3;k++){\n\
        float x=(float(k)-1.0)*1.35;\n\
        vec3 a=vec3(x-0.32,ht*0.82,z),b=vec3(x-0.32,(ht-0.035)*0.82,z+1.15);\n\
        col+=amp(0.75)*exp(-lined(ro,rd,a,b)*lined(ro,rd,a,b)*800.0)*fog*0.85;\n\
      }\n\
    }\n\
  }\n\
  col+=amp(0.45)*exp(-length((uv-vec2(0.0,0.05))*vec2(1.2,2.2))*3.0)*0.18;\n\
  return col;\n\
}\n\
vec3 scComm(vec2 uv,float t){\n\
  vec3 ro=vec3(0.0,0.2,3.2),ta=vec3(0.15,0.08,0.0);\n\
  vec3 rd=look(ro,ta,uv,1.7);\n\
  vec3 col=vec3(0.01,0.012,0.022);\n\
  /* smooth stars, not square pixels */\n\
  vec2 sg=gl_FragCoord.xy*0.45;\n\
  float st=hash(floor(sg));\n\
  vec2 sf=fract(sg)-0.5;\n\
  col+=vec3(0.75,0.85,1.0)*exp(-dot(sf,sf)*40.0)*step(0.965,st)*0.55;\n\
  /* thin expanding ring shells */\n\
  for(int i=0;i<7;i++){\n\
    float fi=float(i);\n\
    float rad=mod(0.35+fi*0.38+t*0.2,2.7)+0.2;\n\
    if(length(ro)>rad+0.04){float hit=sph(ro,rd,rad);if(hit>0.0){vec3 p=ro+rd*hit,n=normalize(p);float fres=pow(1.0-max(dot(n,-rd),0.0),2.2);float band=smoothstep(0.62,0.18,abs(n.y));vec3 c=mix(vec3(0.3,0.6,0.85),amp(0.75),0.6);col+=c*fres*band*0.5;}}\n\
  }\n\
  float cs=cos(t*0.1),sn=sin(t*0.1);\n\
  mat2 m=mat2(cs,sn,-sn,cs);\n\
  vec3 s0=vec3(1.2,0.55,-0.15),s1=vec3(-0.9,0.72,0.55),s2=vec3(0.1,-0.5,0.95),s3=vec3(0.8,0.2,1.15);\n\
  s0.xz=m*s0.xz;s1.xz=m*s1.xz;s2.xz=m*s2.xz;s3.xz=m*s3.xz;\n\
  col+=amp(0.9)*exp(-lined(ro,rd,s0,s1)*lined(ro,rd,s0,s1)*650.0)*1.0;\n\
  col+=vec3(0.4,0.75,0.95)*exp(-lined(ro,rd,s1,s2)*lined(ro,rd,s1,s2)*650.0)*0.7;\n\
  col+=amp(0.8)*exp(-lined(ro,rd,s2,s3)*lined(ro,rd,s2,s3)*650.0)*0.8;\n\
  col+=amp(0.7)*exp(-lined(ro,rd,s3,s0)*lined(ro,rd,s3,s0)*650.0)*0.65;\n\
  /* small relay nodes (glow points, not filled planets) */\n\
  vec3 pts[4];pts[0]=s0;pts[1]=s1;pts[2]=s2;pts[3]=s3;\n\
  for(int i=0;i<4;i++){\n\
    vec3 oc=pts[i]-ro;float lat=length(cross(rd,oc));\n\
    col+=amp(0.95)*exp(-lat*lat*220.0)*1.3;\n\
    col+=vec3(1.0,0.9,0.7)*exp(-lat*lat*2400.0)*1.6;\n\
    /* thin local ripple */\n\
    float rad=0.10+0.03*sin(t*0.9+float(i));if(length(ro-pts[i])>rad){float hit=sph(ro-pts[i],rd,rad);if(hit>0.0){vec3 n=normalize(ro-pts[i]+rd*hit);col+=amp(0.65)*pow(1.0-max(dot(n,-rd),0.0),2.4)*0.22;}}\n\
  }\n\
  return col;\n\
}\n\
vec3 scMkt(vec2 uv,float t){\n\
  vec3 ro=vec3(0.1,1.25,-0.35),ta=vec3(0.15,0.15,4.6);\n\
  vec3 rd=look(ro,ta,uv,1.42);\n\
  vec3 col=vec3(0.012,0.015,0.022);\n\
  float te=0.35;float hit=-1.0;vec3 hp;\n\
  for(int i=0;i<28;i++){\n\
    vec3 p=ro+rd*te;\n\
    float h=0.28*(sin(p.x*1.6+t*0.32)+0.75*sin(p.z*1.25-t*0.26)+0.4*sin(p.x*2.6+p.z*2.0+t*0.18));\n\
    float d=p.y-h;\n\
    if(d<0.014){hit=te;hp=p;break;}\n\
    te+=clamp(d,0.03,0.24);\n\
    if(te>16.0)break;\n\
  }\n\
  if(hit>0.0){\n\
    float fog=exp(-0.08*hit);\n\
    float e=0.05;\n\
    float hx=0.28*(sin((hp.x+e)*1.6+t*0.32)+0.75*sin(hp.z*1.25-t*0.26)+0.4*sin((hp.x+e)*2.6+hp.z*2.0+t*0.18));\n\
    float hz=0.28*(sin(hp.x*1.6+t*0.32)+0.75*sin((hp.z+e)*1.25-t*0.26)+0.4*sin(hp.x*2.6+(hp.z+e)*2.0+t*0.18));\n\
    vec3 N=normalize(vec3(hp.y-hx,e,hp.y-hz));\n\
    float lit=0.3+0.7*max(dot(N,normalize(vec3(0.35,0.85,0.25))),0.0);\n\
    col+=vec3(0.08,0.09,0.12)*lit*fog;\n\
    float gx=abs(fract(hp.x*1.45)-0.5),gz=abs(fract(hp.z*1.45)-0.5);\n\
    col+=amp(0.6)*line(min(gx,gz),0.018)*fog*lit*1.1;\n\
  }\n\
  for(int i=0;i<14;i++){\n\
    float fi=float(i);\n\
    float z=0.7+fi*0.72;\n\
    float fog=exp(-0.09*z);\n\
    for(int k=0;k<7;k++){\n\
      float x=(float(k)-3.0)*0.62+0.06*sin(fi*0.7+float(k));\n\
      float base=0.28*(sin(x*1.6+t*0.32)+0.75*sin(z*1.25-t*0.26)+0.4*sin(x*2.6+z*2.0+t*0.18));float h=base+0.45+1.15*abs(sin(fi*0.62+float(k)*1.21+t*0.28));vec3 a=vec3(x,base+0.02,z),b=vec3(x,h,z);float dd=lined(ro,rd,a,b);col+=mix(amp(0.4),amp(0.95),0.5)*exp(-dd*dd*320.0)*fog*1.15;col+=vec3(1.0,0.88,0.5)*exp(-dd*dd*1800.0)*fog;\n\
    }\n\
  }\n\
  return col;\n\
}\n\
vec3 scBrief(vec2 uv,float t){\n\
  vec3 ro=vec3(0.05+0.1*sin(t*0.11),0.04+0.05*cos(t*0.09),3.2);\n\
  vec3 ta=vec3(0.2,0.04,0.0);\n\
  vec3 rd=look(ro,ta,uv,1.6);\n\
  vec3 col=vec3(0.014,0.016,0.024);\n\
  for(int i=0;i<5;i++){\n\
    float fi=float(i);\n\
    vec3 nrm=normalize(vec3(0.07*sin(fi*0.7+0.2),0.11*cos(fi*0.5),1.0));\n\
    float z0=1.5-fi*0.4;\n\
    float denom=dot(rd,nrm);\n\
    if(abs(denom)>0.001){\n\
      vec3 ctr=vec3(0.12*sin(fi*0.8),0.04*cos(fi),z0);\n\
      float tp=dot(ctr-ro,nrm)/denom;\n\
      if(tp>0.0){\n\
        vec3 p=ro+rd*tp;\n\
        vec3 dlt=p-ctr;\n\
        vec3 uu=normalize(cross(nrm,vec3(0.0,1.0,0.0))),vv=cross(uu,nrm);\n\
        float px=dot(dlt,uu),py=dot(dlt,vv);\n\
        float hw=1.12-fi*0.07,hh=0.68-fi*0.03;\n\
        if(abs(px)<hw && abs(py)<hh){\n\
          float edge=min(hw-abs(px),hh-abs(py));\n\
          float fr=smoothstep(0.0,0.03,edge);\n\
          float frame=smoothstep(0.05,0.0,edge);\n\
          /* fine calm scanlines, no chunky tiles */\n\
          float sl=0.5+0.5*sin((py*70.0)+t*1.2);\n\
          sl=smoothstep(0.72,1.0,sl);\n\
          /* sparse telemetry dashes along the lower third */\n\
          float row=floor((py+hh)*9.0);\n\
          float colx=floor((px+hw)*16.0);\n\
          float dash=step(0.88,hash(vec2(colx,row+fi*3.0)))*step(py,-0.12)*step(abs(px),hw*0.72);\n\
          float beam=exp(-abs(py-(-0.55+fract(t*0.06+fi*0.11)*1.1))*28.0);\n\
          vec3 glass=vec3(0.06,0.08,0.12)+amp(0.4)*0.06;\n\
          col=mix(col,glass,0.28*fr);\n\
          col+=amp(0.8)*frame*0.7;\n\
          col+=vec3(0.7,0.8,0.95)*sl*0.045*fr;\n\
          col+=amp(0.75)*dash*0.16*fr;\n\
          col+=amp(0.8)*beam*0.16*fr;\n\
          /* corner brackets */\n\
          float br=step(hw-0.14,abs(px))*step(hh-0.14,abs(py));\n\
          col+=amp(0.9)*br*fr*0.2;\n\
        }\n\
      }\n\
    }\n\
  }\n\
  return col;\n\
}\n\
vec3 scene(float id,vec2 uv,float t){\n\
  if(id<0.5)return scWire(uv,t);\n\
  if(id<1.5)return scHeat(uv,t);\n\
  if(id<2.5)return scWx(uv,t);\n\
  if(id<3.5)return scGrid(uv,t);\n\
  if(id<4.5)return scComm(uv,t);\n\
  if(id<5.5)return scMkt(uv,t);\n\
  return scBrief(uv,t);\n\
}\n\
void main(){\n\
  vec2 uv=(gl_FragCoord.xy-0.5*uR)/uR.y;\n\
  float t=uT;\n\
  vec3 col=scene(uA,uv,t);\n\
  if(uM>0.003)col=mix(col,scene(uB,uv,t),clamp(uM,0.0,1.0));\n\
  float hold=0.62+0.38*smoothstep(-0.2,0.9,uv.x*0.4+uv.y*0.75);\n\
  col*=hold;\n\
  col+=(hash(gl_FragCoord.xy+vec2(t,t*1.3))-0.5)*0.012;\n\
  col=col/(1.0+col*0.45);\n\
  col=pow(max(col,0.0),vec3(0.90));\n\
  gl_FragColor=vec4(col,1.0);\n\
}\n";

function sh(gl,type,src){
  var s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);
  if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){err(gl.getShaderInfoLog(s)||"shader");gl.deleteShader(s);return null;}
  return s;
}
function prog(gl,vs,fs){
  var p=gl.createProgram(),a=sh(gl,gl.VERTEX_SHADER,vs),b=sh(gl,gl.FRAGMENT_SHADER,fs);
  if(!a||!b)return null;
  gl.attachShader(p,a);gl.attachShader(p,b);gl.linkProgram(p);
  if(!gl.getProgramParameter(p,gl.LINK_STATUS)){err(gl.getProgramInfoLog(p)||"link");return null;}
  return p;
}

var canvas,gl,P,buf,loc={},mode="off",raf=0,start=0,target=0,cur=0,alive=false,vis=true,need=true;
qa.setScene=function(i,snap){target=Math.max(0,Math.min(6,+i||0));if(snap)cur=target;qa.scene=target;};

function size(){
  if(!canvas)return;
  var w=Math.max(1,window.innerWidth|0),h=Math.max(1,window.innerHeight|0);
  var dpr=Math.min(2,window.devicePixelRatio||1);if(w<=500)dpr=Math.min(dpr,1.5);
  var W=(w*dpr)|0,H=(h*dpr)|0;
  if(canvas.width!==W||canvas.height!==H){canvas.width=W;canvas.height=H;canvas.style.width=w+"px";canvas.style.height=h+"px";}
  qa.w=W;qa.h=H;qa.dpr=dpr;
  if(gl)gl.viewport(0,0,W,H);
}

function initGL(){
  try{
    gl=canvas.getContext("webgl",{antialias:true,alpha:false,depth:false,stencil:false,premultipliedAlpha:false,powerPreference:"high-performance"})
      ||canvas.getContext("experimental-webgl",{antialias:true,alpha:false,depth:false,stencil:false,premultipliedAlpha:false});
  }catch(e){err(e);gl=null;}
  if(!gl)return false;
  gl.getExtension("OES_standard_derivatives");
  P=prog(gl,VS,FS);if(!P)return false;
  buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1, 3,-1, -1,3]),gl.STATIC_DRAW);
  var a=gl.getAttribLocation(P,"a");
  gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,2,gl.FLOAT,false,0,0);
  loc.uR=gl.getUniformLocation(P,"uR");
  loc.uT=gl.getUniformLocation(P,"uT");
  loc.uA=gl.getUniformLocation(P,"uA");
  loc.uB=gl.getUniformLocation(P,"uB");
  loc.uM=gl.getUniformLocation(P,"uM");
  loc.uRed=gl.getUniformLocation(P,"uRed");
  qa.webgl=true;mode="gl";
  return true;
}

/* 2D fallback — still a distinct motif per section, never a black frame */
function draw2d(ctx,w,h,scene,t){
  ctx.fillStyle="#07080c";ctx.fillRect(0,0,w,h);
  var g=ctx.createRadialGradient(w*0.62,h*0.32,10,w*0.5,h*0.4,Math.max(w,h)*0.8);
  g.addColorStop(0,"rgba(40,28,12,0.45)");g.addColorStop(1,"rgba(0,0,0,0)");
  ctx.fillStyle=g;ctx.fillRect(0,0,w,h);
  ctx.save();ctx.translate(w*0.58,h*0.38);ctx.scale(Math.min(w,h)*0.38,Math.min(w,h)*0.38);
  ctx.strokeStyle="rgba(232,176,80,0.7)";ctx.lineWidth=0.012;ctx.lineJoin="round";ctx.lineCap="round";
  var i,k;
  if(scene<0.5){
    ctx.beginPath();ctx.arc(0,0,1,0,6.283);ctx.stroke();
    for(i=0;i<8;i++){ctx.beginPath();ctx.ellipse(0,0,1,Math.abs(Math.cos(i*0.4)),i*0.4,0,6.283);ctx.stroke();}
    ctx.strokeStyle="rgba(255,196,90,0.55)";
    for(i=0;i<5;i++){var a=t*0.2+i;ctx.beginPath();ctx.arc(Math.cos(a)*0.6,Math.sin(a)*0.35,0.08+0.12*Math.sin(t+i),0,6.283);ctx.stroke();}
  }else if(scene<1.5){
    ctx.rotate(t*0.13);
    for(i=0;i<7;i++){ctx.beginPath();ctx.arc(0,0,0.2+i*0.12,0,6.283);ctx.stroke();}
    ctx.fillStyle="rgba(200,60,10,0.35)";
    for(i=0;i<6;i++){ctx.beginPath();ctx.arc(Math.cos(i*1.1)*0.5,Math.sin(i*1.7)*0.4,0.12+0.04*Math.sin(t+i),0,6.283);ctx.fill();}
  }else if(scene<2.5){
    ctx.strokeStyle="rgba(170,200,230,0.65)";
    for(i=0;i<5;i++){ctx.beginPath();ctx.arc(0,0.1,0.2+i*0.18,0,6.283);ctx.stroke();}
    ctx.strokeStyle="rgba(230,200,140,0.55)";
    for(i=0;i<3;i++){ctx.beginPath();for(k=0;k<80;k++){var th=k/12+t*0.25+i,r=0.08*Math.exp(th*0.12);var x=Math.cos(th)*r,y=Math.sin(th)*r*0.7;if(k)ctx.lineTo(x,y);else ctx.moveTo(x,y);}ctx.stroke();}
  }else if(scene<3.5){
    ctx.setTransform(1,0,0,1,0,0);ctx.translate(w*0.5,h*0.2);
    ctx.strokeStyle="rgba(220,170,70,0.7)";ctx.lineWidth=1.2;
    for(i=1;i<12;i++){var y=i*i*3.2,s=i*28;ctx.beginPath();ctx.moveTo(-s,y);ctx.lineTo(s,y);ctx.stroke();
      for(k=-3;k<=3;k++){ctx.beginPath();ctx.moveTo(k*(s/3),y);ctx.lineTo(k*(s/3),y+22+i*2);ctx.stroke();}}
  }else if(scene<4.5){
    for(i=0;i<6;i++){var r=0.2+i*0.16+(t*0.08)%0.16;ctx.beginPath();ctx.ellipse(0,0,r,r*0.62,0.3,0,6.283);ctx.stroke();}
    ctx.strokeStyle="rgba(90,180,220,0.5)";
    ctx.beginPath();ctx.moveTo(-0.7,0.4);ctx.lineTo(0.8,-0.15);ctx.lineTo(0.2,0.6);ctx.closePath();ctx.stroke();
  }else if(scene<5.5){
    ctx.setTransform(1,0,0,1,0,0);ctx.translate(w*0.2,h*0.55);
    ctx.strokeStyle="rgba(220,170,70,0.65)";ctx.lineWidth=1.1;
    ctx.beginPath();
    for(i=0;i<40;i++){var x=i*(w*0.7)/40,y=-Math.sin(i*0.35+t*0.3)*40-i*2;if(i)ctx.lineTo(x,y);else ctx.moveTo(x,y);}
    ctx.stroke();
    for(i=0;i<16;i++){var x=30+i*28,hgt=20+Math.abs(Math.sin(i*0.7+t*0.3))*70;ctx.fillStyle="rgba(232,176,80,"+(0.25+0.4*(hgt/90))+")";ctx.fillRect(x, -hgt - i*3, 6, hgt);}
  }else{
    ctx.setTransform(1,0,0,1,0,0);
    for(i=0;i<5;i++){var x=w*0.35+i*18,y=h*0.18+i*16,pw=w*0.5-i*20,ph=h*0.38-i*8;
      ctx.strokeStyle="rgba(232,176,80,"+(0.35+i*0.08)+")";ctx.lineWidth=1;ctx.strokeRect(x,y,pw,ph);
      ctx.fillStyle="rgba(20,22,30,0.25)";ctx.fillRect(x,y,pw,ph);
      ctx.fillStyle="rgba(232,176,80,0.25)";var yy=y+((t*20+i*30)%ph);ctx.fillRect(x,yy,pw,2);}
  }
  ctx.restore();
  /* typography hold-down */ 
  var lg=ctx.createLinearGradient(0,h*0.45,0,h);
  lg.addColorStop(0,"rgba(0,0,0,0)");lg.addColorStop(1,"rgba(0,0,0,0.55)");
  ctx.fillStyle=lg;ctx.fillRect(0,0,w,h);
}

function init2d(){
  gl=null;qa.webgl=false;mode="2d";qa.fallback=qa.fallback||"no-webgl";
  return !!canvas.getContext("2d");
}

function drawGL(t){
  size();
  var A=Math.floor(cur+1e-6),B=Math.min(6,A+1),M=cur-A;
  gl.useProgram(P);
  gl.uniform2f(loc.uR,canvas.width,canvas.height);
  gl.uniform1f(loc.uT,t);
  gl.uniform1f(loc.uA,A);
  gl.uniform1f(loc.uB,B);
  gl.uniform1f(loc.uM,M);
  gl.uniform1f(loc.uRed,reduce?1:0);
  gl.drawArrays(gl.TRIANGLES,0,3);
  qa.scene=A;qa.blend=M;
}

function draw(ts){
  raf=0;
  if(!alive)return;
  var t=((ts||0)-start)*0.001;
  if(reduce)t=8.0;
  if(!reduce)cur+=(target-cur)*0.07;
  else cur=target;
  if(Math.abs(target-cur)<0.001)cur=target;
  try{
    if(mode==="gl"&&gl)drawGL(t);
    else{
      var ctx=canvas.getContext("2d");if(!ctx)return;
      size();
      ctx.setTransform(qa.dpr,0,0,qa.dpr,0,0);
      draw2d(ctx,window.innerWidth,window.innerHeight,Math.round(cur),t);
      qa.scene=Math.round(cur);
    }
    qa.frames++;
  }catch(e){err(e);if(mode==="gl"){qa.fallback="draw-error";init2d();}}
  if(!reduce && vis && alive)raf=requestAnimationFrame(draw);
}

function kick(){if(!alive)return;if(!raf)raf=requestAnimationFrame(draw);}

function menuOpen(){
  var m=d.getElementById("h_menu");
  return !!(m&&m.classList.contains("open"));
}

function onVis(){
  var want=vis && !d.hidden && !menuOpen() && !OFF;
  if(want)kick();
  else if(raf){cancelAnimationFrame(raf);raf=0;}
}

function watch(){
  var secs=[].slice.call(d.querySelectorAll("section.sx"));
  if(!secs.length)return;
  if(!("IntersectionObserver" in window)){target=0;vis=true;return;}
  var io=new IntersectionObserver(function(es){
    var best=-1,br=0,any=false;
    /* also sample all currently observed ratios via bounding boxes */
    secs.forEach(function(s,i){
      var r=s.getBoundingClientRect(),vh=window.innerHeight||1;
      var visH=Math.max(0,Math.min(r.bottom,vh)-Math.max(r.top,0));
      var ratio=visH/vh;
      if(ratio>0.08)any=true;
      if(ratio>br){br=ratio;best=i;}
    });
    if(best>=0)target=best;
    vis=any;
    onVis();
  },{threshold:[0,0.15,0.25,0.5,0.75,1],rootMargin:"0px"});
  secs.forEach(function(s){io.observe(s)});
}

function onLost(e){try{e.preventDefault()}catch(_e){}qa.lost=true;qa.webgl=false;qa.fallback="contextlost";mode="2d";err("webglcontextlost");kick();}
function onRestored(){
  qa.lost=false;
  if(initGL()){qa.fallback="";kick();}
  else init2d();
}

function boot(){
  if(OFF){qa.fallback="killed";return;}
  canvas=d.getElementById("sx-gl");
  if(!canvas){
    canvas=d.createElement("canvas");
    canvas.id="sx-gl";canvas.className="sx-gl";canvas.setAttribute("aria-hidden","true");
    var main=d.getElementById("flow")||d.body;
    main.insertBefore(canvas,main.firstChild);
  }
  size();
  canvas.addEventListener("webglcontextlost",onLost,false);
  canvas.addEventListener("webglcontextrestored",onRestored,false);
  var ok=false;
  if(!OFF)ok=initGL();
  if(!ok){qa.fallback=qa.fallback||"init";init2d();}
  start=performance.now();
  alive=true;
  watch();
  window.addEventListener("resize",function(){size();if(reduce||!raf)kick();},{passive:true});
  d.addEventListener("visibilitychange",onVis);
  /* pause while the nav menu (its own WebGL) is open */
  d.addEventListener("click",function(){setTimeout(onVis,0)},true);
  if(reduce){draw(start+8000);return;}
  kick();
}
if(d.readyState==="loading")d.addEventListener("DOMContentLoaded",boot);
else boot();
})();
