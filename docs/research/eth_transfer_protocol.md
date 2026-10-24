# Protocolo propuesto: una transferencia Donchian a ETHUSDT Spot 4h

**Preparado para revisión; NO ejecutar.** Una estrategia, una configuración y un único experimento real tras autorización futura. La pregunta es si la misma regla reproduce o cambia su comportamiento en ETH, sin asumir rentabilidad. Las cuatro hipótesis BTC siguen cerradas como `DESCARTAR`.

## 1. Fuente y cobertura comprobada

Binance Spot oficial: `https://data.binance.vision/data/spot/monthly/klines/ETHUSDT/4h/ETHUSDT-4h-YYYY-MM.zip`, con su `.zip.CHECKSUM`. Se verificaron **20 archivos**, octubre de 2024–mayo de 2026, **224.028 bytes** en total. Contienen 3.648 velas 4h continuas, desde `2024-10-01T00:00:00Z` hasta `2026-05-31T23:59:59.999999Z`.

El [manifiesto](eth_transfer_data_manifest.json) registra fuentes, hashes, tamaños, conteos, unidades y extremos. Los originales permanecen en `/workspace/quantbot-eth-transfer-data/`. No se importaron ni se calcularon señales o métricas.

## 2. Integridad y procedencia

Pasaron: checksum oficial, CSV único ETHUSDT de 12 columnas, timestamps ms/µs homogéneos por archivo, aperturas cada 4h UTC, cierres regulares, Decimal finitos, OHLC coherente, volúmenes no negativos y ausencia de duplicados/gaps, también entre meses. No interpolar ni sobrescribir conflictos.

La entrada seleccionada tiene **3.596 velas**, hash esperado `3048927a04be75489e0c2ec0852830fbcd28aeeb9b0eca9a384f7f4017df63a1`. Se excluyen 52 velas anteriores al inicio fijo. Tras una eventual importación, comparar todas las filas, identidad ETHUSDT, conteos y hash con las fuentes.

## 3. Desarrollo y evaluación temporal

| Tramo UTC | Período | Velas | Uso |
|---|---|---:|---|
| Desarrollo inicial / entrenamiento | `[2024-10-09T16:00:00Z, 2025-01-01T00:00:00Z)` | 500 | Selección causal inicial entre 18/22; sin experimento exploratorio separado. |
| Evaluación OOS retrospectiva | `[2025-01-01T00:00:00Z, 2026-06-01T00:00:00Z)` | 3.096 | 24 ventanas completas de 129 velas; sin solapamiento de pruebas ni cola sin evaluar. |

La configuración usa ese inicio, `end=2026-05-31T23:59:59.999999Z`, `limit=3596`, entrenamiento móvil de 500 y prueba de 129 velas (21,5 días): los cortes BTC Donchian 4h, cambiando sólo el símbolo. Entrenamientos posteriores pueden usar OOS **ya pasado**, nunca el test actual/futuro. No habrá backtest separado de desarrollo, exploraciones ni datos de junio/julio de 2026.

## 4. Exposición e independencia

**Virginidad del OOS: NO VERIFICADA. Investigación retrospectiva y preliminar.** Mercado, estrategia y cortes se eligen con conocimiento del fracaso BTC; compartir shocks cripto limita su independencia, no estimada aquí.

Los metadatos versionados sólo muestran la comparación anterior con HEAD/checksums de dos meses. Aquí se verificó OHLCV sin calcular resultados financieros. Otras máquinas, personas o consultas no se verificaron. Se registra una nueva pregunta exploratoria entre intentos anteriores; no se afirma independencia ni se libera el holdout BTC.

## 5. Regla y configuración única

Donchian existente, `lookback_period=18` y `22`, en ese orden. Mantener selección por `retorno neto de entrenamiento − drawdown de entrenamiento`, desempate por primer candidato. Excluir la vela actual del canal; señal al cierre confirmado y fill T+1. Cartera OOS continua con un solo capital, posiciones, efectivo y señales pendientes conservados entre ventanas, sin liquidación gratuita ni reinicios de saldo.

La [configuración efectiva única](eth_transfer_config.json), validada por `EdgeConfig`, es idéntica a la validación BTC Donchian 4h salvo `symbol=ETHUSDT`. Capital simulado 1.000 USDT, asignación 95 %, mínimo operativo 10 USDT, `split_mode=full`. Hash canónico: `98bfb0be40ef0133bde6bef062195358f6c6482ec2eefa721361c2639625d26c`; SHA-256 del archivo: `4ee277ab62831ba211fddc208e8a9b6410701d594d3ae851d6419c8c12b69440`.

El experimento incluye entrenamientos, cartera base, dos estreses y dos diagnósticos fijos nativos; no autorizan POST adicionales. Conservar todo resultado negativo. No elegir después parámetros, horarios o períodos. Posición final abierta: valoración a mercado, sin vela extra ni venta gratuita.

## 6. Costos y comparadores

| Escenario fijo | Comisión por lado | Spread completo | Slippage por lado |
|---|---:|---:|---:|
| Base, también en entrenamiento | 0,10 % | 2 bps | 5 bps |
| Adverso | 0,20 % | 5 bps | 10 bps |
| Severo | 0,30 % | 10 bps | 20 bps |

Supuestos BTC intactos: medio spread por lado y misma selección de entrenamiento base para los estreses. Fricción aproximada: 0,32/0,65/1,10 % ida/vuelta. Comisión regular Binance 0,10 % sin descuento BNB; spread/slippage son supuestos no medidos. Se conservan las limitaciones OHLCV/fraccionales: sin profundidad, latencia ni filtros de lote. Si se exige otra regla financiera, detenerse por alcance.

