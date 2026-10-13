"use client";

import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  createSeriesMarkers,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import { useCallback, useEffect, useRef, useState } from "react";
import { BacktestingLab } from "./backtesting-lab";
import { ControlOverview } from "./control-overview";
import { EdgeValidationLab } from "./edge-validation-lab";

type Candle = {
  exchange: string;
  symbol: string;
  interval: "1m" | "5m";
  open_time: string;
  close_time: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  is_closed: boolean;
  updated_at: string;
};

type StreamStatus = {
  state: string;
  reconnect_attempt: number;
  last_message_at: string | null;
  last_error: string | null;
};

type StrategyDefinition = {
  strategy_id: string;
  name: string;
  description: string;
  rules: string;
  defaults: Record<string, string | number>;
  parameters: { properties?: Record<string, { enum?: string[] }> };
};

type StrategySignal = {
  strategy_id: string;
  strategy_name: string;
  candle_open_time: string;
  action: "BUY" | "SELL" | "HOLD";
  metadata: Record<string, string | number | null>;
};

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function wsUrl() {
  const url = new URL(apiUrl);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/ws/market";
  return url;
}

function chartTime(timestamp: string): Time {
  return Math.floor(new Date(timestamp).getTime() / 1000) as Time;
}

function displayPrice(value: string | undefined) {
  if (!value) return "—";
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(Number(value));
}

