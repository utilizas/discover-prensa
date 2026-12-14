"""Genera harvester/sources.yaml a partir de candidates.yaml + check_report.json + ajustes manuales."""
import json, yaml
cand = yaml.safe_load(open("tools/candidates.yaml"))
rep = json.load(open("tools/check_report.json"))
chosen = {(r["id"], r["section"]): r["chosen"]["url"] for r in rep if r["ok"]}

# Rescates verificados a mano (autodetección / sitemap de noticias / portada / navegador real)
override = {
 ("larazon","estatal"): {"url":"https://www.larazon.es/?outputType=xml","path_sections":{"espana":"estatal","internacional":"internacional","tecnologia":"tecnologia","ciencia":"ciencia"},"only_mapped":True},
 ("techpolicy","ia"): {"url":"https://techpolicy.press/rss/feed.xml"},
 ("dn","internacional"): {"url":"https://www.dn.pt/feed/","path_sections":{"internacional":"internacional","mundo":"internacional"},"only_mapped":True},
 ("lacroix","internacional"): {"url":"https://www.la-croix.com/feeds/sitemaps/sitemap_news.xml","type":"sitemap","path_sections":{"international":"internacional","monde":"internacional","europe":"internacional","sciences":"ciencia"},"only_mapped":True},
 ("ctxt","estatal"): {"url":"https://ctxt.es/sitemap-news.xml","type":"sitemap"},
 ("efe","estatal"): {"url":"https://efe.com/news-sitemap.xml","type":"sitemap","path_sections":{"espana":"estatal","politica":"estatal","mundo":"internacional","ciencia-y-tecnologia":"tecnologia","ciencia":"ciencia","efe-ia":"ia","sociedad":"estatal","economia":"estatal"},"only_mapped":True},
 ("publico","estatal"): {"url":"https://www.publico.es/","type":"html","path_sections":{"politica":"estatal","sociedad":"estatal","internacional":"internacional","ciencias":"ciencia","tecnologia":"tecnologia","economia":"estatal"},"only_mapped":True},
 ("guardian","internacional"): {"url":"https://www.theguardian.com/world/rss","note":"verificado desde navegador; vetado en el entorno de pruebas"},
 ("guardian","tecnologia"): {"url":"https://www.theguardian.com/technology/rss"},
 ("guardian","ciencia"): {"url":"https://www.theguardian.com/science/rss"},
 ("npr","internacional"): {"url":"https://feeds.npr.org/1004/rss.xml","note":"verificado desde navegador; vetado en el entorno de pruebas"},
}
drop_feed = {("efe","internacional"), ("publico","internacional")}  # cubiertos por path_sections del feed único
disabled = {
 "corriere": "Sus RSS llevan años sin actualizarse y no publica sitemap de noticias accesible",
 "faz": "Redirige a una página de consentimiento (HTTP 302); sin feed utilizable",
 "eurekalert": "Ya no ofrece RSS ni sitemap de noticias",
 "sinc": "Sin RSS ni sitemap de noticias (fuente sugerida, no estaba en tu directorio)",
 "medrxiv": "El RSS antiguo devuelve 404; habría que usar su API",
 "neurosciencenews": "Protección anti-bots (HTTP 520)",
 "markup": "Sin publicaciones nuevas desde hace ~2 meses",
 "smc": "Su RSS lleva ~8 meses sin actualizarse",
 "arxivai": "Volumen muy alto (~380/día) y sin orden de relevancia; activar si se quiere",
}
max_items = {"openai":20,"huggingface":20,"techpolicy":25,"economist":30,"arxivcy":40,"arxivai":40}
order = ["estatal","internacional","tecnologia","ia","ciencia"]
labels = {"estatal":"ESTATAL","internacional":"INTERNACIONAL","tecnologia":"TECNOLOGÍA","ia":"INTELIGENCIA ARTIFICIAL","ciencia":"CIENCIA"}

def q(s): return json.dumps(s, ensure_ascii=False)
out = ["# Fuentes del Discover de prensa — revisadas el 2026-12-14",
       "# Cada feed declara la sección donde caen sus noticias. type: rss (por defecto) | sitemap (Google News) | html (portada).",
       "# path_sections asigna sección según la ruta de la URL; only_mapped: true descarta lo que no encaje (deportes, gente...).",
       "# Para desactivar una fuente: enabled: false. El recolector intenta además autodetección si un feed falla.",""]
def primary(s):
    secs=[f["section"] for f in s["feeds"]]
    return min(secs, key=order.index) if secs else "estatal"
by = {k:[] for k in order}
for s in cand: by[primary(s)].append(s)
n_on=0
for sec in order:
    out.append(f"# {'='*70}\n# {labels[sec]}\n# {'='*70}")
    for s in by[sec]:
        feeds=[]
        for f in s["feeds"]:
            key=(s["id"],f["section"])
            if key in drop_feed: continue
            if key in override: ff=dict(section=f["section"], **override[key])
            elif key in chosen: ff={"section":f["section"],"url":chosen[key]}
            else: ff={"section":f["section"],"url":f["urls"][0]}
            feeds.append(ff)
        en = s["id"] not in disabled
        n_on += en
        out.append(f"- id: {s['id']}")
        out.append(f"  name: {q(s['name'])}")
        out.append(f"  home: {s['home']}")
        out.append(f"  lang: {s['lang']}")
        if s.get("local"): out.append("  local: true      # Granada")
        if s.get("kind"): out.append(f"  kind: {s['kind']}")
        if s.get("suggested"): out.append("  suggested: true  # no estaba en tu directorio")
        if s["id"] in max_items: out.append(f"  max_items: {max_items[s['id']]}")
        if not en: out.append(f"  enabled: false    # {disabled[s['id']]}")
        out.append("  feeds:")
        for ff in feeds:
            out.append(f"    - section: {ff['section']}")
            out.append(f"      url: {q(ff['url'])}")
            if ff.get("type"): out.append(f"      type: {ff['type']}")
            if ff.get("path_sections"): out.append(f"      path_sections: {json.dumps(ff['path_sections'], ensure_ascii=False)}")
            if ff.get("only_mapped"): out.append("      only_mapped: true")
            if ff.get("note"): out.append(f"      # {ff['note']}")
    out.append("")
open("harvester/sources.yaml","w").write("\n".join(out))
d=yaml.safe_load(open("harvester/sources.yaml"))
print(len(d),"fuentes;", sum(1 for s in d if s.get("enabled",True)),"activas;", sum(len(s['feeds']) for s in d if s.get('enabled',True)),"feeds activos")
from collections import Counter
print(Counter((primary(s), s['lang']) for s in d if s.get('enabled',True)))
