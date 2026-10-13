# QuantBot — primera campaña de investigación cuantitativa

**Fecha:** 2026-10-13 · **Mercado:** Binance Spot BTCUSDT · **Código:** `main` `766d39abf27c64eae5c86feebdabf62ef0dcbb3c` · **Estado:** investigación histórica, sin órdenes.

## Conclusión

No apareció evidencia preliminar suficientemente robusta de ventaja neta. Diecisiete de los dieciocho experimentos tuvieron retorno negativo. El único positivo, RSI 5m en junio de 2024, rindió +0,68 % con 12 operaciones cerradas y cayó a −3,19 % con costos adversos. Las etiquetas siguientes se refieren **sólo a estas configuraciones, costos y períodos**, no a toda posible implementación de cada idea.

| Estrategia | Intervalo | Clasificación | Evidencia observada |
|---|---|---|---|
| Ruptura Donchian | 1m | **DESCARTAR** | 3/3 muestras netas negativas; 2/30 ventanas positivas; variantes fijas también negativas. |
| Ruptura Donchian | 5m | **DESCARTAR** | 3/3 muestras netas negativas; 3/30 ventanas positivas; variantes fijas también negativas. |
| Cruce de medias | 1m | **DESCARTAR** | 3/3 muestras netas negativas; 1/30 ventanas positivas; costos adversos empeoran todas. |
| Cruce de medias | 5m | **DESCARTAR** | 3/3 muestras netas negativas; 3/30 ventanas positivas. Superó a Buy & Hold sólo en la caída de 2022, pero perdió capital. |
| RSI reversión | 1m | **DESCARTAR** | 3/3 muestras netas negativas; 10–17 operaciones cerradas por muestra y costos adversos peores. |
| RSI reversión | 5m | **INCONCLUSA** | Una muestra +0,68 % con 12 operaciones; dos negativas; el caso positivo cambia de signo con costos adversos. |

No se utilizó la categoría «EDGE VALIDADO». No hay base para declarar rentabilidad futura ni iniciar trading real.

## Datos y control de calidad

Las bases PostgreSQL locales examinadas no contenían velas `binance/BTCUSDT`; el collector no estaba ejecutándose. La API REST pública de Binance respondió HTTP 451 desde este entorno. Se descargaron, antes de calcular retornos, seis archivos mensuales públicos de **Binance Data Vision / Spot / klines**, y cada ZIP coincidió con el SHA-256 de su archivo `.CHECKSUM`. El plan local quedó fijado antes de la descarga y ejecución (SHA-256 `64da10fc32e77fe5f94d8771bd8f5ec1577dd77e7bb42bc60c0c45d79d668381`). Esta fijación local no equivale a un prerregistro externo.

Se eligieron los **primeros 5.000 cierres de cada junio de 2022, 2024 y 2026**, para 1m y 5m. Es una selección por calendario, no por retornos. Se interpretaron los timestamps de 2022/2024 en milisegundos y los de 2026 en microsegundos, preservando todos los decimales OHLCV. No se interpolaron velas. Los seis archivos completos y las seis muestras tuvieron **cero gaps y cero duplicados** al comprobar el paso temporal esperado; además, el motor aceptó la continuidad de cada muestra.

