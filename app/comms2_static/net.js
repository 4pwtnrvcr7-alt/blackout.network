/* ---------------------------------------------------------------- Comms accounts + end-to-end messages (Dec 4 2026, pt180u)
   Password -> PBKDF2 -> {auth, vault key}. The server keeps a scrypt of auth, an AES-GCM vault it cannot open, and a PUBLIC
   directory entry (username, display name, photo, inbox code, P-256 public key). Each 1:1 conversation uses a key and a room id
   that only the two accounts can compute (ECDH of their keys, HKDF). Any device signed in to the account holds the same key
   (it lives in the vault), so a second device reads the same conversations. A sealed note in the peer's inbox announces a new
   conversation; a copy in our own inbox tells our other devices. */
var NS="bn_comms_v3",AKEY=NS+"_acct",SIDK=NS+"_sid",te=new TextEncoder(),td=new TextDecoder(),SUB=W.crypto&&W.crypto.subtle,PBKDF=200000;
var API={chk:"/comms/auth/check",reg:"/comms/auth/register",login:"/comms/auth/login",vault:"/comms/auth/vault",dir:"/comms/auth/directory",lookup:"/comms/auth/lookup",search:"/comms/auth/search",del:"/comms/auth/delete",send:"/comms/relay/send",poll:"/comms/relay/poll_many"};
var N={acct:null,vk:null,priv:null,privJwk:null,auth:"",peers:{},on:false,pollT:0,polling:false,lastPush:0,pushT:0,dirty:false,lastPull:0,q:[],qBusy:false,typT:{},sentTyp:{},readyCbs:[]};
function b64(u){u=new Uint8Array(u);var s="";for(var i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s)}
function unb64(s){var b=atob(s),u=new Uint8Array(b.length);for(var i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return u}
function hex(u){u=new Uint8Array(u);var s="";for(var i=0;i<u.length;i++)s+=("0"+u[i].toString(16)).slice(-2);return s}
function cat2(a,b){var o=new Uint8Array(a.length+b.length);o.set(a,0);o.set(b,a.length);return o}
function rnd(n){return W.crypto.getRandomValues(new Uint8Array(n))}
function lsGet(k){try{return JSON.parse(localStorage.getItem(k)||"null")}catch(_){return null}}
function lsSet(k,v){try{localStorage.setItem(k,JSON.stringify(v));return true}catch(_){return false}}
function lsDel(k){try{localStorage.removeItem(k)}catch(_){}}
/* old sessions never come back: the v1 lab app (bnc_*, IndexedDB bn_comms_v1) and the /comms2 sample state */
function wipeOld(){try{var ks=[];for(var i=0;i<localStorage.length;i++){var k=localStorage.key(i);if(k&&(k.indexOf("bnc_")===0||k==="bn_comms2_state_v1"))ks.push(k)}ks.forEach(lsDel)}catch(_){}
 try{if(W.indexedDB&&!lsGet(NS+"_wiped")){indexedDB.deleteDatabase("bn_comms_v1");lsSet(NS+"_wiped",1)}}catch(_){}}
function idb(){return new Promise(function(res,rej){try{var r=indexedDB.open(NS,1);r.onupgradeneeded=function(){r.result.createObjectStore("k")};r.onsuccess=function(){res(r.result)};r.onerror=function(){rej(r.error)}}catch(e){rej(e)}})}
function idbPut(k,v){return idb().then(function(db){return new Promise(function(res,rej){var tx=db.transaction("k","readwrite");tx.objectStore("k").put(v,k);tx.oncomplete=function(){db.close();res()};tx.onerror=tx.onabort=function(){db.close();rej(tx.error)}})})}
function idbGet(k){return idb().then(function(db){return new Promise(function(res,rej){var tx=db.transaction("k","readonly"),rq=tx.objectStore("k").get(k);rq.onsuccess=function(){db.close();res(rq.result)};rq.onerror=function(){db.close();rej(rq.error)}})})}
function idbWipe(){return new Promise(function(res){try{var r=indexedDB.deleteDatabase(NS);r.onsuccess=r.onerror=r.onblocked=function(){res()}}catch(_){res()}setTimeout(res,1500)})}
function derive(u,pass){return SUB.importKey("raw",te.encode(pass),"PBKDF2",false,["deriveBits"]).then(function(base){
  function bits(tag){return SUB.deriveBits({name:"PBKDF2",hash:"SHA-256",salt:te.encode("BN-COMMS-V3|"+tag+"|"+u),iterations:PBKDF},base,256)}
  return Promise.all([bits("auth"),bits("vault")])}).then(function(r){return SUB.importKey("raw",r[1],{name:"AES-GCM"},false,["encrypt","decrypt"]).then(function(vk){return{auth:hex(r[0]),vk:vk,vraw:b64(r[1])}})})}
function seal(key,obj){var iv=rnd(12);return SUB.encrypt({name:"AES-GCM",iv:iv},key,te.encode(JSON.stringify(obj))).then(function(ct){return{iv:b64(iv),ct:b64(ct)}})}
function unseal(key,iv,ct){return SUB.decrypt({name:"AES-GCM",iv:unb64(iv)},key,unb64(ct)).then(function(pt){return JSON.parse(td.decode(pt))})}
function importPub(j){return SUB.importKey("jwk",{kty:"EC",crv:"P-256",x:j.x,y:j.y,ext:true},{name:"ECDH",namedCurve:"P-256"},false,[])}
function hkdf(bits,info,n){return SUB.importKey("raw",bits,"HKDF",false,["deriveBits"]).then(function(k){return SUB.deriveBits({name:"HKDF",hash:"SHA-256",salt:te.encode("BN-COMMS-V3"),info:te.encode(info)},k,n*8)}).then(function(b){return new Uint8Array(b)})}
function aesKey(raw){return SUB.importKey("raw",raw,{name:"AES-GCM"},false,["encrypt","decrypt"])}
function api(method,url,body,auth){var h={};if(body)h["Content-Type"]="application/json";if(auth&&N.acct&&N.acct.tok)h.Authorization="Bearer "+N.acct.tok;var js=body?JSON.stringify(body):undefined;
 return fetch(url,{method:method,headers:h,body:js,credentials:"same-origin",cache:"no-store",keepalive:!!(js&&js.length<60000&&body._ka)}).then(function(r){return r.json().catch(function(){return{}}).then(function(j){j._s=r.status;return j})},function(){return{_s:0,error:"You're offline. Check your connection."}})}
/* signed-in call: a stale token silently signs in again with the stored key */
function authed(method,url,body){if(!N.acct||!N.acct.tok)return(N.acct&&N.auth?relogin():Promise.resolve(false)).then(function(ok){return ok?api(method,url,body,true):{_s:401,error:"Please sign in again."}});return api(method,url,body,true).then(function(j){if(j._s!==401)return j;return relogin().then(function(ok){return ok?api(method,url,body,true):j})})}
function relogin(){if(!N.acct||!N.auth)return Promise.resolve(false);if(N.relog)return N.relog;
 N.relog=api("POST",API.login,{username:N.acct.u,auth_hash:N.auth}).then(function(j){N.relog=null;if(j._s===200&&j.token){N.acct.tok=j.token;saveAcct();N.lastVault=j;return true}
  if(j._s===401)gone();return false});return N.relog}
function gone(){if(N.gone)return;N.gone=true;stopNet();wipeLocal().then(function(){showOnboard("signin",{u:N.acct&&N.acct.u,err:"This account is no longer available. Sign in or create a new one."})})}
function saveAcct(){lsSet(AKEY,N.acct)}
function inboxCode(){var A="ABCDEFGHJKLMNPQRSTUVWXYZ23456789",r=rnd(16),s="BN";for(var i=0;i<16;i++){if(i%4===0)s+="-";s+=A[r[i]%A.length]}return s}
function roomOf(tag){return SUB.digest("SHA-256",te.encode("BN-COMMS-V3|"+tag)).then(function(h){return hex(new Uint8Array(h).slice(0,16))})}
function me(){return N.acct?N.acct.u:""}
/* the pair key + room for one conversation (also works with ourselves) */
function pairFor(u,pub){return importPub(pub).then(function(pk){return SUB.deriveBits({name:"ECDH",public:pk},N.priv,256)}).then(function(sh){return hkdf(sh,"dm|"+[me(),u].sort().join("|"),48)})
 .then(function(b){return aesKey(b.slice(0,32)).then(function(k){return{key:k,room:hex(b.slice(32,48))}})})}
function peer(u,force){var p=N.peers[u],sp=(S.peers||{})[u];
 if(p&&p.key&&!force)return Promise.resolve(p);
 if(!force&&sp&&sp.pub&&!p)return pairFor(u,sp.pub).then(function(x){N.peers[u]={u:u,pub:sp.pub,ic:sp.ic,name:sp.name,key:x.key,room:x.room,at:0};return N.peers[u]});
 return authed("GET",API.lookup+"?username="+encodeURIComponent(u)).then(function(j){
  if(!j.found||!j.ready||!j.dh){if(j._s===404&&p)p.missing=true;if(p)return p;throw new Error("notfound")}
  var same=p&&p.pub&&p.pub.x===j.dh.x&&p.pub.y===j.dh.y;
  return(same?Promise.resolve({key:p.key,room:p.room}):pairFor(u,j.dh)).then(function(x){
   var np={u:u,pub:{x:j.dh.x,y:j.dh.y},ic:j.inbox_code,name:j.display_name||u,av:j.avatar||"",key:x.key,room:x.room,at:now()};N.peers[u]=np;
   S.peers=S.peers||{};S.peers[u]={pub:np.pub,ic:np.ic,name:np.name};
   var c=C(u);if(c){var ch=false;if(!c.ownPhoto&&(c.photo||"")!==np.av){c.photo=np.av;ch=true}if(!c.ownName&&c.name!==np.name&&np.name){c.name=np.name;ch=true}if(ch){save();refreshPhotos(c)}}
   return np})})}
/* sealed note for someone's inbox: ephemeral ECDH, only their key opens it; the inner part is sealed with the pair key (proves the sender) */
function sealTo(pub,obj){return SUB.generateKey({name:"ECDH",namedCurve:"P-256"},true,["deriveBits"]).then(function(e){
 return importPub(pub).then(function(pk){return SUB.deriveBits({name:"ECDH",public:pk},e.privateKey,256)}).then(function(sh){return hkdf(sh,"inbox",32)}).then(aesKey).then(function(k){
  return SUB.exportKey("raw",e.publicKey).then(function(raw){var iv=rnd(12);return SUB.encrypt({name:"AES-GCM",iv:iv},k,te.encode(JSON.stringify(obj))).then(function(ct){return{iv:b64(iv),ct:b64(cat2(new Uint8Array(raw),new Uint8Array(ct)))}})})})})}
function openSealed(iv,ct){var u=unb64(ct);if(u.length<80)return Promise.reject(new Error("short"));
 return SUB.importKey("raw",u.slice(0,65),{name:"ECDH",namedCurve:"P-256"},false,[]).then(function(pk){return SUB.deriveBits({name:"ECDH",public:pk},N.priv,256)}).then(function(sh){return hkdf(sh,"inbox",32)}).then(aesKey)
  .then(function(k){return SUB.decrypt({name:"AES-GCM",iv:unb64(iv)},k,u.slice(65))}).then(function(pt){return JSON.parse(td.decode(pt))})}
function post(room,key,obj,eph){return seal(key,obj).then(function(x){var b={room:room,sender_id:N.acct.sid,iv:x.iv,ct:x.ct};if(eph)b.eph=1;return api("POST",API.send,b)})}
/* tell `u` (and our own other devices) about this conversation */
function hello(u){var p;return peer(u).then(function(x){p=x;return seal(p.key,{k:"hi",f:me(),to:u,ts:now()})}).then(function(a){
  var note={k:"hi",f:me(),to:u,a:a},jobs=[];
  jobs.push(sealTo(p.pub,note).then(function(s){return roomOf("inbox|"+p.ic).then(function(r){return api("POST",API.send,{room:r,sender_id:N.acct.sid,iv:s.iv,ct:s.ct})})}));
  if(u!==me())jobs.push(sealTo(N.acct.pub,note).then(function(s){return roomOf("inbox|"+N.acct.ic).then(function(r){return api("POST",API.send,{room:r,sender_id:N.acct.sid,iv:s.iv,ct:s.ct})})}));
  var t=TH("t-"+u);if(t){t.hiAt=now();save()}return Promise.all(jobs)})}
/* ---- local model helpers */
function toneOf(u){var h=0;for(var i=0;i<u.length;i++)h=(h*31+u.charCodeAt(i))|0;return Math.abs(h)%8}
function ensureContact(u,info,known){var c=C(u);if(!c){c={id:u,name:(info&&info.name)||u,handle:"@"+u,nick:"",notes:"",fav:false,blocked:false,known:known!==false,tone:toneOf(u),photo:(info&&info.av)||""};S.contacts.push(c);save()}
 else if(known===true&&c.known===false){c.known=true;save()}return c}
function ensureThread(u){var t=TH("t-"+u);if(!t){t={id:"t-"+u,members:[u],name:"",pinned:false,pinOrder:99,muted:false,unread:false,readRcpt:true,bg:"none",msgs:[],sched:[],draft:""};S.threads.push(t)}S.watch=S.watch||{};if(!S.watch[u]){S.watch[u]=1}return t}
function msgPayload(m){var p={k:"m",f:me(),mid:m.id,ts:m.t};if(m.type==="image")p.img=m.src;else p.text=m.text;if(m.reply)p.reply=m.reply;return p}
/* ---- outgoing queue: one at a time, retried, so a slow network never drops or reorders a message */
function enqueue(job){N.q.push(job);pump()}
function pump(){if(N.qBusy||!N.q.length||!N.on)return;N.qBusy=true;var job=N.q[0];
 job().then(function(r){if(r&&r._s===429){N.qBusy=false;setTimeout(pump,((r.retry_after_s||5)*1000));return}if(r&&r._s===0){N.qBusy=false;setTimeout(pump,3000);return}N.q.shift();N.qBusy=false;pump()},
  function(){N.q.shift();N.qBusy=false;pump()})}
function netSend(t,m){var u=t.members[0];m.status="sending";ensureContact(u,null,true);save();
 enqueue(function(){return peer(u).then(function(p){return post(p.room,p.key,msgPayload(m)).then(function(r){
   if(r._s===200){if(m.status==="sending"){m.status="delivered";save();if(cur===t)renderChat()}
    var heard=t.msgs.some(function(x){return x.from!=="me"});if(!t.hiAt||(!heard&&now()-t.hiAt>20000))hello(u).catch(function(){})}
   else if(r._s&&r._s!==429&&r._s!==0){m.status="failed";save();if(cur===t)renderChat()}return r})},function(){m.status="failed";save();if(cur===t)renderChat();toast("Couldn\u2019t reach @"+u)})})}
function netEvt(t,obj,eph){var u=t.members[0];obj.f=me();obj.ts=now();enqueue(function(){return peer(u).then(function(p){return post(p.room,p.key,obj,eph)})})}
function netTap(t,m,e,on){netEvt(t,{k:"tb",target:m.id,e:e,on:!!on})}
function netEdit(t,m){netEvt(t,{k:"ed",target:m.id,text:m.text})}
function netUnsend(t,m){netEvt(t,{k:"un",target:m.id})}
function netRead(t){if(!N.on||!t||isGroup(t)||t.readRcpt===false||D.visibilityState==="hidden")return;var last=0;t.msgs.forEach(function(m){if(m.from!=="me"&&m.t>last)last=m.t});if(!last||last<=(t.rdSent||0))return;t.rdSent=last;save();netEvt(t,{k:"rd",upto:last})}
function netTyping(t){if(!N.on||!t||isGroup(t))return;var k=t.id;if(now()-(N.sentTyp[k]||0)<3000)return;N.sentTyp[k]=now();var u=t.members[0];peer(u).then(function(p){return post(p.room,p.key,{k:"ty",f:me(),ts:now()},true)}).catch(function(){})}
/* ---- incoming */
function findIn(t,id){for(var i=t.msgs.length-1;i>=0;i--)if(t.msgs[i].id===id)return t.msgs[i];return null}
function applyEvt(u,p,ev,batch){if(!p||typeof p!=="object")return;var f=p.f;if(f!==u&&f!==me())return;var mine=f===me();var c=C(u);if(c&&c.blocked&&!mine)return;
 if(p.k==="ty"){if(mine||now()-(ev.ts||0)>8000)return;var t0=TH("t-"+u);if(!t0)return;ui.pending[t0.id]="typing";ui.typingFrom=u;if(cur===t0)renderChat();clearTimeout(N.typT[u]);N.typT[u]=setTimeout(function(){if(ui.pending[t0.id]==="typing"){delete ui.pending[t0.id];if(cur===t0)renderChat()}},5000);return}
 if(p.k==="hi")return;
 var t=TH("t-"+u);
 if(p.k==="m"){if(typeof p.mid!=="string"||p.mid.length>40)return;if(!c)c=ensureContact(u,N.peers[u]||{},mine);if(!t)t=ensureThread(u)
  var ex=findIn(t,p.mid);if(ex){if(ex.status==="sending"||ex.status==="failed"){ex.status="delivered";if(!batch){save();if(cur===t)renderChat()}}return}
  var m={id:p.mid,from:mine?"me":u,t:ev.ts||now(),type:p.img?"image":"text",text:p.img?"":String(p.text||"").slice(0,8000),tb:[]};if(p.img&&/^data:image\/(jpeg|png|webp);base64,/.test(p.img))m.src=p.img;else if(p.img)return;
  if(typeof p.reply==="string")m.reply=p.reply;if(mine)m.status="delivered";
  if(ui.pending[t.id]==="typing"&&!mine)delete ui.pending[t.id];
  if(batch){t.msgs.push(m);t.msgs.sort(function(a,b){return a.t-b.t});if(!mine&&cur!==t)t.unread=true;batch.dirty=true}else{pushMsg(t,m,false);if(!mine&&cur===t)netRead(t)}
  if(!mine&&t.notified!==m.id&&!batch)notify(t,m);return}
 if(!t)return;var tm=typeof p.target==="string"?findIn(t,p.target):null;
 if(p.k==="tb"&&tm&&typeof p.e==="string"&&p.e.length<=16){var by=mine?"me":u;tm.tb=(tm.tb||[]).filter(function(x){return x.by!==by});if(p.on)tm.tb.push({e:p.e,by:by});if(!batch&&!mine){ui.lastPop=tm.id+by;Snd.play("pop")}}
 else if(p.k==="ed"&&tm&&((tm.from==="me")===mine)&&typeof p.text==="string"){if(tm.text!==p.text){tm.hist=tm.hist||[];tm.hist.unshift(tm.text);tm.text=p.text.slice(0,8000)}}
 else if(p.k==="un"&&tm&&((tm.from==="me")===mine)){tm.unsent=true;tm.text="";delete tm.src}
 else if(p.k==="rd"&&!mine&&typeof p.upto==="number"){t.msgs.forEach(function(x){if(x.from==="me"&&x.t<=p.upto+60000&&x.status!=="read"){x.status="read";x.readAt=ev.ts||now()}})}
 else if(p.k==="rd"&&mine&&typeof p.upto==="number"){if(t.unread&&lastT(t)<=p.upto+1000){t.unread=false}}
 else return;
 if(batch)batch.dirty=true;else{save();if(cur===t)renderChat();renderInbox()}}
function notify(t,m){try{if(D.visibilityState==="hidden"&&!t.muted&&W.Notification&&Notification.permission==="granted"){var c=C(t.members[0]);new Notification(cname(c),{body:preview(m),tag:t.id,silent:false})}}catch(_){}}
function onInbox(ev){return openSealed(ev.iv,ev.ct).then(function(n){if(!n||n.k!=="hi")return;var from=n.f,to=n.to;if(typeof from!=="string"||typeof to!=="string")return;
  var other=from===me()?to:(to===me()?from:null);if(!other||!USERX.test(other))return;
  return peer(other).then(function(p){return unseal(p.key,n.a.iv,n.a.ct)}).then(function(inner){if(!inner||inner.f!==from||inner.to!==to)return;S.watch=S.watch||{};if(!S.watch[other]){S.watch[other]=1;save();N.kick=true}})}).catch(function(){})}
var USERX=/^[a-z0-9_.-]{2,20}$/;
function rooms(){var out=[],w=S.watch||{};for(var u in w){var p=N.peers[u];if(p&&p.room)out.push({room:p.room,u:u})}return out}
function pollOnce(){if(!N.on||N.polling)return Promise.resolve();N.polling=true;var w=S.watch||{},need=[];for(var u in w)if(!N.peers[u]||!N.peers[u].room)need.push(u);
 return Promise.all(need.slice(0,8).map(function(u){return peer(u).catch(function(){})})).then(function(){
  var list=[{room:N.inboxRoom,u:""}].concat(rooms()),cur0=S.cur||(S.cur={}),chunks=[];for(var i=0;i<list.length;i+=24)chunks.push(list.slice(i,i+24));
  return chunks.reduce(function(pr,ch){return pr.then(function(){var qs=ch.map(function(x){return"r="+x.room+":"+(cur0[x.room]||0)}).join("&");
   return api("GET",API.poll+"?"+qs).then(function(j){if(j._s===429){N.slow=now()+6000;return}if(j._s!==200||!j.rooms)return;
    if(S.epoch!==j.epoch){var first=!S.epoch;S.epoch=j.epoch;S.cur={};cur0=S.cur;if(!first){N.kick=true;return}}
    var batch={dirty:false},seq=Promise.resolve();
    ch.forEach(function(x){var r=j.rooms[x.room];if(!r)return;var evs=r.events||[];var big=evs.length>3?batch:null;
     evs.forEach(function(ev){seq=seq.then(function(){if(x.u===""){return onInbox(ev)}var p=N.peers[x.u];if(!p)return;return unseal(p.key,ev.iv,ev.ct).then(function(o){applyEvt(x.u,o,ev,big)},function(){})})});
     seq=seq.then(function(){if(r.last_id!=null)cur0[x.room]=r.last_id})});
    return seq.then(function(){if(batch.dirty){if(cur&&cur.id&&TH(cur.id))netRead(cur);renderChat();renderInbox()}save()})})})},Promise.resolve())})
 .then(function(){N.polling=false},function(){N.polling=false})}
function loop(){clearTimeout(N.pollT);if(!N.on)return;pollOnce().then(function(){if(!N.on)return;var d=N.kick?50:D.visibilityState==="hidden"?6000:1200;N.kick=false;if(N.slow&&N.slow>now())d=Math.max(d,N.slow-now());N.pollT=setTimeout(loop,d)})}
function stopNet(){N.on=false;clearTimeout(N.pollT);clearTimeout(N.pushT)}
/* ---- vault: keys + profile + conversations, sealed with the password key */
function trimS(){var c=JSON.parse(JSON.stringify(S));delete c._dirty;c.threads.forEach(function(t){t.msgs=t.msgs.slice(-300);delete t.draft});var j=JSON.stringify(c);
 if(j.length>1500000){var imgs=[];c.threads.forEach(function(t){t.msgs.forEach(function(m){if(m.src)imgs.push(m)})});imgs.sort(function(a,b){return a.t-b.t});while(j.length>1500000&&imgs.length){var m=imgs.shift();delete m.src;m.type="text";m.text="Photo";j=JSON.stringify(c)}}return c}
function vaultBody(){return{v:3,dh:N.privJwk,ic:N.acct.ic,S:trimS(),at:now()}}
function pushVault(ka){clearTimeout(N.pushT);if(!N.on||!N.vk)return Promise.resolve();N.dirty=false;N.lastPush=now();
 return seal(N.vk,vaultBody()).then(function(x){var b={vault_iv:x.iv,vault_ct:x.ct};if(ka)b._ka=1;return authed("POST",API.vault,b)}).then(function(r){if(r._s!==200)N.dirty=true;return r},function(){N.dirty=true})}
function markDirty(){if(!N.on)return;N.dirty=true;clearTimeout(N.pushT);var wait=Math.max(4000,15000-(now()-N.lastPush));N.pushT=setTimeout(function(){pushVault()},wait)}
function mergeS(r){if(!r||!r.threads)return;var newer=(r.savedAt||0)>(S.savedAt||0);
 (r.contacts||[]).forEach(function(rc){var lc=C(rc.id);if(!lc)S.contacts.push(rc);else if(newer){["name","nick","notes","fav","blocked","known","photo","ownPhoto","ownName"].forEach(function(k){if(rc[k]!==undefined)lc[k]=rc[k]})}});
 (r.threads||[]).forEach(function(rt){var lt=TH(rt.id);if(!lt){S.threads.push(rt);return}var ids={};lt.msgs.forEach(function(m){ids[m.id]=m});
  rt.msgs.forEach(function(m){var l=ids[m.id];if(!l)lt.msgs.push(m);else{if(m.unsent)l.unsent=true;if(m.status==="read")l.status="read";if(newer){l.text=m.unsent?"":m.text;l.tb=m.tb||l.tb}}});lt.msgs.sort(function(a,b){return a.t-b.t});
  if(newer){["pinned","pinOrder","muted","readRcpt","bg","name"].forEach(function(k){if(rt[k]!==undefined)lt[k]=rt[k]})}});
 S.watch=S.watch||{};for(var u in(r.watch||{}))S.watch[u]=1;S.peers=S.peers||{};for(var u2 in(r.peers||{}))if(!S.peers[u2])S.peers[u2]=r.peers[u2];
 if(newer){S.trash=r.trash||S.trash;S.set=r.set||S.set;if(r.me)S.me=r.me}else if(!S.me&&r.me)S.me=r.me}
function pullVault(){if(!N.on||!N.auth)return Promise.resolve();N.lastPull=now();lsSet(NS+"_pull",N.lastPull);
 return relogin().then(function(ok){var j=N.lastVault;N.lastVault=null;if(!ok||!j||!j.vault_ct)return;return unseal(N.vk,j.vault_iv,j.vault_ct).then(function(v){if(v&&v.S){mergeS(v.S);save();renderInbox();if(cur)renderChat()}},function(){})})}
function publishDir(){var b={inbox_code:N.acct.ic,dh:{kty:"EC",crv:"P-256",x:N.acct.pub.x,y:N.acct.pub.y},display_name:(S.me&&S.me.name)||N.acct.u,avatar:(S.me&&S.me.av)||""};return authed("POST",API.dir,b)}
/* ---- session start (after sign up, sign in, or a reload with a saved session) */
function startSession(){N.gone=false;return roomOf("inbox|"+N.acct.ic).then(function(r){N.inboxRoom=r;N.on=true;
  S.me=S.me||{name:N.acct.name||N.acct.u,av:""};pushMsgHook();renderInbox();applyMe();
  (S.threads||[]).forEach(function(t){t.msgs.forEach(function(m){if(m.status==="sending")N.q.push(function(){return peer(t.members[0]).then(function(p){return post(p.room,p.key,msgPayload(m)).then(function(x){if(x._s===200){m.status="delivered";save();if(cur===t)renderChat()}return x})})})})});pump();
  (S.threads||[]).forEach(function(t){var u=t.members[0];if(u&&!C(u))peer(u).then(function(p){ensureContact(u,p,true);renderInbox()},function(){})});
  N.lastPull=Math.max(N.lastPull,lsGet(NS+"_pull")||0);loop();if(now()-N.lastPull>60000)pullVault();if(!N.published){N.published=true;publishDir()}})}
function pushMsgHook(){}
function applyMe(){var b=$("im2_me");if(b)b.innerHTML=avatar(meContact(),"",30)}
function meContact(){return{id:me(),name:(S.me&&S.me.name)||me(),handle:"@"+me(),photo:(S.me&&S.me.av)||"",tone:toneOf(me()||"x")}}
function keepKeys(vk,vraw){return idbPut("vk",vk).then(function(){lsDel(NS+"_vr")},function(){lsSet(NS+"_vr",vraw)})}
function sealLocal(){return seal(N.vk,{dh:N.privJwk,auth:N.auth}).then(function(x){N.acct.kb=x;saveAcct()})}
function loadKeys(){var a=lsGet(AKEY);if(!a||!a.u||!a.kb)return Promise.resolve(false);N.acct=a;
 var vr=lsGet(NS+"_vr");var getVk=vr?aesKey(unb64(vr)):idbGet("vk");
 return Promise.resolve(getVk).then(function(vk){if(!vk)return false;N.vk=vk;return unseal(vk,a.kb.iv,a.kb.ct).then(function(k){N.auth=k.auth;N.privJwk=k.dh;return importPriv(k.dh).then(function(p){N.priv=p;return true})})}).catch(function(){return false})}
function importPriv(j){return SUB.importKey("jwk",j,{name:"ECDH",namedCurve:"P-256"},false,["deriveBits"])}
function sid(){var s=lsGet(SIDK);if(!s){s="d"+hex(rnd(10));lsSet(SIDK,s)}return s}
function useStateFor(u){KEY=NS+"_s_"+u;S=load();S.watch=S.watch||{};S.peers=S.peers||{};S.cur=S.cur||{}}
function signUp(o){var u=o.u,d,kp,pubJ,privJ,ic=inboxCode();
 return derive(u,o.pass).then(function(x){d=x;return SUB.generateKey({name:"ECDH",namedCurve:"P-256"},true,["deriveBits"])}).then(function(k){kp=k;return Promise.all([SUB.exportKey("jwk",k.publicKey),SUB.exportKey("jwk",k.privateKey)])})
 .then(function(r){pubJ=r[0];privJ=r[1];useStateFor(u);S.threads=[];S.contacts=[];S.me={name:o.name||u,av:o.av||""};S.savedAt=now();N.acct={u:u,ic:ic,pub:{x:pubJ.x,y:pubJ.y},name:o.name,sid:sid()};N.privJwk=privJ;N.vk=d.vk;N.auth=d.auth;
  return importPriv(privJ)}).then(function(p){N.priv=p;return seal(d.vk,vaultBody())}).then(function(x){
  return api("POST",API.reg,{username:u,auth_hash:d.auth,vault_iv:x.iv,vault_ct:x.ct,inbox_code:ic,dh:{kty:"EC",crv:"P-256",x:pubJ.x,y:pubJ.y},display_name:o.name||u,avatar:o.av||""})})
 .then(function(j){if(j._s!==200||!j.token){N.acct=null;throw new Error(j.error||"Something went wrong. Try again.")}N.acct.tok=j.token;N.published=true;N.lastPull=now();
  return keepKeys(d.vk,d.vraw).then(sealLocal).then(function(){save();return startSession()})})}
function signIn(u,pass){var d;return derive(u,pass).then(function(x){d=x;return api("POST",API.login,{username:u,auth_hash:d.auth})}).then(function(j){
  if(j._s!==200)throw new Error(j.error||"Incorrect username or password.");
  return unseal(d.vk,j.vault_iv,j.vault_ct).then(function(v){if(!v||!v.dh||!v.ic)throw new Error("This account can\u2019t be opened here.");
   N.vk=d.vk;N.auth=d.auth;N.privJwk=v.dh;var pub={x:v.dh.x,y:v.dh.y};N.acct={u:u,ic:v.ic,pub:pub,tok:j.token,sid:sid(),name:(v.S&&v.S.me&&v.S.me.name)||u};
   return importPriv(v.dh).then(function(p){N.priv=p;useStateFor(u);mergeS(v.S);if(v.S&&v.S.me)S.me=v.S.me;S.cur={};S.epoch="";save();N.lastPull=now();return keepKeys(d.vk,d.vraw).then(sealLocal).then(startSession)})})})}
function wipeLocal(){var u=me();stopNet();lsDel(AKEY);lsDel(NS+"_vr");lsDel(NS+"_pull");if(u)lsDel(NS+"_s_"+u);N.acct=null;N.vk=null;N.priv=null;N.auth="";N.peers={};N.q=[];return idbWipe()}
function signOut(){var done=function(){wipeLocal().then(function(){location.replace(location.pathname)})};var p=N.dirty?pushVault():Promise.resolve();
 var t=setTimeout(done,3500);p.then(function(){clearTimeout(t);done()},function(){clearTimeout(t);done()})}
function deleteAccount(pass){var u=me();return derive(u,pass).then(function(d){if(d.auth!==N.auth)throw new Error("Incorrect password.");return authed("POST",API.del,{auth_hash:d.auth})}).then(function(j){if(j._s!==200)throw new Error(j.error||"Could not delete the account.");return wipeLocal()})}
D.addEventListener("visibilitychange",function(){if(!N.on)return;if(D.visibilityState==="hidden"){if(N.dirty)pushVault(true)}else{N.kick=true;loop();if(now()-N.lastPull>120000)pullVault();if(cur)netRead(cur)}});
W.addEventListener("pagehide",function(){if(N.on&&N.dirty)pushVault(true)});
/* photos for chat: shrink until the sealed message fits */
function readPhoto(f,cb){var u=URL.createObjectURL(f),im=new Image();im.onload=function(){var side=1024,q=.8,out="";for(var i=0;i<8;i++){var s=Math.min(1,side/Math.max(im.naturalWidth,im.naturalHeight)),cv=D.createElement("canvas");cv.width=Math.max(1,Math.round(im.naturalWidth*s));cv.height=Math.max(1,Math.round(im.naturalHeight*s));
   var x=cv.getContext("2d");x.fillStyle="#000";x.fillRect(0,0,cv.width,cv.height);x.drawImage(im,0,0,cv.width,cv.height);out=cv.toDataURL("image/jpeg",q);if(out.length<46000)break;side=Math.round(side*.8);q=Math.max(.5,q-.06)}
  URL.revokeObjectURL(u);if(out.length<46000)cb(out);else toast("That photo is too large to send")};im.onerror=function(){URL.revokeObjectURL(u);toast("That photo could not be read")};im.src=u}
/* ---------------------------------------------------------------- Apple-style setup: Welcome, Create Account, Sign In */
var OB={el:null,av:"",uEdited:false,chkT:0,chkSeq:0,avail:null};
function obSvg(){return'<svg viewBox="0 0 64 64" aria-hidden="true"><path fill="#fff" d="M32 12c-12.7 0-23 8.3-23 18.6 0 5.9 3.4 11.2 8.7 14.6-.4 3-1.8 5.9-4 8.1 4.2-.2 8.1-1.8 11.1-4.4 2.3.6 4.7.9 7.2.9 12.7 0 23-8.3 23-18.6S44.7 12 32 12z"/></svg>'}
function obMount(){if(OB.el)return OB.el;var el=D.createElement("div");el.className="im2-ov cm-ob";el.id="cm_ob";el.setAttribute("role","dialog");el.setAttribute("aria-modal","true");el.setAttribute("aria-label","Comms setup");D.body.appendChild(el);OB.el=el;D.documentElement.classList.add("cm-obon");return el}
function showOnboard(screen,o){o=o||{};var el=obMount();el.hidden=false;el.classList.remove("cm-out");var h="";
 if(screen==="welcome")h='<div class="cm-scr cm-welcome cm-in"><div class="cm-mid"><div class="cm-icon">'+obSvg()+'</div><h1>Welcome to Comms</h1><p class="cm-sub">Private messages with anyone on BLACKOUT.NETWORK. Only you and the people you write to can read them.</p></div>'
  +'<div class="cm-foot"><button class="cm-btn" type="button" data-go="create">Continue</button><button class="cm-link" type="button" data-go="signin">Already have an account? <b>Sign In</b></button></div></div>';
 if(screen==="create")h='<form class="cm-scr cm-create cm-in" id="cm_create" novalidate autocomplete="on"><div class="cm-top"><button class="cm-back" type="button" data-go="welcome" aria-label="Back">'+I.back+'</button></div><div class="cm-body"><h2>Create Your Account</h2>'
  +'<button class="cm-avpick" type="button" id="cm_av" aria-label="Add Photo"><span class="cm-avc" id="cm_avc">'+obAvInner()+'</span><span class="cm-avl" id="cm_avl">'+(OB.av?"Edit":"Add Photo")+'</span></button>'
  +'<div class="cm-group"><label class="cm-row"><span class="cm-sr">Name</span><input id="cm_name" name="name" type="text" placeholder="Name" autocomplete="name" autocapitalize="words" maxlength="32" enterkeyhint="next"></label>'
  +'<label class="cm-row cm-urow"><span class="cm-at" aria-hidden="true">@</span><span class="cm-sr">Username</span><input id="cm_user" name="username" type="text" placeholder="username" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" maxlength="20" enterkeyhint="next"><i class="cm-ustat" id="cm_ustat" aria-hidden="true"></i></label>'
  +'<label class="cm-row"><span class="cm-sr">Password</span><input id="cm_pass" name="password" type="password" placeholder="Password" autocomplete="new-password" minlength="8" maxlength="128" enterkeyhint="go"></label></div>'
  +'<p class="cm-hint" id="cm_uhint" aria-live="polite"></p><p class="cm-err" id="cm_err" role="alert"></p></div>'
  +'<div class="cm-foot"><button class="cm-btn" type="submit" id="cm_go" disabled>Continue</button><p class="cm-fine">At least 8 characters. Keep it somewhere safe: it can\u2019t be reset.</p></div></form>';
 if(screen==="signin")h='<form class="cm-scr cm-signin cm-in" id="cm_signin" novalidate autocomplete="on"><div class="cm-top"><button class="cm-back" type="button" data-go="welcome" aria-label="Back">'+I.back+'</button></div><div class="cm-body"><div class="cm-icon cm-sm">'+obSvg()+'</div><h2>Sign In to Comms</h2>'
  +'<div class="cm-group"><label class="cm-row cm-urow"><span class="cm-at" aria-hidden="true">@</span><span class="cm-sr">Username</span><input id="cm_suser" name="username" type="text" placeholder="username" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" maxlength="20" value="'+esc(o.u||"")+'" enterkeyhint="next"></label>'
  +'<label class="cm-row"><span class="cm-sr">Password</span><input id="cm_spass" name="password" type="password" placeholder="Password" autocomplete="current-password" maxlength="128" enterkeyhint="go"></label></div>'
  +'<p class="cm-err" id="cm_err" role="alert">'+esc(o.err||"")+'</p></div>'
  +'<div class="cm-foot"><button class="cm-btn" type="submit" id="cm_go">Sign In</button><button class="cm-link" type="button" data-go="create">New to Comms? <b>Create Account</b></button></div></form>';
 el.innerHTML=h;el.dataset.screen=screen;bindOnboard(screen)}
function obAvInner(){if(OB.av)return'<img src="'+OB.av+'" alt="">';var n=($("cm_name")&&$("cm_name").value)||"";return n.trim()?'<b>'+esc(initials(n))+'</b>':I.cam}
function suggestU(n){var s=String(n||"").toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g,"");return s.slice(0,20)}
function setUStat(st,msg){var i=$("cm_ustat"),h=$("cm_uhint");if(!i)return;i.className="cm-ustat"+(st?" cm-"+st:"");i.innerHTML=st==="ok"?I.check:st==="bad"?I.xs:st==="wait"?"<span class=\"cm-spin\"></span>":"";if(h){h.textContent=msg||"";h.className="cm-hint"+(st==="ok"?" cm-okt":st==="bad"?" cm-badt":"")}OB.avail=st==="ok"?$("cm_user").value:null;obValid()}
function checkU(auto){var inp=$("cm_user");if(!inp)return;var v=inp.value.trim().toLowerCase();if(inp.value!==v)inp.value=v;clearTimeout(OB.chkT);var seq=++OB.chkSeq;
 if(!v){setUStat("","");return}if(!USERX.test(v)){setUStat("bad",v.length<2?"At least 2 characters.":"Use letters, numbers, dots, dashes or underscores.");return}
 setUStat("wait","");OB.chkT=setTimeout(function(){api("GET",API.chk+"?username="+encodeURIComponent(v)).then(function(j){if(seq!==OB.chkSeq)return;
  if(j._s===200&&j.available){setUStat("ok","@"+v+" is available")}else if(j._s===200){if(auto&&!OB.uEdited&&(auto<6)){var base=v.replace(/\d+$/,"").slice(0,18);inp.value=base+(auto+1);checkU(auto+1);return}setUStat("bad","@"+v+" is taken")}else setUStat("bad",j.error||"Couldn\u2019t check right now.")})},auto?120:350)}
