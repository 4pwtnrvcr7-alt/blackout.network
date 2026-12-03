import os, sys, json, time, urllib.request
from playwright.sync_api import sync_playwright
BASE = os.environ.get("BASE", "http://127.0.0.1:8799"); CODE = os.environ["COMMS_INVITE_CODE"]
OUT = "/tmp/comms-delivery-qa"; RUN = str(int(time.time()))[-5:]
EL, MT, LT = "elontest" + RUN, "matttest" + RUN, "latetest" + RUN
fails = []
def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name); 
    if not ok: fails.append(name)

def newctx(br, **kw):
    ctx = br.new_context(**kw)
    r = ctx.request.post(BASE + "/comms/invite", data=json.dumps({"code": CODE}), headers={"Content-Type": "application/json"})
    assert r.status == 200, r.status
    return ctx
def go(page):
    page.goto(BASE + "/comms"); page.add_style_tag(content="#bn-menu,.bn-drawer{display:none!important}")
def signup(page, user, display):
    go(page); page.wait_for_selector("#onb_name", state="visible", timeout=20000)
    page.fill("#onb_name", user); page.fill("#onb_pw1", "pw-" + user + "-9x"); page.fill("#onb_nick", display)
    page.click("#onb_go"); page.wait_for_selector("#cl_onb", state="hidden", timeout=30000)
    page.wait_for_function("window.__ok||true")
def lookup(user):
    req = urllib.request.Request(BASE + "/comms/auth/lookup?username=" + user)
    req.add_header("Cookie", "")  # placeholder
def ready(ctx, user, timeout=20):
    t = time.time()
    while time.time() - t < timeout:
        j = ctx.request.get(BASE + "/comms/auth/lookup?username=" + user).json()
        if j.get("ready"): return j
        time.sleep(0.5)
    return j
def has(page, text, timeout=15):
    try: page.wait_for_function("t => document.body.innerText.includes(t)", arg=text, timeout=timeout * 1000); return True
    except Exception: return False
def search_and_send(page, query, user, text, disp=None):
    page.fill("#cl_q", query)
    page.wait_for_selector('#cl_list [data-user="%s"]' % user, timeout=15000)
    page.click('#cl_list [data-user="%s"]' % user)
    page.wait_for_selector("#cl_in", state="visible", timeout=15000)
    if disp: page.wait_for_function("t => document.querySelector('#cl_thead, #cl_thread').innerText.includes(t) && document.querySelector('#cl_q').value===''", arg=disp, timeout=15000)
    page.fill("#cl_in", text); page.keyboard.press("Enter")
    if not has(page, text, 8): page.click("#cl_send")
def open_thread(page, name):
    page.click('#cl_list :text("%s")' % name)

