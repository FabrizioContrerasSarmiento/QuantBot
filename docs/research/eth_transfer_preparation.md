# Preparación ETH completada — esperar autorización de ejecución

**LISTO PARA EJECUTAR técnicamente; NO ejecutar hasta autorización explícita.** Rama `docs/eth-transfer-protocol`. Corrección de código: `5f8bff8c8f835492ef4002f389c88c85aaa6d65d`. No se modificaron configuración, protocolo, reglas de clasificación, estrategias, selección, ledger, fills, contabilidad, esquema ni resultados BTC.

## Cambio y pruebas

Único archivo de producción modificado: `backend/app/market_data/history_import.py`. Símbolo explícito permitido BTCUSDT/ETHUSDT, BTC por defecto; propagación a fuente/nombre CSV, velas, manifiestos, consultas, bloqueo e invalidación preventiva de señales. Rechaza identidad inconsistente del archivo, velas o manifiesto persistido. Conserva checksum opcional del contrato BTC; esta importación ETH exigió los 20 checksums congelados.

`test_eth_import.py` cubre fuente y símbolo, rechazo de archivo y manifiesto incorrectos, separación BTC/ETH, conflictos atómicos, idempotencia y bloqueo PostgreSQL por mercado. El bloqueo ETH no espera al BTC; un segundo bloqueo BTC termina por `lock_timeout` en aproximadamente cinco segundos, hace rollback y permite adquirir después. No se lanzó POST de evaluación para comprobar el semáforo.

Resultado conjunto focalizado: **13 aprobados, 1 omitido, 6 deseleccionados**. El omitido es la comprobación PostgreSQL histórica antigua cuyo URL opcional no se configuró; sí se ejecutaron las dos pruebas PostgreSQL nuevas contra la base desechable migrada. No se seleccionaron tests que ejecutan estrategias. Ruff de todo backend aprobado; diff sin errores. No se repitieron TypeScript/build: frontend intacto.

Las dos bases nuevas aplicaron todas las migraciones existentes hasta `20261013_0010`. Un primer comando Alembic se lanzó desde el directorio incorrecto y no migró; se corrigió el directorio. La construcción de imagen requirió configuración Docker temporal y constructor local por restricciones del entorno; no se cambiaron dependencias ni reglas financieras. Son correcciones de preparación, sin solicitudes de evaluación ni reintentos financieros.

## Datos y reproducción

Base de preparación: `quantbot_eth_transfer_research`; base desechable de pruebas: `quantbot_eth_transfer_import_test`. Ninguna usa la base BTC de resultados. Veinte ZIP oficiales de octubre 2024–mayo 2026, exactamente los congelados: SHA-256 y checksum comprobados antes de escribir.

Persistidas **3.648 velas ETHUSDT 4h y 20 manifiestos**, con correspondencia exacta de timestamps, OHLCV, mercado y cierre contra los originales. Continuidad 4h completa. Segunda importación: **0 filas nuevas**. Selección del experimento: **3.596 velas**, 500 iniciales y 3.096 de evaluación, 24 ventanas de 129.

- SHA-256 de configuración: `4ee277ab62831ba211fddc208e8a9b6410701d594d3ae851d6419c8c12b69440`.
- Hash canónico: `98bfb0be40ef0133bde6bef062195358f6c6482ec2eefa721361c2639625d26c`.
- Hash del dataset seleccionado: `3048927a04be75489e0c2ec0852830fbcd28aeeb9b0eca9a384f7f4017df63a1`.

Cero experimentos, cero backtests y cero señales en la base ETH. No hubo acceso al holdout BTC ni cálculos financieros ETH. OOS retrospectivo y preliminar, virginidad no verificada.

## Entorno y seguridad

Imagen local real: `sha256:45a0509bcd623ae407632036c44fbff78e8eee09d5d6b72d992f93f82eec1bf7`. No tiene RepoDigest de registro; se conserva su Image ID por contenido. Deriva offline de la imagen de dependencias auditada `sha256:6b59e172a3228c9b3357d020022a9d1b7ee5055ac738a16cffcbaaee8aae89b8`. Declara realmente el commit de corrección; se contrastaron los **51 archivos Python de aplicación** con el árbol de ese commit.

GET `/health` 200, `LIVE_TRADING_ENABLED=false`, collector false; un proceso uvicorn con `--workers 1`, sin hijos de evaluación. Conexiones locales y del contenedor: `lock_timeout=5s`, `statement_timeout=120s`. Aplicación con límite duro 1 GiB; muestras de reposo ~60,63 MiB aplicación y ~51,3 MiB PostgreSQL; entorno ~1,61 GiB sobre límite global 32 GiB. Estas muestras no son picos durante backtesting. PostgreSQL sigue sin límite propio: mantener supervisión del conjunto y margen libre de al menos 4 GiB.

Se conserva la evidencia sintética de recursos del perfil numérico idéntico BTC Donchian 4h (`second_campaign_benchmark.json`, perfil 7): tres repeticiones de tendencia y tres de actividad, máximos 5,452 s/222,07 MiB. No se ejecutaron nuevos benchmarks de estrategia ETH durante esta preparación. Sólo cambió el importador; motor y dependencias conservados. Revalidar controles al iniciar el futuro experimento y detenerse ante cualquier discrepancia, sin reintentos automáticos.

Servicios de preparación y PostgreSQL detenidos normalmente al finalizar; volumen e imagen conservados. Backup local `eth_research.dump`, logs, scripts de importación/verificación y hashes en `/workspace/quantbot-eth-transfer-data/preparation/`. [Evidencia versionada](eth_transfer_preparation_evidence.json) conserva mediciones, identidad, inventario y hashes de artefactos.

## Presupuesto y próxima puerta

El JSON registra el tiempo de pared medido de esta preparación. El tiempo laboral efectivo de la revisión anterior no fue registrado por separado: no se inventa. Para control conservador se descuentan de las 4,5 jornadas restantes **0,75 de revisión y 1 de preparación**, aunque la preparación medida fue menor: **quedan como máximo 2,75 jornadas** dentro del techo original. Son reservas de presupuesto, no jornadas afirmadas como trabajadas; cualquier tiempo humano adicional se descuenta del saldo.

No hay bloqueos técnicos detectados. Antes de la ejecución única: autorización explícita, comprobación del commit/imagen/hashes/base, worker único, timeouts, memoria y cero trabajos activos. Sin cambios de configuración ni consultas BTC. Política de parada congelada vigente. No fusionar ni iniciar automáticamente.
