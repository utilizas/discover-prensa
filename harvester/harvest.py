#!/usr/bin/env python3
"""
Recolector del «Discover de prensa».

1. Visita cada fuente de sources.yaml por la vía que tenga: RSS/Atom, sitemap de Google News
   o portada HTML. Si un feed falla, intenta autodetectar otro (enlaces <link rel=alternate>)
   o el sitemap de noticias declarado en robots.txt.
2. Normaliza y deduplica las noticias, y las fusiona con el estado anterior (el news.json
   publicado), de modo que una pieza que sale del feed no desaparece hasta que caduca.
3. Agrupa por hecho, dentro de cada idioma: TF-IDF sobre titular (x2) + entradilla, con raíces
   (Snowball) y realce de nombres propios; clustering jerárquico de enlace medio con umbral de
   similitud y restricción temporal.
4. Puntúa cada grupo: nº de medios que lo cubren, prominencia en sus feeds y actualidad.
5. Completa con trafilatura la imagen o la entradilla que falten en los grupos más relevantes.
6. Escribe <out>/news.json y <out>/status.json; con --archive-dir guarda el día anterior.

Uso típico (GitHub Actions):
  python harvester/harvest.py --prev "$SITE_URL/data/news.json" --prev-status "$SITE_URL/data/status.json" \
                              --out site/data --archive-dir archive
"""
from __future__ import annotations

import argparse
import calendar
import gzip
import hashlib
import html as htmlmod
import json
import logging
import math
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import feedparser
import numpy as np
import requests
import snowballstemmer
import yaml
from lxml import etree
from lxml import html as lhtml
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

sys.path.insert(0, str(Path(__file__).parent))
from stopwords import STOP  # noqa: E402

try:
    from trafilatura.metadata import extract_metadata
except Exception:  # trafilatura es opcional: sin él solo se pierde el enriquecimiento
    extract_metadata = None

log = logging.getLogger("discover")
HERE = Path(__file__).parent
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 "
      "DiscoverPrensa/1.0 (+https://github.com/utilizas/discover-prensa)")
SPECIFICITY = ["ia", "ciencia", "tecnologia", "internacional", "economia", "estatal"]  # desempate de sección
SLOW_SECTIONS = {"ia", "ciencia"}
NOW = time.time()
EXCLUDE = None  # se compila desde config.yaml (exclude_title_patterns)


# ----------------------------------------------------------------------------- utilidades
def make_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=2, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET"], respect_retry_after_header=False)
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=32))
    s.mount("http://", HTTPAdapter(max_retries=retry, pool_maxsize=32))
    s.headers.update({"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"})
    return s


class Fetcher:
    """GET con caché opcional en disco (solo para desarrollo: --cache-dir)."""

    def __init__(self, cache_dir: str | None = None):
        self.sess = make_session()
        self.cache = Path(cache_dir) if cache_dir else None
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)

    def get(self, url: str, timeout: int = 25, accept: str | None = None):
        """Devuelve (status, bytes, url_final, error)."""
        key = None
        if self.cache:
            key = self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".json")
            if key.exists():
                try:
                    d = json.loads(key.read_text())
                    return d["status"], bytes.fromhex(d["body"]), d["final"], d["err"]
                except Exception:
                    pass  # escritura a medias de otro hilo: se vuelve a pedir
        headers = {"Accept": accept} if accept else {}
        try:
            r = self.sess.get(url, timeout=timeout, headers=headers)
            res = (r.status_code, r.content, r.url, None if r.ok else f"HTTP {r.status_code}")
        except Exception as e:  # red, TLS, reintentos agotados…
            msg = type(e).__name__
            if "Max retries" in str(e) and "responses" in str(e):
                m = re.search(r"too many (\d+) error", str(e))
                msg = f"HTTP {m.group(1)} (reintentos agotados)" if m else msg
            res = (0, b"", url, msg)
        if key:
            tmp = key.with_suffix(f".{os.getpid()}.{id(res)}.tmp")
            tmp.write_text(json.dumps({"status": res[0], "body": res[1].hex(), "final": res[2], "err": res[3]}))
            tmp.replace(key)  # escritura atómica
        return res


TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ns_|ref$|ref_|ito$|int_|cmpid|ocid|smid|partner|xtor|sara_|"
                      r"rss$|feed$|origin$|cid$|src$|at_|mbid|traffic_source|outputtype)", re.I)


def canon_url(u: str) -> str:
    try:
        p = urlsplit(u.strip())
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)]
        scheme = "https" if p.scheme in ("http", "https", "") else p.scheme
        return urlunsplit((scheme, p.netloc.lower(), p.path or "/", urlencode(q), ""))
    except Exception:
        return u