function obValid(){var b=$("cm_go");if(!b||OB.el.dataset.screen!=="create")return;var ok=!!OB.avail&&OB.avail===$("cm_user").value&&$("cm_pass").value.length>=8&&$("cm_name").value.trim().length>0;b.disabled=!ok}
function obBusy(b,on,label){if(!b)return;b.disabled=on;b.classList.toggle("cm-busy",on);if(on){b.dataset.l=b.textContent;b.innerHTML='<span class="cm-spin"></span>'+esc(label)}else if(b.dataset.l)b.textContent=b.dataset.l}
function bindOnboard(screen){var el=OB.el;el.querySelectorAll("[data-go]").forEach(function(b){b.addEventListener("click",function(){Snd.play("tap");showOnboard(b.dataset.go)})});
 if(screen==="welcome")setTimeout(function(){var b=el.querySelector(".cm-btn");if(b&&FINE)b.focus()},50);
 if(screen==="create"){var nm=$("cm_name"),us=$("cm_user"),pw=$("cm_pass");OB.uEdited=false;
  nm.addEventListener("input",function(){if(!OB.av)$("cm_avc").innerHTML=obAvInner();if(!OB.uEdited){us.value=suggestU(nm.value);checkU(us.value?1:0)}obValid()});
  us.addEventListener("input",function(){OB.uEdited=true;checkU(0)});pw.addEventListener("input",obValid);
  $("cm_av").addEventListener("click",function(){pickFile(function(f){cropper(f,function(u){if(!u)return;OB.av=u;$("cm_avc").innerHTML=obAvInner();$("cm_avl").textContent="Edit"})})});
  $("cm_create").addEventListener("submit",function(e){e.preventDefault();var b=$("cm_go");if(b.disabled)return;$("cm_err").textContent="";obBusy(b,true,"Setting Up\u2026");
   signUp({u:us.value.trim(),pass:pw.value,name:nm.value.trim(),av:OB.av}).then(function(){Snd.play("send");obDone()},function(er){obBusy(b,false);$("cm_err").textContent=er.message||"Something went wrong. Try again.";obValid()})});
  setTimeout(function(){nm.focus()},FINE?60:350)}
 if(screen==="signin"){var su=$("cm_suser"),sp=$("cm_spass");
  $("cm_signin").addEventListener("submit",function(e){e.preventDefault();var b=$("cm_go"),u=su.value.trim().toLowerCase().replace(/^@/,"");$("cm_err").textContent="";
   if(!USERX.test(u)||!sp.value){$("cm_err").textContent="Enter your username and password.";return}obBusy(b,true,"Signing In\u2026");
   signIn(u,sp.value).then(function(){obDone()},function(er){obBusy(b,false);$("cm_err").textContent=er.message||"Incorrect username or password.";sp.select()})});
  setTimeout(function(){(su.value?sp:su).focus()},FINE?60:350)}}
