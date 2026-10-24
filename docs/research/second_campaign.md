# Segunda campaña histórica BTCUSDT Spot: resultados

**Investigación retrospectiva y preliminar. Virginidad del OOS: NO VERIFICADA.** Se ejecutaron exactamente los ocho experimentos preregistrados, una vez y en orden, sin incidentes durante esta reanudación. Las cuatro hipótesis reciben **DESCARTAR bajo los supuestos probados**. No hay candidatas para validación adicional derivadas de esta campaña.

Ejecución supervisada el 23/10/2026, de 23:18:11 a 23:19:27 ART (UTC−3): 75.738 s desde el primer POST hasta el cierre. El incidente anterior ocurrió antes de cualquier POST; esta reanudación fue autorizada expresamente. No hubo repeticiones de selección, cambios de parámetros ni pruebas adicionales sobre el OOS después de ver resultados. El backend quedó detenido al terminar, sin procesos de evaluación ni trabajos `running`.

## Resultados completos de los ocho experimentos

Capital inicial simulado: 1.000 USDT por experimento. Todas las cifras de retorno son netas de costos del escenario indicado. Los porcentajes visibles se redondean sólo para presentación; los [CSV completos](second_campaign_results.csv), los [JSON exactos](second_campaign_results.json.gz) y las respuestas originales preservan las cifras originales. Efectivo: 0 % en USDT, sin intereses, para los ocho casos.

| Orden | Etapa | Estrategia | Temporalidad | Ventanas | Retorno base | Cierres | Drawdown | Buy & Hold | Adverso | Severo |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | Desarrollo | Medias | 1h | 25 | -1.27% | 239 | 41.06% | 237.30% | -53.40% | -83.26% |
| 2 | Desarrollo | Donchian | 1h | 25 | 1.45% | 138 | 32.86% | 237.30% | -34.28% | -63.64% |
| 3 | Desarrollo | Medias | 4h | 30 | 133.04% | 70 | 21.18% | 246.07% | 87.10% | 38.70% |
| 4 | Desarrollo | Donchian | 4h | 30 | 123.52% | 38 | 23.70% | 246.07% | 98.09% | 68.01% |
| 5 | Validación | Medias | 1h | 24 | -65.28% | 229 | 67.47% | -21.39% | -83.06% | -93.63% |
| 6 | Validación | Donchian | 1h | 24 | -40.93% | 135 | 46.23% | -21.39% | -61.31% | -78.27% |
| 7 | Validación | Medias | 4h | 24 | -35.64% | 66 | 40.13% | -21.39% | -47.66% | -60.52% |
| 8 | Validación | Donchian | 4h | 24 | -32.86% | 35 | 47.37% | -21.39% | -39.83% | -48.19% |

Los desarrollos 1h usan 15.384 velas de entrada y 25 ventanas OOS; los desarrollos 4h, 4.386 velas y 30 ventanas. Las validaciones usan 14.384/3.596 velas de entrada en 1h/4h, con sus prefijos de entrenamiento de 2024 y 24 ventanas de prueba que cubren exactamente enero de 2025–mayo de 2026. Desarrollo 1h evalúa desde 2023-06-23T08:00Z hasta antes de 2024-12-11T20:00Z; desarrollo 4h desde 2023-03-25T08:00Z hasta antes de 2024-12-29T08:00Z. Los extremos exactos figuran en los CSV.

Tres desarrollos terminan con posición abierta (medias 1h, Donchian 1h y Donchian 4h): sus retornos incluyen valoración final sin venta ficticia y no equivalen a beneficios realizados. Las cuatro validaciones terminan sin posición abierta. Los resultados favorables de desarrollo 4h no rescatan una validación fallida.

## Métricas de validación y distribución temporal

