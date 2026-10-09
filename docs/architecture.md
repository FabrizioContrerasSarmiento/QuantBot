# Decisiones arquitectónicas — Fases 1, 2, 3 y 4

## Monorepo por límites de despliegue

`backend`, `frontend`, `infra` y `docs` separan responsabilidades y permiten evolucionar cada componente sin mezclar ciclos de release. Docker Compose une los servicios para el entorno local.

## API desacoplada de la interfaz

FastAPI expone una API HTTP independiente de Next.js. El dashboard consume contratos HTTP y WebSocket normalizados, sin acoplarse a SQLAlchemy ni al proveedor de exchange.

## Configuración por entorno

Pydantic Settings centraliza las variables de entorno del backend. Los secretos viven fuera del repositorio mediante `.env`; `.env.example` documenta únicamente valores de desarrollo no sensibles.

## Persistencia y migraciones

SQLAlchemy 2 se utiliza como capa de persistencia y Alembic como fuente de verdad de cambios de esquema. PostgreSQL es la base de ejecución local mediante Compose. Las pruebas usan SQLite en memoria para ser rápidas y deterministas.

La tabla `system_metadata` es intencionalmente mínima: valida el circuito de migraciones sin adelantar el modelo de datos de mercado, estrategias o ejecuciones a fases posteriores.

## Observabilidad

El backend configura logging JSON estructurado para que los mensajes puedan ser ingeridos por herramientas de desarrollo u observabilidad sin cambiar el código de negocio.

## Seguridad operacional

No se implementa un ejecutor de órdenes. `LIVE_TRADING_ENABLED` queda en `false` por defecto y Compose lo fuerza a `false`. La Fase 1 no acepta credenciales de brokers/exchanges ni contiene secretos.

## Calidad

Ruff centraliza linting y formato básico de Python; pytest verifica el endpoint `/health` y el valor seguro de configuración. El frontend usa TypeScript estricto y el build de Next.js como validación de compilación.

## Market data — Fase 2

`MarketDataProvider` separa la lógica del collector de Binance. `BinanceSpotProvider` usa REST público para bootstrap y recuperación de huecos, y WebSocket público combinado para velas en tiempo real.

`market_candles` conserva precios y volumen como `NUMERIC(28, 10)`. La clave única `(exchange, symbol, interval, open_time)` hace los writes idempotentes. Una actualización tardía de una vela abierta no puede degradar una vela ya confirmada.

El collector vive en su propio servicio Compose. PostgreSQL advisory locks evitan dos collectors para el mismo exchange y símbolo. Su estado se guarda en `market_collector_status`, permitiendo que la API y el dashboard informen conexión, reconexiones y último error sin compartir memoria de proceso.

El WebSocket de QuantBot transmite las actualizaciones persistidas, no una conexión directa del navegador al exchange. Así mantiene un formato único y evita exponer detalles del proveedor al frontend.

## Strategy engine — Fase 3

`Strategy`, `StrategyConfig`, `StrategyEngine` y `StrategyRegistry` separan cálculo, validación,
orquestación y descubrimiento. Las implementaciones reciben `CandleData`; no conocen Binance,
SQLAlchemy ni FastAPI.

El motor descarta velas abiertas, ordena cronológicamente, rechaza duplicados y reporta saltos
temporales. Cada indicador emite `None` durante warm-up. No se rellenan valores parciales.

Convenciones numéricas:

- SMA: promedio de los últimos N cierres, disponible desde el índice N-1.
- EMA: primera EMA igual a la SMA de N valores; luego usa `2 / (N + 1)`.
- RSI: primera lectura tras N cambios; promedios iniciales simples y suavizado de Wilder.
- ATR: primer True Range es `high - low`; semilla media de N TR y suavizado de Wilder.

Todas las operaciones usan `Decimal`. Cada valor depende solo del prefijo hasta su vela. Donchian
calcula el canal con las N velas anteriores y excluye expresamente la actual.

`strategy_signals` guarda solo BUY y SELL. La clave única combina estrategia, hash SHA-256 de la
configuración canónica, mercado, intervalo y vela. HOLD se devuelve como estado de evaluación, pero
no se persiste. Ninguna señal representa una orden o una rentabilidad realizada.

## Backtesting — Fase 4

`BacktestEngine` consume `CandleData` y `Strategy`; no conoce Binance ni realiza llamadas de red.
`ExecutionSimulator`, `Portfolio`, `RiskManager` y `PerformanceAnalyzer` separan ejecución,
contabilidad, límites y métricas. Toda contabilidad usa `Decimal`.

### Convención temporal

La señal calculada con el cierre de T crea una orden después de `close_time(T)`. El único precio de
referencia permitido es `open(T+1)`. El motor valida continuidad antes de simular y aborta ante un
gap. La última señal queda `UNFILLED_NO_NEXT_CANDLE`; nunca se rellena retroactivamente.

### Ejecución y costos

Un basis point equivale a `0.0001`. Para evitar duplicar el spread, se aplica media amplitud:

```text
adverse_rate = (slippage_bps + spread_bps / 2) / 10000
BUY execution_price  = next_open * (1 + adverse_rate)
SELL execution_price = next_open * (1 - adverse_rate)
commission = notional * commission_rate
```

La compra reserva comisión mediante `notional = cash * allocation / (1 + commission_rate)`.
No existen short, deuda, leverage ni segunda posición. Falta precisión exacta de filtros Binance;
por eso no se inventa `stepSize` o `minNotional`.

OHLCV no describe libro, profundidad, liquidez ni impacto. Los fills completos son una hipótesis
conservadora, no ejecuciones reales.

### Valuación y métricas

Cada cierre registra `cash + BTC_quantity * close`. Una posición abierta queda mark-to-market y no
se fuerza una venta. Retorno bruto repite señales al `open(T+1)` sin comisión, spread ni slippage.
Buy & Hold compra al primer open con costos configurados y valora la posición al último close.

Drawdown usa `(running_peak - equity) / running_peak`. Win rate, ganancia media, pérdida media y
profit factor usan sólo ventas que cierran una posición. Valores sin observaciones suficientes son
`null`, no cero. Sharpe usa retornos por vela, tasa libre de riesgo cero, desviación muestral y
anualización cripto 24/7: raíz de `525600` para 1m o `105120` para 5m. Historias cortas no dan
evidencia estadística sólida.

El split opcional 70/30 es cronológico. Testing conserva velas previas para warm-up, reinicia capital
y no ejecuta señales del tramo de training. Una sola partición no demuestra robustez.

### Auditoría

`backtest_runs`, `backtest_orders`, `backtest_fills` y `backtest_equity_points` guardan configuración,
hash SHA-256, identidad del dataset, estados, rechazos, ejecuciones y curva. El dataset se identifica
con hash de timestamps y OHLCV. Ninguna tabla de mercado se modifica.
