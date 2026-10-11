"use client";

import { useEffect, useMemo, useState } from "react";
import { linePoints, sharedEquityScale } from "../lib/equity-chart";

type StrategyDefinition = {
  strategy_id: string;
  name: string;
  defaults: Record<string, string | number>;
  parameters: { properties?: Record<string, { enum?: string[] }> };
};

type Metrics = {
  final_equity: string;
  net_return: string;
  gross_return_for_net_accepted_orders?: string;
  gross_return_before_costs?: string;
  total_commissions: string;
  estimated_spread_slippage_costs: string;
  max_drawdown: string;
  execution_count: number;
  closed_trade_count: number;
  win_rate: string | null;
  profit_factor: string | null;
  sharpe_ratio: string | null;
  exposure: string;
  buy_hold_return: string;
  open_position: boolean;
};

type BacktestRun = {
  backtest_id: string;
  status: "running" | "completed" | "error";
  metrics: Metrics | null;
  segment_metrics: Record<string, Metrics> | null;
  error: string | null;
};

type Fill = {
  order_id: string;
  action: "BUY" | "SELL";
  signal_time: string;
  execution_time: string;
  reference_price: string;
  execution_price: string;
  quantity: string;
  commission: string;
  realized_pnl: string | null;
};

type EquityPoint = {
  time: string;
  equity: string;
  buy_hold_equity: string;
  drawdown: string;
};

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function formatMoney(value: string | number | null | undefined) {
  if (value === null || value === undefined) return "Undefined";
  const amount = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(Number(value));
  return `${amount} USDT`;
}

function formatPercent(value: string | null | undefined) {
  if (value === null || value === undefined) return "Undefined";
  return `${(Number(value) * 100).toFixed(2)}%`;
}

