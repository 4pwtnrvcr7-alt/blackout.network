import sys
exec(open('e2e.py').read().split("with sync_playwright() as p:")[0])
LG = "legacy" + RUN
def signin(br, user, pw, vp={"width": 1180, "height": 820}):
    C = newctx(br, viewport=vp); pc = C.new_page(); go(pc); pc.wait_for_selector("#onb_t_in", timeout=20000); pc.click("#onb_t_in")
    pc.fill("#onb_iu", user); pc.fill("#onb_ip", pw); pc.click("#onb_in_go"); pc.wait_for_selector("#cl_onb", state="hidden", timeout=40000)
    return C, pc
with sync_playwright() as p:
    br = p.chromium.launch()
    A = newctx(br, viewport={"width": 1440, "height": 900}); pa = A.new_page(); signup(pa, EL, "Elon Test")
    L0 = newctx(br); pl = L0.new_page(); signup(pl, LG, "Legacy Test"); time.sleep(3)
    # downgrade the account to a pre-directory vault: no ECDH key, no inbox, and an empty directory entry
    res = pl.evaluate("""async () => {
      const S = window.BNComms.state, te = new TextEncoder();
      const prof = Object.assign({}, S.prof); delete prof.inbox;
      const ident = {jwk: S.ident.jwk, x: S.ident.x, y: S.ident.y, created: S.ident.created || 0};
      const snap = {v:1, created: Date.now(), profile: prof, identity: ident, conversations: [], messages: [], contacts: []};
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const ct = new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM', iv}, S.acct.vk, te.encode(JSON.stringify(snap))));
      const b64 = u => btoa(String.fromCharCode(...u));
      const r = await fetch('/comms/auth/vault', {method:'PUT', headers:{'Content-Type':'application/json','Authorization':'Bearer '+S.acct.token}, body: JSON.stringify({vault_iv:b64(iv), vault_ct:b64(ct)}), credentials:'same-origin'});
      return r.status; }""")
    print("legacy vault PUT", res); pl.close(); L0.close()
    pw = "pw-" + LG + "-9x"
    C1, p1 = signin(br, LG, pw); time.sleep(6)       # "iPhone"
    C2, p2 = signin(br, LG, pw); time.sleep(6)       # "iPad"
    d = ready(A, LG); print("directory inbox", d.get("inbox_code"))
    search_and_send(pa, "Legacy Test", LG, "Hi legacy", "Legacy Test")
    r1 = has(p1, "Hi legacy", 20); r2 = has(p2, "Hi legacy", 20)
    check("LEGACY iPhone-side device receives", r1); check("LEGACY iPad-side device receives", r2)
    # phase 2: the iPad ends up holding its OWN key pair (stale/diverged local state), then both devices are used
    p2.evaluate("""async () => {
      const kp = await crypto.subtle.generateKey({name:'ECDH', namedCurve:'P-256'}, true, ['deriveKey']);
      const j = await crypto.subtle.exportKey('jwk', kp.privateKey);
      const db = await new Promise((res, rej) => { const q = indexedDB.open('bn_comms_v1', 1); q.onsuccess = () => res(q.result); q.onerror = rej; });
      const get = (st) => new Promise(r => { const q = db.transaction(st).objectStore(st).get('me'); q.onsuccess = () => r(q.result); });
      const put = (st, v) => new Promise(r => { const t = db.transaction(st, 'readwrite'); t.objectStore(st).put(v, 'me'); t.oncomplete = r; });
      const id = await get('identity'); id.dh = {kty:j.kty, crv:j.crv, x:j.x, y:j.y, d:j.d, ext:true}; delete id.legacy; await put('identity', id);
      const pr = await get('profile'); pr.inbox = 'BN-ZZZZ-ZZZZ-ZZZZ-ZZZZ'.replace(/Z/g, () => 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'[Math.floor(Math.random()*31)]); await put('profile', pr); }""")
    p2.reload(); p2.add_style_tag(content="#bn-menu,.bn-drawer{display:none!important}"); time.sleep(10)
    d2 = ready(A, LG); print("directory inbox after iPad reload", d2.get("inbox_code"), "same as before:", d2.get("inbox_code") == d.get("inbox_code"))
    E2 = newctx(br, viewport={"width": 1440, "height": 900}); pe = E2.new_page(); signup(pe, EL + "b", "Elon Two")
    search_and_send(pe, "Legacy Test", LG, "New chat after divergence", "Legacy Test")
    r3 = has(p1, "New chat after divergence", 25); r4 = has(p2, "New chat after divergence", 25)
    check("DIVERGED first device receives new chat", r3); check("DIVERGED second device receives new chat", r4)
    br.close()
print("FAILS:", fails)
