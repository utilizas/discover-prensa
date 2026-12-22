# Prensa · descubrir

Un «Discover» de prensa propio: cada hora visita ~80 medios del directorio [sl.ugr.es/prensa](https://sites.google.com/view/pr3s/inicio), agrupa las piezas que cuentan el mismo hecho, compara cómo lo titula cada medio y señala quién no lo ha cubierto.

- **Sin servidor propio ni proxies CORS.** El trabajo lo hace GitHub Actions; la interfaz es un único `index.html` que lee un JSON del mismo origen (GitHub Pages).
- **Sin IA generativa.** La agrupación es determinista (TF-IDF + clustering jerárquico), reproducible y auditable.
- **Coste cero** en un repositorio público.

```
Fuentes (RSS · sitemap de Google News · portada HTML)
   │  cada hora, GitHub Actions → harvester/harvest.py
   ▼
Recolectar → Limpiar/deduplicar → Agrupar por hecho (por idioma) → Puntuar → Completar imagen (trafilatura)
   │
   ├── site/data/news.json   (grupos + piezas, ventana de 48 h–7 días)
   ├── site/data/status.json (salud de cada feed)
   └── archive/AAAA/MM/AAAA-MM-DD.jsonl.gz  (corpus diario, se versiona en el repo)
   ▼
site/index.html en GitHub Pages  →  incrustable en Google Sites
```

## Puesta en marcha (una sola vez, ~10 minutos)

1. **Crea el repositorio** en GitHub con la cuenta `utilizas`: nombre sugerido `discover-prensa`, **público** (GitHub Pages gratuito y minutos de Actions ilimitados requieren repo público).
2. **Sube estos archivos** (arrastrándolos en «Add file → Upload files», o con `git push`). Debe quedar la carpeta `.github/workflows/` incluida.
3. **Activa Pages:** *Settings → Pages → Build and deployment → Source: **GitHub Actions***.
4. **Primera ejecución:** pestaña *Actions → Discover de prensa → Run workflow*. Tarda 1–2 minutos.
5. Abre `https://utilizas.github.io/discover-prensa/`. A partir de ahí se actualiza sola cada hora.

### Incrustar en Google Sites

*Insertar → Insertar (Embed) → Por URL* → pega la URL de Pages → «Página completa». Ajusta el alto del marco (≥ 1200 px). Alternativa más cómoda en móvil: un enlace en el menú de la web que abra la página en pestaña nueva.

## Qué ofrece la interfaz

| Vista | Qué hace |
|---|---|
| **Portada** | El hecho más cubierto del momento y los principales de cada sección. |
| **Estatal · Internacional · Tecnología · IA · Ciencia** | Agrupado **por idioma** (bloques «En español», «In English»…), con chips para quedarse en uno. En IA, además, preprints recientes de arXiv (cs.CY). |
| **Economía** | El hecho económico del día y **cuatro bloques temáticos de 6 hechos (filas de 3 + 3)**: prensa económica internacional · análisis y opinión · prensa económica en español · empresa, inversión y emprendimiento. Debajo, **«Mostrar más titulares»** añade 12 más cada vez, por relevancia. Los chips de idioma siguen disponibles. |
| **Detalle de un hecho** | «Cómo lo titula cada medio» (comparación de titulares con hora y posición en portada), «Sin rastro en» (medios del mismo idioma y sección, activos en la ventana, que no lo han publicado) y exportación a **Markdown** para clase. |
| **Temas** | Filtros **multilingües** que cruzan secciones e idiomas (IA, vivienda, clima, biotecnología, universidad, desinformación, Granada). Puedes crear los tuyos; se guardan en tu navegador. |
| **Fuentes** | Estado de cada feed: vía usada (RSS/sitemap/portada), entradas, piezas en ventana, última pieza, errores. Sirve para revisar y mantener la lista. |

La **barra de cobertura** de cada tarjeta tiene una celda por medio del mismo idioma y sección: rellena si lo ha cubierto, vacía si no.

Atajos: `/` busca, `Esc` cierra. Botones **A− / A+** para el tamaño de letra y de tema claro/oscuro (se recuerdan en el navegador). Arriba a la derecha, la hora exacta de la edición y el botón **Actualizar**. Las piezas aparecidas desde tu última visita llevan la etiqueta «Nuevo».

## Cómo funciona la recolección

Para cada feed de `harvester/sources.yaml`, en este orden:

1. **RSS/Atom** declarado (vía principal en la mayoría de medios).
2. **Sitemap de Google News** (`type: sitemap`): los diarios lo mantienen al minuto; se usa en EFE, CTXT y La Croix.
3. **Portada HTML** (`type: html`): titulares en orden editorial; se usa en Público, que no tiene ni RSS ni sitemap de noticias.
4. Si un RSS falla, **rescate automático**: busca `<link rel="alternate">` en la portada y el sitemap de noticias en `robots.txt`; si encuentra uno, lo recuerda en `status.json`.

`path_sections` reparte las piezas de un feed general por secciones según la URL (p. ej. `efe.com/mundo/…` → Internacional, `efe.com/economia/…` → Economía) y, con `only_mapped: true`, descarta el resto (deportes, gente…).

Las piezas que llegan sin fecha (portadas HTML, algunos sitemaps) se fechan por la primera vez que se vieron, y `news.json` guarda durante 14 días esa fecha (`seen`) para que una pieza que sigue en una portada no reaparezca como nueva.

## Cómo se agrupan los hechos

Dentro de cada idioma: vector TF-IDF de titular (peso doble) + entradilla, con raíces Snowball, sin palabras vacías ni rótulos («en directo», «última hora»…) y con realce de nombres propios. Clustering jerárquico de **enlace medio** con umbral de similitud (`cluster.threshold`, 0,24) y sin unir piezas separadas más de 48 h (120 h en IA y ciencia).

**Puntuación** de cada hecho = (cobertura^1,3 + 0,6 × prominencia en sus feeds) × actualidad × decaimiento del hecho, donde:
- *cobertura* cuenta al 100 % los medios que han publicado sobre el hecho en las últimas horas (`fresh_hours`: 12 h en Estatal e Internacional) y al 35 % los anteriores;
- *actualidad* decae según la pieza más reciente (`recency_halflife_hours`);
- *decaimiento del hecho*: pasado `fresh_hours`, un tema pierde la mitad de su peso cada `story_halflife_hours` (36 h), aunque siga recibiendo piezas. Así la portada no se queda días con el mismo asunto.

Los medios locales (Granada) cuentan medio punto, para que no inflen la cobertura estatal.

Si ves grupos que mezclan hechos distintos, sube el umbral (0,26–0,30); si el mismo hecho aparece partido, bájalo (0,20–0,22).

## Mantenimiento

- **Añadir o quitar fuentes:** edita `harvester/sources.yaml` (cada entrada lleva `id`, `name`, `home`, `lang` y sus `feeds` con `section` y `url`). Para apagar una sin borrarla: `enabled: false`. Las desactivadas llevan anotado el motivo. Campos opcionales:
  - `block:` bloque de la fuente en secciones con bloques (Economía: `global`, `analisis`, `es`, `empresa`). Sin él, la fuente va al bloque de su idioma (`default_by_lang` en `config.yaml`).
  - `window_hours:` ventana propia para medios que publican despacio (análisis, think tanks).
  - `link_pattern:` en feeds `type: html`, expresión regular que deben cumplir los enlaces de la portada (p. ej., solo artículos de HBR).
- **Bloques de una sección:** `section_blocks` en `config.yaml` define los bloques, sus nombres y cuántos hechos enseña cada uno (`per_block`).
- **Ajustes:** `harvester/config.yaml` (ventanas, vida media de la relevancia, umbral, filtros de titulares comerciales, temas por defecto).
- **Probar en local:**
  ```bash
  pip install -r harvester/requirements.txt
  python harvester/harvest.py --out site/data
  cd site && python -m http.server 8000   # abre http://localhost:8000
  ```
- **Comprobar feeds candidatos:** `python tools/check_feeds.py tools/candidates.yaml tools/check_report.json`.

## Archivo histórico

Cada día se guarda `archive/AAAA/MM/AAAA-MM-DD.jsonl.gz` con las piezas vistas por primera vez ese día (titular, entradilla breve, URL, medio, idioma, sección, posición, fechas). Es un corpus longitudinal listo para R:

```r
library(jsonlite); library(dplyr)
d <- stream_in(gzfile("archive/2026/12/2026-12-15.jsonl.gz"))
d |> count(source, sort = TRUE)
```

## Disparador externo y botón «Actualizar» (recomendado)

GitHub da la prioridad más baja a los horarios (`schedule`) de los repositorios nuevos y gratuitos: pueden retrasarse horas o no ejecutarse. `tools/disparador-github.gs` (Google Apps Script) resuelve las dos cosas: lanza el workflow cada hora y atiende el botón **Actualizar** de la página. El token nunca aparece en la web: solo lo conoce el script.

1. En GitHub: *Settings (de tu cuenta) → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token*. Acceso solo a `discover-prensa`; permiso **Actions: Read and write**. Copia el token.
2. En [script.google.com](https://script.google.com): *Nuevo proyecto* → pega el contenido de `tools/disparador-github.gs` y guarda.
3. *Configuración del proyecto → Propiedades del script → Añadir*: `GITHUB_TOKEN` = el token.
4. Ejecuta `instalarDisparador` una vez (acepta los permisos) y luego `lanzarDiscover` para probar.
5. **Para el botón:** *Implementar → Nueva implementación → Aplicación web*, con *Ejecutar como: Yo* y *Quién tiene acceso: Cualquier usuario*. Copia la URL que termina en `/exec` y pégala en `harvester/config.yaml` → `trigger_url`. Tras el commit, la siguiente edición ya lleva el botón activo.

Qué hace el botón: primero mira si hay una edición publicada más reciente que la que tienes en pantalla (consultando el diminuto `data/version.json`) y la carga. Si no la hay y `trigger_url` está configurada, pide una recolección y muestra un contador hasta que se publica la nueva edición (unos 3 minutos). El script admite como mucho una recolección cada 10 minutos, de modo que aunque alguien descubra la URL no puede saturar nada.

El token caduca en la fecha que elijas: renuévalo y actualiza la propiedad. Si cambias el código del script, actualiza la aplicación web con *Implementar → Gestionar implementaciones → Editar → Nueva versión* para que la URL no cambie.

## Avisos

- **GitHub desactiva los workflows programados** de repos públicos tras 60 días sin actividad. El commit diario del archivo debería mantenerlo activo; si aun así se para, *Actions → Discover de prensa → Enable workflow*.
- Algunos medios pueden bloquear las IP de GitHub; aparecerán en rojo en **Fuentes**.
- **Uso:** la página muestra titulares, extractos breves y enlaces a cada medio. Está pensada para uso personal; si se abre al público conviene mantener los extractos muy breves (derecho afín de los editores de prensa, RDL 24/2021).
- **La licencia MIT cubre el código**. Los titulares, extractos e imágenes recogidos pertenecen a sus medios y se enlazan siempre a la fuente original.
