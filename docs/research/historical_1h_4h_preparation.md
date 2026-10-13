# QuantBot: preparación de investigación histórica 1h/4h

Esta entrega habilita la **preparación** de experimentos BTCUSDT Spot horarios y de cuatro horas. No ejecuta la segunda campaña, no selecciona parámetros con sus resultados y no incorpora órdenes reales ni paper trading continuo.

## Separación temporal obligatoria

- **Desarrollo:** velas con cierre anterior a `2026-07-01T00:00:00Z`. Pueden importarse y usarse para diseñar futuras evaluaciones.
- **Holdout final:** velas con cierre desde `2026-07-01T00:00:00Z`. El laboratorio aplica la misma política a 1m/5m/1h/4h: valida el período solicitado y las velas reales antes del snapshot, en el runner y al invocar directamente el motor con cualquier `BacktestConfig`. Un `end` explícito no puede pasar el corte; sin `end`, 1m/5m se consulta sólo hasta el último microsegundo anterior. 1h/4h exige `end`. La importación mensual también valida las velas al persistir. No se usó el holdout en los benchmarks.
- El holdout necesita más historia antes de constituir una prueba final sólida, especialmente en 4h. Liberarlo exigirá un cambio explícito y revisado de esta política, tras fijar candidatos, costos y ventanas sin consultarlo. Los OOS ya examinados en la primera campaña 1m/5m no cuentan como prueba independiente de una hipótesis ajustada a ellos.

## Límite elegido mediante mediciones

El contrato general `BacktestConfig` de Fase 4 conserva `limit <= 5000` e intervalos 1m/5m. `ResearchBacktestConfig`, usado por edge, conserva ese límite para 1m/5m y permite 1h/4h con `limit <= 30000`. Esto alcanza aproximadamente **3,4 años** de 1h o **13,7 años** de 4h, sujeto a disponibilidad histórica. Continúan los máximos de 4 candidatos, 3 escenarios de costos y 50 ventanas OOS. Las fórmulas, selección en entrenamiento, señales T+1, fills, costos y ledger OOS no cambian. La única extensión métrica son los factores de anualización para Sharpe: 8760 velas/año en 1h y 2190 en 4h; los factores previos permanecen idénticos.

Medición previa a habilitar el límite: 24 ZIP oficiales de Binance Data Vision, 1h y 4h de enero a diciembre de 2024, verificados contra sus `.CHECKSUM`. Son 8784 velas reales 1h y 2196 velas reales 4h. Para medir historiales más largos **se repitieron los valores OHLCV de 2024 con nuevas fechas continuas**. Esa extensión sólo mide costo informático; **no es dato real ni resultado de inversión**. Se ejecutó el runner auditado en procesos aislados, Python 3.12, PostgreSQL no incluido en el tiempo medido. La memoria es RSS máxima del proceso; tamaños JSON sin comprimir.

| Intervalo y velas | Perfil | Ventanas | Tiempo | RSS máx. | Snapshot | Resultado |
|---|---|---:|---:|---:|---:|---:|
| 1h 5000 | 1 candidato, 1 estrés | 10 | 1,42 s | 79,6 MiB | 1,30 MiB | 1,17 MiB |
| 1h 30000 | 1 candidato, 1 estrés | 26 | 13,69 s | 293,5 MiB | 7,83 MiB | 7,52 MiB |
| 1h 30000 | 3 candidatos, 2 estreses | 26 | 33,18 s | 349,5 MiB | 7,83 MiB | 7,52 MiB |
| 1h 50000 | 1 candidato, 1 estrés | 46 | 25,02 s | 471,1 MiB | 13,05 MiB | 13,26 MiB |
| 1h 50000 | 3 candidatos, 2 estreses | 46 | 58,46 s | 542,5 MiB | 13,05 MiB | 13,27 MiB |
| 4h 12000 | 3 candidatos, 2 estreses | 8 | 9,67 s | 165,7 MiB | 3,14 MiB | 2,32 MiB |

**Decisión:** 50 000 se aproxima a un minuto de cálculo y supera 540 MiB antes de sumar API, ORM y PostgreSQL. Se habilitan **30 000** como límite inicial; una prueba optativa de 30 000 comprueba tiempo y memoria sobre una muestra determinista. Los benchmarks no garantizan los mismos recursos en otra máquina. Cada experimento todavía almacena su snapshot y resultado JSON; muchas repeticiones con 30 000 velas pueden crecer la base. Antes de ampliar el volumen o subir el límite, medir el camino API+PostgreSQL y revisar compresión/deduplicación sin reescribir experimentos previos.