| Intervalo y mes | Velas del ZIP | Período usado (UTC) | SHA-256 ZIP | Hash dataset del motor |
|---|---:|---|---|---|
| [1m/2022-06](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2022-06.zip) | 43,200 | 2022-06-01 00:00 → 2022-06-04 11:19 | `0ced8899e9c3b2c098e1c5fc4993250bac22d8684d2d38404310351f35e32c0c` | `08aaa9683552fbaf86d59704015455762a0c4909bb65f1a1e78f532944ace0cf` |
| [5m/2022-06](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2022-06.zip) | 8,640 | 2022-06-01 00:00 → 2022-06-18 08:39 | `5d4ef9d9fd134a239daebe1cd9261da7379991503d3093a0848d85c6172c9ab0` | `90684eadd63af457599487a257a39acf62b3f76ed327213c7e1af84cbffac9a4` |
| [1m/2024-06](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2024-06.zip) | 43,200 | 2024-06-01 00:00 → 2024-06-04 11:19 | `90f4fc3f55918787848c71f4cd0f2f1a5851bbffaf6392e76e9ab555b7479d2b` | `91f54d0bb5c4247fd3b261672d9f750a2a42fc9c0b9d3549fa0e99b85f034e9d` |
| [5m/2024-06](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2024-06.zip) | 8,640 | 2024-06-01 00:00 → 2024-06-18 08:39 | `627dd48125d89759e498d2db2e523166787bda4dd9a64ca56abf9fba235ba71e` | `ff8b36a2201c5fc2787b3d4a785e46e8ee568c127cf766966ae5a66d0f525503` |
| [1m/2026-06](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2026-06.zip) | 43,200 | 2026-06-01 00:00 → 2026-06-04 11:19 | `c8e1d5e70b766dd2312fc9cd7085785bb25708e27e75c21a5a5aaba61a6d07f5` | `b976597d3a1059c6a3be2526c7b4268a1fcacc0736fa72a9301dd00ad638213e` |
| [5m/2026-06](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2026-06.zip) | 8,640 | 2026-06-01 00:00 → 2026-06-18 08:39 | `963dd95de6dc9c49727d1c3fb8c4746a22709b2f2abc014f088cdf4571be3b3b` | `9f00c01530de74b65c3bd749da06bf1d4cc5705a12dbe871dfdc0a05f5c6f2e7` |

Cada experimento utiliza 5.000 velas: 1.000 para el primer entrenamiento y 4.000 OOS, repartidas en diez ventanas de prueba de 400. En 1m, la muestra cubre 3,47 días y el OOS 2,78 días; en 5m cubre 17,36 y 13,89 días. Los períodos de 1m y 5m del mismo mes se superponen en calendario y **no son evidencia independiente**.

## Método y configuración fijada

Se ejecutó directamente `EdgeRunner` del commit indicado, con velas reales confirmadas y el ledger OOS continuo auditado. Cada selección de parámetros utiliza únicamente las 1.000 velas de entrenamiento anteriores a su ventana; las diez ventanas de prueba son cronológicas, contiguas y no se solapan. El capital, efectivo, posiciones y señales pendientes continúan entre ventanas. No se reinicia el capital ni se liquidan posiciones gratuitamente. Los resultados por ventana, fills, equity y parámetros elegidos están íntegros en el artefacto.

| Estrategia | Candidatos predefinidos de entrenamiento |
|---|---|
| Cruce de medias | SMA 10/30, SMA 12/36, EMA 12/36 |
| RSI reversión | Períodos 12, 14 y 16; umbrales 30/70 en los tres |
| Ruptura Donchian | Lookback 18, 20 y 22 |

Capital inicial: **1.000 USDT** por experimento independiente; asignación máxima **95 %** y mínimo operativo **10 USDT**. Los importes son unidades simuladas de USDT. Los costos son supuestos de investigación, no tarifas verificadas de una cuenta:

| Escenario | Comisión por lado | Spread | Slippage |
|---|---:|---:|---:|
| Base | 0,10 % | 2 bps | 5 bps |
| Adverso | 0,20 % | 5 bps | 10 bps |
| Severo | 0,30 % | 10 bps | 20 bps |

Los escenarios adversos vuelven a simular la **misma secuencia de parámetros elegida con costos base**; miden sensibilidad de esa política, sin escoger otra usando OOS. La comparación Buy & Hold realiza una compra al primer open OOS con costos base y valora la posición al cierre OOS final. Las posiciones abiertas finales de las estrategias también se valoran, sin vender ni reconocer su ganancia como realizada. Buy & Hold mantiene una exposición distinta; la comparación es de retorno neto observado, no de riesgo igualado.

Se conservaron los **18 intentos en el orden ejecutado**, incluidas pérdidas y advertencias. Tres estrategias comparten cada período OOS: esto constituye comparación múltiple y resultados correlacionados, no 18 réplicas independientes. La sensibilidad de candidatos fijos usa los mismos OOS como diagnóstico; ninguno se eligió retrospectivamente para rehacer esta campaña.

## Resultados OOS por intento

Retorno, Buy & Hold y escenarios adversos se expresan respecto del capital inicial de cada intento; drawdown máximo se mide desde el pico de equity. PF = profit factor; expectativa = USDT netos por operación **cerrada**; V+ = ventanas con retorno neto positivo sobre diez. Las cifras de la tabla están redondeadas para lectura; el artefacto conserva precisión completa.

