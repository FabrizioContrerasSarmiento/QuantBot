# QuantBot — correcciones de auditoría de Fase 4.2

Esta rama parte de `fix/backtesting-phase4-1` en `691902f` y cierra los defectos H07 y H08 de la
segunda auditoría. No agrega trading real ni modifica estrategias. La evidencia adversarial está
en `backend/tests/test_phase42_postgres.py`; se ejecuta contra una base PostgreSQL desechable.

## H07: contrato contable persistido

`backtest_fills` y `backtest_equity_points` almacenan precios, cantidades, dinero y drawdown en
`NUMERIC(38,18)`: máximo 20 dígitos enteros y quantum `1e-18`. Las velas del mercado y los
snapshots usan `NUMERIC(28,10)`. `CandleData` rechaza precios/volumen fuera de esta última escala.
El capital inicial y todos los campos monetarios aceptados se comprueban antes de insertarse.

BUY dimensiona la **cantidad** hacia abajo a `1e-18`, luego liquida el nominal como
`floor(cantidad × precio, 1e-18)` y la comisión como `ceil(nominal × tasa, 1e-18)`. El efectivo,
la posición y el costo base se actualizan con esos valores ya representables. SELL liquida el
nominal sobre la cantidad persistible, con la misma regla, antes de tocar el portafolio. Un
nominal positivo que se volvería cero se rechaza con 422 y la corrida queda `error`, sin fills
parciales. El precio ejecutado se cuantiza de forma adversa: arriba en BUY y abajo en SELL.
Equity = efectivo + `floor(cantidad × close, 1e-18)`; Buy & Hold usa la misma regla. Drawdown y
costo estimado también se cuantizan antes de guardarse. Las fracciones inferiores al quantum
son reglas explícitas de liquidación, no redondeos implícitos de PostgreSQL. El residuo de efectivo
de una compra depende de `precio × quantum de cantidad` y de la comisión; no se promete un máximo
constante en USDT. El escenario de cantidad `1,5e-18` compra `1e-18` y liquida `0,5` USDT, sin
crear el desfase de `0,25` USDT que generaba la persistencia anterior. Los datos de corridas ya
guardadas no se recalculan ni se declaran reconciliados retroactivamente.

## H08: publicación causal de señales

Lectura/evaluación/publicación y upsert de velas adquieren primero el mismo advisory lock
transaccional PostgreSQL, derivado de `(exchange, symbol, interval)`. Cada transacción toma un
solo lock de mercado antes de filas de velas o señales; las señales se revisan en orden estable.
Esto incluye inserciones sin fila previa. La API verifica nuevamente la identidad completa de
las velas leídas, bajo el lock, inmediatamente antes de publicar. El lock permanece hasta el
commit de señales. Si la corrección gana primero, la evaluación lee el dataset nuevo; si la
evaluación gana primero, la corrección espera y retira sus señales después. Una discrepancia de
identidad aborta la evaluación. Las retractaciones por vela corregida se guardan en
`strategy_signal_revisions.reason = candle_correction`; una reevaluación posterior puede publicar
SELL o dejar la señal inactiva ante HOLD. Los writers externos deben usar el mismo protocolo de
repositorio; escrituras SQL directas fuera de él no reciben esta garantía.

## API, procedencia y compatibilidad

`GET /api/backtests/{id}` y la respuesta de creación incluyen `code_provenance`:
`verified_checkout` (Git limpio para rutas ejecutables relevantes), `dirty` (también archivos no
rastreados relevantes), `declared` (`QUANTBOT_CODE_VERSION`) o `unknown`. El SHA declarado de una
imagen Docker no prueba que la imagen contenga ese código; `unavailable` tampoco acredita replay.
El inventario Git evita archivos `.env` y contenido ignorado. Dependencias y proceso de build no
están atestados, incluso cuando el checkout es limpio.

`dataset_full_start`, `testing_start` y `periods` distinguen el snapshot íntegro, warm-up,
training y testing. `dataset_start` se conserva para compatibilidad: en corridas nuevas es el
inicio del dataset completo; en split históricos puede seguir siendo el inicio de testing.
`periods` es `null` para corridas antiguas sin snapshot. `snapshot_status` es `available` o
`unavailable` tanto en la corrida como en `/candles`; un arreglo de velas vacío con
`unavailable` significa que no existe copia histórica, no que el mercado estuviera vacío.

La métrica de API `gross_return_for_net_accepted_orders` reemplaza el nombre engañoso
`gross_return_before_costs`. El dashboard la muestra como retorno sin costes de órdenes aceptadas
por el portafolio neto. Corridas antiguas se presentan con el nuevo nombre sin alterar el valor
guardado. No representa una estrategia contrafactual independiente sin costes.

La migración `20261011_0006` agrega metadatos y motivo de revisiones. Conserva artefactos viejos;
marca snapshots 4.1 existentes como disponibles y mantiene los anteriores como no disponibles.
Se debe ejecutar `cd backend && alembic upgrade head` antes de iniciar API o collector.

Permanecen H10 (futuras estrategias arbitrarias), H11 (corridas running abandonadas) y H12
(fills OHLCV sin profundidad ni latencia). Estos resultados son de investigación y no acreditan
ejecutabilidad de operaciones reales. Antes de Fase 5 corresponde una tercera auditoría independiente.
