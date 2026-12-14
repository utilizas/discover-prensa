"""Comprueba las URL candidatas de tools/candidates.yaml y escribe un informe JSON.

Uso: python tools/check_feeds.py tools/candidates.yaml tools/check_report.json
"""
import json, sys, time, calendar
from concurrent.futures import ThreadPoolExecutor
import requests, feedparser, yaml

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36 discover-prensa/0.1"

def probe(url):
    t0 = time.time()
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8"}, timeout=20)
    except Exception as e:
        return {"url": url, "ok": False, "err": type(e).__name__ + ": " + str(e)[:120]}
    res = {"url": url, "status": r.status_code, "bytes": len(r.content), "ms": int((time.time() - t0) * 1000)}
    if r.status_code != 200:
        res.update(ok=False, err=f"HTTP {r.status_code}")
        return res
    d = feedparser.parse(r.content)
    n = len(d.entries)
    newest = None
    for e in d.entries:
        tt = e.get("published_parsed") or e.get("updated_parsed")
        if tt:
            ts = calendar.timegm(tt)
            newest = max(newest or 0, ts)
    age_h = round((time.time() - newest) / 3600, 1) if newest else None
    imgs = sum(1 for e in d.entries if e.get("media_content") or e.get("media_thumbnail") or any(l.get("type", "").startswith("image") for l in e.get("links", [])))
    res.update(ok=n > 0, n=n, newest_age_h=age_h, with_image=imgs,
               first=(d.entries[0].get("title", "")[:90] if n else None),
               bozo=bool(d.bozo) and n == 0)
    if n == 0:
        res["err"] = "sin entradas"
    return res

def check_feed(src, feed):
    tried = []
    for u in feed["urls"]:
        p = probe(u)
        tried.append(p)
        if p.get("ok"):
            break
        if p.get("status") == 403 and len(tried) == 1:
            # puede ser veto del proxy de este entorno: no insistir con el mismo host
            pass
    best = next((p for p in tried if p.get("ok")), None)
    return {"id": src["id"], "name": src["name"], "lang": src["lang"], "section": feed["section"],
            "ok": bool(best), "chosen": best, "tried": tried}

def main(cand, out):
    sources = yaml.safe_load(open(cand))
    jobs = [(s, f) for s in sources for f in s["feeds"]]
    with ThreadPoolExecutor(10) as ex:
        results = list(ex.map(lambda sf: check_feed(*sf), jobs))
    json.dump(results, open(out, "w"), ensure_ascii=False, indent=1)
    ok = sum(r["ok"] for r in results)
    print(f"feeds OK {ok}/{len(results)}")
    for r in results:
        c = r["chosen"]
        if r["ok"]:
            print(f"OK   {r['id']:16} {r['section']:13} n={c['n']:<4} age={c['newest_age_h']}h img={c['with_image']} {c['url']}")
        else:
            errs = "; ".join(f"{p.get('err','?')}" for p in r["tried"])
            print(f"FAIL {r['id']:16} {r['section']:13} {errs}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
