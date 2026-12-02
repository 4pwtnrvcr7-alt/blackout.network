""" /wire Sound / Muted pill (Matt t257u, CD-33). Run: cd app && python3 -m unittest tests.test_wire_sound_pill -v """
import os, re, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_timeline as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    return open(os.path.join(ROOT, *parts), encoding="utf-8").read()


class SoundPillMarkup(unittest.TestCase):
    def setUp(self):
        self.html = W.page_html()
        self.css = _read("wire_timeline_static", "app.css")
        self.js = _read("wire_timeline_static", "app.js")
        self.py = _read("wire_timeline.py")

    def test_full_pill_button_in_header(self):
        h = self.html
        self.assertIn('id="tl_soundb"', h)
        self.assertIn('class="tl-snd"', h)
        self.assertIn('aria-pressed="true"', h)  # sound on by default
        self.assertIn("Sound is on. Tap to mute", h)
        self.assertIn("tl-snd-on", h)
        self.assertIn("tl-snd-off", h)
        self.assertIn('class="tl-snd-lab">Sound</span>', h)
        # sits in the header cluster with the menu, not in the filter row
        self.assertIn('class="w2-bar-end"', h)
        self.assertLess(h.index('id="tl_soundb"'), h.index('id="w2_open"'))
        self.assertLess(h.index('id="w2_bar"'), h.index('id="tl_soundb"'))
        self.assertLess(h.index("</header>"), h.index('id="tl_ref"'))
        self.assertNotIn('id="tl_soundb"', h[h.index('id="tl_ctl"'):])

    def test_full_pill_styling(self):
        c = self.css
        self.assertIn(".tl-snd{", c)
        blk = c[c.index(".tl-snd{"):c.index(".tl-snd{") + 500]
        self.assertIn("border-radius:9999px", blk)
        self.assertIn("backdrop-filter:blur(16px)", blk)
        self.assertIn("background:rgba(8,10,18,.72)", blk)
        self.assertIn("border:1px solid rgba(240,240,250,.14)", blk)
        self.assertIn(".tl-snd[aria-pressed=false] .tl-snd-off{display:block}", c)
        self.assertIn("height:44px;min-height:44px", c)
        self.assertIn('html[data-theme="light"] .tl-snd', c)
        self.assertIn("html[data-contrast=\"high\"] .tl-snd", c)
        self.assertIn("body.tl-th-hc .tl-snd", c)
        # no rounded-rectangle radius on the sound pill itself
        self.assertNotRegex(blk, r"border-radius:\s*(0|4px|8px|12px|16px)")

    def test_localstorage_sync_keys(self):
        j = self.js
        self.assertIn('localStorage.setItem("bn_wire_sound","0")', j)
        self.assertIn('localStorage.setItem("bn_wire_mute","1")', j)
        self.assertIn('localStorage.setItem("bn_wire_sound","1")', j)
        self.assertIn('localStorage.setItem("bn_wire_mute","0")', j)
        self.assertIn('localStorage.getItem("bn_wire_sound")', j)
        self.assertIn('localStorage.getItem("bn_wire_mute")', j)
        self.assertIn('addEventListener("storage"', j)
        self.assertIn("function setMuted(on)", j)
        self.assertIn("function setSound(on)", j)
        self.assertIn("function paintSound()", j)
        self.assertIn('lab.textContent=on?"Sound":"Muted"', j)
        self.assertIn("Sound is muted. Tap to turn it on", j)

    def test_new_content_chime_hook(self):
        j = self.js
        self.assertIn("function arriveChime()", j)
        self.assertIn("function arrive(arr,silent)", j)
        self.assertIn("if(!silent&&W.BNWireSound&&BNWireSound.arriveChime)BNWireSound.arriveChime()", j)
        # the 1-2-3 stems match the Heat Map follow-in pulses
        self.assertIn('["w1","w2","w3"].forEach', j)
        self.assertIn("i*0.14", j)
        # manual refresh stays silent (pull-to-refresh already plays the completion stem)
        self.assertIn("n=arrive(newer,true)", j)
        # first paint never goes through arrive()
        self.assertNotIn("arrive(", j[j.index("function adoptBoot"):j.index("function dropSsr()")])
        self.assertNotIn("arrive(", j[j.index("function loadOlder()"):j.index("function adoptBoot")])

    def test_mute_stops_current_and_crit_tones(self):
        j = self.js
        self.assertIn("function stopAll()", j)
        self.assertIn("if(typeof critStopTone===\"function\")critStopTone()", j)
        self.assertIn("critMuted(){try{if(W.BN_CRIT_OFF||W.BN_CRIT_MUTE)return true", j)
        self.assertIn('localStorage.getItem("bn_wire_sound")', j[j.index("function critMuted()"):j.index("function critCtx()")])
        self.assertIn('localStorage.getItem("bn_wire_mute")', j[j.index("function critMuted()"):j.index("function critCtx()")])
        self.assertIn("W.BNWireSound={muted:muted,setMuted:setMuted", j)
        self.assertIn("W.BN_PTR_STOP=stopAll", j)

    def test_ios_unlock_on_pill_tap(self):
        j = self.js
        self.assertIn("if(W.BNWireSound&&W.BNWireSound.wake)W.BNWireSound.wake()", j)
        self.assertIn('id="tl_soundb"', self.html)


# tighten the last assertion in a clearer test
class SoundPillUnlock(unittest.TestCase):
    def test_wake_listeners_and_pill_click(self):
        js = _read("wire_timeline_static", "app.js")
        self.assertIn('d.addEventListener("touchstart"', js)
        self.assertIn('d.addEventListener("click"', js)
        self.assertIn("function wake()", js)
        self.assertIn('btn.addEventListener("click",function(){if(W.BNWireSound&&W.BNWireSound.wake)W.BNWireSound.wake()', js)
        self.assertIn("webkitAudioContext", js)
