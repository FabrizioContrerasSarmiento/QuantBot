"use client";

import { useEffect, useState } from "react";

type Strategy = {
  strategy_id: string;
  name: string;
  defaults: Record<string, string | number>;
};

type Metrics = {
  final_equity: string;
  net_return: string;
  max_drawdown: string;
  closed_trade_count: number;
  win_rate: string | null;
  profit_factor: string | null;
  net_expectancy_per_closed_trade: string | null;
  buy_hold_return: string;
};

type WindowResult = {
  index: number;
  testing_start: string;
  testing_end: string;
  prior_regime: string;
  selected_parameters: Record<string, unknown>;
  starting_equity: string;
  pending_action_at_end: string | null;
  training: Metrics;
  testing: Metrics;
};

type EdgeResult = {
  portfolio_basis?: string;
  windows: WindowResult[];
  aggregate: Metrics & {
    window_count: number;
    regimes: Record<string, { window_count: number; compounded_net_return: string | null }>;
    trade_count_buckets: Record<string, { window_count: number; median_net_return: string | null }>;
    median_window_net_return: string;
    worst_window_net_return: string;
    positive_window_fraction: string;
  };
  cost_scenarios: Record<string, string>;
  parameter_sensitivity: { parameters: Record<string, unknown>; compounded_oos_return: string }[];
  warnings: string[];
  unused_tail_candles: number;
};

type Experiment = {
  experiment_id: string;
  status: "running" | "completed" | "error";
  strategy_id: string;
  dataset_hash: string | null;
  code_version: string;
  code_provenance: string;
  result: EdgeResult | null;
  error: string | null;
};

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function percent(value: string | null | undefined) {
  return value == null ? "Indefinido" : `${(Number(value) * 100).toFixed(2)}%`;
}

function amount(value: string | null | undefined) {
  return value == null ? "Indefinido" : `${Number(value).toFixed(2)} USDT`;
}