ETH buy-and-hold: compra con capital completo y costos base al primer open OOS; valoración final sin venta ficticia. Informar su distinta exposición frente a la asignación de estrategia del 95 %. Efectivo: 0 % USDT sin intereses. Spot financiado; sin préstamo, funding, staking o apalancamiento.

## 7. Métricas y decisión determinista

Conservar agregado y 24 ventanas: retorno neto, equity, drawdown, cierres/fills, profit factor, win rate, expectancy neta, exposición, distribución temporal, costos, parámetros y posiciones. Comparar con ETH buy-and-hold, efectivo y ambos candidatos fijos. Aplicar en orden:

1. **INCONCLUSA:** menos de 24 ventanas, procedencia de datos/código no comprobada, métrica necesaria no disponible o menos de **30 operaciones cerradas** en la cartera base. Conservar y mostrar cualquier pérdida observada. Un fallo operativo se registra primero como ejecución detenida, sin reinterpretarlo como evidencia financiera.
2. **DESCARTAR:** con evidencia completa y al menos 30 cierres, cualquiera de los retornos agregados base/adverso/severo es **≤0**. Una pérdida marcada a mercado con posición abierta no se rescata mediante un cierre sin costos.
3. **CANDIDATA PARA MÁS PRUEBAS:** los tres retornos son >0; base supera buy-and-hold y efectivo; drawdown base ≤25 %; al menos **13/24 ventanas** base estrictamente positivas; ambos candidatos fijos tienen retorno base ≥0; no hay posición final abierta; y la mayor ganancia monetaria de ventana es ≤50 % de la suma de ganancias monetarias positivas. Ganancia de ventana = equity final menos inicial del mismo ledger continuo. Con base >0 ese denominador es positivo.
4. **INCONCLUSA:** cualquier otro resultado, incluida posición final abierta con retorno positivo o concentración excesiva.

Los umbrales BTC permanecen iguales. «Procedencia comprobada» exige datos/código trazables, no OOS virgen. Incluso `CANDIDATA` sería preliminar, nunca edge validado ni permiso de trading. No reajustar ni iniciar automáticamente otra prueba.

## 8. Requisitos operativos y parada

Presupuesto: **2.140.560 unidades**, límite 12.000.000. Antes de ejecutar: tres mediciones sintéticas independientes del perfil en base separada, cada una ≤60 s/750 MiB; hijo con timeout de 90 s y aplicación limitada a 1 GiB. Registrar imagen, versión efectiva y equivalencia de archivos sin atribuir otra identidad al contenedor.

Base ETH separada y migrada, sólo datos autorizados, cero experimentos previos/`running`. Exigir trading false, un worker, collector apagado, sin importaciones concurrentes, `lock_timeout=5s` y `statement_timeout=120s` efectivos. Vigilar aplicación/PostgreSQL/entorno, manteniendo ≥4 GiB libres en el entorno de 32 GiB o capacidad equivalente demostrada. PostgreSQL sin límite propio requiere supervisión.

Primero GET `/health` con el lanzador final y marca de ejecución única. Sin reinicios durante evaluación. Ante error, timeout, OOM, bloqueo, huérfano, inconsistencia o estado ambiguo: **DETENER, conservar evidencia, no reintentar y solicitar autorización**. Tras éxito: exactamente un resultado, snapshot, hashes, costos, logs y clasificación; apagar servicios y esperar decisión.

## 9. Compatibilidad pendiente y presupuesto total

`EdgeConfig`, estrategias y modelos admiten ETH, pero el importador fija BTCUSDT en URL/nombre, velas, bloqueos, consultas y manifiestos: **no puede importar ETH correctamente todavía**. La única corrección admisible es propagar el símbolo permitido BTC/ETH, conservando BTC por defecto, idempotencia, conflictos, bloqueo correcto y política temporal. No renombrar fuentes ni cambiar reglas contables, esquema o dependencias; verificar compatibilidad/hashes BTC. Esta entrega no implementa ni importa.

| Trabajo total, revisión y eventual ejecución incluidas | Reserva (jornadas de 8 h) |
|---|---:|
| Comparación previa, datos, protocolo y configuración de esta entrega | 0,50 |
| Corrección mínima del importador y pruebas BTC/ETH de compatibilidad/procedencia | 1,00 |
| Revisión independiente de protocolo y corrección | 0,75 |
| Importación autorizada, comparación de filas y pruebas operativas/sintéticas | 0,50 |
| Una ejecución autorizada, exportación, clasificación y cierre | 0,25 |
| Contingencia total | 2,00 |
| **Techo total** | **5,00** |

Son reservas, no horas facturadas: 0,5 jornada para esta preparación; quedan **2,5 nominales + 2 de contingencia**, máximo **4,5**. Contar tiempo real de todas las personas, revisión incluida, sin ampliar el techo. Datos: USD 0; cómputo/trabajo no cotizados. No se necesita capital real.

## 10. Estado y puerta de autorización

**GO para revisión; NO EJECUTAR.** Datos/configuración congelables, sin discrepancia detectada. Pendientes: importador mínimo, revisión, controles operativos y autorización. Si exige cambiar ledger, fills, selección, costos o reglas financieras, o supera cinco jornadas totales: **NO-GO**, sin ampliar alcance. Holdout reservado y BTC cerrado.