| Estrategia | Temporalidad | Profit factor | Win rate | Expectancy neta/cierre (USDT) | Exposición temporal | Ventanas +/−/0 | Mediana ventana | Peor ventana | Mejor ventana | Concentración positiva |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| Medias | 1h | 0.547 | 26.64% | -2.851 | 50.87% | 7/17/0 | -4.95% | -16.67% | 12.50% | 39.73% |
| Donchian | 1h | 0.677 | 28.89% | -3.031 | 51.11% | 8/16/0 | -3.19% | -15.03% | 14.97% | 29.66% |
| Medias | 4h | 0.612 | 31.82% | -5.400 | 50.55% | 9/15/0 | -1.97% | -10.94% | 16.99% | 32.63% |
| Donchian | 4h | 0.516 | 28.57% | -9.389 | 51.71% | 7/17/0 | -2.45% | -12.43% | 17.10% | 30.82% |

El [detalle de las 206 ventanas](second_campaign_windows.csv) conserva fechas de entrenamiento y prueba, parámetros seleccionados, régimen previo, equity inicial/final, retorno, drawdown, cierres, profit factor, expectancy, exposición y posiciones/señales pendientes. Concentración positiva = mayor ganancia monetaria de ventana / suma de ganancias monetarias positivas, usando el mismo ledger continuo. No es participación sobre el retorno total negativo.

## Sensibilidad a parámetros y costos

| Hipótesis de validación | Primer candidato fijo | Retorno neto | Segundo candidato fijo | Retorno neto |
|---|---|---:|---|---:|
| Medias 1h | SMA 10/30 | -65.40% | SMA 12/36 | -67.30% |
| Donchian 1h | Donchian 18 | -45.84% | Donchian 22 | -38.60% |
| Medias 4h | SMA 10/30 | -38.35% | SMA 12/36 | -45.61% |
| Donchian 4h | Donchian 18 | -40.42% | Donchian 22 | -25.01% |

Los costos base son comisión de 0,10 % por lado, spread completo de 2 bps y slippage de 5 bps por lado. El escenario adverso usa 0,20 %, 5 bps y 10 bps; el severo, 0,30 %, 10 bps y 20 bps. El motor aplica medio spread por lado. Los escenarios reusan el calendario de parámetros elegido con entrenamiento a costos base. Ambos candidatos fijos de cada validación son negativos; no se eligió uno después de observarlos. El laboratorio conserva retornos agregados para estrés y sensibilidad, no detalles de fills de esos diagnósticos; no se hicieron ejecuciones extra para ampliarlos.

## Clasificación congelada y decisión

| Hipótesis | Clasificación | Regla aplicada |
|---|---|---|
| Medias 1h | DESCARTAR | 24 ventanas, 229 cierres (≥30), procedencia contrastada y retornos base/adverso/severo negativos: regla 2. |
| Donchian 1h | DESCARTAR | 24 ventanas, 135 cierres (≥30), procedencia contrastada y retornos base/adverso/severo negativos: regla 2. |
| Medias 4h | DESCARTAR | 24 ventanas, 66 cierres (≥30), procedencia contrastada y retornos base/adverso/severo negativos: regla 2. |
| Donchian 4h | DESCARTAR | 24 ventanas, 35 cierres (≥30), procedencia contrastada y retornos base/adverso/severo negativos: regla 2. |

Todas las validaciones rindieron menos que Buy & Hold (−21,39 %) y el efectivo (0 %). Sus profit factors son inferiores a 1 y sus expectancies netas son negativas. Ninguna supera la primera condición de rentabilidad de la regla de candidatura. Donchian 4h tiene sólo 35 cierres: cumple el umbral preregistrado, pero sigue siendo una muestra limitada. La decisión es descartar estas cuatro hipótesis bajo los períodos, costos y variantes probados; no constituye una afirmación sobre toda posible estrategia de medias o rupturas.

Las cuatro comparaciones comparten mercado e historia. Los resultados son retrospectivos y preliminares, con virginidad del OOS no verificada y sin declaración de significación estadística, rentabilidad futura ni edge validado. No se propone otra optimización ni se reasigna el holdout. La campaña terminó y queda a la espera de evaluación del usuario.