Con la implementación final, la prueba optativa de 30 000 velas 1h completó 26 ventanas en **13,59 s** y el proceso de pytest alcanzó **338,7 MiB** de RSS máximo. Usa una serie determinista repetida para verificar recursos y causalidad; tampoco es evidencia de rentabilidad.

## Procedencia e importación

La importación usa archivos mensuales públicos `data.binance.vision/data/spot/monthly/klines/BTCUSDT/{1h|4h}/`. Lee también el `.CHECKSUM` de Binance; si está publicado, exige SHA-256 exacto. Un 404 de checksum se registra expresamente como `checksum_verified=false`, conservando igualmente el SHA-256 calculado. Cualquier otro error HTTP o checksum incorrecto aborta. Registra URL, hash, estado del checksum, mercado, intervalo, mes, cantidad y rango en `historical_candle_imports` (migración `20261013_0010`). No se añaden columnas a experimentos antiguos.

Antes de escribir, valida el nombre y tamaño del ZIP/CSV, las 12 columnas, timestamps enteros en milisegundos o microsegundos, OHLCV Decimal, horario esperado, cierres confirmados, número completo de velas del mes, duplicados y gaps. El mes se confirma en una transacción con el mismo bloqueo de mercado que usan las escrituras normales. Las velas idénticas se omiten; cualquier vela existente distinta aborta **todo el mes** y exige revisión manual. Una inserción histórica anterior a señales aún activas también se rechaza, para evitar señales obsoletas. Repetir un import válido no duplica filas ni manifiestos. La ruta pública REST de Binance respondió HTTP 451 en el entorno de desarrollo; Data Vision y sus checksums estuvieron accesibles.

Ejemplo de validación, seguido de importación deliberada en una base migrada de desarrollo:

```bash
cd backend
python -m app.market_data.history_import --interval 1h --from-month 2023-01 --through-month 2025-12 --dry-run
python -m app.market_data.history_import --interval 1h --from-month 2023-01 --through-month 2025-12
```

El comando usa `DATABASE_URL` para la segunda línea y no accede a fondos ni envía órdenes. Los meses de holdout se rechazan antes de descargarse. La importación no inicia automáticamente evaluaciones.

## Compatibilidad y verificación

Los experimentos históricos conservan configuración, hashes, IDs y snapshots inline; la migración sólo agrega una tabla de manifiestos. Se verificó PostgreSQL 16 desde base nueva y desde la revisión `20261012_0009` con una fila edge anterior: su configuración, hash, retorno y versión de código permanecieron iguales. Se importó un ZIP real de enero de 2024 dos veces en una base temporal: 744 velas nuevas en la primera ejecución y cero en la segunda, con checksum válido. Los tests reproducen desde el artefacto de la primera campaña un experimento 1m y otro 5m con resultados íntegros idénticos.

Los benchmarks no prueban ventaja financiera. No se han hecho búsquedas masivas de parámetros ni evaluaciones exploratorias con el holdout.

## Controles de Fase 6.2 para la segunda campaña

**Acceso temporal.** `GET /api/market/candles?purpose=research` y `/ws/market?purpose=research` devuelven sólo velas cerradas antes del corte, para cualquier intervalo admitido. El modo operativo predeterminado conserva los endpoints de mercado existentes, que necesitan mostrar datos recientes. Tanto `/api/edge-evaluations/run` como `/api/backtests/run` excluyen el período reservado antes de calcular o persistir resultados. Los detalles y snapshots históricos con datos posteriores al corte responden 403; los backtests antiguos de ese período tampoco aparecen en el listado de investigación. Sus filas permanecen intactas. Los resultados históricos pre-holdout y sus identificadores se pueden reproducir como antes. Un experimento edge nuevo no guarda snapshots del período reservado aun si una consulta interna devuelve filas inesperadas.

**Garantía y límite:** los validadores impiden la incorporación del holdout por las rutas de investigación de esta aplicación. La tabla `market_candles` y las credenciales de base de datos siguen compartidas con el collector; no existen roles ni almacenamiento físicamente separados. Un cliente con acceso operativo o directo a Binance puede observar el período reservado. Por lo tanto, el holdout todavía requiere aislamiento de permisos/dataset para una evaluación final independiente. La política no altera registros antiguos.

