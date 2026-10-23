# Segunda campaña: parada antes del primer experimento

**Estado: DETENIDA, 0/8 experimentos ejecutados.** La autorización se ejerció sólo hasta la verificación previa y el intento de iniciar el lanzador. Se aplicó la política de parada ante el error descrito abajo. No se envió ningún POST a `/api/edge-evaluations/run`, no hay resultados financieros nuevos y no se reintentó ningún experimento.

## Verificación previa completada

- Rama `docs/second-campaign-protocol`, árbol limpio antes del inicio, commit auditado `1743b99b3fa8d020c9d27a1f0c04d9d21089740f`. `main` permaneció en `938d323a95389d9711dfd0a5294a3b57b01f0401`.
- Configuraciones SHA-256 `23a46846da3321cce63f843ebf9296a5c7023093fbde501be4b313b8b20457d3`; ocho hashes canónicos y presupuestos verificados.
- Los 79 ZIP requeridos y sus checksums coinciden con el manifiesto; las 35.250 velas persistidas coinciden con sus fuentes en timestamps y OHLCV. Se calcularon los hashes esperados de dataset completo y evaluado para los ocho perfiles, sin ejecutar estrategias.
- Un worker, collector deshabilitado, `LIVE_TRADING_ENABLED=false`, `lock_timeout=5s`, `statement_timeout=120s` y tope de 1 GiB de aplicación verificados desde el contenedor. No había jobs `running` ni experimentos reales completados.
- Procedencia real conservada: código declarado `78ff786a07a14ea1beb16dc77e1ae12366682b6c`, procedencia `declared`; los 51 archivos Python de aplicación coinciden con el checkout auditado. Imagen `sha256:6b59e172a3228c9b3357d020022a9d1b7ee5055ac738a16cffcbaaee8aae89b8`. No se atribuyó al contenedor el SHA del preregistro.

## Incidente operativo y estado final

El script externo de supervisión definió una función llamada `http`, ocultando el módulo importado `http.client`. La primera consulta GET a `/health` falló con `AttributeError: 'function' object has no attribute 'client'` **antes de llegar al bucle que envía los experimentos**. Es un error del lanzador preparado para esta sesión, no del motor financiero. La marca de inicio preventivo se conserva para impedir una repetición accidental.

Se comprobaron tanto los logs del backend (ningún POST de evaluación) como los IDs de PostgreSQL: sólo permanecen los dos errores históricos de diagnóstico, `a45ead3e-cad0-48a5-9d03-519adb0032b2` y `69a18576-9c8b-4269-b67e-8b2d43168887`. No se creó ninguna fila nueva. El backend se detuvo normalmente con código 0; no hay trabajos `running` ni hijos de evaluación en ejecución.

Se preservó el script original y se preparó una copia con la única corrección de nombres `http` → `http_request`. Se validaron únicamente GET `/health` (HTTP 200, trading real false), procesos, estado de base de datos e inicialización de lecturas del monitor; no se invocó el bucle de ejecución de la copia corregida. Hash del script original: `5db901148fbc202c5467a14a48cbb9ec31b0ba478f81e2792e2c999171ba7f9b`; hash de la copia corregida: `4eb85447673e776a178edfe398efbb456ec6f830c503597f5d22c1b6ca3bf235`. No cambió ningún archivo de aplicación, estrategia, configuración, costo, período o regla de clasificación.

No corresponde responder con retornos, operaciones, comparaciones o clasificaciones: **no existen resultados de esta campaña**. Las cuatro hipótesis siguen sin evaluar. Si se autoriza reanudar, serán los mismos ocho experimentos preregistrados y seguirán siendo investigación retrospectiva preliminar, con virginidad del OOS no verificada. No se accedió al holdout ni se habilitó trading real.

## Evidencia y autorización pendiente

El [paquete de evidencia](second_campaign_execution_incident.json.gz), SHA-256 `54cadb63705fe953125500e40bc8ae37f09705ad1fe47b7d5455e7861b7dbf85`, conserva verificación previa, hashes de los 51 archivos, hashes esperados de los datasets, protocolo y configuraciones congelados, identidad del contenedor, logs, incidente y estado final. Los scripts exactos y su copia corregida permanecen fuera de Git en `/workspace/quantbot-second-campaign-data/second_campaign_20261023/`; no se incorporaron sus cadenas locales de conexión al paquete público.

**No reanudar automáticamente.** La instrucción del usuario exige detenerse ante errores y solicitar autorización antes de continuar. La copia corregida está preparada, pero la campaña permanece detenida hasta recibir esa autorización. No se fusionó `main` ni se inició otra investigación.