def item_id(url: str) -> str:
    return hashlib.sha1(canon_url(url).encode()).hexdigest()[:12]


BOILER = re.compile(r"\s*(The post .{0,200} appeared first on .{0,120}\.?|Continue reading.{0,40}|Leer más.{0,10}|"
                    r"Seguir leyendo.{0,10}|Read more.{0,10}|\[…\]|\[\.\.\.\]|Comments|Leer)\s*$", re.I)


def clean_text(s: str | None, limit: int | None = None) -> str:
    if not s:
        return ""
    if "<" in s and ">" in s:
        try:
            s = lhtml.fromstring(f"<div>{s}</div>").text_content()
        except Exception:
            s = re.sub(r"<[^>]+>", " ", s)
    s = htmlmod.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    s = BOILER.sub("", s).strip()
    if limit and len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"
    return s


def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def parse_iso(s: str | None) -> float | None:
    if not s:
        return None
    s = s.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            s += "T00:00:00+00:00"
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        t = feedparser._parse_date(s) if hasattr(feedparser, "_parse_date") else None
        return calendar.timegm(t) if t else None


def iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def load_json(src: str | None, fetcher: Fetcher | None = None):
    """Lee JSON de una ruta local o de una URL (estado anterior). Silencioso si no existe."""
    if not src:
        return None
    try:
        if re.match(r"https?://", src):
            r = make_session().get(src, timeout=30)
            if r.status_code != 200:
                log.info("Estado anterior no disponible (%s): HTTP %s", src, r.status_code)
                return None
            return r.json()
        p = Path(src)
        return json.loads(p.read_text()) if p.exists() else None
    except Exception as e:
        log.warning("No se pudo leer %s: %s", src, e)
        return None


# ----------------------------------------------------------------------------- lectura de feeds
def entry_time(e) -> float | None:
    for k in ("published_parsed", "updated_parsed", "created_parsed"):
        t = e.get(k)
        if t:
            try:
                return float(calendar.timegm(t))
            except Exception:
                pass
    return None


def _width(m) -> int:
    w = str(m.get("width") or "")
    return int(w) if w.isdigit() else 0


def entry_image(e) -> str | None:
    cands = []
    for m in e.get("media_content") or []:
        u, t, med = m.get("url"), (m.get("type") or ""), (m.get("medium") or "")
        if u and (t.startswith("image") or med == "image" or re.search(r"\.(jpe?g|png|webp|gif)(\?|$)", u, re.I)):
            cands.append((_width(m), u))
    for m in e.get("media_thumbnail") or []:
        if m.get("url"):
            cands.append((_width(m), m["url"]))
    for l in (e.get("links") or []) + (e.get("enclosures") or []):
        href = l.get("href") or l.get("url")
        if href and (l.get("type") or "").startswith("image"):
            cands.append((0, href))
    if cands:
        return max(cands, key=lambda x: x[0])[1]
    blob = (e.get("summary") or "") + " ".join(c.get("value", "") for c in (e.get("content") or []))
    m = re.search(r'<img[^>]+src=["\']([^"\']+)', blob, re.I)
    return m.group(1) if m else None


def parse_rss(content: bytes, base: str):
    d = feedparser.parse(content)
    out = []
    for rank, e in enumerate(d.entries):
        link = e.get("link") or ""
        if not link and e.get("id", "").startswith("http"):
            link = e["id"]
        title = clean_text(e.get("title"))
        if not link or not title:
            continue
        summary = e.get("summary") or ""
        if not clean_text(summary) and e.get("content"):
            summary = e["content"][0].get("value", "")
        out.append({"url": urljoin(base, link), "title": title, "summary": summary,
                    "ts": entry_time(e), "image": entry_image(e), "rank": rank})
    return out, d


def parse_news_sitemap(content: bytes):
    root = etree.fromstring(content, parser=etree.XMLParser(recover=True, huge_tree=True))
    if root is None:
        return [], []
    if root.tag.endswith("sitemapindex"):
        locs = [l.text.strip() for l in root.iter("{*}loc") if l.text]
        return [], [l for l in locs if "news" in l.lower()] or locs[:1]
    out = []
    for rank, u in enumerate(root.findall("{*}url")):
        loc = (u.findtext("{*}loc") or "").strip()
        title = clean_text(u.findtext(".//{*}news/{*}title"))
        if not loc or not title:
            continue
        ts = parse_iso(u.findtext(".//{*}news/{*}publication_date") or u.findtext("{*}lastmod"))
        img = (u.findtext(".//{*}image/{*}loc") or "").strip() or None
        out.append({"url": loc, "title": title, "summary": "", "ts": ts, "image": img, "rank": None})
    out.sort(key=lambda x: -(x["ts"] or 0))
    return out, []