function obDone(){var el=OB.el;D.documentElement.classList.remove("cm-obon");el.classList.add("cm-out");OB.av="";setTimeout(function(){el.hidden=true;el.innerHTML=""},REDUCED?0:520);
 renderInbox();if(isPhone()){setPane("list",false);renderChat()}else{var v=visibleThreads();if(v.length)openThread(v[0].id,false);else renderChat()}}
function pickFile(cb){var inp=D.createElement("input");inp.type="file";inp.accept="image/*";inp.style.cssText="position:fixed;left:-9999px;top:0;opacity:0";D.body.appendChild(inp);
 inp.addEventListener("change",function(){var f=inp.files&&inp.files[0];setTimeout(function(){inp.remove()},0);if(f)cb(f)});inp.click()}
/* Move and Scale: circular crop, drag to move, pinch / scroll to zoom */
function cropper(file,cb){var url=URL.createObjectURL(file),im=new Image();im.onerror=function(){URL.revokeObjectURL(url);toast("That photo could not be read");cb("")};
 im.onload=function(){var ov=D.createElement("div");ov.className="im2-ov cm-crop";ov.innerHTML='<div class="cm-crop-t">Move and Scale</div><div class="cm-crop-stage"><img alt="" draggable="false"><div class="cm-crop-mask"></div></div><div class="cm-crop-bar"><button class="cm-btn cm-ghost" type="button" data-x>Cancel</button><button class="cm-btn" type="button" data-ok>Choose</button></div>';
  D.body.appendChild(ov);var st=ov.querySelector(".cm-crop-stage"),img=st.querySelector("img");img.src=url;var B=Math.min(W.innerWidth-48,340);st.style.setProperty("--b",B+"px");
  var iw=im.naturalWidth,ih=im.naturalHeight,s0=B/Math.min(iw,ih),z=1,x=0,y=0,pts={},g=null;
  function lim(){var w=iw*s0*z,h=ih*s0*z,mx=Math.max(0,(w-B)/2),my=Math.max(0,(h-B)/2);x=clamp(x,-mx,mx);y=clamp(y,-my,my)}
  function draw(){lim();img.style.width=iw*s0+"px";img.style.height=ih*s0+"px";img.style.transform="translate(-50%,-50%) translate3d("+x+"px,"+y+"px,0) scale("+z+")"}draw();
  requestAnimationFrame(function(){ov.classList.add("cm-on")});
  st.addEventListener("pointerdown",function(e){st.setPointerCapture&&st.setPointerCapture(e.pointerId);pts[e.pointerId]={x:e.clientX,y:e.clientY};g=null});
  st.addEventListener("pointermove",function(e){var p=pts[e.pointerId];if(!p)return;var ids=Object.keys(pts);
   if(ids.length===1){x+=e.clientX-p.x;y+=e.clientY-p.y}else if(ids.length>=2){var a=pts[ids[0]],b=pts[ids[1]];p.x=e.clientX;p.y=e.clientY;var d=Math.hypot(a.x-b.x,a.y-b.y);if(g)z=clamp(z*d/g,1,5);g=d;draw();return}
   p.x=e.clientX;p.y=e.clientY;draw()});
  function up(e){delete pts[e.pointerId];g=null}st.addEventListener("pointerup",up);st.addEventListener("pointercancel",up);
  st.addEventListener("wheel",function(e){e.preventDefault();z=clamp(z*(e.deltaY<0?1.08:.93),1,5);draw()},{passive:false});
  function close(v){ov.classList.remove("cm-on");setTimeout(function(){ov.remove();URL.revokeObjectURL(url)},REDUCED?0:300);cb(v)}
  ov.querySelector("[data-x]").addEventListener("click",function(){close("")});
  ov.querySelector("[data-ok]").addEventListener("click",function(){var sc=s0*z,sw=B/sc,sx=iw/2-x/sc-sw/2,sy=ih/2-y/sc-sw/2,size=192,q=.85,out="";
   for(var i=0;i<6;i++){var cv=D.createElement("canvas");cv.width=cv.height=size;var c2=cv.getContext("2d");c2.fillStyle="#000";c2.fillRect(0,0,size,size);c2.imageSmoothingQuality="high";c2.drawImage(im,sx,sy,sw,sw,0,0,size,size);out=cv.toDataURL("image/jpeg",q);if(out.length<20000)break;q-=.1;if(q<.5){size=Math.round(size*.8);q=.8}}
   close(out)})};im.src=url}
