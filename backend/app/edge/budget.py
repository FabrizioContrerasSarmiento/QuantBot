"""Conservative resource admission for synchronous exploratory evaluations."""

from app.edge.schemas import EdgeConfig

MAX_RESEARCH_WORK_UNITS = 12_000_000
RESEARCH_TIMEOUT_SECONDS = 90.0


def estimated_work(config: EdgeConfig, candle_count: int) -> int:
    """Count candidate training and every OOS evaluation at a strategy cost factor.

    Donchian scans its preceding ``lookback_period`` bars at each step. The
    current RSI and moving-average strategies compute indicators linearly.
    """
    windows = max(0, (candle_count - config.training_candles) // config.testing_candles)
    factors = [
        int(candidate["lookback_period"])
        if config.backtest.strategy_id == "donchian_breakout"
        else 1
        for candidate in config.parameter_candidates
    ]
    training = windows * config.training_candles * sum(factors)
    # Base portfolio, stressed portfolios and each fixed-candidate diagnostic.
    oos_runs = 1 + len(config.cost_scenarios) + len(config.parameter_candidates)
    oos = windows * (config.training_candles + config.testing_candles) * oos_runs * max(factors)
    return training + oos


def check_research_budget(config: EdgeConfig, candle_count: int) -> int:
    units = estimated_work(config, candle_count)
    if units > MAX_RESEARCH_WORK_UNITS:
        raise ValueError(
            f"research work budget exceeded: {units} > {MAX_RESEARCH_WORK_UNITS} units"
        )
    return units