| Nº | Mes | Marco | Estrategia | Op. cerradas | V+ | Neto | DD máx. | PF | Expectativa | Buy & Hold | Adverso | Severo | Parámetros fijos: rango OOS |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 2022-06 | 1m | Cruce de medias | 66 | 0/10 | -20.14 % | 20.15 % | 0.06 | -3.03 | -2.54 % | -35.16 % | -51.20 % | -26.51 % a -18.61 % |
| 2 | 2022-06 | 1m | RSI reversión | 10 | 3/10 | -5.24 % | 5.48 % | 0.12 | -5.24 | -2.54 % | -8.16 % | -12.00 % | -5.44 % a -4.80 % |
| 3 | 2022-06 | 1m | Ruptura Donchian | 56 | 0/10 | -21.41 % | 21.74 % | 0.04 | -3.82 | -2.54 % | -34.06 % | -48.09 % | -22.36 % a -20.23 % |
| 4 | 2022-06 | 5m | Cruce de medias | 61 | 1/10 | -26.40 % | 26.79 % | 0.30 | -4.33 | -35.82 % | -39.21 % | -53.15 % | -28.54 % a -22.79 % |
| 5 | 2022-06 | 5m | RSI reversión | 15 | 3/10 | -26.41 % | 31.74 % | 0.27 | -16.78 | -35.82 % | -29.89 % | -34.38 % | -29.95 % a -23.91 % |
| 6 | 2022-06 | 5m | Ruptura Donchian | 45 | 3/10 | -23.16 % | 25.62 % | 0.36 | -5.15 | -35.82 % | -33.27 % | -44.94 % | -25.47 % a -22.25 % |
| 7 | 2024-06 | 1m | Cruce de medias | 68 | 0/10 | -18.71 % | 18.71 % | 0.06 | -2.72 | +1.64 % | -34.42 % | -51.06 % | -21.59 % a -17.81 % |
| 8 | 2024-06 | 1m | RSI reversión | 17 | 4/10 | -2.32 % | 2.82 % | 0.24 | -1.09 | +1.64 % | -7.53 % | -14.19 % | -5.59 % a -2.10 % |
| 9 | 2024-06 | 1m | Ruptura Donchian | 56 | 1/10 | -14.75 % | 14.75 % | 0.08 | -2.59 | +1.64 % | -28.58 % | -43.90 % | -17.87 % a -14.91 % |
| 10 | 2024-06 | 5m | Cruce de medias | 65 | 1/10 | -20.42 % | 20.65 % | 0.14 | -3.11 | -4.80 % | -35.19 % | -51.01 % | -29.68 % a -19.12 % |
| 11 | 2024-06 | 5m | RSI reversión | 12 | 5/10 | +0.68 % | 3.41 % | 1.54 | +0.91 | -4.80 % | -3.19 % | -8.22 % | -7.33 % a +0.74 % |
| 12 | 2024-06 | 5m | Ruptura Donchian | 45 | 0/10 | -14.94 % | 17.64 % | 0.22 | -3.29 | -4.80 % | -26.24 % | -39.28 % | -18.29 % a -14.09 % |
| 13 | 2026-06 | 1m | Cruce de medias | 49 | 1/10 | -17.50 % | 17.50 % | 0.13 | -3.57 | -12.32 % | -29.25 % | -42.61 % | -27.49 % a -17.50 % |
| 14 | 2026-06 | 1m | RSI reversión | 11 | 1/10 | -13.27 % | 13.83 % | 0.01 | -10.33 | -12.32 % | -16.34 % | -20.35 % | -15.82 % a -11.52 % |
| 15 | 2026-06 | 1m | Ruptura Donchian | 45 | 1/10 | -16.24 % | 16.64 % | 0.12 | -3.61 | -12.32 % | -27.25 % | -39.98 % | -21.40 % a -15.37 % |
| 16 | 2026-06 | 5m | Cruce de medias | 63 | 1/10 | -19.52 % | 20.82 % | 0.30 | -3.16 | +3.09 % | -34.04 % | -49.72 % | -20.09 % a -18.69 % |
| 17 | 2026-06 | 5m | RSI reversión | 15 | 4/10 | -1.44 % | 7.30 % | 0.74 | -0.96 | +3.09 % | -5.97 % | -11.81 % | -3.94 % a +0.82 % |
| 18 | 2026-06 | 5m | Ruptura Donchian | 51 | 0/10 | -19.76 % | 21.51 % | 0.23 | -3.96 | +3.09 % | -31.72 % | -45.21 % | -20.60 % a -18.75 % |

