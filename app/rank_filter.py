"""Shared 0-10 rank filter (Dec 2 2026, Matt pt328u: "better filter options for wire and heat map. For 0-10 scale.
Should be able to choose whatever you want to see. Color coded. Neat.").

One component, used by /wire (wire_timeline.py) and the Heat Map (/map, heat3.py), so both look and behave the same:
  * Quick picks  All · 5+ · 7+   and eleven exact-rank pills 0 … 10, every one a full pill (border-radius 9999px).
  * Colours are the site's one severity scale (the Heat Map pins, glow and Key): steel blue 0-3, amber 4-6,
    orange-red 7-8, crimson 9-10.
  * Interaction:  All on (nothing picked) + tap 7  -> only 7.   Then tap 8, 9 -> 7, 8, 9.   Tap a lit number -> it goes off.
                  Turning off the last lit number, tapping All, or lighting all eleven -> back to All (never a blank screen).
                  5+ / 7+ select that run; tapping the lit preset again returns to All.
  * URL: ?ranks=0,5,10 (also reads the older ?min_rank=5 and ?sev=lo|mid|hi so existing links keep working).
"""
import html as _html

SEVC = ["#4FA8D8"] * 4 + ["#F2A93B"] * 3 + ["#FF5A2C"] * 2 + ["#FF1F4D"] * 2
NAMES = {0: "Noise", 1: "Low", 2: "Low", 3: "Minor", 4: "Elevated", 5: "Notable", 6: "Serious", 7: "Major", 8: "Severe",
         9: "Critical", 10: "Catastrophic"}
PRESETS = (("all", "All"), ("5", "5+"), ("7", "7+"))


def html(el_id, label="Rank, 0 to 10"):
    """Server-rendered markup (starts in the All state). The page's script mounts it with BNRankFilter.mount."""
    pre = "".join(f'<button type="button" class="bn-rkp" data-p="{p}" aria-pressed="{"true" if p == "all" else "false"}"'
                  f'{"" if p == "all" else f" aria-label=" + chr(34) + "Rank " + p + " and up" + chr(34)}>{t}</button>'
                  for p, t in PRESETS)
    nums = "".join(f'<button type="button" class="bn-rkn" data-r="{i}" aria-pressed="false" style="--c:{SEVC[i]}" '
                   f'aria-label="Rank {i}, {NAMES[i]}" title="Rank {i} · {NAMES[i]}"><i aria-hidden="true"></i>{i}</button>'
                   for i in range(11))
    return (f'<div class="bn-rkf is-all" id="{_html.escape(el_id)}" role="group" aria-label="{_html.escape(label)}">'
            f'<div class="bn-rkf-top">{pre}<span class="bn-rkf-cap" aria-live="polite">All ranks</span></div>'
            f'<div class="bn-rkf-n">{nums}</div></div>')


CSS = """
.bn-rkf{container-type:inline-size;display:flex;flex-direction:column;gap:8px;width:100%;max-width:640px;box-sizing:border-box}
.bn-rkf-top{display:flex;align-items:center;gap:6px;min-width:0}
.bn-rkp,.bn-rkn{all:unset;box-sizing:border-box;cursor:pointer;border-radius:9999px!important;touch-action:manipulation;-webkit-tap-highlight-color:transparent;
 font-family:Inter,system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums;user-select:none;-webkit-user-select:none;
 transition:background-color .16s ease,border-color .16s ease,color .16s ease,box-shadow .16s ease}
.bn-rkp{flex:none;display:inline-flex;align-items:center;justify-content:center;height:36px;min-width:48px;padding:0 14px;
 background:#141418;border:1px solid rgba(240,240,250,.13);color:rgba(240,240,250,.72);font-weight:600;font-size:12.5px;letter-spacing:.02em}
.bn-rkp[aria-pressed=true]{background:#F0F0FA;border-color:#F0F0FA;color:#0A0A0B}
.bn-rkf-cap{margin-left:4px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:500 11.5px/1.2 Inter,system-ui,sans-serif;
 letter-spacing:.02em;color:rgba(240,240,250,.55);padding-left:6px}
.bn-rkf:not(.is-all) .bn-rkf-cap{color:rgba(240,240,250,.86)}
.bn-rkf-n{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px}
@container (min-width:500px){.bn-rkf-n{grid-template-columns:repeat(11,minmax(0,1fr))}}
.bn-rkn{display:flex;align-items:center;justify-content:center;gap:6px;height:38px;min-width:0;background:#141418;
 border:1px solid color-mix(in srgb,var(--c) 24%,rgba(240,240,250,.06));color:color-mix(in srgb,var(--c) 52%,#7A8089);font-weight:700;font-size:13.5px}
.bn-rkn i{flex:none;width:6px;height:6px;border-radius:50%;background:var(--c);opacity:.5;transition:opacity .16s ease,box-shadow .16s ease}
.bn-rkn[aria-pressed=true]{background:color-mix(in srgb,var(--c) 24%,#0A0A0B);border-color:var(--c);color:#fff;
 box-shadow:0 0 0 1px color-mix(in srgb,var(--c) 40%,transparent),0 0 16px -2px color-mix(in srgb,var(--c) 55%,transparent)}
.bn-rkn[aria-pressed=true] i{opacity:1;box-shadow:0 0 6px var(--c)}
@media (hover:hover) and (pointer:fine){
 .bn-rkp:hover{border-color:rgba(240,240,250,.42);color:#F0F0FA}.bn-rkp[aria-pressed=true]:hover{color:#0A0A0B}
 .bn-rkn:hover{border-color:var(--c);color:#F0F0FA}.bn-rkn:hover i{opacity:1}}
.bn-rkp:focus-visible,.bn-rkn:focus-visible{outline:2px solid #F0F0FA;outline-offset:2px}
.bn-rkp:active,.bn-rkn:active{transform:scale(.96)}
@media (hover:hover) and (pointer:fine){.bn-rkp{height:32px;font-size:12px;padding:0 13px}.bn-rkn{height:32px;font-size:12.5px}}
@media (max-width:360px){.bn-rkf-n{gap:5px}.bn-rkn{gap:4px;font-size:13px}.bn-rkp{padding:0 12px}}
@media (prefers-reduced-motion:reduce){.bn-rkp,.bn-rkn,.bn-rkn i{transition:none}.bn-rkp:active,.bn-rkn:active{transform:none}}
"""