def parse_frontpage(content: bytes, base: str, link_pattern: str | None = None):
    doc = lhtml.fromstring(content)
    only = re.compile(link_pattern) if link_pattern else None
    doc.make_links_absolute(base)
    host = urlsplit(base).netloc.replace("www.", "")
    seen, out = set(), []
    for a in doc.xpath("//h1//a[@href] | //h2//a[@href] | //h3//a[@href] | //a[@href][.//h1 or .//h2 or .//h3]"):
        t = clean_text(a.text_content())
        h = canon_url(a.get("href", ""))
        if not (30 <= len(t) <= 240) or urlsplit(h).netloc.replace("www.", "") != host or h in seen:
            continue
        if only and not only.search(h):
            continue
        seen.add(h)
        out.append({"url": h, "title": t, "summary": "", "ts": None, "image": None, "rank": len(out)})
    return out


def discover_feeds(fetcher: Fetcher, home: str) -> list[str]:
    st, body, final, err = fetcher.get(home, accept="text/html")
    found = []
    if st == 200 and body:
        txt = body[:600_000].decode("utf-8", "ignore")
        for tag in re.findall(r"<link[^>]+>", txt, re.I):
            if re.search(r'type=["\']application/(rss|atom)\+xml', tag, re.I):
                h = re.search(r'href=["\']([^"\']+)', tag)
                if h:
                    found.append(urljoin(final or home, htmlmod.unescape(h.group(1))))
    return found + [urljoin(home, p) for p in ("/feed/", "/rss/", "/rss.xml", "/index.xml")]


def news_sitemaps_from_robots(fetcher: Fetcher, home: str) -> list[str]:
    st, body, _, _ = fetcher.get(urljoin(home, "/robots.txt"))
    if st != 200:
        return []
    sms = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", body.decode("utf-8", "ignore"))
    return [s for s in sms if "news" in s.lower()]


def map_section(url: str, feed: dict) -> str | None:
    ps = feed.get("path_sections")
    if not ps:
        return feed["section"]
    segs = [s for s in urlsplit(url).path.lower().split("/") if s]
    for s in segs[:3]:
        if s in ps:
            return ps[s]
    return None if feed.get("only_mapped") else feed["section"]


def read_feed(fetcher: Fetcher, src: dict, feed: dict, prev_status: dict | None):
    """Lee un feed por su vía declarada y, si falla, por las de rescate. Devuelve (items, status)."""
    t0 = time.time()
    status = {"source": src["id"], "name": src["name"], "lang": src["lang"], "section": feed["section"],
              "url": feed["url"], "method": feed.get("type", "rss"), "ok": False}
    attempts = [(feed.get("type", "rss"), feed["url"])]
    if prev_status and prev_status.get("discovered"):
        attempts.append(prev_status["discovered"])
    items, last_err, http = [], None, None

    def run(kind, url):
        st, body, final, err = fetcher.get(url)
        if st != 200:
            return None, err or f"HTTP {st}", st
        try:
            if kind == "sitemap":
                its, follow = parse_news_sitemap(body)
                if follow:  # índice de sitemaps: seguir el primero de noticias
                    st2, body2, _, err2 = fetcher.get(follow[0])
                    if st2 != 200:
                        return None, err2 or f"HTTP {st2}", st2
                    its, _ = parse_news_sitemap(body2)
            elif kind == "html":
                its = parse_frontpage(body, final or url, feed.get("link_pattern"))
            else:
                its, d = parse_rss(body, final or url)
                if not its and d.bozo:
                    return None, "XML no válido", st
        except Exception as e:
            return None, f"error de análisis: {type(e).__name__}", st
        return (its or None), (None if its else "sin entradas"), st

    for kind, url in attempts:
        items, last_err, http = run(kind, url)
        if items:
            status.update(method=kind, used_url=url)
            break
    if not items and feed.get("type", "rss") == "rss" and not feed.get("no_discovery"):
        # rescate: autodetección en la portada y sitemap de noticias de robots.txt
        rescue = [("rss", u) for u in discover_feeds(fetcher, src["home"]) if u != feed["url"]]
        rescue += [("sitemap", u) for u in news_sitemaps_from_robots(fetcher, src["home"])]
        for kind, url in rescue[:6]:
            its, err, _ = run(kind, url)
            if its:
                items = its
                status.update(method=kind, used_url=url, discovered=[kind, url],
                              note="feed declarado caído; usando alternativa detectada")
                break
    status["ms"] = int((time.time() - t0) * 1000)
    status["http"] = http
    if not items:
        status["error"] = last_err or "sin datos"
        return [], status
    status["ok"] = True
    status["n_entries"] = len(items)
    newest = max((i["ts"] for i in items if i["ts"]), default=None)
    status["newest_age_h"] = round((NOW - newest) / 3600, 1) if newest else None
    return items, status


