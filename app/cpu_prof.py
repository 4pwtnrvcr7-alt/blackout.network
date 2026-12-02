"""Per-thread CPU profile of the public web node, written to the app log (Dec 2 2026, CD-26).

The 1c-2g web instance sits at ~1.0 CPU and nothing in the logs says which thread burns it. Every BN_CPU_PROF_S seconds
(default 300) this logs one line per busy thread (CPU seconds and % of one core over the window, from /proc/self/task/*/stat),
the CPU of request threads that already ended, and the hottest Python stacks of threads that were actually on the CPU when sampled
(BN_CPU_PROF_HZ samples a second, default 2). Read-only: no file writes, no network, no public endpoint. Kill switch: BN_CPU_PROF=0."""
import os, re, sys, time, threading, collections

TCK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
ST = {"started": False, "last": None}

def on():
    return os.environ.get("BN_CPU_PROF", "1") != "0" and os.path.isdir("/proc/self/task")

def _stat_cpu(path):
    try:
        with open(path) as f: s = f.read()
        p = s[s.rfind(")") + 2:].split()
        return (int(p[11]) + int(p[12])) / TCK
    except Exception:
        return None

def _tasks():
    out = {}
    try: tids = os.listdir("/proc/self/task")
    except Exception: return out
    for t in tids:
        v = _stat_cpu(f"/proc/self/task/{t}/stat")
        if v is not None: out[int(t)] = v
    return out

def _norm(name):
    return re.sub(r"\d+", "N", name or "?")[:48]

def _stack(fr, depth=4):
    parts = []
    while fr is not None and len(parts) < depth:
        c = fr.f_code
        parts.append(f"{os.path.basename(c.co_filename)}:{c.co_name}:{fr.f_lineno}")
        fr = fr.f_back
    return " < ".join(parts)

def _run():
    every = max(30, int(os.environ.get("BN_CPU_PROF_S", "300") or 300))
    hz = min(10.0, max(0.2, float(os.environ.get("BN_CPU_PROF_HZ", "2") or 2)))
    me = threading.get_ident()
    p0 = _stat_cpu("/proc/self/stat") or 0.0; w0 = time.time()
    t_start = _tasks(); prev = dict(t_start)
    names = {}
    stacks = collections.Counter(); busy_n = collections.Counter(); samples = 0
    while True:
        time.sleep(1.0 / hz)
        try:
            cur = _tasks(); samples += 1
            by_native = {th.native_id: th for th in threading.enumerate() if getattr(th, "native_id", None)}
            frames = None
            for tid, cpu in cur.items():
                th = by_native.get(tid)
                if th is not None: names[tid] = th.name
                if cpu - prev.get(tid, cpu) > 0 and th is not None and th.ident != me:
                    if frames is None: frames = sys._current_frames()
                    fr = frames.get(th.ident)
                    nm = _norm(th.name)
                    busy_n[nm] += 1
                    if fr is not None: stacks[(nm, _stack(fr))] += 1
            prev = cur
            if time.time() - w0 < every: continue
            p1 = _stat_cpu("/proc/self/stat") or 0.0; w1 = time.time(); win = max(1e-6, w1 - w0)
            per = collections.Counter()
            for tid, cpu in cur.items():
                d = cpu - t_start.get(tid, 0.0 if tid not in t_start else cpu)
                if d > 0: per[_norm(names.get(tid, f"tid{tid}"))] += d
            live = sum(per.values()); total = p1 - p0
            ended = max(0.0, total - live)
            top = ", ".join(f"{n}={round(s, 1)}s/{round(100 * s / win)}%" for n, s in per.most_common(14))
            print(f"cpu_prof: window {round(win)}s process {round(total, 1)}s = {round(100 * total / win)}% of 1 core; "
                  f"ended threads (requests) {round(ended, 1)}s = {round(100 * ended / win)}%; live threads: {top}", flush=True)
            hot = "; ".join(f"[{n}] {s} x{c}" for (n, s), c in stacks.most_common(12))
            print(f"cpu_prof: busy samples {sum(busy_n.values())}/{samples} by thread {dict(busy_n.most_common(10))}; hot stacks: {hot}"[:6000], flush=True)
            try:
                wt = sys.modules.get("wire_timeline")
                if wt is not None:
                    w = wt._WARM
                    print(f"cpu_prof: warm builds={w.get('builds')} build_s={w.get('build_s')} idle_skips={w.get('idle_skips')} requested_pages={len(wt._PA)} "
                          f"qcache={wt._QC_ST} entries={len(wt._QC)}", flush=True)
                    w["builds"] = 0; w["build_s"] = 0.0; w["idle_skips"] = 0
            except Exception:
                pass
            ST["last"] = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cpu_pct": round(100 * total / win), "ended_pct": round(100 * ended / win),
                          "top": [(n, round(s, 1)) for n, s in per.most_common(14)]}
            p0, w0, t_start = p1, w1, cur
            stacks.clear(); busy_n.clear(); samples = 0
        except Exception as ex:
            print("cpu_prof:", str(ex)[:200], flush=True); time.sleep(30)

def start():
    if ST["started"] or not on(): return False
    ST["started"] = True
    threading.Thread(target=_run, name="bn-cpu-prof", daemon=True).start()
    return True