/* ---------------------------------------------------------------- Account sheet (profile, sign out, delete) */
function accountSheet(){sheet({title:"Account",render:function(a){function draw(){var m=meContact();
   a.body.innerHTML='<div class="im2-hero"><button class="im2-heroav" type="button" data-photo aria-label="Change your photo">'+avatar(m)+'<span class="im2-camb">'+I.cam+'</span></button><h3>'+esc(m.name)+'</h3><p>@'+esc(me())+'</p></div>'
    +'<div class="im2-form"><label>Name</label><input name="n" value="'+esc(m.name)+'" maxlength="32" autocomplete="name"></div>'
    +'<div class="im2-card"><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="savename">Save Name</button>'+(m.photo?'<button class="im2-cellbtn im2-cl im2-danger" type="button" data-a="rmphoto">Remove Photo</button>':"")+'</div>'
    +'<p class="im2-fnote">People find you by @'+esc(me())+' or your name. Your messages are end-to-end encrypted and synced to every device you sign in on.</p>'
    +'<div class="im2-card"><button class="im2-cellbtn im2-cl im2-blue" type="button" data-a="out">Sign Out</button></div>'
    +'<div class="im2-card"><button class="im2-cellbtn im2-cl im2-danger" type="button" data-a="del">Delete Account</button></div>'}
  draw();a.body.addEventListener("click",function(e){if(e.target.closest("[data-photo]")){pickFile(function(f){cropper(f,function(u){if(!u)return;S.me.av=u;save();applyMe();publishDir();draw();toast("Photo updated")})});return}
   var b=e.target.closest("[data-a]");if(!b)return;var act=b.dataset.a;
   if(act==="savename"){var v=a.body.querySelector("[name=n]").value.trim().slice(0,32);if(!v){toast("Add a name");return}S.me.name=v;N.acct.name=v;saveAcct();save();applyMe();publishDir();draw();toast("Name saved")}
   else if(act==="rmphoto"){S.me.av="";save();applyMe();publishDir();draw();toast("Photo removed")}
   else if(act==="out")confirmSheet("Sign out of Comms?","Your conversations stay in your account. Sign in again on any device.","Sign Out",function(){signOut()})
   else if(act==="del")deleteSheet()})}})}
