"use client";

import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { resolveLiveTradingState } from "../lib/live-trading-state";

type Source<T> = { data: T | null; error: string | null; receivedAt: number | null };
type Health = { status: string; database: boolean; live_trading_enabled?: unknown };
type Stream = {
  interval: string;
  state: string;
  reconnect_attempt: number;
  last_message_at: string | null;
  last_error: string | null;
};
type MarketStatus = { collector_enabled: boolean; streams: Stream[] };
type Candle = {
  open_time: string;
  close_time: string;
  close: string;
  is_closed: boolean;
};
type Signal = {
  id: number;
  strategy_name: string;
  action: "BUY" | "SELL";
  candle_open_time: string;
  evaluated_at: string;
};
type Backtest = {
  backtest_id: string;
  strategy_id: string;
  status: string;
  created_at: string;
  completed_at: string | null;
  error: string | null;
  metrics: { final_equity: string; net_return: string; max_drawdown: string; execution_count: number } | null;
};

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const empty = <T,>(): Source<T> => ({ data: null, error: null, receivedAt: null });

function dateTime(value: string | null | undefined): string {
  if (!value) return "Sin registro";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Fecha inválida" : date.toLocaleString("es-AR");
}

function percent(value: string): string {
  return `${(Number(value) * 100).toFixed(2)} %`;
}

function money(value: string): string {
  return `${new Intl.NumberFormat("es-AR", { maximumFractionDigits: 2 }).format(Number(value))} USDT`;
}

function sourceMessage<T>(source: Source<T>, emptyMessage: string): string {
  if (source.error && !source.data) return "No disponible";
  if (!source.data) return "Cargando…";
  return emptyMessage;
}

