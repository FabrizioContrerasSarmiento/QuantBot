# Preparación revisada de la segunda campaña, sin evaluaciones reales

**Decisión propuesta: LISTO PARA REVISIÓN FINAL.** Se aplicó únicamente la exclusión autorizada de enero–marzo de 2023 a los dos desarrollos 1h. El ZIP oficial anómalo `BTCUSDT-1h-2023-03.zip` y su checksum permanecen inalterados en cuarentena. No se crearon estrategias, fills, resultados financieros ni snapshots de evaluación; no se consultó el holdout desde `2026-07-01T00:00:00Z`.

## Prerregistro y decisión estadística

El [protocolo](second_campaign_protocol.md) y las [ocho configuraciones](second_campaign_configs.json) conservan cuatro hipótesis, candidatos, costos, selección de entrenamiento, reglas de ejecución y cuatro validaciones OOS sin cambios. Sólo los desarrollos 1h de medias y Donchian comienzan `2023-04-01T00:00:00Z`, con 15.384 velas, 25 ventanas completas y 484 velas finales no probadas. Sus hashes canónicos nuevos son, respectivamente, `2fc0c2b6a670a62435ce0b0c3e1283693ea9f88e19c1862185867bb6bcfd7a63` y `3168edd0ff8eea5d8a1faf6aff6cfeb3948bc0b06ce2892709572a5366051de5`; los otros seis hashes no cambiaron. SHA-256 del archivo de configuraciones: `23a46846da3321cce63f843ebf9296a5c7023093fbde501be4b313b8b20457d3`.

Las reglas `DESCARTAR / INCONCLUSA / CANDIDATA PARA MÁS PRUEBAS` sólo utilizan las **24 ventanas de validación por hipótesis** y los umbrales fijados antes de ver resultados reales. El paso de 30 a 25 ventanas de desarrollo 1h no cambia ningún umbral ni permite elegir retrospectivamente variantes. Toda conclusión futura seguirá siendo **retrospectiva y preliminar**: la virginidad del OOS 2025–mayo 2026 continúa no verificada.

## Datos seleccionados e importados

El [manifiesto de selección](second_campaign_required_archives.json) contiene exactamente **79 ZIP oficiales** con sus URLs, checksums SHA-256, conteos y extremos: 38 meses 1h (`2023-04`–`2026-05`) y 41 meses 4h (`2023-01`–`2026-05`). SHA-256 del manifiesto: `332286236c9518f6186f6432bc6fbaed2d85ab0cf03fc04a38b0b7aa853810f1`; digest de las líneas `intervalo:mes:SHA-256`: `0e2fc8656fc32d9e537fceffaa3242e89adb8d52da9ae8c55fcd91f4ccf330a8`. Los ZIP 1h de enero–febrero de 2023 son válidos pero no forman parte del dataset requerido. El 1h de marzo sigue en cuarentena; no se interpoló, fabricó ni modificó ninguna vela.

Antes de escribir en PostgreSQL, los 79 ZIP pasaron el validador mensual con su `.CHECKSUM`, el orden continuo de aperturas dentro y entre meses, cierres regulares en ms/µs y los límites exactos de las ocho configuraciones. La serie 1h contiene **27.768 velas**, desde `2023-04-01T00:00:00Z` hasta el cierre `2026-05-31T23:59:59.999999Z`; la 4h contiene **7.482**, desde `2023-01-01T00:00:00Z` hasta el mismo cierre. Ninguna fecha alcanza junio o julio de 2026.

La base separada `quantbot_second_campaign_research` está migrada hasta `20261013_0010` y contiene esos **35.250 registros y 79 manifiestos**. Se compararon **todas** las filas persistidas con sus ZIP: exchange, símbolo, intervalo, apertura, cierre, OHLCV y estado cerrado coinciden. Reimportar los 79 archivos insertó **0** filas y conservó los mismos conteos. `edge_experiments` contiene sólo dos filas históricas `error` de pruebas de timeout sobre la base vacía: **0 `completed`, 0 `running` y 0 resultados financieros**. El respaldo de ZIP y manifiestos sigue fuera de Git en `/workspace/quantbot-second-campaign-data/`.

## Mediciones y operación

Se repitieron únicamente los dos perfiles afectados, con el mismo generador sintético de semilla `62002`, patrones `active` y `trend`, y tres repeticiones por patrón. Los 12 llamados por API terminaron HTTP 200. El [registro de benchmark actualizado](second_campaign_benchmark.json) conserva las 36 mediciones anteriores de los otros seis perfiles, cuyos hashes son idénticos.

| Desarrollo 1h revisado | Tiempo máximo active/trend | Pico cgroup active/trend | Límite |
|---|---:|---:|---:|
| Medias | 16,488 / 16,375 s | 433,05 / 434,49 MiB | 60 s; 750 MiB |
| Donchian | 18,260 / 15,683 s | 499,59 / 414,54 MiB | 60 s; 750 MiB |

El contenedor aplicó `memory.max=1 GiB`; el medidor muestrea cada 50 ms y el límite duro cubre picos entre muestras. La configuración de investigación conserva un solo worker, collector deshabilitado, `LIVE_TRADING_ENABLED=false`, `lock_timeout=5s` y `statement_timeout=120s`. `/health` devolvió `database=true` y `live_trading_enabled=false`; PostgreSQL seguía con esos timeouts y sin trabajos `running`. La suite backend terminó con **143 tests aprobados, 1 omitido** en una base descartable migrada; Ruff pasó. Su propio cgroup **no tiene límite duro de memoria** (`memory.max=max`); el pico observado del contenedor actual, incluida la importación y verificaciones, fue 181,11 MiB. Esa observación no garantiza el consumo durante evaluaciones reales. Persisten además los riesgos documentados de interrupciones abruptas del padre y protección del holdout a nivel de aplicación, sin aislamiento físico.

La importación es preparación de datos, no una evaluación. La campaña continúa detenida hasta que una auditoría independiente revise el período revisado, manifiestos, mediciones y límites operativos. No fusionar ni ejecutar ninguna de las ocho configuraciones sólo por este estado.
