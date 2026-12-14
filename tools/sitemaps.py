import sys, re, requests, time
from lxml import etree
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
NS={'sm':'http://www.sitemaps.org/schemas/sitemap/0.9','news':'http://www.google.com/schemas/sitemap-news/0.9','image':'http://www.google.com/schemas/sitemap-image/1.1'}
def get(u):
    try: return requests.get(u,headers={"User-Agent":UA},timeout=20)
    except Exception: return None
def parse_news(u, depth=0):
    r=get(u)
    if not r or r.status_code!=200: return f"HTTP {getattr(r,'status_code',None)}"
    try: root=etree.fromstring(r.content)
    except Exception as e: return "xml err"
    if root.tag.endswith('sitemapindex'):
        locs=[l.text for l in root.findall('.//sm:loc',NS)]
        news=[l for l in locs if 'news' in l.lower()] or locs[:1]
        return {"index":len(locs), "follow": news[:2], "sub": parse_news(news[0],depth+1) if news and depth<1 else None}
    urls=root.findall('sm:url',NS)
    titled=[u for u in urls if u.find('news:news/news:title',NS) is not None]
    first=titled[0].find('news:news/news:title',NS).text if titled else (urls[0].find('sm:loc',NS).text if urls else None)
    date=(titled[0].find('news:news/news:publication_date',NS).text if titled else None)
    img=sum(1 for u in urls if u.find('image:image',NS) is not None)
    return {"urls":len(urls),"news_titled":len(titled),"img":img,"first":(first or '')[:70],"date":date}
for home in sys.argv[1:]:
    r=get(home.rstrip('/')+'/robots.txt')
    sms=re.findall(r'(?im)^\s*sitemap:\s*(\S+)', r.text) if r is not None and r.status_code==200 else []
    news=[s for s in sms if 'news' in s.lower()]
    print(home, "robots", getattr(r,'status_code',None), "sitemaps", len(sms), "news:", news[:3])
    for s in news[:1]:
        print("   ", parse_news(s))