Se conservaron las advertencias del motor por múltiples candidatos, resultados mixtos entre ventanas, regímenes previos no observados y cambios de parámetros con posiciones o señales pendientes. Las cuatro ejecuciones Donchian registran además una evaluación previa sobre el mismo OOS: es la comparación de medias preregistrada inmediatamente anterior, no un reintento. Estas comparaciones no se presentan como evidencia independiente.

## Integridad, procedencia y ejecución

Prerregistro financiero auditado: `1743b99b3fa8d020c9d27a1f0c04d9d21089740f`; checkout limpio de ejecución: `2807789ea5cbac642ce9841799e426f20d9ca8cd`. Las únicas diferencias previas eran los dos artefactos documentales del incidente. SHA-256 de configuraciones: `23a46846da3321cce63f843ebf9296a5c7023093fbde501be4b313b8b20457d3`; del protocolo: `c38eff1b33029f948739e9fc4ab0231c79cc41ba443e96735856d488e44679c3`. Contenedor declarado: `78ff786a07a14ea1beb16dc77e1ae12366682b6c`, procedencia `declared`; digest de imagen `sha256:6b59e172a3228c9b3357d020022a9d1b7ee5055ac738a16cffcbaaee8aae89b8`. Sus 51 archivos de aplicación coinciden con el código auditado. La advertencia automática sobre procedencia declarada se conserva; el contraste externo de archivos e imagen satisface la verificación de procedencia del protocolo sin alterar esa etiqueta.

Los 79 manifiestos y 35.250 registros fuente permanecen íntegros y fuera del holdout. PostgreSQL conserva exactamente 8 resultados completados y 2 errores históricos de diagnóstico anteriores a la campaña, sin filas nuevas adicionales ni `running`. Los logs del backend contienen exactamente ocho POST de evaluación con HTTP 200 en orden. Los ocho snapshots (75.500 barras al sumar experimentos que comparten fuentes) y hashes completos/evaluados coinciden con los calculados antes de ejecutar. No se consultó el holdout, no hubo collector/importaciones concurrentes y `LIVE_TRADING_ENABLED=false` permaneció efectivo.

Cada experimento tardó entre 3.416 y 14.395 s por API. Pico duro registrado en el cgroup de aplicación: 411.21 MiB (límite 1 GiB; puerta 750 MiB); PostgreSQL: 212.57 MiB. Pico muestreado del entorno completo: 1.238 GiB, dentro de su límite global de 32 GiB. No hubo eventos OOM ni presión de límite. PostgreSQL sigue sin límite duro propio; lock_timeout=5s y statement_timeout=120s se mantuvieron efectivos. El backend no se reinició durante la campaña y se detuvo normalmente después de verificar resultados y respaldar la base.

## Artefactos reproducibles

El [paquete completo](second_campaign_artifacts.tar.gz), SHA-256 `de4297724836a4abe115d01f58757fb1e476d9edcbfe3ec67643103614e8c470`, conserva las respuestas originales con métricas/fills/equity, snapshots, verificaciones previa y posterior, diarios de ejecución y memoria, GET corregido, contextos de reanudación y logs. El [manifiesto](second_campaign_manifest.json) contiene IDs de ejecución, hashes individuales, identidad de imagen, procedencia y respaldo. Los [resultados exactos](second_campaign_results.json.gz), [tabla agregada](second_campaign_results.csv) y [ventanas](second_campaign_windows.csv) permiten revisar todos los resultados negativos sin repetir los experimentos.

Respaldo completo de la base de investigación: `/workspace/quantbot-second-campaign-data/second_campaign_20261023_resume_01/research_database_after.dump`, SHA-256 `0cee9a87e27ff2c6051880b616bb198260af68b5f95d9a19c84d99829051ae71`; se conserva localmente fuera de Git. Los scripts originales privados permanecen en el mismo directorio y sus hashes se registran; no se publicaron cadenas locales de conexión. No se modificó el motor financiero, no se fusionó `main` y no se inició paper trading, trading real ni otra campaña.