La cartera OOS es independiente entre meses: **no se componen** porcentajes de junio de 2022, 2024 y 2026 como si fueran una única cartera continua. Hay diez ventanas por fila y treinta por combinación de estrategia e intervalo.

## Interpretación, hipótesis y límites

**Hechos observados.** Los 18 agregados financieros se reconciliaron de forma independiente: retorno con equity inicial/final, número de fills y cierres, expectancy con PnL realizado, profit factor con ganancias/pérdidas cerradas, diez ventanas sin solapamiento y deterioro de retorno en ambos escenarios de costos. La reproducción desde los snapshots fue idéntica para un resultado negativo (intento 1) y el único positivo (intento 11). En los 18 casos el escenario adverso fue peor que el base y el severo peor que el adverso. RSI cerró sólo 10–17 operaciones por muestra de 1m y 12–15 por muestra de 5m: sus signos son especialmente frágiles. El único neto positivo no sobrevive siquiera al primer aumento de costos.

**Hipótesis para estudio posterior.** La rotación y la fricción parecen contribuir a las pérdidas de medias y Donchian: aun cuando alguna de sus variantes supera a Buy & Hold en la caída de 2022, su equity termina bajo el capital inicial. Esto no justifica reajustar candidatos usando estos OOS. El +0,68 % de RSI 5m en 2024 no constituye una ventaja confirmada; cualquier estudio futuro requiere períodos nuevos, posteriores a los usados aquí y no consultados para elegir parámetros.

**Límites.** El tope auditado de 5.000 velas acorta especialmente 1m; tres fechas de junio no cubren estaciones, ciclos ni microestructura variada. El clasificador causal de regímenes marcó regímenes no observados en los 18 intentos. Varias posiciones terminan abiertas y quedan valoradas sin costo de salida futura; la expectativa sólo considera cierres. Los fills OHLCV no modelan profundidad, cola, latencia ni impacto, y las comisiones reales dependen de la cuenta. Las tres variantes por estrategia, las 18 comparaciones y los OOS compartidos generan sesgo de selección si se escoge retrospectivamente el mejor resultado. Ningún resultado de esta campaña debe reutilizarse como test independiente después de ajustar parámetros.

## Ampliación mínima propuesta, sin aplicar

Los ZIP ya contienen 43.200 velas 1m y 8.640 velas 5m por mes, pero el límite actual del backtest sólo deja usar 5.000 por experimento. Una ampliación acotada sería permitir al **laboratorio edge** hasta 50.000 velas por ejecución, con lectura paginada y límites explícitos de memoria/tiempo, manteniendo como máximo 50 ventanas OOS y todas las reglas auditadas de fills y ledger. Haría falta especificar y revisar el cambio de contrato de `BacktestConfig.limit` (hoy compartido con Fase 4), probar continuidad, hashes/snapshots, bordes T+1, capital OOS y equivalencia de los primeros 5.000 resultados antes de usarlo. Este informe **no** cambia ese límite. Con el límite ampliado, fijar por adelantado meses completos nuevos y una partición posterior intocada para evaluar cualquier hipótesis siguiente.

## Artefactos y reproducción

El archivo [first_campaign_artifacts.json.gz](first_campaign_artifacts.json.gz) contiene el plan, metadatos y hashes de los seis ZIP, las **30.000 velas usadas**, configuraciones canónicas, hashes, los 18 resultados íntegros (incluidas órdenes, fills, equity, ventanas, escenarios y advertencias), estado y orden de cada intento. SHA-256 del artefacto: `20c79f966d78bb40eef326f03cf2a238d3213e467feae760982aef43e1a2178d`. No contiene datos sintéticos ni operaciones reales.

Para reproducir un intento, descomprimir el JSON, validar `attempt["config"]` con `EdgeConfig`, validar `snapshots[attempt["dataset_key"]]` con `CandleData` y ejecutar `EdgeRunner().run(config, candles)` con el commit indicado; el objeto resultante debe ser idéntico a `attempt["result"]`. Se comprobaron los intentos 1 y 11. Para comprobar procedencia, descargar cada ZIP enlazado y verificar su SHA-256 en la tabla contra su `.CHECKSUM` publicado.
