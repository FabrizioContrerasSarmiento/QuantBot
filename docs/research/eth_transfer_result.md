# ETHUSDT Spot 4h — cierre de la prueba única Donchian 18/22

**COMPLETADO, 1/1, sin incidentes. Clasificación congelada: DESCARTAR.** Investigación retrospectiva y preliminar, virginidad del OOS no verificada. No constituye validación independiente de edge ni justifica operar.

ID: `2f5181eb-3aac-456b-9248-362a1ca35273`. Único POST de evaluación, sin reintentos ni configuraciones adicionales. Ventanas de evaluación: enero de 2025–mayo de 2026. Entrada: 3.596 velas ETHUSDT 4h, 500 iniciales y 24 ventanas de 129. Sin cambios en selección causal, parámetros, costos, períodos, comparadores o criterios. Los dos escenarios de costos y los dos candidatos fijos son diagnósticos internos del único experimento autorizado.

| Cartera/comparador | Retorno neto | Equity final sobre 1.000 USDT |
|---|---:|---:|
| OOS continuo, costos base | −58,1604 % | 418,3963 USDT |
| OOS continuo, costos adversos | −62,6190 % | 373,8100 USDT |
| OOS continuo, costos severos | −67,9423 % | 320,5767 USDT |
| ETH buy-and-hold, costos base | −39,9660 % | 600,3400 USDT |
| Efectivo USDT, sin interés | 0 % | 1.000 USDT |

Equities adversa/severa expresadas desde el retorno agregado publicado y el capital inicial; el motor sólo publica retornos agregados de esos escenarios, no un registro detallado adicional. Buy-and-hold invierte todo el capital, estrategia asigna 95 %; ambos comparadores y esa diferencia se conservaron. La estrategia quedó 18,1944 puntos porcentuales por debajo de buy-and-hold y perdió frente a efectivo.

| Métrica base | Observado |
|---|---:|
| Operaciones cerradas / fills | 36 / 72 |
| Profit factor | 0,475219 |
| Expectancy neta por cierre | −16,155659 USDT |
| Drawdown máximo | 60,7123 % |
| Win rate | 25 % |
| Exposición temporal | 55,3941 % |
| Ventanas positivas / negativas / cero | 8 / 16 / 0 |
| Mediana / peor retorno de ventana | −4,7384 % / −25,9918 % |
| Mayor ganancia monetaria de ventana | 172,967623 USDT |
| Suma de ganancias de ventanas positivas | 577,882384 USDT |
| Concentración de ganancias positivas | 29,9313 % |
| Candidato fijo 18, costos base | −51,3851 % |
| Candidato fijo 22, costos base | −54,1267 % |

La concentración usa diferencias de equity del mismo ledger financiable; no pondera todas las ventanas como si reiniciaran capital. Final: efectivo 418,396263072424688541 USDT, cantidad ETH cero, valor de posición cero. No se añadió una liquidación ni una vela posterior. PnL realizado sumado desde los 36 cierres: −581,603736927575311459 USDT; reconcilia exactamente el cambio de equity. Profit factor y expectancy también se contrastaron desde los fills conservados, sin ejecutar estrategias de nuevo.

## Aplicación del protocolo y limitaciones

Hay 24 ventanas, 36 cierres y procedencia comprobada de datos/código: no aplica la regla de falta de evidencia. Base, adverso y severo son no positivos, por lo que **aplica DESCARTAR, regla 2**, sin rescate mediante otras métricas. Ambos candidatos fijos también resultaron negativos. No hay candidata; no se modifican ni optimizan las hipótesis descartadas de BTC o ETH.

Las 24 ventanas fueron etiquetadas `volatile` por el clasificador causal existente: no hay evidencia sobre estabilidad entre regímenes distintos. El motor advierte cambios de parámetros con posición/señal pendiente, selección entre múltiples candidatos y retornos mixtos entre ventanas. El contenedor informa procedencia `declared` y la advertencia `code_version_not_verified_clean_checkout` al no incluir checkout Git; la identidad real se documenta sin ocultarla. Se verificaron externamente los 51 archivos Python de aplicación contra el código aprobado. No se presenta la etiqueta del contenedor como una comprobación Git interna.

Spread/slippage son supuestos OHLCV, no mediciones de microestructura; sin profundidad, latencia ni filtros de lote. Esta prueba de transferencia fue elegida conociendo el fracaso BTC, comparte shocks cripto y su OOS no tiene virginidad acreditada. Sólo permite descartar esta hipótesis bajo los supuestos preregistrados, sin extrapolar a todas las estrategias o mercados.

## Identidad, controles y conservación

- Checkout de ejecución: `0923deaee33660e4935bfe831e239854c3269d83`.
- Código declarado real y contrastado: `5f8bff8c8f835492ef4002f389c88c85aaa6d65d`.
- Imagen local por contenido: `sha256:45a0509bcd623ae407632036c44fbff78e8eee09d5d6b72d992f93f82eec1bf7`; sin RepoDigest de registro.
- SHA-256 del archivo de configuración: `4ee277ab62831ba211fddc208e8a9b6410701d594d3ae851d6419c8c12b69440`.
- Hash canónico: `98bfb0be40ef0133bde6bef062195358f6c6482ec2eefa721361c2639625d26c`.
- Dataset y snapshot: `3048927a04be75489e0c2ec0852830fbcd28aeeb9b0eca9a384f7f4017df63a1`.

Preflight: 20 ZIP y manifiestos, 3.648 filas contra fuentes, cero experimentos previos y cero backtests/señales, conexión exclusiva a `quantbot_eth_transfer_research`, un worker, collector apagado, trading false, timeouts efectivos 5/120 s. GET `/health` previo sin POST; ejecución marcada como única. Los únicos contenedores activos fueron PostgreSQL y backend ETH, sin importaciones concurrentes.

Solicitud supervisada: aproximadamente 3,99 s; 13 muestras durante la ejecución. Máximos muestreados: aplicación 243,98 MiB, PostgreSQL 48,93 MiB y entorno 0,44 GiB sobre límite global 32 GiB. Aplicación limitada a 1 GiB. Sin OOM ni errores del supervisor. Son máximos de muestreo, no una garantía sobre picos entre muestras; PostgreSQL sigue sin límite duro propio. Sin reinicios de servicios durante el experimento.

Estado final: exactamente una fila `completed`, cero `running`, sin hijos de evaluación. Backend y PostgreSQL detenidos normalmente, exit 0, OOM false. Backup PostgreSQL local, snapshots y logs conservados. No se consultó el holdout BTC, no se habilitó trading/paper trading y no se fusionó con main.

[Resultados exactos](eth_transfer_results.json), [24 ventanas](eth_transfer_windows.csv), [manifiesto de ejecución y hashes](eth_transfer_execution_manifest.json) y [artefactos completos](eth_transfer_artifacts.tar.gz) conservan evidencia reproducible. El bundle incluye respuesta íntegra, snapshot, controles previos, logs, memoria y preregistro. Backup y scripts ejecutados permanecen en `/workspace/quantbot-eth-transfer-data/execution_20261024_once/`, con hashes en el manifiesto.

El manifiesto registra tiempo de pared de ejecución/análisis/exportación. Se reserva conservadoramente 0,25 jornada de las 2,75 autorizadas; quedan 2,50 jornadas de techo sin utilizar. No se afirma que esa reserva sean horas efectivamente trabajadas ni se inventa tiempo de revisión previo. No se autoriza actividad posterior con ese saldo.

**Investigación cerrada. Esperar evaluación del usuario; no iniciar nuevas pruebas.**