**Presupuesto y cancelación.** Antes de iniciar un experimento, se calcula un límite conservador de **12 000 000 unidades**:

`ventanas × entrenamiento × suma(factores de candidatos) + ventanas × (entrenamiento + prueba) × (1 + escenarios de estrés + candidatos) × factor máximo`.

El factor Donchian es su `lookback_period` porque recorre la ventana anterior en cada vela; los indicadores actuales RSI y medias tienen factor 1 por su cálculo lineal. Además se mantienen 30 000 velas y 50 ventanas máximas. La evaluación web corre en un proceso hijo con plazo de **90 segundos**; al vencer, el padre lo termina, registra estado `error` y devuelve 504, liberando el cupo local. Una caída abrupta del padre o la máquina todavía puede dejar una fila `running`: sigue pendiente la recuperación general H11. El presupuesto estima trabajo, no garantiza tiempo o memoria idénticos en otras máquinas.

El perfil adversarial de 30 000 velas, entrenamiento 4 000, prueba 520, **50 ventanas**, candidatos Donchian 497–500 y tres estreses consumió más de 180 s antes de esta corrección. Ahora se calcula en **1 302 800 000 unidades** y se rechaza antes de ejecutar la estrategia: **1,00 s**, **142,6 MiB** de RSS del proceso de prueba, con datos sintéticos previos al corte. Un perfil admitido de 30 000 velas 1h, 26 ventanas, un candidato Donchian con lookback 2 y un estrés completó el camino API+PostgreSQL en **17,33 s**. Su respuesta fue HTTP 200, **6,18 MB**, con RSS máximo **305,2 MiB** del padre y **331,1 MiB** del hijo (picos separados, no suma simultánea garantizada). Los dos perfiles son sólo pruebas de recursos; no aportan evidencia de edge.

**Listado.** `GET /api/edge-evaluations` selecciona columnas de resumen y comprueba `snapshot_available` con `IS NOT NULL` en PostgreSQL, sin cargar JSON de snapshots o resultados. Conserva `limit` 1–50 y el mismo contrato de respuesta. Las consultas individuales de detalle/snapshot siguen cargando su JSON cuando se solicita expresamente.

Con los mismos diez snapshots sintéticos de 30 000 velas (77,7 MB de JSON en total), listar diez resúmenes de 4 797 bytes pasó de **0,99 s / 458,7 MiB** de RSS máximo a **0,03 s / 67,9 MiB** en procesos independientes. La prueba PostgreSQL además inspecciona el SQL para verificar que no selecciona las columnas JSON completas. El tamaño de almacenamiento de snapshots individuales continúa siendo un costo de la investigación y requiere supervisión.

## Riesgos aceptados al integrar Fase 6.2 en `main`

La auditoría independiente aprobó con observaciones `ab2f22de9450e3734d5e553689133a089eafa12e` para investigación supervisada con **un solo worker**. La integración no autoriza trading real, paper trading desatendido ni la segunda campaña. Permanecen estos riesgos:

- **Presupuesto RSI:** la estimación trata RSI como costo lineal y no está suficientemente calibrada para combinaciones exigentes. Un trabajo admitido puede agotar los 90 segundos o consumir mucha memoria. Supervisar tiempo y memoria; recalibrar antes de aumentar concurrencia o volumen.
- **Interrupción abrupta:** una caída del proceso padre puede dejar un hijo huérfano y una evaluación persistida en `running`. Reconciliar trabajos al reiniciar y verificar procesos antes de reintentar; la recuperación automática H11 sigue pendiente.
- **Esperas PostgreSQL:** las esperas por bloqueos de base de datos ocurren fuera del timeout del proceso de cálculo. Mantener un solo worker y vigilar bloqueos; agregar límites de espera antes de operar con concurrencia.
- **`snapshot_available` y JSON `null`:** el listado usa `IS NOT NULL` sobre la columna JSON y puede indicar `true` para un valor JSON `null`, mientras el detalle considera que no hay snapshot. No interpretar esa bandera como prueba de reproducibilidad sin comprobar el detalle; corregir el predicado en una revisión posterior.
- **Holdout por aplicación:** el corte de `2026-07-01T00:00:00Z` se impone en las rutas de investigación, pero el dataset y las credenciales siguen compartidos con los servicios operativos. Un acceso directo a la base o a Binance elude esa separación. Aislar almacenamiento y permisos antes de usar el holdout como evaluación final independiente.
