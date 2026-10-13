# QuantBot: preparación de investigación histórica 1h/4h

Esta entrega habilita la **preparación** de experimentos BTCUSDT Spot horarios y de cuatro horas. No ejecuta la segunda campaña, no selecciona parámetros con sus resultados y no incorpora órdenes reales ni paper trading continuo.

## Separación temporal obligatoria

- **Desarrollo:** velas con cierre anterior a `2026-07-01T00:00:00Z`. Pueden importarse y usarse para diseñar futuras evaluaciones.
- **Holdout final:** velas con cierre desde `2026-07-01T00:00:00Z`. La importación mensual 1h/4h y las evaluaciones edge lo rechazan. Una petición histórica debe indicar `end` no posterior al límite; el runner vuelve a comprobar las velas realmente suministradas. No se usó este período en los benchmarks.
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
