# Fase 5 — panel mínimo y contratos para automatización

El panel principal consulta cada 20 segundos los endpoints existentes `/health`,
`/api/market/status`, `/api/market/candles`, `/api/strategies`,
`/api/strategies/signals` y `/api/backtests`. Muestra BTC/USDT a 1 minuto, la última
vela, estrategias, señales activas y el backtest más reciente. Una vela con cierre
anterior a 3 minutos se marca desactualizada; los fallos de red conservan la última
respuesta recibida y muestran una advertencia. Los enlaces del resumen llevan a los
gráficos, evaluaciones históricas y Backtesting Lab existentes. Las métricas del panel
proceden exclusivamente de backtests históricos, nunca de una cartera en vivo o paper.

`GET /api/automation/status` devuelve el estado honesto `stopped`, el mercado
configurado, la conexión observada del collector y la última actividad registrada.
No existe un proceso autónomo ni rutas para iniciarlo, pausarlo o enviar órdenes.
`app.automation.contracts` define los estados futuros `stopped`, `starting`,
`running`, `paused` y `error`, la configuración de mercado/estrategia, límites de
riesgo propuestos y registros que distinguen la señal analítica, el veredicto de
riesgo y la ejecución `not_requested`. Esos límites aún no se aplican porque no hay
motor de decisiones. La migración `20261012_0007` crea `automation_events`, una
bitácora interna de decisiones y errores enlazada a la señal cuando corresponde.
No hay endpoint público de escritura ni de consulta de detalles de errores; el
servicio futuro deberá controlar acceso y redacción de datos sensibles.

## Condiciones obligatorias antes de Fase 6

- **H10:** imponer causalidad por prefijos a cada estrategia nueva, con interfaz que
  entregue sólo velas disponibles en el momento de decisión. Rechazar estrategias
  arbitrarias que puedan observar el futuro.
- **H11:** persistir transición de estados, heartbeat y recuperación tras caída.
  Detectar y resolver backtests o procesos `running` abandonados antes de actuar.
- **H12:** modelar volumen disponible, liquidez, latencia y costes de ejecución.
  El fill OHLCV actual no demuestra ejecutabilidad.
- Implementar y probar límites de exposición, pérdidas y tamaño de órdenes;
  pausa de emergencia; idempotencia de decisiones y órdenes; y bitácora auditable
  con control de acceso. El servicio debe funcionar sin navegador abierto.

`LIVE_TRADING_ENABLED=false` sigue siendo el valor predeterminado y Compose lo fija
en `false`. Fase 5 no agrega ejecución real, paper trading continuo ni un loop de
trading. Aplicar la migración con `cd backend && alembic upgrade head` antes de
iniciar la API.

## Correcciones de auditoría F5-01 y F5-02

`/health` informa el valor efectivo de `LIVE_TRADING_ENABLED` tanto si PostgreSQL
responde como si está inaccesible. El indicador del panel distingue `DESACTIVADO`,
`ACTIVADO` y `DESCONOCIDO`: un campo ausente, un valor no booleano o un fallo de red
produce `DESCONOCIDO`, incluso si había una respuesta anterior. Los tests cubren
ambos valores del flag con base disponible e inaccesible y los casos de campo
ausente y desconexión.

`/api/automation/status` conserva la fecha de la última actividad general, pero
obtiene `last_error` del error más reciente de la bitácora. Una decisión `block`
posterior no oculta ese error. La respuesta pública continúa ocultando su mensaje
interno; los tests comprueban secuencias alternadas de errores y decisiones.

Verificación: `pytest backend/tests` con PostgreSQL temporal migrado,
`ruff check backend`, `cd frontend && node --test tests/live-trading-state.test.mjs`,
`npm run lint` y `npm run build`. El panel también se comprobó en Chromium con
respuestas degradadas, campo ausente y pérdida de conexión.
