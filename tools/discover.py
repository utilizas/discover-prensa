import sys, re, requests, feedparser, time, calendar
from urllib.parse import urljoin
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
COMMON=["/feed/","/rss/","/rss.xml","/feed","/rss","/index.xml","/atom.xml","/feeds/rss.xml","/rss/portada.xml"]
def get(u):
    try: return requests.get(u,headers={"User-Agent":UA},timeout=20)
    except Exception as e: return None
def check(u):
    r=get(u)
    if not r or r.status_code!=200: return None
    d=feedparser.parse(r.content)
    if not d.entries: return None
    ts=[calendar.timegm(e.get('published_parsed') or e.get('updated_parsed')) for e in d.entries if (e.get('published_parsed') or e.get('updated_parsed'))]
    age=round((time.time()-max(ts))/3600,1) if ts else None
    return (u,len(d.entries),age, d.feed.get('title','')[:50])
def discover(home):
    r=get(home); cands=[]
    if r is not None:
        print("  home status", r.status_code, len(r.content))
        if r.status_code==200:
            for m in re.finditer(r'<link[^>]+>', r.text, re.I):
                tag=m.group(0)
                if re.search(r'type=["\']application/(rss|atom)\+xml', tag, re.I):
                    h=re.search(r'href=["\']([^"\']+)', tag)
                    if h: cands.append(urljoin(home,h.group(1)))
    cands += [urljoin(home,p) for p in COMMON]
    seen=set(); out=[]
    for c in cands:
        if c in seen: continue
        seen.add(c); res=check(c)
        if res: out.append(res)
        if len(out)>=4: break
    return out
for home in sys.argv[1:]:
    print(home)
    for x in discover(home): print("   ", x)
