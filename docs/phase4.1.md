# QuantBot — correcciones de auditoría de Fase 4.1

Esta fase corrige H01–H08 del [informe independiente de Fase 4](audits/2026-10-09-phase4/INFORME.md).
La auditoría original queda intacta como evidencia histórica; sus aserciones sobre el contrato
anterior y sobre saldos exactamente cero no sustituyen las regresiones de esta fase.
Al ejecutar el script archivado contra el código corregido se observaron **36 casos aprobados y
7 fallidos**: las fallas restantes provienen de tolerancias contables inferiores al redondeo
persistido, de la antigua expectativa de no guardar training, de la construcción ahora inválida de
una vela solapada, de extraer la función gráfica de su ubicación anterior y de esperar que se
persistiera una cantidad subcuántica. Las regresiones nuevas comprueban los contratos actuales.

## Contratos vigentes

- **Tiempo:** `start` incluye velas con `open_time >= start`; `end` incluye sólo velas con
  `close_time <= end`. Ambas fechas exigen zona horaria. Cada vela cerrada debe cerrar antes de la
  apertura esperada de la siguiente vela según su intervalo. El motor rechaza solapamientos y gaps
  antes de simular; una ejecución exige `execution_time > signal_time`.
- **Dinero:** las compras redondean el nominal hacia abajo a 18 decimales para no gastar más del
  efectivo disponible. Puede quedar un residuo positivo menor a `1e-18` USDT. Se rechazan órdenes
  cuya cantidad o nominal quedarían por debajo de la precisión persistida de 18 decimales; no se
  guarda un fill positivo como cero.
- **Identidad del dataset:** el hash incluye identidad de mercado, ambas marcas temporales y todos
  los campos OHLCV/estado cerrado. Cada corrida nueva guarda una copia ordenada de sus velas en
  `backtest_candles`. `GET /api/backtests/{id}/candles?offset=0&limit=1000` permite recuperarlas
  por páginas. Las corridas previas a esta migración no tienen copia retrospectiva de sus velas.
- **Versión de código:** cada corrida nueva guarda el SHA de Git del checkout, con sufijo `-dirty`
  si hay cambios rastreados sin confirmar en backend o frontend. En una imagen Docker, establecer
  `QUANTBOT_CODE_VERSION` al SHA de 40 caracteres usado para construirla; Compose lo pasa como
  argumento de build. Sin esa marca ni checkout Git se guarda `unavailable`, que declara que no
  puede acreditarse la revisión ejecutada. Una marca `-dirty` tampoco basta para reconstruir el
  contenido exacto de los cambios locales.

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

El retorno bruto sigue reutilizando las mismas señales y ejecuciones sin costes; con riesgo ligado
al patrimonio, no equivale necesariamente a una simulación independiente que redimensiona cada
orden desde su propio patrimonio bruto (H09). Las pruebas de prefijos comprueban causalidad en las
estrategias registradas, pero la interfaz aún permite crear una estrategia que mire velas futuras
(H10). Un proceso interrumpido puede dejar una corrida en estado `running` hasta intervención
operativa (H11). Los precios OHLCV no prueban liquidez, profundidad ni calidad externa de datos
(H12). Una partición 70/30 no acredita por sí sola resultados fuera de muestra si los parámetros
se eligieron después de ver el tramo de prueba. No hay órdenes reales en esta fase.