# ----------------------------------------------------------------------------- normalización
def build_items(sources, fetcher, cfg, prev_status_map, workers):
    jobs = [(s, f) for s in sources for f in s["feeds"]]
    win = cfg["window_hours"]
    items: dict[str, dict] = {}
    statuses = []

    def job(sf):
        s, f = sf
        key = f"{s['id']}|{f['section']}"
        return s, f, *read_feed(fetcher, s, f, prev_status_map.get(key))

    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(job, jobs))

    for s, f, raw, st in results:
        cap = s.get("max_items", cfg.get("max_items_per_feed", 40))
        kept = 0
        limit = cap if (r_is_ranked(raw) and not f.get("path_sections")) else cap * 3
        for r in raw[:limit]:
            sec = map_section(r["url"], f)
            if not sec:
                continue
            url = canon_url(r["url"])
            iid = item_id(url)
            ts = r["ts"]
            if ts and ts > NOW + 3600:  # relojes de feed adelantados
                ts = NOW
            if ts and NOW - ts > (s.get("window_hours") or win.get(sec, 48)) * 3600:
                continue
            title = r["title"]
            if EXCLUDE and EXCLUDE.search(title):
                continue
            summ = clean_text(r["summary"], 420)
            if summ and fold(summ).startswith(fold(title)[:60]):
                summ = clean_text(summ[len(title):], 420)
            it = items.get(iid)
            if it:  # misma URL en dos feeds del mismo medio (p. ej., portada + sección)
                it["sections"] = sorted(set(it["sections"]) | {sec}, key=SPECIFICITY.index)
                if r["rank"] is not None and (it["rank"] is None or r["rank"] < it["rank"]):
                    it["rank"] = r["rank"]
                it["image"] = it["image"] or r["image"]
                it["summary"] = it["summary"] or summ
                continue
            items[iid] = {"id": iid, "url": url, "title": title, "summary": summ,
                          "published": iso(ts), "first_seen": iso(NOW), "last_seen": iso(NOW),
                          "source": s["id"], "lang": s["lang"], "sections": [sec],
                          "image": urljoin(url, r["image"]) if r["image"] else None,
                          "rank": r["rank"], "kind": s.get("kind", "news")}
            if not ts:
                items[iid]["undated"] = True  # portada o sitemap sin fecha: se fecha por first_seen
            kept += 1
        st["n_kept"] = kept
        statuses.append(st)
    return items, statuses


def r_is_ranked(raw) -> bool:
    return bool(raw) and raw[0].get("rank") is not None


SEEN_DAYS = 14  # memoria de piezas sin fecha, para no darlas por nuevas si siguen en una portada


def item_window_h(it, sources_by_id, win) -> float:
    src = sources_by_id.get(it.get("source"), {})
    return src.get("window_hours") or max(win.get(x, 48) for x in (it.get("sections") or ["estatal"]))


def merge_previous(items, prev, sources_by_id, cfg):
    """Fusiona con el estado anterior: conserva first_seen, imágenes enriquecidas y piezas que salieron del feed.

    Las piezas sin fecha (portadas HTML, algunos sitemaps) se fechan por la primera vez que se vieron;
    `seen` recuerda esa fecha 14 días para que una pieza que sigue en portada no reaparezca como nueva.
    """
    win = cfg["window_hours"]
    merged = dict(items)
    prev = prev or {}
    prev_items = prev.get("items", {})
    seen = {k: v for k, v in (prev.get("seen") or {}).items()
            if (parse_iso(v) or 0) > NOW - SEEN_DAYS * 86400}
    for iid, old in prev_items.items():
        if old.get("source") not in sources_by_id:
            continue
        new = merged.get(iid)
        if new:  # sigue en su feed
            new["first_seen"] = old.get("first_seen", new["first_seen"])
            if not new["published"]:
                new["published"] = old.get("published") or old.get("first_seen")
            new["image"] = new["image"] or old.get("image")
            new["summary"] = new["summary"] or old.get("summary", "")
            new["enriched"] = old.get("enriched", False)
            if old.get("undated"):
                new["undated"] = True
            continue
        ts = parse_iso(old.get("published")) or parse_iso(old.get("first_seen"))
        if not ts or NOW - ts > item_window_h(old, sources_by_id, win) * 3600:
            continue
        old = dict(old)
        old["rank"] = None if old.get("rank") is None else old["rank"] + 10  # ya no está en portada
        merged[iid] = old
    # pieza sin fecha que ya se vio antes (aunque saliera de la ventana): conservar su primera fecha
    for iid, it in merged.items():
        if it.get("undated") and iid not in prev_items and iid in seen:
            it["first_seen"] = seen[iid]
            it["published"] = seen[iid]
    for iid in list(merged):  # ventana final, también para lo que llegó sin fecha
        it = merged[iid]
        ts = parse_iso(it.get("published")) or parse_iso(it.get("first_seen"))
        if ts and NOW - ts > item_window_h(it, sources_by_id, win) * 3600:
            del merged[iid]
    for iid, it in merged.items():
        if it.get("undated"):
            seen[iid] = it["first_seen"]
    merged_seen[0] = seen
    return merged