export function BacktestingLab() {
  const [strategies, setStrategies] = useState<StrategyDefinition[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [parameters, setParameters] = useState<Record<string, string>>({});
  const [form, setForm] = useState({
    symbol: "BTCUSDT",
    interval: "1m",
    start: "",
    end: "",
    initial_capital: "1000",
    allocation: "0.95",
    commission_rate: "0.001",
    spread_bps: "2",
    slippage_bps: "5",
    split_mode: "full",
  });
  const [state, setState] = useState<"idle" | "running" | "completed" | "error">("idle");
  const [run, setRun] = useState<BacktestRun | null>(null);
  const [fills, setFills] = useState<Fill[]>([]);
  const [equity, setEquity] = useState<EquityPoint[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);

  useEffect(() => {
    fetch(`${apiUrl}/api/strategies`)
      .then((response) => response.json())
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
      .catch((reason: Error) => setError(reason.message));
  }, []);

  const selected = strategies.find((strategy) => strategy.strategy_id === strategyId);
  const chart = useMemo(() => {
    const strategy = equity.map((point) => Number(point.equity));
    const benchmark = equity.map((point) => Number(point.buy_hold_equity));
    const drawdown = equity.map((point) => -Number(point.drawdown));
    const moneyScale = sharedEquityScale(strategy, benchmark);
    return {
      equity: linePoints(strategy, moneyScale),
      buyHold: linePoints(benchmark, moneyScale),
      drawdown: linePoints(drawdown, sharedEquityScale(drawdown, [])),
      minimum: moneyScale.minimum,
      maximum: moneyScale.maximum,
    };
  }, [equity]);

  const selectStrategy = (value: string) => {
    setStrategyId(value);
    const definition = strategies.find((strategy) => strategy.strategy_id === value);
    setParameters(
      Object.fromEntries(
        Object.entries(definition?.defaults ?? {}).map(([key, item]) => [key, String(item)]),
      ),
    );
  };

  const execute = async () => {
    setState("running");
    setError(null);
    setRun(null);
    setFills([]);
    setEquity([]);
    setHovered(null);
    try {
      const strategyParameters = Object.fromEntries(
        Object.entries(parameters).map(([key, value]) => [
          key,
          key === "ma_type" ? value : Number(value),
        ]),
      );
      const response = await fetch(`${apiUrl}/api/backtests/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          strategy_id: strategyId,
          strategy_parameters: strategyParameters,
          symbol: form.symbol,
          interval: form.interval,
          start: form.start ? new Date(form.start).toISOString() : null,
          end: form.end ? new Date(form.end).toISOString() : null,
          limit: 1000,
          initial_capital: form.initial_capital,
          allocation: form.allocation,
          commission_rate: form.commission_rate,
          spread_bps: form.spread_bps,
          slippage_bps: form.slippage_bps,
          split_mode: form.split_mode,
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(typeof payload.detail === "string" ? payload.detail : "Backtest rejected");
      }
      const completed = payload as BacktestRun;
      const [tradesResponse, equityResponse] = await Promise.all([
        fetch(`${apiUrl}/api/backtests/${completed.backtest_id}/trades?limit=1000`),
        fetch(`${apiUrl}/api/backtests/${completed.backtest_id}/equity?limit=5000`),
      ]);
      const trades = await tradesResponse.json();
      const curve = await equityResponse.json();
      setRun(completed);
      setFills(trades.fills as Fill[]);
      setEquity(curve.equity as EquityPoint[]);
      setState("completed");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Backtest failed");
      setState("error");
    }
  };

  const metrics = run?.metrics;
  return (
    <section id="backtests" className="mt-6 rounded-2xl border border-line bg-panel p-4 sm:p-6">
      <div>
        <p className="text-xs font-medium tracking-widest text-cyan-300">BACKTESTING LAB</p>
        <h2 className="mt-2 text-xl font-medium">Causal spot simulation</h2>
        <p className="mt-1 text-sm text-slate-500">
          Signal at close T executes at open T+1. No leverage, shorts or forced final sale.
        </p>
      </div>

      <div className="mt-5 grid gap-4 md:grid-cols-3 lg:grid-cols-4">
        <label className="text-sm text-slate-400">Strategy<select className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={strategyId} onChange={(event) => selectStrategy(event.target.value)}>{strategies.map((strategy) => <option key={strategy.strategy_id} value={strategy.strategy_id}>{strategy.name}</option>)}</select></label>
        <label className="text-sm text-slate-400">Symbol<input className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={form.symbol} onChange={(event) => setForm({...form, symbol: event.target.value.toUpperCase()})} /></label>
        <label className="text-sm text-slate-400">Interval<select className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={form.interval} onChange={(event) => setForm({...form, interval: event.target.value})}><option value="1m">1m</option><option value="5m">5m</option></select></label>
        <label className="text-sm text-slate-400">Period<select className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={form.split_mode} onChange={(event) => setForm({...form, split_mode: event.target.value})}><option value="full">Full sample</option><option value="70_30">70/30 out of sample</option></select></label>
        <label className="text-sm text-slate-400">Start<input className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" type="datetime-local" value={form.start} onChange={(event) => setForm({...form, start: event.target.value})} /></label>
        <label className="text-sm text-slate-400">End<input className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" type="datetime-local" value={form.end} onChange={(event) => setForm({...form, end: event.target.value})} /></label>
        {Object.entries({initial_capital: "Capital USDT", allocation: "Allocation", commission_rate: "Commission", spread_bps: "Spread bps", slippage_bps: "Slippage bps"}).map(([key, label]) => <label className="text-sm text-slate-400" key={key}>{label}<input className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" type="number" step="any" value={form[key as keyof typeof form]} onChange={(event) => setForm({...form, [key]: event.target.value})} /></label>)}
        {Object.entries(parameters).map(([key, value]) => {
          const choices = selected?.parameters.properties?.[key]?.enum;
          return <label className="text-sm text-slate-400" key={key}>{key.replaceAll("_", " ")}{choices ? <select className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={value} onChange={(event) => setParameters({...parameters, [key]: event.target.value})}>{choices.map((choice) => <option key={choice}>{choice}</option>)}</select> : <input className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" type="number" value={value} onChange={(event) => setParameters({...parameters, [key]: event.target.value})} />}</label>;
        })}
      </div>

      <button className="mt-5 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 disabled:opacity-50" disabled={!strategyId || state === "running"} onClick={execute}>{state === "running" ? "Running..." : "Run backtest"}</button>
      <span className="ml-3 text-sm text-slate-400">Status: {state}</span>
      {error ? <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-200">{error}</div> : null}

      {metrics ? <>
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[['Net return', formatPercent(metrics.net_return)], ['Final equity', formatMoney(metrics.final_equity)], ['Max drawdown', formatPercent(metrics.max_drawdown)], ['Sharpe', metrics.sharpe_ratio ? Number(metrics.sharpe_ratio).toFixed(2) : 'Undefined'], ['Win rate', formatPercent(metrics.win_rate)], ['Profit factor', metrics.profit_factor ? Number(metrics.profit_factor).toFixed(2) : 'Undefined'], ['Closed trades', String(metrics.closed_trade_count)], ['Buy & Hold', formatPercent(metrics.buy_hold_return)]].map(([label, value]) => <article className="rounded-xl border border-line bg-ink p-4" key={label}><p className="text-xs text-slate-500">{label}</p><p className="mt-2 text-xl font-medium">{value}</p></article>)}
        </div>
        <p className="mt-3 text-xs text-slate-500">No-cost return on orders accepted by the net portfolio: {formatPercent(metrics.gross_return_for_net_accepted_orders ?? metrics.gross_return_before_costs)} · Commissions: {formatMoney(metrics.total_commissions)} · Spread/slippage estimate: {formatMoney(metrics.estimated_spread_slippage_costs)} · Exposure: {formatPercent(metrics.exposure)}{metrics.open_position ? " · Open position marked to market" : ""}</p>
      </> : null}

      {equity.length > 1 ? <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <article className="rounded-xl border border-line bg-ink p-4"><h3 className="text-sm font-medium">Equity vs Buy & Hold · USDT</h3><svg className="mt-4 h-56 w-full" preserveAspectRatio="none" viewBox="0 0 1000 220" aria-label="Strategy and Buy & Hold equity in USDT on the same scale" onMouseMove={(event) => { const bounds = event.currentTarget.getBoundingClientRect(); const fraction = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)); setHovered(Math.round(fraction * (equity.length - 1))); }} onMouseLeave={() => setHovered(null)}><polyline fill="none" points={chart.buyHold} stroke="#64748b" strokeWidth="3"/><polyline fill="none" points={chart.equity} stroke="#22d3ee" strokeWidth="4"/></svg><p className="text-xs text-slate-500">Cyan: strategy · Gray: Buy & Hold · Shared scale {formatMoney(chart.minimum)}–{formatMoney(chart.maximum)}</p><p className="mt-1 text-xs text-slate-500">{new Date(equity[0].time).toLocaleString()} – {new Date(equity[equity.length - 1].time).toLocaleString()}</p>{hovered !== null && equity[hovered] ? <p className="mt-2 text-sm text-slate-200" role="status">{new Date(equity[hovered].time).toLocaleString()} · Strategy: {equity[hovered].equity} USDT · Buy & Hold: {equity[hovered].buy_hold_equity} USDT</p> : null}</article>
        <article className="rounded-xl border border-line bg-ink p-4"><h3 className="text-sm font-medium">Drawdown</h3><svg className="mt-4 h-56 w-full" preserveAspectRatio="none" viewBox="0 0 1000 220"><polyline fill="none" points={chart.drawdown} stroke="#fb7185" strokeWidth="4"/></svg><p className="text-xs text-slate-500">Peak-to-current equity decline</p></article>
      </div> : null}

      <div className="mt-6 overflow-x-auto"><h3 className="mb-3 text-sm font-medium">Simulated fills</h3><table className="w-full min-w-[900px] text-left text-sm"><thead className="border-b border-line text-xs text-slate-500"><tr><th className="pb-3">SIGNAL</th><th className="pb-3">EXECUTION</th><th className="pb-3">SIDE</th><th className="pb-3">REFERENCE</th><th className="pb-3">FILL</th><th className="pb-3">QUANTITY</th><th className="pb-3">FEE</th><th className="pb-3">REALIZED PNL</th></tr></thead><tbody>{fills.map((fill) => <tr className="border-b border-line/60" key={fill.order_id}><td className="py-3">{new Date(fill.signal_time).toLocaleString()}</td><td className="py-3">{new Date(fill.execution_time).toLocaleString()}</td><td className={fill.action === "BUY" ? "text-emerald-400" : "text-rose-400"}>{fill.action}</td><td>{formatMoney(fill.reference_price)}</td><td>{formatMoney(fill.execution_price)}</td><td>{Number(fill.quantity).toPrecision(6)}</td><td>{formatMoney(fill.commission)}</td><td>{fill.realized_pnl === null ? "Open" : formatMoney(fill.realized_pnl)}</td></tr>)}{fills.length === 0 ? <tr><td className="py-6 text-slate-500" colSpan={8}>No simulated fills.</td></tr> : null}</tbody></table></div>

      <div className="mt-6 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-100">Simulación histórica. Los resultados pasados no garantizan resultados futuros. OHLCV no contiene profundidad, liquidez ni libro de órdenes.</div>
    </section>
  );
}
