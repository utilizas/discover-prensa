/**
 * Disparador del «Discover de prensa» (Google Apps Script).
 *
 * 1) Cada hora lanza el workflow de GitHub (los horarios de GitHub fallan en repositorios nuevos).
 * 2) Publicado como aplicación web, atiende el botón «Actualizar» de la página: lanza una
 *    recolección al momento, como mucho una cada 10 minutos. El token nunca sale de aquí.
 *
 * Instalación:
 *  1. script.google.com → Nuevo proyecto → pega este código y guarda.
 *  2. Configuración del proyecto (⚙) → Propiedades del script → Añadir:
 *       GITHUB_TOKEN = token de GitHub de grano fino, solo para este repo, permiso Actions: Read and write
 *  3. Ejecuta «instalarDisparador» una vez y acepta los permisos (activador horario).
 *  4. Para el botón: Implementar → Nueva implementación → tipo «Aplicación web»
 *       Ejecutar como: Yo · Quién tiene acceso: Cualquier usuario → Implementar.
 *     Copia la URL que termina en /exec y ponla en harvester/config.yaml → trigger_url.
 *     Si más adelante cambias este código: Implementar → Gestionar implementaciones → editar → Nueva versión
 *     (así la URL no cambia).
 */
const OWNER = 'utilizas';
const REPO = 'discover-prensa';
const WORKFLOW = 'discover.yml';
const PAUSA_MIN = 10;   // mínimo entre recolecciones pedidas desde la web

function lanzarDiscover() {
  const token = PropertiesService.getScriptProperties().getProperty('GITHUB_TOKEN');
  if (!token) throw new Error('Falta la propiedad GITHUB_TOKEN en Configuración del proyecto → Propiedades del script');
  const url = `https://api.github.com/repos/${OWNER}/${REPO}/actions/workflows/${WORKFLOW}/dispatches`;
  const res = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    payload: JSON.stringify({ ref: 'main' }),
    muteHttpExceptions: true
  });
  const code = res.getResponseCode();
  if (code !== 204) throw new Error(`GitHub respondió ${code}: ${res.getContentText().slice(0, 300)}`);
  CacheService.getScriptCache().put('ultimo', String(Date.now()), PAUSA_MIN * 60);
  console.log('Workflow lanzado: ' + new Date().toISOString());
}

/** Botón «Actualizar» de la página (aplicación web). Responde en JSON. */
function doGet() {
  const cache = CacheService.getScriptCache();
  const ultimo = Number(cache.get('ultimo') || 0);
  let out;
  if (ultimo && Date.now() - ultimo < PAUSA_MIN * 60 * 1000) {
    out = { ok: true, status: 'throttled', minutos_desde_ultimo: Math.round((Date.now() - ultimo) / 60000) };
  } else {
    try {
      lanzarDiscover();
      out = { ok: true, status: 'launched' };
    } catch (err) {
      console.error(err);
      out = { ok: false, status: 'error', message: 'no se pudo lanzar (ver Ejecuciones en Apps Script)' };
    }
  }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

/** Crea (o recrea) el activador horario. Ejecutar una sola vez. */
function instalarDisparador() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'lanzarDiscover')
    .forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('lanzarDiscover').timeBased().everyHours(1).create();
  console.log('Activador horario instalado.');
}