merged_seen = [{}]  # memoria `seen` resultante, para escribirla en news.json


# ----------------------------------------------------------------------------- agrupación
STEMMERS = {"es": "spanish", "en": "english", "fr": "french", "de": "german", "it": "italian", "pt": "portuguese"}
_stem_cache: dict = {}
WORD = re.compile(r"[^\W\d_][\w'’\-]*", re.U)


def stemmer(lang):
    if lang not in _stem_cache:
        _stem_cache[lang] = snowballstemmer.stemmer(STEMMERS.get(lang, "english"))
    return _stem_cache[lang]


def tokens(item, surface: dict) -> list[str]:
    lang = item["lang"]
    stop, stem = STOP.get(lang, STOP["en"]), stemmer(lang)
    out = []
    for part, weight, is_title in ((item["title"], 2, True), ((item.get("summary") or "")[:320], 1, False)):
        words = WORD.findall(part)
        for i, w in enumerate(words):
            w = w.strip("'’-")
            if not w:
                continue
            f = fold(w)
            acronym = w.isupper() and 2 <= len(w) <= 5
            if (len(f) < 3 and not acronym) or f in stop:
                continue
            st = fold(stem.stemWord(w.lower())) if not acronym else f
            boost = weight + (1 if is_title and i > 0 and w[0].isupper() else 0)
            out.extend([st] * boost)
            surface[st][w] += 1
    return out


def cluster_language(items: list[dict], cfg) -> tuple[list[list[int]], list[list[str]]]:
    """Devuelve grupos (índices) y palabras clave por grupo para un idioma."""
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.feature_extraction.text import TfidfVectorizer

    n = len(items)
    surface: dict = defaultdict(Counter)
    docs = [tokens(it, surface) for it in items]
    if n == 1:
        return [[0]], [[]]
    try:
        vec = TfidfVectorizer(analyzer=lambda d: d, sublinear_tf=True, max_df=0.5 if n > 30 else 1.0)
        X = vec.fit_transform(docs)
    except ValueError:  # vocabulario vacío
        return [[i] for i in range(n)], [[] for _ in range(n)]
    S = (X @ X.T).toarray()
    ts = np.array([parse_iso(it["published"]) or parse_iso(it["first_seen"]) or NOW for it in items])
    slow = np.array([it["sections"][0] in SLOW_SECTIONS for it in items])
    gap = np.abs(ts[:, None] - ts[None, :]) / 3600
    maxgap = np.where(slow[:, None] & slow[None, :], cfg["cluster"]["max_gap_hours_slow"], cfg["cluster"]["max_gap_hours"])
    S[gap > maxgap] = 0.0
    D = np.clip(1.0 - S, 0.0, 1.0)
    np.fill_diagonal(D, 0.0)
    labels = AgglomerativeClustering(n_clusters=None, metric="precomputed", linkage="average",
                                     distance_threshold=1.0 - cfg["cluster"]["threshold"]).fit_predict(D)
    groups = defaultdict(list)
    for i, lab in enumerate(labels):
        groups[lab].append(i)
    vocab = np.array(vec.get_feature_names_out())
    out_groups, out_kw = [], []
    for idx in groups.values():
        out_groups.append(idx)
        centroid = np.asarray(X[idx].mean(axis=0)).ravel()
        top = centroid.argsort()[::-1][:6]
        kws = []
        for t in top:
            if centroid[t] <= 0:
                break
            word = surface[vocab[t]].most_common(1)[0][0] if surface[vocab[t]] else vocab[t]
            if fold(word) not in {fold(k) for k in kws}:
                kws.append(word)
        out_kw.append(kws[:5])
        # guardar similitud al medoide para elegir representante
        sub = S[np.ix_(idx, idx)]
        for j, i in enumerate(idx):
            items[i]["_cent"] = float(sub[j].sum())
    return out_groups, out_kw