export function ControlOverview() {
  const [health, setHealth] = useState<Source<Health>>(empty);
  const [market, setMarket] = useState<Source<MarketStatus>>(empty);
  const [candles, setCandles] = useState<Source<{ candles: Candle[] }>>(empty);
  const [strategies, setStrategies] = useState<Source<{ strategies: { strategy_id: string; name: string }[] }>>(empty);
  const [signals, setSignals] = useState<Source<{ signals: Signal[] }>>(empty);
  const [backtests, setBacktests] = useState<Source<{ runs: Backtest[] }>>(empty);
  const [now, setNow] = useState<number | null>(null);

  useEffect(() => {
    let mounted = true;
    async function load<T>(path: string, set: Dispatch<SetStateAction<Source<T>>>) {
      try {
        const response = await fetch(`${apiUrl}${path}`, {
          cache: "no-store",
          signal: AbortSignal.timeout(10_000),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = (await response.json()) as T;
        if (mounted) set({ data, error: null, receivedAt: Date.now() });
      } catch (reason) {
        if (mounted) set((current) => ({
          ...current,
          error: reason instanceof Error && reason.name === "TimeoutError"
            ? "Tiempo de espera agotado"
            : reason instanceof TypeError ? "Sin conexión con el backend"
              : reason instanceof Error ? reason.message : "Error de conexión",
        }));
      }
    }
    function refresh() {
      setNow(Date.now());
      void Promise.all([
        load("/health", setHealth),
        load("/api/market/status?symbol=BTCUSDT", setMarket),
        load("/api/market/candles?symbol=BTCUSDT&interval=1m&limit=1", setCandles),
        load("/api/strategies", setStrategies),
        load("/api/strategies/signals?symbol=BTCUSDT&limit=5", setSignals),
        load("/api/backtests?limit=1", setBacktests),
      ]);
    }
    refresh();
    const timer = window.setInterval(refresh, 20_000);
    return () => { mounted = false; window.clearInterval(timer); };
  }, []);

  const stream = market.data?.streams.find((item) => item.interval === "1m");
  const lastCandle = candles.data?.candles.at(-1);
  const latestRun = backtests.data?.runs[0];
  const recentSignals = [...(signals.data?.signals ?? [])].reverse();
  const age = lastCandle && now !== null ? now - new Date(lastCandle.close_time).getTime() : null;
  const staleCandle = age !== null && (!Number.isFinite(age) || age > 3 * 60_000);
  const sources = { backend: health, collector: market, velas: candles, estrategias: strategies,
    señales: signals, backtests };
  const liveTradingState = resolveLiveTradingState(health.data, health.error);
  const warnings = Object.entries(sources).flatMap(([name, source]) =>
    source.error ? [`${name}: ${source.error}${source.data ? " (se muestran datos anteriores)" : ""}`] : [],
  );
  if (health.data && (health.data.status !== "ok" || !health.data.database)) {
    warnings.push("Backend o base de datos degradados.");
  }
  if (liveTradingState === "ACTIVADO") warnings.push("Configuración insegura: LIVE_TRADING_ENABLED=true.");
  if (market.data && !market.data.collector_enabled) warnings.push("Collector deshabilitado.");
  if (market.data && !stream) warnings.push("No hay estado del collector para BTC/USDT 1m.");
  if (stream?.last_error) warnings.push(`Collector: ${stream.last_error}`);
  if (stream && !["connected", "bootstrapped"].includes(stream.state)) {
    warnings.push(`Collector en estado ${stream.state}.`);
  }
  if (staleCandle) warnings.push("Datos BTC/USDT desactualizados: última vela con más de 3 minutos.");
  if (latestRun?.error) warnings.push(`Último backtest: ${latestRun.error}`);
  if (latestRun?.status === "running" && now !== null &&
      now - new Date(latestRun.created_at).getTime() > 10 * 60_000) {
    warnings.push("El último backtest continúa en running desde hace más de 10 minutos.");
  }
  const olderResponse = Object.values(sources).some((source) =>
    source.receivedAt !== null && now !== null && now - source.receivedAt > 45_000,
  );
  return (
    <section aria-labelledby="control-title" className="mb-8 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-widest text-violet-300">QUANTBOT / SUPERVISIÓN</p>
          <h1 id="control-title" className="mt-2 text-3xl font-semibold">Panel de control</h1>
          <p className="mt-2 text-sm text-slate-400">Estado observado del sistema de investigación. Se actualiza cada 20 segundos.</p>
        </div>
        <div className={`rounded-lg border px-4 py-2 text-sm font-semibold ${liveTradingState === "ACTIVADO"
          ? "border-rose-500 bg-rose-500/10 text-rose-200"
          : liveTradingState === "DESACTIVADO" ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
            : "border-amber-500/40 bg-amber-500/10 text-amber-200"}`}>
          {`LIVE TRADING ${liveTradingState}`}
          {liveTradingState === "DESCONOCIDO" ? <span className="block text-xs font-normal">Configuración del backend sin verificar</span> : null}
        </div>
      </div>

      <nav aria-label="Secciones del dashboard" className="flex flex-wrap gap-2 text-sm">
        <a href="#market-chart" className="rounded-lg border border-line px-3 py-2 text-violet-200 hover:bg-panel">Gráficos y velas</a>
        <a href="#strategies" className="rounded-lg border border-line px-3 py-2 text-violet-200 hover:bg-panel">Estrategias</a>
        <a href="#backtests" className="rounded-lg border border-line px-3 py-2 text-violet-200 hover:bg-panel">Backtesting Lab</a>
      </nav>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-400">Backend</h2>
          <p className={`mt-2 text-xl font-medium ${health.data?.database ? "text-emerald-300" : "text-amber-300"}`}>
            {health.data ? (health.data.status === "ok" && health.data.database ? "Disponible" : "Degradado") : sourceMessage(health, "—")}
          </p>
          <p className="mt-1 text-xs text-slate-500">Base de datos: {health.data ? (health.data.database ? "conectada" : "sin conexión") : "sin verificar"}</p>
        </article>
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-400">Collector BTC/USDT</h2>
          <p className={`mt-2 text-xl font-medium ${stream?.state === "connected" ? "text-emerald-300" : "text-amber-300"}`}>
            {stream?.state ?? sourceMessage(market, "Sin estado")}
          </p>
          <p className="mt-1 text-xs text-slate-500">Último mensaje: {dateTime(stream?.last_message_at)}</p>
        </article>
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-400">Datos BTC/USDT · 1m</h2>
          <p className={`mt-2 text-xl font-medium ${!lastCandle || staleCandle ? "text-amber-300" : "text-emerald-300"}`}>
            {lastCandle ? (staleCandle ? "Desactualizados" : "Recientes") : sourceMessage(candles, "Sin velas")}
          </p>
          <p className="mt-1 text-xs text-slate-500">Última vela: {dateTime(lastCandle?.close_time)}</p>
        </article>
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="text-xs uppercase tracking-wide text-slate-400">Última vela recibida</h2>
          <p className="mt-2 text-xl font-medium">{lastCandle ? money(lastCandle.close) : sourceMessage(candles, "Sin velas")}</p>
          <p className="mt-1 text-xs text-slate-500">{lastCandle ? (lastCandle.is_closed ? "Confirmada" : "En formación") : "BTC/USDT"}</p>
        </article>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="font-medium">Estrategias disponibles</h2>
          <div className="mt-3 space-y-2 text-sm text-slate-300">
            {strategies.data?.strategies.map((strategy) => <p key={strategy.strategy_id}>{strategy.name}</p>)}
            {strategies.data?.strategies.length === 0 || !strategies.data ? <p className="text-slate-500">{sourceMessage(strategies, "Sin estrategias")}</p> : null}
          </div>
        </article>
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="font-medium">Últimas señales activas</h2>
          <div className="mt-3 space-y-3 text-sm">
            {recentSignals.map((signal) => <div key={signal.id} className="flex justify-between gap-3 border-b border-line/60 pb-2">
              <span><span className={signal.action === "BUY" ? "text-emerald-300" : "text-rose-300"}>{signal.action}</span> · {signal.strategy_name}</span>
              <time className="shrink-0 text-xs text-slate-400" dateTime={signal.evaluated_at}>{dateTime(signal.evaluated_at)}</time>
            </div>)}
            {!recentSignals.length ? <p className="text-slate-500">{sourceMessage(signals, "No hay señales activas")}</p> : null}
          </div>
          <p className="mt-3 text-xs text-slate-500">Señales analíticas; no son órdenes.</p>
        </article>
        <article className="rounded-xl border border-line bg-panel p-4">
          <h2 className="font-medium">Último backtest</h2>
          {latestRun ? <div className="mt-3 space-y-2 text-sm text-slate-300">
            <p>{latestRun.strategy_id} · {latestRun.status}</p>
            <p className="text-xs text-slate-400">{dateTime(latestRun.completed_at ?? latestRun.created_at)}</p>
            {latestRun.metrics ? <>
              <p>Equity final: {money(latestRun.metrics.final_equity)}</p>
              <p>Retorno neto: {percent(latestRun.metrics.net_return)}</p>
              <p>Drawdown máximo: {percent(latestRun.metrics.max_drawdown)} · Fills: {latestRun.metrics.execution_count}</p>
            </> : <p className="text-slate-500">Métricas aún no disponibles.</p>}
          </div> : <p className="mt-3 text-sm text-slate-500">{sourceMessage(backtests, "Sin backtests")}</p>}
        </article>
      </div>

      {olderResponse ? <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-200">El resumen conserva respuestas anteriores: comprobá la conexión.</p> : null}
      {warnings.length ? <div role="status" className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4">
        <h2 className="text-sm font-medium text-amber-200">Advertencias</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-100">{warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
      </div> : null}
    </section>
  );
}