JS = r"""(function(W){if(W.BNRankFilter)return;
var BAND={lo:[0,3],mid:[4,6],hi:[7,10],"0-3":[0,3],"4-6":[4,6],"7-10":[7,10]};
function norm(a){var o={},r=[];(a||[]).forEach(function(x){x=+x;if(x>=0&&x<=10&&x===Math.floor(x))o[x]=1});for(var i=0;i<=10;i++)if(o[i])r.push(i);return r.length===11?[]:r}
function parse(s){s=String(s==null?"":s).trim().toLowerCase();if(!s)return[];var out=[];
 if(BAND[s]){for(var i=BAND[s][0];i<=BAND[s][1];i++)out.push(i);return norm(out)}
 s.split(",").forEach(function(p){var m=p.trim().match(/^(\d{1,2})(?:(\+)|-(\d{1,2}))?$/);if(!m)return;var a=+m[1],b=m[2]?10:(m[3]!=null?+m[3]:a);if(a>b){var t=a;a=b;b=t}for(var j=a;j<=b;j++)out.push(j)});
 return norm(out)}
function same(a,b){return a.length===b.length&&a.every(function(x,i){return x===b[i]})}
function range(a){var r=[];for(var i=a;i<=10;i++)r.push(i);return r}
function runs(a){var o=[],i=0;while(i<a.length){var j=i;while(j+1<a.length&&a[j+1]===a[j]+1)j++;o.push(j-i>=2?a[i]+"\u2013"+a[j]:(j>i?a[i]+", "+a[j]:String(a[i])));i=j+1}return o.join(", ")}
function label(a){return a.length?(a.length===1?"Rank ":"Ranks ")+runs(a):"All ranks"}
function fmt(a){return norm(a).join(",")}
function fromURL(){try{var u=new URLSearchParams(location.search);if(u.get("ranks"))return parse(u.get("ranks"));
 if(u.get("min_rank")){var n=parseInt(u.get("min_rank"),10);if(isFinite(n))return parse(Math.max(0,Math.min(10,n))+"+")}
 if(u.get("sev"))return parse(u.get("sev"))}catch(e){}return[]}
function toURL(a){try{var u=new URLSearchParams(location.search);u.delete("min_rank");u.delete("sev");u.delete("ranks");
 var q=u.toString(),r=fmt(a);if(r)q=(q?q+"&":"")+"ranks="+r;var href=location.pathname+(q?"?"+q:"")+location.hash;
 if(href!==location.pathname+location.search+location.hash)history.replaceState(history.state,"",href)}catch(e){}}
function mount(el,opt){if(!el)return null;opt=opt||{};var S=norm(opt.value||[]);
 function paint(){var on={};S.forEach(function(x){on[x]=1});
  el.querySelectorAll(".bn-rkn").forEach(function(b){b.setAttribute("aria-pressed",on[+b.getAttribute("data-r")]?"true":"false")});
  el.querySelectorAll(".bn-rkp").forEach(function(b){var p=b.getAttribute("data-p");b.setAttribute("aria-pressed",String(p==="all"?!S.length:same(S,range(+p))))});
  el.classList.toggle("is-all",!S.length);var c=el.querySelector(".bn-rkf-cap");if(c)c.textContent=label(S)}
 el.addEventListener("click",function(e){var b=e.target.closest(".bn-rkp,.bn-rkn");if(!b||!el.contains(b))return;var nx;
  if(b.hasAttribute("data-p")){var p=b.getAttribute("data-p");nx=p==="all"?[]:(same(S,range(+p))?[]:range(+p))}
  else{var n=+b.getAttribute("data-r");if(!S.length)nx=[n];else if(S.indexOf(n)>=0)nx=S.filter(function(x){return x!==n});else nx=S.concat([n])}
  nx=norm(nx);if(same(nx,S))return;S=nx;paint();if(opt.url)toURL(S);if(opt.onChange)opt.onChange(S.slice())});
 paint();
 return{get:function(){return S.slice()},set:function(a,quiet){S=norm(a);paint();if(opt.url)toURL(S);if(!quiet&&opt.onChange)opt.onChange(S.slice())},label:function(){return label(S)}}}
W.BNRankFilter={mount:mount,parse:parse,fmt:fmt,label:label,fromURL:fromURL,toURL:toURL,colors:%COLORS%};
})(window);"""
JS = JS.replace("%COLORS%", "[" + ",".join('"%s"' % c for c in SEVC) + "]")


def head():
    """The shared style + script, inlined once per page (no extra request; the page's own app.js mounts it)."""
    return f"<style id=\"bn-rkf-css\">{CSS}</style><script>{JS}</script>"