LIVE = re.compile(r"(en directo|última hora|ultima hora|minuto a minuto|\blive\b|live updates|liveblog|\bticker\b|en direct)", re.I)


GENERIC_IMG = re.compile(r"(/logos?/|/(logo|logotipo|default|placeholder|no[-_]?image|fallback|og[-_]?(image|default)?|share|social|blank)"
                         r"([-_][^/]*)?\.(jpe?g|png|webp|gif|svg)$|/cgi-bin/)", re.I)


def drop_default_images(items: dict) -> int:
    """Quita imágenes genéricas: las que un mismo medio repite en ≥3 piezas o cuyo nombre lo delata."""
    freq = Counter((it["source"], it["image"]) for it in items.values() if it.get("image"))
    n = 0
    for it in items.values():
        img = it.get("image")
        if img and (freq[(it["source"], img)] >= 3 or GENERIC_IMG.search(urlsplit(img).path)):
            it["image"] = None
            n += 1
    return n


def block_of(it: dict, section: str, sources_by_id: dict, cfg) -> str | None:
    """Bloque de una pieza dentro de una sección con bloques (p. ej., Economía)."""
    bc = (cfg.get("section_blocks") or {}).get(section)
    if not bc:
        return None
    src = sources_by_id.get(it["source"], {})
    if src.get("block"):
        return src["block"]
    by_lang = bc.get("default_by_lang", {})
    return by_lang.get(it["lang"], by_lang.get("*"))


def build_clusters(items: dict, sources_by_id: dict, cfg) -> tuple[list[dict], list[dict]]:
    news = [it for it in items.values() if it.get("kind", "news") != "preprint"]
    preprints = sorted((it for it in items.values() if it.get("kind") == "preprint"),
                       key=lambda x: x.get("published") or x["first_seen"], reverse=True)
    by_lang = defaultdict(list)
    for it in news:
        by_lang[it["lang"]].append(it)
    hl = cfg["recency_halflife_hours"]
    fresh_cfg = cfg.get("fresh_hours", {})
    story_cfg = cfg.get("story_halflife_hours", {})
    clusters = []
    for lang, its in by_lang.items():
        t0 = time.time()
        groups, kws = cluster_language(its, cfg)
        log.info("  %s: %d piezas → %d grupos (%.1fs)", lang, len(its), len(groups), time.time() - t0)
        for idx, kw in zip(groups, kws):
            members = [its[i] for i in idx]
            # sección: voto ponderado por especificidad
            votes = Counter(s for m in members for s in m["sections"])
            top = max(votes.values())
            section = min((s for s, v in votes.items() if v == top), key=SPECIFICITY.index)
            srcs = []
            best_rank = {}
            for m in members:
                r = m["rank"] if m["rank"] is not None else 12
                if m["source"] not in best_rank or r < best_rank[m["source"]]:
                    best_rank[m["source"]] = r
                if m["source"] not in srcs:
                    srcs.append(m["source"])
            times = [parse_iso(m["published"]) or parse_iso(m["first_seen"]) for m in members]
            newest, oldest = max(times), min(times)
            # Relevancia: pesa sobre todo la cobertura RECIENTE (medios que han publicado en las últimas
            # fresh_hours); la cobertura antigua cuenta un 35 %. Además, un hecho que ya lleva tiempo
            # en circulación decae aunque siga recibiendo alguna pieza nueva.
            fresh_h = fresh_cfg.get(section, 12)
            weight = lambda s: 0.5 if sources_by_id[s].get("local") else 1.0
            recent_srcs = {m["source"] for m, t in zip(members, times) if NOW - t <= fresh_h * 3600}
            cov_all = sum(weight(s) for s in srcs)
            cov_recent = sum(weight(s) for s in recent_srcs)
            coverage = cov_recent + 0.35 * (cov_all - cov_recent)
            prominence = sum(1.0 / (1.0 + r / 5.0) for r in best_rank.values())
            age_h = max(0.0, (NOW - newest) / 3600)
            recency = 0.5 ** (age_h / hl.get(section, 12))
            story_age_h = max(0.0, (NOW - oldest) / 3600)
            age_decay = 0.5 ** (max(0.0, story_age_h - fresh_h) / story_cfg.get(section, 36))
            score = (coverage ** 1.3 + 0.6 * prominence) * recency * age_decay
            members.sort(key=lambda m: (-m.get("_cent", 0), best_rank.get(m["source"], 99)))
            rep = min(members, key=lambda m: (bool(LIVE.search(m["title"])) or len(m["title"]) < 35,
                                              -m.get("_cent", 0)))
            image = next((m["image"] for m in members if m.get("image")), None)
            summary = rep["summary"] or next((m["summary"] for m in members if m["summary"]), "")
            cid = hashlib.sha1("|".join(sorted(m["id"] for m in members)).encode()).hexdigest()[:10]
            block = None
            bc = (cfg.get("section_blocks") or {}).get(section)
            if bc:  # bloque mayoritario entre los medios del hecho; empate: orden de los bloques
                first_by_src = {}
                for m in members:
                    first_by_src.setdefault(m["source"], m)
                bvotes = Counter(block_of(m, section, sources_by_id, cfg) for m in first_by_src.values())
                order = [b["id"] for b in bc["blocks"]]
                btop = max(bvotes.values())
                block = min((b for b, v in bvotes.items() if v == btop),
                            key=lambda b: order.index(b) if b in order else 99)
            clusters.append({
                "id": cid, "lang": lang, "section": section, "block": block, "score": round(score, 4),
                "title": rep["title"], "summary": clean_text(summary, 320), "image": image,
                "url": rep["url"], "rep": rep["id"],
                "n_sources": len(srcs), "n_recent": len(recent_srcs), "n_items": len(members), "sources": srcs,
                "first_seen": iso(oldest), "updated": iso(newest), "keywords": kw,
                "items": [m["id"] for m in sorted(members, key=lambda m: (best_rank.get(m["source"], 99), m["source"]))],
            })
    for it in items.values():
        it.pop("_cent", None)
    clusters.sort(key=lambda c: -c["score"])
    return clusters, preprints