export function EdgeValidationLab() {
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategyId, setStrategyId] = useState("");
  const [candidates, setCandidates] = useState("[]");
  const [form, setForm] = useState({
    interval: "1m", start: "", end: "", limit: "1000",
    training_candles: "400", testing_candles: "100",
    initial_capital: "1000", allocation: "0.95",
    commission_rate: "0.001", spread_bps: "2", slippage_bps: "5",
    stress_multiplier: "2",
  });
  const [experiment, setExperiment] = useState<Experiment | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "running" | "error">("loading");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      fetch(`${apiUrl}/api/strategies`).then((response) => {
        if (!response.ok) throw new Error("No se pudieron cargar las estrategias");
        return response.json() as Promise<{ strategies: Strategy[] }>;
      }),
      fetch(`${apiUrl}/api/edge-evaluations?limit=1`).then((response) => {
        if (!response.ok) throw new Error("No se pudo consultar el último experimento");
        return response.json() as Promise<{ experiments: Experiment[] }>;
      }),
    ]).then(async ([available, recent]) => {
      setStrategies(available.strategies);
      if (available.strategies[0]) {
        setStrategyId(available.strategies[0].strategy_id);
        setCandidates(JSON.stringify([available.strategies[0].defaults], null, 2));
      }
      if (recent.experiments[0]) {
        const response = await fetch(`${apiUrl}/api/edge-evaluations/${recent.experiments[0].experiment_id}`);
        if (!response.ok) throw new Error("No se pudo cargar el último experimento");
        setExperiment(await response.json() as Experiment);
      }
      setState("ready");
    }).catch((reason: Error) => {
      setError(reason.message);
      setState("error");
    });
  }, []);

  const changeStrategy = (value: string) => {
    setStrategyId(value);
    const selected = strategies.find((item) => item.strategy_id === value);
    setCandidates(JSON.stringify([selected?.defaults ?? {}], null, 2));
  };

  const run = async () => {
    setState("running");
    setError(null);
    try {
      const parsed: unknown = JSON.parse(candidates);
      if (!Array.isArray(parsed) || parsed.length === 0 || parsed.length > 4 ||
          parsed.some((value) => value === null || typeof value !== "object" || Array.isArray(value))) {
        throw new Error("Indicá entre 1 y 4 objetos JSON de parámetros.");
      }
      const multiplier = Number(form.stress_multiplier);
      if (!Number.isFinite(multiplier) || multiplier < 1) {
        throw new Error("El multiplicador de costos debe ser al menos 1.");
      }
      const response = await fetch(`${apiUrl}/api/edge-evaluations/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          backtest: {
            strategy_id: strategyId, strategy_parameters: {}, symbol: "BTCUSDT",
            interval: form.interval, start: form.start ? new Date(form.start).toISOString() : null,
            end: form.end ? new Date(form.end).toISOString() : null,
            limit: Number(form.limit), initial_capital: form.initial_capital,
            allocation: form.allocation, commission_rate: form.commission_rate,
            spread_bps: form.spread_bps, slippage_bps: form.slippage_bps,
            split_mode: "full",
          },
          parameter_candidates: parsed,
          training_candles: Number(form.training_candles),
          testing_candles: Number(form.testing_candles),
          cost_scenarios: [{
            name: "stress", commission_rate: String(Number(form.commission_rate) * multiplier),
            spread_bps: String(Number(form.spread_bps) * multiplier),
            slippage_bps: String(Number(form.slippage_bps) * multiplier),
          }],
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail));
      }
      setExperiment(payload as Experiment);
      setState("ready");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Falló la evaluación");
      setState("error");
    }
  };

  const result = experiment?.result;
  const fundedResult = result?.portfolio_basis === "single_funded_continuous_oos_ledger" ? result : null;
  return <section id="edge-validation" className="mt-6 rounded-2xl border border-line bg-panel p-4 sm:p-6">
    <p className="text-xs font-medium tracking-widest text-cyan-300">EDGE VALIDATION LAB</p>
    <h2 className="mt-2 text-xl font-medium">Walk-forward de BTCUSDT</h2>
    <p className="mt-1 text-sm text-slate-400">Entrenamiento cronológico y pruebas fuera de muestra sin ventanas de prueba superpuestas. Sólo simulación histórica.</p>
    <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <label className="text-sm text-slate-400">Estrategia<select className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={strategyId} onChange={(event) => changeStrategy(event.target.value)}>{strategies.map((item) => <option key={item.strategy_id} value={item.strategy_id}>{item.name}</option>)}</select></label>
      <label className="text-sm text-slate-400">Intervalo<select className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" value={form.interval} onChange={(event) => setForm({ ...form, interval: event.target.value, end: (event.target.value === "1h" || event.target.value === "4h") && !form.end ? "2026-06-30T00:00" : form.end })}><option value="1m">1m</option><option value="5m">5m</option><option value="1h">1h</option><option value="4h">4h</option></select></label>
      {([
        ["start", "Inicio", "datetime-local"], ["end", "Fin", "datetime-local"],
        ["limit", "Máximo de velas", "number"], ["training_candles", "Velas entrenamiento", "number"],
        ["testing_candles", "Velas prueba", "number"], ["initial_capital", "Capital inicial simulado", "number"],
        ["allocation", "Asignación", "number"], ["commission_rate", "Comisión", "number"],
        ["spread_bps", "Spread (bps)", "number"], ["slippage_bps", "Slippage (bps)", "number"],
        ["stress_multiplier", "Multiplicador de costos", "number"],
      ] as const).map(([key, label, type]) => <label className="text-sm text-slate-400" key={key}>{label}<input className="mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-slate-100" type={type} step={type === "number" ? "any" : undefined} value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })} /></label>)}
    </div>
    <p className="mt-3 text-sm text-amber-300">Investigación histórica: las velas que cierran desde el 1 de julio de 2026 UTC están reservadas. En 1h/4h indicá una fecha de fin; en 1m/5m, si la omitís, se usarán sólo datos anteriores al corte.</p>
    <label className="mt-4 block text-sm text-slate-400">Candidatos de parámetros predefinidos (JSON; 1–4). La selección usa sólo entrenamiento.
      <textarea className="mt-2 min-h-28 w-full rounded-lg border border-line bg-ink px-3 py-2 font-mono text-sm text-slate-100" value={candidates} onChange={(event) => setCandidates(event.target.value)} />
    </label>
    <button className="mt-4 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 disabled:opacity-50" disabled={!strategyId || state === "running" || state === "loading"} onClick={run}>{state === "running" ? "Evaluando…" : "Evaluar edge"}</button>
    <span className="ml-3 text-sm text-slate-400">{state === "loading" ? "Cargando…" : state === "running" ? "Simulando…" : "Listo"}</span>
    {error ? <p role="alert" className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-200">{error}</p> : null}
    {experiment?.status === "error" ? <p role="alert" className="mt-4 text-sm text-rose-200">Experimento fallido: {experiment.error}</p> : null}
    {result && !fundedResult ? <p role="alert" className="mt-5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-100">Este experimento anterior reiniciaba la cartera entre ventanas. Sus métricas OOS agregadas no son confiables; ejecutá una evaluación nueva.</p> : null}
    {fundedResult ? <>
      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {([
          ["Retorno OOS neto", percent(fundedResult.aggregate.net_return)],
          ["Drawdown OOS", percent(fundedResult.aggregate.max_drawdown)],
          ["Buy & Hold OOS", percent(fundedResult.aggregate.buy_hold_return)],
          ["Trades cerrados", String(fundedResult.aggregate.closed_trade_count)],
          ["Expectancy neta / trade", amount(fundedResult.aggregate.net_expectancy_per_closed_trade)],
          ["Profit factor", fundedResult.aggregate.profit_factor ?? "Indefinido"],
          ["Win rate", percent(fundedResult.aggregate.win_rate)],
          ["Ventanas", String(fundedResult.aggregate.window_count)],
          ["Mediana por ventana", percent(fundedResult.aggregate.median_window_net_return)],
          ["Peor ventana", percent(fundedResult.aggregate.worst_window_net_return)],
          ["Ventanas positivas", percent(fundedResult.aggregate.positive_window_fraction)],
        ]).map(([label, value]) => <article className="rounded-xl border border-line bg-ink p-4" key={label}><p className="text-xs text-slate-500">{label}</p><p className="mt-2 text-lg font-medium">{value}</p></article>)}
      </div>
      <p className="mt-3 text-xs text-slate-400">Una cartera financiada continúa entre ventanas: conserva efectivo, posiciones y señales pendientes. La señal final se ejecuta sólo si existe una apertura OOS siguiente. La posición final se valora a mercado. El entrenamiento de cada ventana es una simulación independiente para elegir parámetros.</p>
      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        <article className="rounded-xl border border-line bg-ink p-4"><h3 className="font-medium">Sensibilidad a costos · carteras OOS continuas</h3>{Object.entries(fundedResult.cost_scenarios).map(([name, value]) => <p className="mt-2 text-sm" key={name}>{name}: {percent(value)}</p>)}</article>
        <article className="rounded-xl border border-line bg-ink p-4"><h3 className="font-medium">Regímenes previos a cada prueba</h3>{Object.entries(fundedResult.aggregate.regimes).map(([name, item]) => <p className="mt-2 text-sm" key={name}>{name}: {item.window_count} ventanas · producto de retornos {percent(item.compounded_net_return)}</p>)}</article>
        <article className="rounded-xl border border-line bg-ink p-4"><h3 className="font-medium">Tamaño de muestra por ventana</h3>{Object.entries(fundedResult.aggregate.trade_count_buckets).map(([name, item]) => <p className="mt-2 text-sm" key={name}>{name.replaceAll("_", " ")}: {item.window_count} ventanas · mediana {percent(item.median_net_return)}</p>)}</article>
      </div>
      <div className="mt-4 rounded-xl border border-line bg-ink p-4"><h3 className="font-medium">Sensibilidad de parámetros · candidato fijo en cartera continua</h3>{fundedResult.parameter_sensitivity.map((item, index) => <p className="mt-2 break-words text-sm" key={index}>{JSON.stringify(item.parameters)} · OOS {percent(item.compounded_oos_return)}</p>)}</div>
      <div className="mt-5 overflow-x-auto"><h3 className="mb-3 font-medium">Ventanas cronológicas</h3><p className="mb-3 text-xs text-slate-400">Entrenamiento: simulación independiente. Prueba: tramo de la cartera OOS continua.</p><table className="w-full min-w-[1050px] text-left text-sm"><thead className="border-b border-line text-slate-400"><tr><th>Prueba</th><th>Régimen previo</th><th>Parámetros</th><th>Entrenamiento</th><th>Capital inicial OOS</th><th>Capital final OOS</th><th>Retorno OOS</th><th>Drawdown OOS</th><th>Trades</th><th>Señal pendiente</th></tr></thead><tbody>{fundedResult.windows.map((window) => <tr className="border-b border-line/60" key={window.index}><td className="py-2">{new Date(window.testing_start).toLocaleString()} – {new Date(window.testing_end).toLocaleString()}</td><td>{window.prior_regime}</td><td className="break-all">{JSON.stringify(window.selected_parameters)}</td><td>{percent(window.training.net_return)}</td><td>{amount(window.starting_equity)}</td><td>{amount(window.testing.final_equity)}</td><td>{percent(window.testing.net_return)}</td><td>{percent(window.testing.max_drawdown)}</td><td>{window.testing.closed_trade_count}</td><td>{window.pending_action_at_end ?? "—"}</td></tr>)}</tbody></table></div>
      <div className="mt-5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-100"><h3 className="font-medium">Advertencias</h3>{fundedResult.warnings.length ? <ul className="mt-2 list-disc pl-5">{fundedResult.warnings.map((warning) => <li key={warning}>{warning.replaceAll("_", " ")}</li>)}</ul> : <p className="mt-2">Sin advertencias automáticas; revisá igual cada ventana y sus supuestos.</p>}</div>
      <p className="mt-3 break-all text-xs text-slate-500">Experimento {experiment?.experiment_id} · Dataset SHA-256 {experiment?.dataset_hash} · Código {experiment?.code_version} ({experiment?.code_provenance}) · Velas finales sin ventana completa: {fundedResult.unused_tail_candles}</p>
    </> : null}
  </section>;
}