with sync_playwright() as p:
    br = p.chromium.launch()
    A = newctx(br, viewport={"width": 1440, "height": 900}); pa = A.new_page()
    B = newctx(br, viewport={"width": 1440, "height": 900}); pb = B.new_page()
    D = newctx(br, viewport={"width": 1440, "height": 900}); pd = D.new_page()
    for pg in (pa, pb, pd): pg.on("pageerror", lambda e: print("PAGEERR", e))
    signup(pa, EL, "Elon Test"); signup(pb, MT, "Matt Test"); signup(pd, LT, "Late Test")
    mt_pub = ready(B, MT); check("directory ready: matttest", bool(mt_pub.get("ready"))); check("directory ready: elontest", bool(ready(A, EL).get("ready")))
    ld = ready(D, LT); check("directory ready: latetest", bool(ld.get("ready")))
    # Scenario 1
    search_and_send(pa, "MattTest", MT, "Hello from Elon")
    check("S1 Elon sees own message", has(pa, "Hello from Elon", 8))
    ok = has(pb, "Hello from Elon", 20); check("S1 Matt receives 'Hello from Elon' without reload", ok)
    pa.screenshot(path=OUT + "/desktop_elon.png"); pb.screenshot(path=OUT + "/desktop_matt.png")
    # Scenario 4 part 1: Matt replies
    if ok:
        open_thread(pb, "Elon Test") if not pb.query_selector("#cl_in:visible") else None
        pb.fill("#cl_in", "Got it"); pb.keyboard.press("Enter")
        check("S4 Elon receives 'Got it'", has(pa, "Got it", 20))
    # Scenario 2: Late closes tab, Elon starts a brand-new search chat
    pd.close()
    search_and_send(pa, "Late Test", LT, "Sent while offline", "Late Test")
    time.sleep(2)
    pd2 = D.new_page(); pd2.on("pageerror", lambda e: print("PAGEERR", e)); go(pd2)
    got = has(pd2, "Elon Test", 25) or has(pd2, "Sent while offline", 5)
    check("S2 Late reopens: invite arrives (thread appears)", got)
    try:
        pd2.click('#cl_list :text("Elon Test")', timeout=5000)
    except Exception: pass
    r = has(pd2, "Sent while offline", 20); check("S2 Late backfills 'Sent while offline'", r)
    if not r:
        print("DIAG late list:", repr(pd2.inner_text("#cl_list")[:200]), "thread:", repr(pd2.inner_text("#cl_thread")[:300])); print("DIAG elon thread:", repr(pa.inner_text("#cl_thread")[:300]))
    # also: existing thread, recipient tab closed, message after reopen
    pb.close(); pa_msg = "Sent to closed tab"
    pa.click('#cl_list :text("Matt Test")'); time.sleep(0.5)
    pa.fill("#cl_in", pa_msg); pa.keyboard.press("Enter"); time.sleep(1)
    pb2 = B.new_page(); go(pb2)
    try: pb2.click('#cl_list :text("Elon Test")', timeout=15000)
    except Exception: pass
    check("S2b Matt reopens and gets existing-thread message", has(pb2, pa_msg, 20))
    # Scenario 3: second device
    C = newctx(br, viewport={"width": 1180, "height": 820}); pc = C.new_page(); pc.on("pageerror", lambda e: print("PAGEERR", e))
    go(pc); pc.wait_for_selector("#onb_t_in", timeout=20000); pc.click("#onb_t_in")
    pc.fill("#onb_iu", MT); pc.fill("#onb_ip", "pw-" + MT + "-9x"); pc.click("#onb_in_go")
    pc.wait_for_selector("#cl_onb", state="hidden", timeout=40000)
    time.sleep(6)
    after = ready(C, MT)
    check("S3 second device keeps the same directory key", after.get("dh", {}).get("x") == mt_pub.get("dh", {}).get("x") and after.get("inbox_code") == mt_pub.get("inbox_code"))
    pa.click('#cl_list :text("Matt Test")'); time.sleep(0.5)
    pa.fill("#cl_in", "Message to second device"); pa.keyboard.press("Enter")
    try: pc.click('#cl_list :text("Elon Test")', timeout=8000)
    except Exception: pass
    check("S3 second device receives 'Message to second device'", has(pc, "Message to second device", 25))
    try: pb2.click('#cl_list :text("Elon Test")', timeout=3000)
    except Exception: pass
    check("S3 first device still receives it", has(pb2, "Message to second device", 25))
    # Scenario 4: reply from second device
    try:
        pc.fill("#cl_in", "Got it from iPad"); pc.keyboard.press("Enter")
    except Exception as e: print(e)
    check("S4 Elon receives reply from second device", has(pa, "Got it from iPad", 20))
    pc.screenshot(path=OUT + "/iphone_matt_second_device.png")
    # fresh chat started by the SECOND device (search-initiated) to Elon-side newcomer: Late -> Matt via device C
    search_and_send(pc, "Late Test", LT, "From second device search", "Late Test")
    check("S3b Late receives chat started from second device", has(pd2, "From second device search", 20) or (pd2.click('#cl_list :text("Matt Test")') is None and has(pd2, "From second device search", 20)))
    br.close()
print("FAILS:", fails); sys.exit(1 if fails else 0)