# ----------------------------------------------------------------------------- enriquecimiento
OG_IMG = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)(?::src)?["\'][^>]*>', re.I)


def enrich(clusters, items, fetcher, budget, workers):
    """Completa imagen/entradilla visitando el artículo (trafilatura) en los grupos más relevantes."""
    todo = []
    for c in clusters:
        if len(todo) >= budget:
            break
        need_img = not c["image"]
        rep = items[c["rep"]]
        need_sum = not c["summary"]
        if not (need_img or need_sum):
            continue
        cand = [items[i] for i in c["items"] if not items[i].get("enriched")]
        cand.sort(key=lambda m: m["id"] != rep["id"])
        if cand:
            todo.append((c, cand[0]))

    def visit(ci):
        c, it = ci
        st, body, final, err = fetcher.get(it["url"], timeout=15, accept="text/html")
        it["enriched"] = True
        if st != 200 or not body:
            return
        txt = body[:800_000].decode("utf-8", "ignore")
        img = desc = None
        if extract_metadata:
            try:
                md = extract_metadata(txt, default_url=final or it["url"])
                img = getattr(md, "image", None)
                desc = getattr(md, "description", None)
            except Exception:
                pass
        if not img:
            m = OG_IMG.search(txt)
            if m:
                h = re.search(r'content=["\']([^"\']+)', m.group(0))
                img = h.group(1) if h else None
        if img:
            it["image"] = urljoin(final or it["url"], htmlmod.unescape(img))
        if desc and not it["summary"]:
            it["summary"] = clean_text(desc, 420)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(visit, todo))
    for c in clusters:
        if not c["image"]:
            c["image"] = next((items[i]["image"] for i in c["items"] if items[i].get("image")), None)
        if not c["summary"]:
            c["summary"] = clean_text(items[c["rep"]]["summary"] or next(
                (items[i]["summary"] for i in c["items"] if items[i]["summary"]), ""), 320)
    return len(todo)


# ----------------------------------------------------------------------------- archivo
def write_archive(items: dict, archive_dir: str, tz: ZoneInfo) -> str | None:
    """Guarda en JSONL comprimido las piezas vistas por primera vez AYER (hora local), si aún no existe."""
    day = (datetime.now(tz) - timedelta(days=1)).date()
    path = Path(archive_dir) / f"{day:%Y}" / f"{day:%m}" / f"{day:%Y-%m-%d}.jsonl.gz"
    if path.exists():
        return None
    rows = [it for it in items.values()
            if it.get("first_seen") and datetime.fromisoformat(it["first_seen"].replace("Z", "+00:00")).astimezone(tz).date() == day]
    if not rows:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    keep = ("id", "url", "title", "summary", "published", "first_seen", "source", "lang", "sections", "rank", "kind")
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for it in sorted(rows, key=lambda x: x["first_seen"]):
            fh.write(json.dumps({k: it.get(k) for k in keep}, ensure_ascii=False) + "\n")
    return str(path)


