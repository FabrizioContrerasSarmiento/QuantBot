# QuantBot

QuantBot es un monorepo para construir un sistema de trading cuantitativo de forma modular. Esta entrega agrega el **panel de supervisión de Fase 5** sobre el motor de backtesting de Fase 4.

La plataforma adquiere datos públicos de mercado, pero no contiene brokers privados, credenciales ni ejecución de órdenes reales.

## Requisitos

- Python 3.12+
- Node.js 20+
- npm 10+
- Docker Desktop y Docker Compose (recomendado para PostgreSQL)

## Estructura

```text
backend/     API FastAPI, configuración, SQLAlchemy, Alembic y pruebas
frontend/    Next.js, TypeScript, Tailwind CSS y dashboard inicial
infra/       Dockerfiles y Docker Compose
docs/        Decisiones arquitectónicas
```

## Configuración local

1. Copiar `.env.example` a `.env` y ajustar los valores si es necesario.
2. Crear y activar un entorno virtual:

   ```powershell
   py -3.12 -m venv .venv
   .\\.venv\\Scripts\\Activate.ps1
   ```

3. Instalar dependencias del backend y herramientas:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r backend\\requirements.txt
   ```

4. Iniciar PostgreSQL con Docker:

   ```powershell
   docker compose -f infra\\docker-compose.yml up -d db
   ```

5. Ejecutar migraciones y levantar la API:

   ```powershell
   cd backend
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

   La API queda disponible en <http://localhost:8000> y su documentación en <http://localhost:8000/docs>.

6. En otra terminal instalar y ejecutar el frontend:

   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```

   El dashboard queda disponible en <http://localhost:3000>.

## Ejecución completa con Docker Compose

```powershell
Copy-Item .env.example .env
docker compose -f infra\\docker-compose.yml up --build
```

Servicios:

- Frontend: <http://localhost:3000>
- Backend: <http://localhost:8000>
- Health check: <http://localhost:8000/health>
- PostgreSQL: `localhost:5432`

Para detenerlos:

```powershell
docker compose -f infra\\docker-compose.yml down
```

Para eliminar también el volumen de desarrollo de PostgreSQL:

```powershell
docker compose -f infra\\docker-compose.yml down -v
```

## Calidad y pruebas

Desde la raíz del repositorio:

```powershell
pytest
ruff check .
```

El backend usa SQLite en memoria durante las pruebas para que sean reproducibles sin depender de un servicio externo. La ejecución normal usa PostgreSQL mediante `DATABASE_URL`.

## Market Data — Fase 2

El collector independiente consume solamente endpoints públicos de Binance Spot para `BTCUSDT`, intervalos `1m` y `5m`. Descarga histórico, persiste velas OHLCV, detecta huecos, los recupera por REST y mantiene una sola conexión lógica por mercado mediante un advisory lock de PostgreSQL.

Variables relevantes:

```text
MARKET_EXCHANGE=binance
MARKET_SYMBOL=BTCUSDT
MARKET_INTERVALS=1m,5m
MARKET_HISTORY_LIMIT=500
```

Endpoints:

- `GET /api/market/symbols`
- `GET /api/market/candles?symbol=BTCUSDT&interval=1m&limit=300`
- `GET /api/market/status`
- `WS /ws/market?symbol=BTCUSDT&interval=1m`

El dashboard consume estos endpoints y no inventa precios si Binance o el collector no están disponibles.

## Motor de estrategias — Fase 3

El motor usa exclusivamente velas confirmadas almacenadas en `market_candles`. Las estrategias
son independientes de Binance y producen eventos analíticos; nunca crean órdenes.

Estrategias incluidas:

- `moving_average_crossover`: cruce SMA o EMA.
- `rsi_mean_reversion`: salida de zonas RSI; hipótesis experimental no probada como rentable.
- `donchian_breakout`: ruptura del canal previo, sin incluir la vela actual.

Endpoints:

- `GET /api/strategies`
- `GET /api/strategies/{strategy_id}`
- `POST /api/strategies/evaluate`
- `GET /api/strategies/signals`

Ejemplo de evaluación:

```powershell
$body = @{
  strategy_id = "donchian_breakout"
  symbol = "BTCUSDT"
  interval = "1m"
  parameters = @{ lookback_period = 20 }
  limit = 500
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/strategies/evaluate `
  -ContentType "application/json" -Body $body
```

La respuesta incluye `signals` con BUY/SELL, `latest_signal` que puede ser HOLD, gaps detectados y
cantidad de registros nuevos. Solo BUY/SELL se guardan en `strategy_signals`; la restricción única
hace repetibles las evaluaciones sin duplicar eventos.

El dashboard permite seleccionar estrategia, intervalo y parámetros. La tabla y los marcadores del
gráfico usan exclusivamente la respuesta de la API.

## Backtesting — Fase 4

El backtester simula un portafolio BTC/USDT long-only. Una señal confirmada al cierre de T sólo
puede ejecutarse en la apertura continua de T+1. Un gap aborta el run.

Endpoints:

- `GET /api/backtests?offset=0&limit=20`
- `POST /api/backtests/run`
- `GET /api/backtests/{backtest_id}`
- `GET /api/backtests/{backtest_id}/trades`
- `GET /api/backtests/{backtest_id}/equity`

Ejemplo:

```powershell
$body = @{
  strategy_id = "moving_average_crossover"
  strategy_parameters = @{ fast_period = 9; slow_period = 21; ma_type = "EMA" }
  symbol = "BTCUSDT"
  interval = "1m"
  limit = 500
  initial_capital = "1000"
  allocation = "0.95"
  commission_rate = "0.001"
  spread_bps = "2"
  slippage_bps = "5"
  split_mode = "full"
} | ConvertTo-Json -Depth 4
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/backtests/run `
  -ContentType "application/json" -Body $body
```

`Backtesting Lab` permite configurar el run, muestra métricas, equity contra Buy & Hold, drawdown y
fills. `split_mode=70_30` usa una partición cronológica y permite warm-up previo sin operaciones.

Las correcciones de auditoría de Fase 4.1, los cambios de contrato de la API y las comprobaciones
del dashboard están documentados en [`docs/phase4.1.md`](docs/phase4.1.md). El [informe independiente
original](docs/audits/2026-10-09-phase4/INFORME.md) se conserva con sus resultados iniciales.

La [Fase 5](docs/phase5.md) agrega un resumen de supervisión y contratos para la futura
automatización. El bot continúa detenido; no existe un ejecutor de órdenes.

## Seguridad y alcance

- `LIVE_TRADING_ENABLED=false` es el valor predeterminado y el backend no contiene un ejecutor de órdenes.
- No se incluyen claves privadas, tokens ni credenciales de brokers o exchanges.
- `.env` está excluido del control de versiones; solo se publica `.env.example`.
- No incluye órdenes reales, paper trading continuo ni rentabilidad real. Las métricas son simuladas.

## Decisiones arquitectónicas

Las decisiones y sus motivos están documentados en [`docs/architecture.md`](docs/architecture.md).
