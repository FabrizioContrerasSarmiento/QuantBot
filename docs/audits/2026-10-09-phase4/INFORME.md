# QuantBot — auditoría independiente de Fase 4

**Fecha:** 9 de octubre de 2026. **Veredicto: REQUIERE CORRECCIONES.**

Repositorio auditado: `FabrizioContrerasSarmiento/QuantBot`, commit `8fde8b4e8ff1c7c197b6f420ce240af26f5895d1`.

Auditoría de solo lectura del checkout. No se modificaron código, tests del repositorio, migraciones, configuración de seguridad ni parámetros guardados. Los contraejemplos se ejecutaron en un script temporal, SQLite en memoria y tablas `pg_temp` de PostgreSQL, eliminadas al cerrar sus conexiones. `git status --short` quedó vacío. Las tablas persistentes disponibles antes y después fueron únicamente `public.alembic_version`.


> Publicación posterior autorizada por el propietario: se incorporan los artefactos de esta auditoría al repositorio. El checkout auditado se identifica por el commit indicado arriba; las correcciones posteriores se documentan en [Fase 4.1](../../phase4.1.md). El script se adapta a rutas portables y a una conexión PostgreSQL explícita; ver [instrucciones](README.md).

## A. Veredicto general

**REQUIERE CORRECCIONES.** El núcleo contable y las fórmulas principales funcionan en los escenarios normales comprobados. Las estrategias actuales conservaron las señales de cada prefijo al agregar datos futuros, y las ejecuciones normales usan la apertura de la vela siguiente. Sin embargo, existe un contraejemplo aceptado por los modelos que ejecuta antes de existir la señal; el gráfico comparativo es matemáticamente engañoso; y hay fallos de redondeo, trazabilidad y precisión persistida.

La suite original pasó: **50 aprobados**. La batería independiente ejecutó **43 casos: 35 aprobados y 8 fallidos**, sin casos omitidos ni marcados como fallos esperados. Los ocho fallos corresponden a expectativas auditadas; algunos revelan limitaciones de contrato, no necesariamente errores de las fórmulas financieras. El detalle se clasifica a continuación.

No están disponibles los registros de la corrida EMA 9/21 citada, sus 32 fills ni sus 500 velas. Por lo tanto, **no se certifican los valores específicos de esa corrida**. Para reproducirla hacen falta las velas exactas con timestamps, OHLCV y confirmación; configuración completa; identificador de ejecución; órdenes, fills y equity; y versión exacta del código. Un resumen de métricas no sustituye esa evidencia.

## B. Hallazgos

### H01 — Se puede ejecutar antes del cierre de la vela de señal

