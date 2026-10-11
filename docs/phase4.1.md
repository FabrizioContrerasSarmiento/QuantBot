# QuantBot — correcciones de auditoría de Fase 4.1

Esta fase corrige H01–H08 del [informe independiente de Fase 4](audits/2026-10-09-phase4/INFORME.md).
La auditoría original queda intacta como evidencia histórica; sus aserciones sobre el contrato
anterior y sobre saldos exactamente cero no sustituyen las regresiones de esta fase.
La segunda auditoría sobre el commit exacto `691902f` obtuvo **35 casos aprobados y 8 fallidos**
del script archivado. Además de las expectativas antiguas sobre cálculos, segmentos, velas y
gráfico, el octavo caso esperaba que se aceptara un fill vinculado a otra corrida, ahora impedido
por la clave foránea compuesta. La segunda auditoría también encontró dos defectos reales H07/H08,
que motivaron [Fase 4.2](phase4.2.md). El conteo de tests no acredita integridad financiera.

## Contratos vigentes

- **Tiempo:** `start` incluye velas con `open_time >= start`; `end` incluye sólo velas con
  `close_time <= end`. Ambas fechas exigen zona horaria. Cada vela cerrada debe cerrar antes de la
  apertura esperada de la siguiente vela según su intervalo. El motor rechaza solapamientos y gaps
  antes de simular; una ejecución exige `execution_time > signal_time`.
- **Dinero (contrato histórico de 4.1):** el nominal se redondeaba hacia abajo a 18 decimales.
  La afirmación anterior de que el residuo era menor a `1e-18` USDT era falsa: con capital 18,
  comisión 0,0988 y asignación 1 se observó `1,0984e-18` USDT. La política 4.2 cuantiza primero
  la cantidad; el residuo depende del precio, la comisión y el quantum de cantidad. No se publica
  una cota fija sin demostración. Véase [Fase 4.2](phase4.2.md).
- **Identidad del dataset:** el hash incluye identidad de mercado, ambas marcas temporales y todos
  los campos OHLCV/estado cerrado. Cada corrida nueva guarda una copia ordenada de sus velas en
  `backtest_candles`. `GET /api/backtests/{id}/candles?offset=0&limit=1000` permite recuperarlas
  por páginas. Las corridas previas a esta migración no tienen copia retrospectiva de sus velas.
- **Versión de código (contrato histórico de 4.1):** un SHA provisto por entorno se guardaba como
  si identificara el contenido ejecutado; el checkout omitía archivos no rastreados. Fase 4.2
  distingue versión declarada, checkout limpio, dirty y desconocida. Un SHA de Docker es una
  declaración, no una atestación del build ni de sus dependencias.

  Para un build trazable desde un checkout limpio en PowerShell:

  ```powershell
  $env:QUANTBOT_CODE_VERSION = (git rev-parse HEAD).Trim()
  docker compose -f infra/docker-compose.yml up --build
  ```
- **Split:** las órdenes, fills y puntos de equity nuevos llevan `segment=training` o
  `segment=testing`. `GET /api/backtests/{id}/trades?segment=training` y
  `GET /api/backtests/{id}/equity?segment=training` muestran el tramo de entrenamiento; `testing`
  muestra el tramo de prueba. Si se omite `segment`, una corrida split devuelve `testing`, como antes.
  Una corrida `full` sólo acepta `segment=full`. Cada respuesta indica su tramo. La migración etiqueta
  como `testing` los artefactos históricos de corridas split, porque el training anterior no se
  persistía y no puede reconstruirse.
- **Señales corregidas:** una vela reemplazada invalida las señales existentes desde su apertura
  en adelante para el mismo mercado, símbolo e intervalo. `GET /api/strategies/signals` devuelve
  sólo señales activas; `include_inactive=true` permite inspeccionar las antiguas. Al reevaluar, una
  señal cambiada conserva su ID, guarda la versión anterior en
  `GET /api/strategies/signals/{id}/revisions` y publica la nueva acción. La invalidación no equivale
  a reevaluación automática: hay que volver a llamar `POST /api/strategies/evaluate`.
- **Gráfico:** estrategia y Buy & Hold comparten escala en USDT; el tooltip muestra valores reales.
  La distancia vertical entre dos curvas representa la diferencia monetaria en ese instante.

La migración `20261010_0005` añade velas, segmentos y revisiones sin fabricar datos históricos.
También impide, mediante clave foránea compuesta, que un fill apunte a una orden de otra corrida.
Aplicarla antes de iniciar backend o collector: `cd backend && alembic upgrade head` con
`DATABASE_URL` apuntando a la base prevista.

## Comprobación en el dashboard

Abrir Backtesting Lab con velas cerradas, ejecutar una corrida y revisar que la comparación de
equity comparta eje USDT y que el tooltip dé importes, no porcentajes normalizados por serie.
Ejecutar `split_mode=70_30` y contrastar el gráfico y fills visibles con
`GET /api/backtests/{id}/equity?segment=testing` y `/trades?segment=testing`; consultar
`segment=training` y la ruta `/candles` para auditar el resto. Para reproducir la corrección H08,
reemplazar una vela de un dataset de prueba, comprobar que la señal anterior desaparezca de la
consulta predeterminada, reevaluar y consultar `/revisions`. No modificar velas de producción para
esta comprobación.

## Límites pendientes

La métrica de retorno sin costes conserva decisiones condicionadas por el portafolio neto (H09);
en 4.2 se rotula explícitamente así. Las pruebas de prefijos comprueban causalidad en las
estrategias registradas, pero la interfaz aún permite crear una estrategia que mire velas futuras
(H10). Un proceso interrumpido puede dejar una corrida en estado `running` hasta intervención
operativa (H11). Los precios OHLCV no prueban liquidez, profundidad ni calidad externa de datos
(H12). Una partición 70/30 no acredita por sí sola resultados fuera de muestra si los parámetros
se eligieron después de ver el tramo de prueba. No hay órdenes reales en esta fase.