# ----------------------------------------------------------------------------- principal
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", default=str(HERE / "sources.yaml"))
    ap.add_argument("--config", default=str(HERE / "config.yaml"))
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--prev", help="news.json anterior (ruta o URL)")
    ap.add_argument("--prev-status", help="status.json anterior (ruta o URL)")
    ap.add_argument("--archive-dir", help="carpeta del archivo diario (p. ej., archive)")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--no-enrich", action="store_true")
    ap.add_argument("--cache-dir", help="solo desarrollo: guarda/reutiliza las respuestas HTTP")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(message)s")

    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    global EXCLUDE
    pats = cfg.get("exclude_title_patterns") or []
    EXCLUDE = re.compile("|".join(f"(?:{p})" for p in pats), re.I) if pats else None
    sources = [s for s in yaml.safe_load(open(a.sources, encoding="utf-8")) if s.get("enabled", True)]
    sources_by_id = {s["id"]: s for s in sources}
    tz = ZoneInfo(cfg.get("timezone", "Europe/Madrid"))
    fetcher = Fetcher(a.cache_dir)

    prev = load_json(a.prev)
    prev_status = load_json(a.prev_status) or {}
    prev_status_map = {f"{s['source']}|{s['section']}": s for s in prev_status.get("feeds", [])}

    t0 = time.time()
    log.info("Leyendo %d fuentes (%d feeds)…", len(sources), sum(len(s["feeds"]) for s in sources))
    items, statuses = build_items(sources, fetcher, cfg, prev_status_map, a.workers)
    ok = sum(s["ok"] for s in statuses)
    log.info("Feeds OK %d/%d · %d piezas nuevas en ventana (%.0fs)", ok, len(statuses), len(items), time.time() - t0)
    items = merge_previous(items, prev, sources_by_id, cfg)
    log.info("Tras fusionar con el estado anterior: %d piezas", len(items))

    log.info("Imágenes genéricas descartadas: %d", drop_default_images(items))
    log.info("Agrupando…")
    clusters, preprints = build_clusters(items, sources_by_id, cfg)
    n_enr = 0 if a.no_enrich else enrich(clusters, items, fetcher, cfg.get("enrich_budget", 150), a.workers)
    if n_enr:
        drop_default_images(items)
        ids_img = {it["image"] for it in items.values() if it.get("image")}
        for c in clusters:
            if c["image"] and c["image"] not in ids_img:
                c["image"] = next((items[i]["image"] for i in c["items"] if items[i].get("image")), None)
    log.info("Grupos: %d (≥2 medios: %d) · enriquecidas: %d", len(clusters),
             sum(c["n_sources"] >= 2 for c in clusters), n_enr)

    # estado de feeds: conservar la última vez que funcionaron
    for st in statuses:
        old = prev_status_map.get(f"{st['source']}|{st['section']}", {})
        st["last_ok"] = iso(NOW) if st["ok"] else old.get("last_ok")
        if not st["ok"] and old.get("discovered"):
            st["discovered"] = old["discovered"]

    gen = iso(NOW)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    src_public = {s["id"]: {"name": s["name"], "home": s["home"], "lang": s["lang"],
                            "local": bool(s.get("local")), "kind": s.get("kind", "news"), "block": s.get("block"),
                            "sections": sorted({f["section"] for f in s["feeds"]}, key=SPECIFICITY.index)}
                  for s in sources}
    news = {"version": 1, "generated": gen, "timezone": cfg.get("timezone"),
            "sections": cfg["sections"], "topics": cfg.get("topics", []),
            "window_hours": cfg["window_hours"], "sources": src_public,
            "trigger_url": (cfg.get("trigger_url") or "").strip() or None,
            "blocks": cfg.get("section_blocks") or {},
            "seen": merged_seen[0],
            "clusters": clusters, "preprints": [p["id"] for p in preprints[:120]],
            "items": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in items.items()}}
    (out / "news.json").write_text(json.dumps(news, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "version.json").write_text(json.dumps({"generated": gen, "clusters": len(clusters)}), encoding="utf-8")
    (out / "status.json").write_text(json.dumps({"generated": gen, "feeds": statuses}, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    log.info("Escrito %s (%.0f KB) en %.0fs", out / "news.json", (out / "news.json").stat().st_size / 1024, time.time() - t0)

    if a.archive_dir:
        p = write_archive(items, a.archive_dir, tz)
        log.info("Archivo diario: %s", p or "nada nuevo")


if __name__ == "__main__":
    main()
