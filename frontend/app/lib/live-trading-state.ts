export type LiveTradingState = "DESACTIVADO" | "ACTIVADO" | "DESCONOCIDO";

export function resolveLiveTradingState(
  health: { live_trading_enabled?: unknown } | null,
  error: string | null,
): LiveTradingState {
  if (error !== null || typeof health?.live_trading_enabled !== "boolean") {
    return "DESCONOCIDO";
  }
  return health.live_trading_enabled ? "ACTIVADO" : "DESACTIVADO";
}