export function MarketDashboard() {
  const chartRef = useRef<HTMLDivElement>(null);
  const chartApi = useRef<IChartApi | null>(null);
  const candleSeries = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeSeries = useRef<ISeriesApi<"Histogram"> | null>(null);
  const seriesMarkers = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const socket = useRef<WebSocket | null>(null);
  const [interval, setIntervalValue] = useState<"1m" | "5m">("1m");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [status, setStatus] = useState<StreamStatus>({
    state: "loading",
    reconnect_attempt: 0,
    last_message_at: null,
    last_error: null,
  });
  const [error, setError] = useState<string | null>(null);
  const [strategies, setStrategies] = useState<StrategyDefinition[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [parameters, setParameters] = useState<Record<string, string>>({});
  const [signals, setSignals] = useState<StrategySignal[]>([]);
  const [evaluationState, setEvaluationState] = useState<"idle" | "loading">("idle");
  const [strategyError, setStrategyError] = useState<string | null>(null);

  const renderCandles = useCallback((items: Candle[]) => {
    if (!candleSeries.current || !volumeSeries.current) return;
    candleSeries.current.setData(
      items.map((item) => ({
        time: chartTime(item.open_time),
        open: Number(item.open),
        high: Number(item.high),
        low: Number(item.low),
        close: Number(item.close),
      })),
    );
    volumeSeries.current.setData(
      items.map((item) => ({
        time: chartTime(item.open_time),
        value: Number(item.volume),
        color: Number(item.close) >= Number(item.open) ? "#34d39966" : "#fb718566",
      })),
    );
    chartApi.current?.timeScale().fitContent();
  }, []);

  useEffect(() => {
    if (!chartRef.current) return;
    const chart = createChart(chartRef.current, {
      layout: { background: { type: ColorType.Solid, color: "#101621" }, textColor: "#94a3b8" },
      grid: { vertLines: { color: "#202b3c" }, horzLines: { color: "#202b3c" } },
      height: 460,
      rightPriceScale: { borderColor: "#202b3c" },
      timeScale: { borderColor: "#202b3c", timeVisible: true },
    });
    chartApi.current = chart;
    candleSeries.current = chart.addSeries(CandlestickSeries, {
      upColor: "#34d399",
      downColor: "#fb7185",
      borderVisible: false,
      wickUpColor: "#34d399",
      wickDownColor: "#fb7185",
    });
    seriesMarkers.current = createSeriesMarkers(candleSeries.current, []);
    volumeSeries.current = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "" });
    volumeSeries.current.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    const observer = new ResizeObserver(() => chart.applyOptions({ width: chartRef.current?.clientWidth ?? 0 }));
    observer.observe(chartRef.current);
    return () => {
      observer.disconnect();
      seriesMarkers.current = null;
      chart.remove();
    };
  }, []);

  useEffect(() => {
    fetch(`${apiUrl}/api/strategies`)
      .then(async (response) => {
        if (!response.ok) throw new Error(`Strategy API error: ${response.status}`);
        return response.json();
      })
      .then((payload: { strategies: StrategyDefinition[] }) => {
        setStrategies(payload.strategies);
        const first = payload.strategies[0];
        if (first) {
          setStrategyId(first.strategy_id);
          setParameters(
            Object.fromEntries(
              Object.entries(first.defaults).map(([key, value]) => [key, String(value)]),
            ),
          );
        }
      })
      .catch((reason: Error) => setStrategyError(reason.message));
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    setStatus((current) => ({ ...current, state: "loading" }));
    fetch(`${apiUrl}/api/market/candles?symbol=BTCUSDT&interval=${interval}&limit=300`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error(`API error: ${response.status}`);
        return response.json();
      })
      .then((payload) => {
        const items = payload.candles as Candle[];
        setCandles(items);
        renderCandles(items);
      })
      .catch((reason: Error) => {
        if (reason.name !== "AbortError") setError(reason.message);
      });

    fetch(`${apiUrl}/api/market/status?symbol=BTCUSDT`, { signal: controller.signal })
      .then((response) => response.json())
      .then((payload) => {
        const stream = payload.streams?.find((item: { interval: string }) => item.interval === interval);
        if (stream) setStatus(stream);
      })
      .catch(() => undefined);

    return () => controller.abort();
  }, [interval, renderCandles]);

  useEffect(() => {
    setSignals([]);
    seriesMarkers.current?.setMarkers([]);
  }, [interval]);

  useEffect(() => {
    const url = wsUrl();
    url.searchParams.set("symbol", "BTCUSDT");
    url.searchParams.set("interval", interval);
    const connection = new WebSocket(url);
    socket.current = connection;
    connection.onopen = () => setStatus((current) => ({ ...current, state: "connected" }));
    connection.onmessage = (event) => {
      const message = JSON.parse(event.data) as { type: string; data: Candle | StreamStatus };
      if (message.type === "status") setStatus(message.data as StreamStatus);
      if (message.type === "candle") {
        const candle = message.data as Candle;
        setCandles((current) => {
          const withoutCurrent = current.filter((item) => item.open_time !== candle.open_time);
          const next = [...withoutCurrent, candle].sort((a, b) => a.open_time.localeCompare(b.open_time));
          candleSeries.current?.update({
            time: chartTime(candle.open_time),
            open: Number(candle.open),
            high: Number(candle.high),
            low: Number(candle.low),
            close: Number(candle.close),
          });
          volumeSeries.current?.update({
            time: chartTime(candle.open_time),
            value: Number(candle.volume),
            color: Number(candle.close) >= Number(candle.open) ? "#34d39966" : "#fb718566",
          });
          return next;
        });
      }
    };
    connection.onerror = () => setError("WebSocket market feed unavailable");
    connection.onclose = () => setStatus((current) => ({ ...current, state: "disconnected" }));
    return () => connection.close();
  }, [interval]);

  const selectStrategy = (value: string) => {
    setStrategyId(value);
    const selected = strategies.find((strategy) => strategy.strategy_id === value);
    setParameters(
      Object.fromEntries(
        Object.entries(selected?.defaults ?? {}).map(([key, item]) => [key, String(item)]),
      ),
    );
    setSignals([]);
    seriesMarkers.current?.setMarkers([]);
  };

  const evaluateStrategy = async () => {
    if (!strategyId) return;
    setEvaluationState("loading");
    setStrategyError(null);
    try {
      const normalized = Object.fromEntries(
        Object.entries(parameters).map(([key, value]) => [
          key,
          key === "ma_type" ? value : Number(value),
        ]),
      );
      const response = await fetch(`${apiUrl}/api/strategies/evaluate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          strategy_id: strategyId,
          symbol: "BTCUSDT",
          interval,
          parameters: normalized,
          limit: 500,
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(typeof payload.detail === "string" ? payload.detail : "Invalid parameters");
      }
      const generated = payload.signals as StrategySignal[];
      setSignals(generated);
      const chartMarkers: SeriesMarker<Time>[] = generated.map((signal) => ({
        time: chartTime(signal.candle_open_time),
        position: signal.action === "BUY" ? "belowBar" : "aboveBar",
        color: signal.action === "BUY" ? "#34d399" : "#fb7185",
        shape: signal.action === "BUY" ? "arrowUp" : "arrowDown",
        text: signal.action,
      }));
      seriesMarkers.current?.setMarkers(chartMarkers);
    } catch (reason) {
      setStrategyError(reason instanceof Error ? reason.message : "Evaluation failed");
    } finally {
      setEvaluationState("idle");
    }
  };

  const latest = candles.at(-1);
  return (
    <main className="min-h-screen bg-ink px-6 py-8 text-slate-100 sm:px-10 lg:px-16">
      <div className="mx-auto max-w-7xl">
        <ControlOverview />
        <header className="flex flex-col gap-5 border-b border-line pb-8 sm:flex-row sm:items-end sm:justify-between">
          <div><p className="text-sm font-medium tracking-widest text-violet-300">QUANTBOT / MARKET DATA</p><h2 className="mt-3 text-3xl font-semibold">BTCUSDT Spot</h2></div>
          <div className="flex items-center gap-3 text-sm"><span className={`h-2 w-2 rounded-full ${status.state === "connected" ? "bg-emerald-400" : "bg-amber-400"}`} />{status.state}{status.reconnect_attempt > 0 ? ` · retry ${status.reconnect_attempt}` : ""}</div>
        </header>

        <section className="grid gap-4 py-6 sm:grid-cols-4">
          <article className="rounded-xl border border-line bg-panel p-4"><p className="text-xs text-slate-500">PRICE</p><p className="mt-2 text-2xl font-medium">{displayPrice(latest?.close)}</p></article>
          <article className="rounded-xl border border-line bg-panel p-4"><p className="text-xs text-slate-500">VOLUME</p><p className="mt-2 text-2xl font-medium">{displayPrice(latest?.volume)}</p></article>
          <article className="rounded-xl border border-line bg-panel p-4"><p className="text-xs text-slate-500">CANDLE</p><p className="mt-2 text-2xl font-medium">{latest ? (latest.is_closed ? "Confirmed" : "Forming") : "—"}</p></article>
          <article className="rounded-xl border border-line bg-panel p-4"><p className="text-xs text-slate-500">LAST UPDATE</p><p className="mt-2 text-sm font-medium">{latest ? new Date(latest.updated_at).toLocaleTimeString() : "—"}</p></article>
        </section>

        <section id="market-chart" className="rounded-2xl border border-line bg-panel p-4 sm:p-6">
          <div className="mb-5 flex items-center justify-between"><div><h2 className="font-medium">Candles</h2><p className="mt-1 text-sm text-slate-500">Binance public data. No simulated prices.</p></div><div className="flex rounded-lg border border-line p-1">{(["1m", "5m"] as const).map((value) => <button className={`rounded-md px-3 py-1.5 text-sm ${interval === value ? "bg-violet-500 text-white" : "text-slate-400"}`} key={value} onClick={() => setIntervalValue(value)}>{value}</button>)}</div></div>
          {error ? <div className="mb-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-200">{error}</div> : null}
          {!error && candles.length === 0 ? <div className="flex h-[460px] items-center justify-center text-sm text-slate-500">Loading real market data…</div> : null}
          <div className={candles.length === 0 ? "hidden" : "block"} ref={chartRef} />
          {status.last_error ? <p className="mt-4 text-sm text-amber-300">Reconnect detail: {status.last_error}</p> : null}
        </section>

        <section id="strategies" className="mt-6 rounded-2xl border border-line bg-panel p-4 sm:p-6">
          <div className="mb-5">
            <p className="text-xs font-medium tracking-widest text-violet-300">STRATEGY ENGINE</p>
            <h2 className="mt-2 text-xl font-medium">Historical signals</h2>
            <p className="mt-1 text-sm text-slate-500">
              Analytical events from confirmed candles. They are not orders or proven returns.
            </p>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <label className="text-sm text-slate-400">
              Strategy
              <select
                className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100"
                value={strategyId}
                onChange={(event) => selectStrategy(event.target.value)}
              >
                {strategies.map((strategy) => (
                  <option key={strategy.strategy_id} value={strategy.strategy_id}>
                    {strategy.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-sm text-slate-400">
              Interval
              <select
                className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100"
                value={interval}
                onChange={(event) => setIntervalValue(event.target.value as "1m" | "5m")}
              >
                <option value="1m">1m</option>
                <option value="5m">5m</option>
              </select>
            </label>
            {Object.entries(parameters).map(([key, value]) => {
              const selected = strategies.find((strategy) => strategy.strategy_id === strategyId);
              const choices = selected?.parameters.properties?.[key]?.enum;
              return (
                <label className="text-sm text-slate-400" key={key}>
                  {key.replaceAll("_", " ")}
                  {choices ? (
                    <select
                      className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100"
                      value={value}
                      onChange={(event) =>
                        setParameters((current) => ({ ...current, [key]: event.target.value }))
                      }
                    >
                      {choices.map((choice) => <option key={choice}>{choice}</option>)}
                    </select>
                  ) : (
                    <input
                      className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100"
                      type="number"
                      value={value}
                      onChange={(event) =>
                        setParameters((current) => ({ ...current, [key]: event.target.value }))
                      }
                    />
                  )}
                </label>
              );
            })}
          </div>

          <button
            className="mt-5 rounded-lg bg-violet-500 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
            disabled={!strategyId || evaluationState === "loading"}
            onClick={evaluateStrategy}
          >
            {evaluationState === "loading" ? "Evaluating..." : "Run historical evaluation"}
          </button>
          {strategyError ? <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-200">{strategyError}</div> : null}

          <div className="mt-6 overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead className="border-b border-line text-xs text-slate-500">
                <tr><th className="pb-3">TIME</th><th className="pb-3">ACTION</th><th className="pb-3">PRICE</th><th className="pb-3">REASON</th><th className="pb-3">INDICATOR</th></tr>
              </thead>
              <tbody>
                {signals.map((signal) => (
                  <tr className="border-b border-line/60" key={`${signal.strategy_id}-${signal.candle_open_time}`}>
                    <td className="py-3 text-slate-300">{new Date(signal.candle_open_time).toLocaleString()}</td>
                    <td className={`py-3 font-medium ${signal.action === "BUY" ? "text-emerald-400" : "text-rose-400"}`}>{signal.action}</td>
                    <td className="py-3">{displayPrice(String(signal.metadata.close))}</td>
                    <td className="py-3 text-slate-400">{String(signal.metadata.reason ?? "-")}</td>
                    <td className="py-3 text-slate-400">{displayPrice(String(signal.metadata.fast_ma ?? signal.metadata.rsi ?? signal.metadata.channel_high ?? ""))}</td>
                  </tr>
                ))}
                {signals.length === 0 ? <tr><td className="py-6 text-slate-500" colSpan={5}>No BUY or SELL signals in this evaluation.</td></tr> : null}
              </tbody>
            </table>
          </div>
        </section>
        <BacktestingLab />
        <EdgeValidationLab />
      </div>
    </main>
  );
}