- **Severidad:** ALTA. **Tipo:** error confirmado de validación temporal.
- **Ubicación:** [market_data/schemas.py:48](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/market_data/schemas.py#L48), [backtesting/engine.py:226](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L226), [backtesting/engine.py:194](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L194).
- **Explicación:** `CandleData` exige que el cierre sea posterior a su propia apertura. El motor comprueba continuidad entre aperturas, pero no duración de la vela ni que `close_time(T) < open_time(T+1)`.
- **Reproducción ejecutada:** aperturas separadas por un minuto; vela T abre a 00:01 y cierra a 00:02:30; T+1 abre a 00:02. El modelo acepta las velas y el fill registra señal a **00:02:30 UTC** y ejecución a **00:02:00 UTC**.
- **Impacto:** causalidad violada con datos temporalmente malformados, capaces de introducir información futura. No se observó esta anomalía en datos originales de Binance, que no estaban disponibles; el contraejemplo demuestra la ausencia de la garantía en el motor.
- **Corrección recomendada:** validar duración y alineación según la convención del proveedor, ausencia de solapamiento y orden temporal de cada señal/fill. Rechazar el dataset antes de simular.
- **Evidencia:** fallo `test_confirmed_overlapping_candle_breaks_t_plus_one`; sección `overlap` de `evidence.json`.

### H02 — El gráfico de estrategia y Buy & Hold usa escalas incompatibles

- **Severidad:** ALTA por presentación de resultados. **Tipo:** error confirmado.
- **Ubicación:** [backtesting-lab.tsx:69](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/frontend/app/components/backtesting-lab.tsx#L69), [backtesting-lab.tsx:124](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/frontend/app/components/backtesting-lab.tsx#L124), [backtesting-lab.tsx:233](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/frontend/app/components/backtesting-lab.tsx#L233).
- **Explicación:** `linePoints` normaliza cada serie con sus propios mínimo y máximo; luego se superponen ambas curvas en un mismo SVG.
- **Reproducción ejecutada:** se extrajo y ejecutó la función real con Node. Estrategia `[1000, 950, 900]` y benchmark `[1000, 999, 998]` producen exactamente `0,0 500,110 1000,220`.
- **Impacto:** una pérdida del 10% se dibuja igual que una del 0,2%. Las posiciones verticales y cruces no representan comparación de patrimonios. Las cifras de la API no cambian.
- **Corrección recomendada:** escala Y compartida para ambas series, valores/ejes explícitos y tratamiento consistente de series constantes.
- **Evidencia:** fallo `test_confirmed_chart_independent_scales_hide_amounts`; sección `chart`.

### H03 — Redondeo Decimal rechaza una compra financiable y aborta el backtest

- **Severidad:** MEDIA. **Tipo:** error confirmado.
- **Ubicación:** [portfolio.py:44](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/portfolio.py#L44), [engine.py:97](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L97).
- **Explicación:** se redondea el nocional al dividir y luego la comisión al multiplicar. La suma puede exceder el presupuesto en la última cifra Decimal. La comparación estricta lo interpreta como insuficiencia de efectivo.
- **Reproducción ejecutada:** capital `13`, comisión `0.0478`, asignación del benchmark `1`: nocional `12.40694789081885856079404467`, comisión `0.5930521091811414392059553352`, suma `13.00000000000000000000000001`.
- **Impacto:** `ValueError('insufficient cash')` desde Buy & Hold, incluso en un backtest sin señales. Son entradas válidas según `BacktestConfig`. No se produjo saldo negativo: el error es un rechazo espurio.
- **Corrección recomendada:** definir precisión y reglas de cuantización; calcular conservadoramente el nocional y ajustar el residuo de modo que gasto más comisión nunca exceda el presupuesto. No eliminar la comprobación ni introducir una tolerancia arbitraria sin política monetaria.
- **Evidencia:** fallo `test_confirmed_valid_capital_and_fee_rejected_by_rounding`; sección `rounding`.

### H04 — `end` limita aperturas, no la información disponible al final del período

- **Severidad:** MEDIA. **Tipo:** limitación confirmada de contrato, con riesgo de interpretación temporal.
- **Ubicación:** [market_data/repository.py:65](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/market_data/repository.py#L65), [backtesting/api.py:157](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/api.py#L157).
- **Explicación:** el filtro es `open_time <= end`. Por tanto puede incluir una vela cuyo cierre es posterior a `end` y usar ese cierre en señales, valorización y métricas.
- **Reproducción ejecutada por API:** `end=2026-01-01T00:04:30Z`; respuesta con `dataset_end=2026-01-01T00:04:59.999Z`.
- **Impacto:** si `end` se interpreta como corte de información, hay datos posteriores al corte. Filtrar por apertura inclusiva puede ser una convención válida, pero debe declararse; no equivale a un límite temporal estricto. No es un solapamiento interno del split 70/30.
- **Corrección recomendada:** definir el contrato; para un corte de información usar cierre confirmado no posterior a `end`. Si se conserva la semántica por apertura, nombrarla/documentarla y mostrar el período efectivo.
- **Evidencia:** fallo `test_confirmed_end_boundary_exceeds_requested_time`; sección `end_boundary`.

### H05 — Identidad y almacenamiento insuficientes para reproducibilidad exacta

- **Severidad:** MEDIA. **Tipo:** error confirmado en la cobertura del hash; riesgo confirmado de trazabilidad del dataset y código.
- **Ubicación:** [engine.py:262](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L262), [repository.py:25](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/repository.py#L25), [market_data/repository.py:29](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/market_data/repository.py#L29), [models.py:124](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/db/models.py#L124).
- **Explicación:** el hash contiene apertura y OHLCV, pero omite `close_time`, que sí determina señal, equity y límites. Tampoco existe un snapshot inmutable del dataset asociado al run. Una vela confirmada puede reemplazarse por otra confirmada. La versión de estrategia es el literal `phase4-v1`, no el commit ni un hash del código.
- **Reproducciones ejecutadas:** cambiar todos los cierres temporales en 1 ms cambia timestamps de resultados y deja igual el hash. En otra prueba, corregir una vela confirmada cambió el hash de una nueva corrida, mientras la anterior conservó su hash sin conservar el dataset original como artefacto del run.
- **Impacto:** el hash no prueba igualdad de todos los inputs relevantes y no permite recuperar datos reemplazados. Cambios de código podrían compartir la misma etiqueta de versión. Guardar configuración y hash no garantiza replay exacto.
- **Corrección recomendada:** identidad canónica de todos los campos relevantes y del mercado; dataset inmutable/versionado o snapshot; commit y versiones necesarias del motor/estrategia/dependencias. Documentar también cómo se fija la precisión Decimal.
- **Evidencia:** fallo `test_confirmed_dataset_hash_omits_close_time`; pruebas `test_market_correction_changes_history_without_run_snapshot`; secciones `hash_omission` y `mutable_dataset`.

### H06 — El split conserva métricas de training, pero descarta sus artefactos

- **Severidad:** MEDIA. **Tipo:** limitación confirmada de auditabilidad.
- **Ubicación:** [engine.py:48](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L48), [repository.py:49](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/repository.py#L49).
- **Explicación:** se calculan training y testing, pero `orders`, `fills` y `equity` del resultado son exclusivamente los de testing. Training queda resumido en métricas.
- **Reproducción ejecutada:** diez velas; BUY y SELL dentro de training, ninguna señal en testing. `training.execution_count=2`, pero `result.fills=[]` y no hay curva de training que persistir.
- **Impacto:** no se pueden reconciliar desde los artefactos guardados las métricas de training con sus operaciones. Además, `candle_count` incluye todo el dataset mientras `dataset_start` comienza en testing: en el ejemplo, cuenta 10 velas pero la curva contiene 3. No demuestra que las métricas de training estén mal calculadas.
- **Corrección recomendada:** artefactos identificados por segmento y metadatos separados para dataset completo, warm-up y período activo. Permitir reconciliar ambos segmentos.
- **Evidencia:** fallo `test_confirmed_training_artifacts_not_returned`; secciones `training_artifacts` y `split`.

### H07 — Una cantidad válida en memoria puede persistirse como cero

- **Severidad:** MEDIA; impacto económico del contraejemplo diminuto. **Tipo:** error confirmado de consistencia entre capas.
- **Ubicación:** [schemas.py:23](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/schemas.py#L23), [models.py:187](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/db/models.py#L187), [20260104_0004_backtesting.py:70](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/alembic/versions/20260104_0004_backtesting.py#L70).
- **Explicación:** los importes de configuración permiten precisiones arbitrariamente pequeñas; las cantidades calculadas se guardan en `NUMERIC(38,18)` sin normalización previa.
- **Reproducción ejecutada en PostgreSQL temporal:** capital `1000`, asignación `1e-18`, precio `50000`, costos predeterminados. Cantidad en memoria `1.996803915652606438135120925E-20`; cantidad guardada `0E-18`; nocional guardado `9.99E-16`; métricas JSON indican `open_position=true`.
- **Impacto:** existe un fill con nocional positivo y cantidad almacenada cero, y las métricas discrepan del estado persistido. En cantidades ordinarias el roundtrip ensayado quedó dentro de `1e-18`; no se encontró una pérdida material de patrimonio con parámetros típicos.
- **Corrección recomendada:** una política explícita de unidades, mínimos y redondeos compartida por validación, simulación y persistencia; rechazar cantidades no representables antes de ejecutar. Los filtros reales del exchange son otra capa y no deben inventarse.
- **Evidencia:** fallo `test_confirmed_postgres_small_quantity_disappears`; sección `postgres_precision`.

### H08 — Una reevaluación puede devolver SELL mientras la señal persistida sigue siendo BUY

- **Severidad:** MEDIA. **Tipo:** error confirmado de consistencia en Fase 3; no contamina directamente el motor de backtesting actual.
- **Ubicación:** [strategies/repository.py:39](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/strategies/repository.py#L39), [strategies/engine.py:42](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/strategies/engine.py#L42).
- **Explicación:** la persistencia usa `ON CONFLICT DO NOTHING` con identidad por estrategia, parámetros, mercado y apertura. No incorpora la versión del dataset ni actualiza señales corregidas; HOLD tampoco elimina señales previas.
- **Reproducción ejecutada:** Donchian de una vela, historia `[100,100,102,99]`; inicialmente BUY en la tercera vela. Corregir su cierre a 98 hace que la evaluación devuelva SELL, pero la consulta guardada sigue devolviendo BUY.
- **Impacto:** divergencia entre evaluación histórica/reevaluación y eventos almacenados tras correcciones de datos; una ventana distinta también puede cambiar inicialización de indicadores. Fase 4 recalcula señales desde las velas y no consume `strategy_signals`, por lo que no corresponde atribuirle este resultado al backtest.
- **Corrección recomendada:** versionar la evaluación por dataset/origen del warm-up o adoptar una política explícita de revisión y sustitución/retractación de señales, manteniendo trazabilidad.
- **Evidencia:** fallo `test_confirmed_corrected_history_leaves_stale_strategy_signal`; sección `stale_signal`.

### H09 — El retorno bruto es condicional a las decisiones de riesgo del portafolio neto

- **Severidad:** MEDIA. **Tipo:** limitación confirmada de interpretación.
- **Ubicación:** [engine.py:167](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L167), [engine.py:185](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L185), [metrics.py:47](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/metrics.py#L47).
- **Explicación:** `gross` utiliza capital y cantidades propios sin costos, pero sólo recibe operaciones aceptadas por el portafolio neto. Si el neto cae bajo el capital mínimo, tampoco opera el bruto aunque podría financiar la compra.
- **Reproducción ejecutada:** capital y mínimo `10`, asignación `1`, comisión `10%`, dos oportunidades BUY/SELL, precios `[100,100,100,100,200,200]`. Bruto informado `0%`; corrida separada a costo cero `100%`; dos fills contra cuatro.
- **Impacto:** no equivale en general a ejecutar toda la estrategia con costos cero. Tampoco corresponde sumar comisiones y estimación de ejecución al patrimonio neto para obtener su bruto: las cantidades y su evolución son distintas.
- **Corrección recomendada:** declarar con precisión «contrafactual sin costos de operaciones aceptadas» o calcular un escenario sin costos con validación de riesgo independiente. No interpretar la diferencia bruto-neto como una identidad contable de las partidas de costo.
- **Evidencia:** prueba `test_gross_comparator_depends_on_net_risk_decisions`; sección `gross_risk_coupling`.

### H10 — El contrato del motor confía en la causalidad de la estrategia

- **Severidad:** MEDIA. **Tipo:** riesgo de extensión; no se detectó look-ahead en las estrategias registradas.
- **Ubicación:** [engine.py:91](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/engine.py#L91), [strategies/base.py:38](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/strategies/base.py#L38).
- **Explicación:** se entrega toda la historia a `strategy.evaluate` una vez. La interfaz permite consultar datos posteriores a cada señal. El nombre del test original `test_result_is_deterministic_and_strategy_has_no_future_access` no aporta esa garantía: sólo compara dos resultados iguales.
- **Reproducción ejecutada:** una estrategia temporal emite BUY en la primera vela sólo si el cierre final es mayor. El motor la acepta y opera. Esa estrategia no está registrada ni es seleccionable mediante la API normal.
- **Impacto:** una estrategia futura podría introducir look-ahead sin que lo detecte el motor. Las estrategias actuales pasaron comparación de todos los prefijos de 80 velas, incluidos metadatos de indicadores.
- **Corrección recomendada:** pruebas obligatorias de invariancia ante sufijos para cada estrategia; si se necesita garantía arquitectónica, evaluación incremental o una interfaz que sólo exponga el prefijo permitido. No es necesario reescribir todo para añadir esa prueba.
- **Evidencia:** `test_full_batch_interface_does_not_enforce_causal_strategy` y cuatro casos `test_all_strategy_prefixes_are_causal`.

### H11 — Recuperación y garantías de integridad operativa parciales

- **Severidad:** MEDIA. **Tipo:** riesgo confirmado por diseño; no se observó corrupción en el flujo normal.
- **Ubicación:** [repository.py:25](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/repository.py#L25), [repository.py:107](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/repository.py#L107), [api.py:28](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/api.py#L28), [models.py:176](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/db/models.py#L176).
- **Explicación:** `running` se confirma antes del cálculo. Una excepción manejada pasa a `error`, pero no hay lease, heartbeat ni reconciliación de ejecuciones abandonadas por muerte del proceso. El semáforo limita un proceso Python, no varios workers. Las dos FK de un fill prueban que run y orden existen, pero no que pertenezcan al mismo run.
- **Reproducciones ejecutadas:** una fila `running` permanece así al cerrar la sesión después de `create_running`; PostgreSQL temporal acepta asociar el `backtest_id` de un fill a otro run manteniendo su orden original. No se demostró una ruta normal de la API que produzca esa asociación errónea.
- **Impacto:** estados pendientes indefinidos ante interrupción abrupta, concurrencia más alta que la anunciada en múltiples procesos y protección incompleta frente a writers incorrectos.
- **Corrección recomendada:** reconciliación de runs abandonados, coordinación compartida sólo si se requiere límite global, y restricción compuesta de pertenencia fill/orden/run. Mantener el guardado atómico actual de los artefactos.
- **Evidencia favorable:** error inyectado durante inserción de equity revierte órdenes y fills y deja el run en `error`; FK rechaza orden huérfana; duplicación de orden falla sin confirmar artefactos parciales; semáforo responde 429 y se libera tras errores. Pruebas SQLite y PostgreSQL temporales.
- **Límite de evidencia:** no se mató un proceso ni se probó concurrencia real entre varios workers; eso figura entre los ensayos pendientes, no entre fallos ejecutados.

### H12 — OHLCV, valorización y muestra corta limitan la interpretación financiera

- **Severidad:** MEDIA. **Tipo:** limitaciones metodológicas conocidas.
- **Ubicación:** [execution.py:24](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/execution.py#L24), [portfolio.py:94](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/portfolio.py#L94), [metrics.py:23](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/backend/app/backtesting/metrics.py#L23), [docs/architecture.md](https://github.com/FabrizioContrerasSarmiento/QuantBot/blob/8fde8b4e8ff1c7c197b6f420ce240af26f5895d1/docs/architecture.md).
- **Explicación y efecto:** el open OHLCV es precio de transacción, no mid observado. Aplicarle medio spread más slippage es una hipótesis de ejecución, no una medición de bid/ask. Se ejecuta la cantidad completa sin volumen disponible, cola, impacto, latencia, mínimos ni pasos del exchange. Llamarlo globalmente «conservador» no está justificado: los ajustes de precio son adversos, pero los fills completos pueden ser optimistas.
- **Valorización:** las posiciones abiertas se marcan al close sin costo de liquidación hipotético. Es correcto para mark-to-market, pero no representa efectivo neto tras vender. Drawdown sólo ve cierres; exposición cuenta velas con posición al cierre. Pérdidas intravela no aparecen y la exposición es una aproximación temporal, aunque coherente con fills en aperturas.
- **Reproducción/evidencia:** pruebas de posiciones abiertas, benchmark y costos; inspección del modelo de ejecución, que no consulta volumen para dimensionar. No se simuló un libro real ni se calibraron costos externos.
- **Corrección recomendada:** explicitar las hipótesis y mantener diferenciadas simulación OHLCV, valorización y resultado liquidado. Antes de extraer conclusiones financieras, validar sensibilidad a costos y muestras más largas; no optimizar parámetros usando la misma muestra de testing.

## C. Auditoría numérica independiente

Ejemplo ejecutado con aritmética racional `Fraction`, independiente de `Portfolio`:

- Capital: 1000 USDT; asignación: 95%; presupuesto: 950 USDT.
- Comisión: 0,001; spread: 2 bps; slippage: 5 bps.
- Tasa adversa: `(5 + 2/2) / 10000 = 0,0006`.
- Apertura de compra: 100; apertura de venta posterior: 110.

| Concepto | Cálculo independiente | Resultado aproximado |
|---|---|---:|
| Precio BUY | `100 × 1,0006` | 100,0600000000 |
| Nocional BUY | `950 / 1,001` | 949,0509490509 |
| Comisión BUY | `nocional × 0,001` | 0,9490509491 |
| Cantidad | `nocional / 100,06` | 9,48481859935 |
| Efectivo restante | `1000 − 950` | 50,0000000000 |
| Precio SELL | `110 × 0,9994` | 109,9340000000 |
| Nocional SELL | `cantidad × 109,934` | 1042,7040479009 |
| Comisión SELL | `nocional × 0,001` | 1,0427040479 |
| PnL realizado | `nocional SELL − comisión SELL − 950` | 91,6613438530 |
| Patrimonio final | `50 + nocional SELL − comisión SELL` | **1091,6613438530** |
| Comisiones totales | suma de ambas | 1,9917549970 |
| Spread/slippage estimado | `cantidad × (0,06 + 0,066)` | 1,1950871435 |
| Retorno neto | `final / 1000 − 1` | **9,1661343853%** |
| Retorno bruto del escenario | `1095 / 1000 − 1` | **9,5%** |

El motor coincidió con los cálculos racionales, con tolerancia absoluta de `1e-20` en este ejemplo. También se compararon 200 trayectorias de compra/venta con semilla fija y cálculo racional, con tolerancia `1e-17` para magnitudes mayores; todas pasaron.

La comisión de compra forma parte del costo de adquisición. En la venta, `realized_pnl = proceeds − cost_basis` incluye ambas comisiones. El costo estimado de spread/slippage se informa, pero no se debita una segunda vez: ya está incorporado en el precio de ejecución. Se vende toda la posición; no existe emparejamiento FIFO ambiguo entre múltiples lotes porque no hay piramidación ni ventas parciales.

Con posición abierta se verificó `equity = initial_capital + realized_pnl + unrealized_pnl`, reconstruyendo este último desde cantidad y costo de adquisición. La API no expone una descomposición agregada explícita del PnL no realizado; se trata de trazabilidad limitada, no de un doble cómputo observado.

## D. Métricas, causalidad y split

### Estado de verificación

| Aspecto | Resultado y alcance |
|---|---|
| Señales de estrategias actuales | SMA/EMA crossover, RSI y Donchian invariantes para todos los prefijos ensayados. No se detectó look-ahead en ellas. |
| Indicadores | Ejemplos numéricos independientes de SMA, EMA, RSI y ATR correctos; warm-up `None` y Donchian excluye vela actual del canal. |
| Fill T+1 y sizing | Usa el próximo open, no próximo close. Cambiar el close de ejecución no cambió cantidad/fills. H01 impide afirmar garantía universal temporal. El tamaño se decide al precio de ejecución como gasto en moneda cotizada, no como cantidad BTC ya fijada en T. |
| Velas abiertas, orden y gaps | Abiertas filtradas; historia reordenada; duplicados rechazados; gap aborta; última señal queda sin fill. |
| UTC | Datetimes con offset equivalente se normalizan a UTC; timestamps sin zona rechazados en CandleData/config. No se normaliza una cronología inválida: H01. |
| Retorno neto/final equity | Correctos en los ejemplos contables, escenarios extremos aceptados y comparaciones independientes. |
| Retorno bruto | Coherente bajo la definición restringida H09; no es contrafactual completo independiente del riesgo neto. |
| Drawdown | Fórmula de pico a cierre verificada. En el flujo actual la primera observación permanece en efectivo, por lo que inicializar el pico en esa observación no omite una pérdida inicial de la estrategia. No mide drawdown intravela. |
| Sharpe | Media de retornos simples por vela / desviación muestral × raíz de períodos anuales. Comparación independiente aprobada; `None` con menos de dos retornos o varianza cero. Tasa libre de riesgo cero. |
| Win rate | Ventas con PnL neto positivo / ventas cerradas. Un empate no cuenta como victoria. Caso de 16 pérdidas: 32 fills, 16 cierres, win rate 0% correcto. |
| Profit factor | Suma de ganancias / valor absoluto de pérdidas. Sin pérdidas devuelve `None`, no infinito. Con sólo pérdidas devuelve 0. |
| Ganancia/pérdida media | Se calculan por separado; pérdida media conserva signo negativo. Correctas en casos ensayados. |
| Cantidad de operaciones | Fills y ventas cerradas diferenciados; rechazos y última señal sin vela no cuentan como fills. |
| Exposición | Fracción de observaciones al cierre con cantidad positiva. Cálculo verificado; es una convención discreta. |
| Buy & Hold | Compra 100% al primer open activo con costo y comisión; mantiene hasta el último close sin venta forzada. Fórmula contrastada racionalmente. Distinta asignación/warm-up que la estrategia: comparación económica, no igualación de exposición. |
| Persistencia | Métricas JSON preservadas; fills normales dentro de precisión de 18 decimales; fechas UTC preservadas en PostgreSQL. H05-H08 limitan trazabilidad/consistencia en casos concretos. |

### Sobre las cifras suministradas

`946,2455 / 1000 − 1 = −5,37545%`: compatible, dentro del redondeo informado, con −5,3755%. Esta relación aritmética no verifica fills ni evolución del patrimonio.

32 fills y 16 operaciones cerradas son compatibles con 16 compras y 16 ventas. Win rate 0% requiere que ninguna de esas 16 ventas tenga PnL neto positivo; puede haber pérdidas o empates. Se reprodujo exactamente el conteo con 16 pérdidas en una serie constante con costos. **No se comprobó que las 16 operaciones originales cumplan esto**, porque faltan sus fills.

Para 1m, `sqrt(525600) ≈ 724,9827584`. Sharpe −179,24 equivale a `media / desviación ≈ −0,2472335` por minuto. Es matemáticamente posible bajo la fórmula implementada; su magnitud no demuestra un bug. Con 500 velas hay como máximo 499 retornos entre cierres, unas 8 h 20 min de datos. Anualizar esa muestra presupone estabilidad y escalamiento que no están demostrados, además de ignorar dependencia temporal y selección de estrategia. No es evidencia fiable de Sharpe anual esperado.

Comisiones más costo estimado: `29,5484 + 17,7290 = 47,2774 USDT`. Del bruto informado se deduce aproximadamente `993,404 USDT`; diferencia con el neto: `47,1585 USDT`. La discrepancia de `0,1189` no prueba un error: bruto y neto usan cantidades/equity distintos y H09 muestra que pueden incluso ejecutar conjuntos distintos de operaciones. La igualdad exigible es entre costos informados y sus fills, no entre esa suma y la diferencia de escenarios. Esa reconciliación original quedó sin verificar.

No se verificaron numéricamente el drawdown 5,7817%, Buy & Hold −0,6531%, Sharpe −179,24, retornos training/testing ni los costos originales. Sus fórmulas sí se revisaron y se probaron con evidencia controlada.

### Interpretación del split 70/30

El corte es `floor(N × 0,70)` tras filtrar y ordenar velas cerradas. Para 500 velas: 350 training y 150 testing. Se comprobó:

1. Training sólo recibe su prefijo. Cambiar precios futuros de testing no alteró sus métricas.
2. Testing calcula indicadores con historia previa, pero reinicia efectivo y posición; la primera observación activa permanece en efectivo.
3. No se ejecutan señales emitidas durante training, ni siquiera la de su última vela. El primer fill posible corresponde a una señal de la primera vela de testing, ejecutada en la segunda.
4. Una posición abierta en training queda valorizada al final de training y no se hereda ni se liquida en testing.
5. Por ello, un run completo difiere de dos segmentos independientes. Las tasas de training/testing no deben sumarse ni componerse para reconstruir el retorno full. Incluso la composición ingenua de los valores citados da aproximadamente −5,2314133%, y esa diferencia con −5,3755% no demuestra un error.

No hay entrenamiento ni selección automática de parámetros en el motor: se evalúa la misma configuración fija en dos tramos. La etiqueta «out of sample» es defendible sólo si el investigador fijó estrategia y parámetros sin usar testing. El software no puede acreditar esa procedencia ni evitar ajustes humanos repetidos. Una única partición, con testing de 150 minutos en este ejemplo, no demuestra robustez. Además, H06 impide auditar el training desde sus artefactos persistidos.

## E. Tests, seguridad y límites de la evidencia

### Tests existentes ejecutados

Comando desde la raíz del repositorio:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q -p no:cacheprovider
```

**50 aprobados; 1 advertencia de deprecación de una dependencia.** No omitidos. La advertencia no es un fallo contable.

### Tests adversariales nuevos ejecutados

[Script de reproducción](test_independent_audit.py), [salida completa](test-results.txt) y [evidencia numérica](evidence.json).

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=backend \
  .venv/bin/pytest -q -p no:cacheprovider \
  docs/audits/2026-10-09-phase4/test_independent_audit.py --tb=short
```

**43 ejecutados: 35 aprobados y 8 fallidos, exit code 1 preservado.** Los fallos corresponden a H01-H08; H04 y H06 se clasifican como limitaciones, no como prueba de rentabilidades numéricamente incorrectas.

Cobertura ejecutada: precios constantes, ascendentes y descendentes; indicadores independientes; todos los prefijos de cuatro variantes de estrategia; sizing y next open; gaps, desorden, duplicados, abiertas, UTC; historia insuficiente; BUY repetido, SELL sin posición, BUY sin efectivo suficiente; capital mínimo y debajo del mínimo; comisión máxima permitida; precio `1e-10`; cantidades muy pequeñas; posición abierta; última señal; compra y venta consecutivas; 16 pérdidas, mezcla de ganancias/pérdidas/empates, cero varianza; split y reset; repetición de motor y API; validación de inputs; semáforo; error inyectado durante persistencia; FK y transacción en PostgreSQL; precisión persistida; cambio de dataset y señal desactualizada; ejecución real de la función gráfica con Node.

Las estrategias sintéticas, parámetros de prueba y datasets artificiales sólo viven en el script temporal. Se usaron para construir contraejemplos, no para optimizar resultados ni alterar estrategias guardadas.

### Propuestos pero no ejecutados

- Replay de la corrida original, reconciliación de sus 32 fills, curva completa, costos, 16 PnL, drawdown y segmentos: faltan registros originales.
- Matar un worker durante el cálculo y simular desconexión real de PostgreSQL entre commits: se comprobó error de inserción controlado, no fallos físicos de infraestructura.
- Concurrencia simultánea entre varios procesos/hosts: se probó el semáforo de un proceso, no coordinación distribuida.
- Validación de latencia, spread, slippage, liquidez y restricciones contra mercado/libro real: fuera de los datos disponibles; no se operó ni se enviaron órdenes.
- Suite E2E completa de navegador: se ejecutó la función gráfica real, no automatización visual de toda la UI.

### Seguridad comprobada

Se inspeccionaron rutas, dependencias y destinos de red del backend. El proveedor usa `/api/v3/klines` público y stream público de Binance. No se encontró ejecutor real, SDK de órdenes, firma de solicitudes privadas ni necesidad de claves de exchange. El motor de backtesting opera en memoria y persistencia local; no invoca al proveedor de trading.

`Settings().live_trading_enabled` dio **False** en esta instancia y Compose lo fija a `false` para backend y collector. La API rechazó con 422 un campo adicional `live_trading_enabled=true`, así como capital negativo, comisión fuera del máximo, asignación cero, NaN, infinito, exceso de límite y fecha sin zona. No existe en las rutas examinadas una transición de backtest a orden real. La variable booleana no es por sí misma una barrera financiera; aquí la protección principal es que no hay ejecutor real implementado.

No se cambiaron valores de seguridad ni se contactaron endpoints privados. No hubo escritura en datos persistentes de producción. Las pruebas API usaron aplicaciones aisladas con SQLite en memoria; PostgreSQL usó tablas de sesión temporales.

## F. Respuestas y prioridades

1. **¿Respeta causalidad T+1?** En los casos normales y estrategias actuales probados, sí; como garantía general, no, por H01. H10 demuestra además que la interfaz confía en la estrategia. Corregir la validación temporal y mantener pruebas de prefijos.
2. **¿Conserva correctamente el patrimonio?** Sí en los ejemplos independientes y 200 trayectorias ensayadas: cash/posición, comisiones, costo y PnL se reconcilian. No se encontró doble contabilización ni venta mayor que la posición. H03 y H07 impiden una aprobación sin reservas de redondeo/persistencia.
3. **¿Costos bien modelados y registrados?** Conversión bps, dirección adversa, medio spread y comisión sobre nocional correctos en pruebas. El spread/slippage es una hipótesis aplicada a OHLCV, no costo observado. El bruto necesita la aclaración H09.
4. **¿Métricas coherentes?** Fórmulas principales correctas bajo sus convenciones verificadas. El gráfico comparativo es incorrecto; hay limitaciones de bruto, frecuencia, posiciones abiertas y segmentos. Las métricas originales no se certifican.
5. **¿Riesgo de resultados artificialmente optimistas?** Sí: cronología malformada, estrategia futura con look-ahead, fills completos sin restricciones de liquidez/latencia, valorización abierta interpretada como liquidación, elección de parámetros mirando testing y presentación gráfica distorsionada. Son vías distintas; no se comprobó que expliquen la corrida original.
6. **¿Listo como herramienta experimental de investigación?** Útil para investigar y depurar con datasets controlados y estas salvedades. Aún no aprobable como fuente confiable de comparación cuantitativa sin corregir los errores prioritarios y garantizar replay. No demuestra rentabilidad ni capacidad operativa real.
7. **¿Qué corregir antes de avanzar?** Primero H01 y H02; luego H03 y contratos de precisión H07. Definir corte temporal H04 y asegurar dataset/código reproducibles H05. Conservar artefactos de ambos segmentos H06, resolver señales corregidas H08 y aclarar bruto H09. Fortalecer recuperación/integridad H11 según el despliegue y mantener pruebas causales H10. H12 requiere documentación y evidencia metodológica, no una optimización de resultados.

La auditoría no implementa estas recomendaciones ni avanza a Fase 5.
