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
| **Detalle de un hecho** | «Cómo lo titula cada medio» (comparación de titulares con hora y posición en portada), «Sin rastro en» (medios del mismo idioma y sección, activos en la ventana, que no lo han publicado) y exportación a **Markdown** para clase. |
| **Temas** | Filtros **multilingües** que cruzan secciones e idiomas (IA, vivienda, clima, biotecnología, universidad, desinformación, Granada). Puedes crear los tuyos; se guardan en tu navegador. |
| **Fuentes** | Estado de cada feed: vía usada (RSS/sitemap/portada), entradas, piezas en ventana, última pieza, errores. Sirve para revisar y mantener la lista. |

La **barra de cobertura** de cada tarjeta tiene una celda por medio del mismo idioma y sección: rellena si lo ha cubierto, vacía si no.

Atajos: `/` busca, `Esc` cierra. Botón de tema claro/oscuro. Las piezas aparecidas desde tu última visita llevan la etiqueta «Nuevo».

## Cómo funciona la recolección

Para cada feed de `harvester/sources.yaml`, en este orden:

1. **RSS/Atom** declarado (vía principal en la mayoría de medios).
2. **Sitemap de Google News** (`type: sitemap`): los diarios lo mantienen al minuto; se usa en EFE, CTXT y La Croix.
3. **Portada HTML** (`type: html`): titulares en orden editorial; se usa en Público, que no tiene ni RSS ni sitemap de noticias.
4. Si un RSS falla, **rescate automático**: busca `<link rel="alternate">` en la portada y el sitemap de noticias en `robots.txt`; si encuentra uno, lo recuerda en `status.json`.

`path_sections` reparte las piezas de un feed general por secciones según la URL (p. ej. `efe.com/mundo/…` → Internacional) y, con `only_mapped: true`, descarta el resto (deportes, gente…).

## Cómo se agrupan los hechos

Dentro de cada idioma: vector TF-IDF de titular (peso doble) + entradilla, con raíces Snowball, sin palabras vacías ni rótulos («en directo», «última hora»…) y con realce de nombres propios. Clustering jerárquico de **enlace medio** con umbral de similitud (`cluster.threshold`, 0,24) y sin unir piezas separadas más de 48 h (120 h en IA y ciencia).

**Puntuación** de cada hecho = (medios que lo cubren^1,3 + 0,6 × prominencia en sus feeds) × decaimiento por antigüedad. Los medios locales (Granada) cuentan medio punto, para que no inflen la cobertura estatal.

Si ves grupos que mezclan hechos distintos, sube el umbral (0,26–0,30); si el mismo hecho aparece partido, bájalo (0,20–0,22).

## Mantenimiento

- **Añadir o quitar fuentes:** edita `harvester/sources.yaml` (cada entrada lleva `id`, `name`, `home`, `lang` y sus `feeds` con `section` y `url`). Para apagar una sin borrarla: `enabled: false`. Las desactivadas llevan anotado el motivo.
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

## Disparador horario externo (recomendado)

GitHub da la prioridad más baja a los horarios (`schedule`) de los repositorios nuevos y gratuitos: pueden retrasarse horas o no ejecutarse. Para que la edición se renueve de verdad cada hora, `tools/disparador-github.gs` lanza el workflow desde Google Apps Script:

1. En GitHub: *Settings (de tu cuenta) → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token*. Acceso solo a `discover-prensa`; permiso **Actions: Read and write**. Copia el token.
2. En [script.google.com](https://script.google.com): *Nuevo proyecto* → pega el contenido de `tools/disparador-github.gs`.
3. *Configuración del proyecto → Propiedades del script → Añadir*: `GITHUB_TOKEN` = el token.
4. Ejecuta `instalarDisparador` una vez (acepta los permisos) y luego `lanzarDiscover` para probar.

El token caduca en la fecha que elijas: renuévalo y actualiza la propiedad. El horario de GitHub se mantiene como respaldo; si coinciden dos ejecuciones, la segunda espera a que termine la primera.

## Avisos

- **GitHub desactiva los workflows programados** de repos públicos tras 60 días sin actividad. El commit diario del archivo debería mantenerlo activo; si aun así se para, *Actions → Discover de prensa → Enable workflow*.
- Algunos medios pueden bloquear las IP de GitHub; aparecerán en rojo en **Fuentes**.
- **Uso:** la página muestra titulares, extractos breves y enlaces a cada medio. Está pensada para uso personal; si se abre al público conviene mantener los extractos muy breves (derecho afín de los editores de prensa, RDL 24/2021).
- **La licencia MIT cubre el código**. Los titulares, extractos e imágenes recogidos pertenecen a sus medios y se enlazan siempre a la fuente original.