function deleteSheet(){sheet({title:"Delete Account",short:true,right:{t:"Delete",pri:true,fn:function(a){var pw=a.body.querySelector("input").value;if(!pw){toast("Enter your password");return}
   var er=a.body.querySelector(".cm-err");er.textContent="";deleteAccount(pw).then(function(){location.replace(location.pathname)},function(x){er.textContent=x.message})}},
  render:function(a){a.body.innerHTML='<p class="im2-fnote" style="margin-top:4px">This permanently deletes @'+esc(me())+' and its conversations. Enter your password to confirm.</p><div class="im2-form"><label>Password</label><input type="password" autocomplete="current-password" maxlength="128"></div><p class="cm-err" role="alert"></p>';setTimeout(function(){a.body.querySelector("input").focus()},380)}})}
/* ---------------------------------------------------------------- people search (New Message, Add Contact) */
var srT=0,srSeq=0;function searchPeople(q,cb){clearTimeout(srT);var s=++srSeq;q=q.trim().replace(/^@/,"");if(!q){cb([]);return}srT=setTimeout(function(){authed("GET",API.search+"?limit=12&q="+encodeURIComponent(q)).then(function(j){if(s!==srSeq)return;cb((j.users||[]).filter(function(x){return x.username!==me()&&x.ready}))})},180)}
function boot(){wipeOld();if(!SUB){showOnboard("welcome");return}
 loadKeys().then(function(ok){if(ok){N.acct.sid=N.acct.sid||sid();useStateFor(N.acct.u);renderInbox();startSession().then(function(){var m=/#t=([^&]+)/.exec(location.hash),st=m?TH(decodeURIComponent(m[1])):null;if(st)openThread(st.id,false);else if(!isPhone()){var v=visibleThreads();if(v.length)openThread(v[0].id,false)}})}
  else{var a=lsGet(AKEY);if(a&&a.u){lsDel(AKEY);showOnboard("signin",{u:a.u})}else showOnboard("welcome")}})}
