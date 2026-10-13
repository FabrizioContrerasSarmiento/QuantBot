"""Synchronous, bounded historical experiments; no trading worker or exchange orders."""

from datetime import UTC, datetime
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import and_, func, or_, select

from app.backtesting.api import _candle_data, _utc
from app.backtesting.repository import code_identity
from app.db.models import EdgeExperiment
from app.edge.budget import check_research_budget
from app.edge.runner import EdgeRunner, canonical_hash
from app.edge.schemas import EdgeConfig
from app.edge.worker import run_with_timeout
from app.market_data.repository import CandleRepository
from app.research_policy import (
    HOLDOUT_START,
    LAST_DEVELOPMENT_CLOSE,
    check_research_candles,
    check_research_snapshot,
)

router = APIRouter(prefix="/api/edge-evaluations", tags=["edge-evaluations"])
slot = BoundedSemaphore(value=1)
runner = EdgeRunner()
candles_repository = CandleRepository()


def _payload(row: EdgeExperiment, *, include_result: bool = True) -> dict[str, object]:
    return {
        "experiment_id": row.id,
        "status": row.status,
        "strategy_id": row.strategy_id,
        "config": row.config,
        "config_hash": row.config_hash,
        "dataset_hash": row.dataset_hash,
        "evaluated_dataset_hash": row.evaluated_dataset_hash,
        "oos_start": _utc(row.oos_start).isoformat() if row.oos_start else None,
        "oos_end": _utc(row.oos_end).isoformat() if row.oos_end else None,
        "snapshot_available": (
            row.snapshot_available
            if hasattr(row, "snapshot_available")
            else row.candle_snapshot is not None
        ),
        "code_version": row.code_version,
        "code_provenance": row.code_provenance,
        "result": row.result if include_result else None,
        "error": row.error,
        "created_at": _utc(row.created_at).isoformat(),
        "completed_at": _utc(row.completed_at).isoformat() if row.completed_at else None,
    }


def _require_development_result(row: EdgeExperiment) -> None:
    """Archived holdout results remain stored, but cannot be queried as research."""
    try:
        check_research_snapshot(row.candle_snapshot)
    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    if (
        row.result is not None
        and row.candle_snapshot is None
        and (row.oos_end is None or _utc(row.oos_end) >= HOLDOUT_START)
    ):
        raise HTTPException(status_code=403, detail="research period cannot be verified")


@router.get("")
def list_experiments(
    request: Request, limit: int = Query(default=10, ge=1, le=50)
) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        rows = session.execute(
            select(
                EdgeExperiment.id,
                EdgeExperiment.status,
                EdgeExperiment.strategy_id,
                EdgeExperiment.config,
                EdgeExperiment.config_hash,
                EdgeExperiment.dataset_hash,
                EdgeExperiment.evaluated_dataset_hash,
                EdgeExperiment.oos_start,
                EdgeExperiment.oos_end,
                EdgeExperiment.candle_snapshot.is_not(None).label("snapshot_available"),
                EdgeExperiment.code_version,
                EdgeExperiment.code_provenance,
                EdgeExperiment.error,
                EdgeExperiment.created_at,
                EdgeExperiment.completed_at,
            )
            .where(
                (EdgeExperiment.oos_end < HOLDOUT_START)
                | (EdgeExperiment.oos_end.is_(None) & EdgeExperiment.result.is_(None))
            )
            .order_by(EdgeExperiment.created_at.desc(), EdgeExperiment.id.desc())
            .limit(limit)
        ).all()
        return {"experiments": [_payload(row, include_result=False) for row in rows]}


@router.get("/{experiment_id}")
def get_experiment(experiment_id: str, request: Request) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        row = session.get(EdgeExperiment, experiment_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        _require_development_result(row)
        return _payload(row)


@router.get("/{experiment_id}/candles")
def get_snapshot(experiment_id: str, request: Request) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        row = session.get(EdgeExperiment, experiment_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
        _require_development_result(row)
        return {
            "experiment_id": row.id,
            "dataset_hash": row.dataset_hash,
            "candles": row.candle_snapshot,
        }


@router.post("/run")
def run_experiment(config: EdgeConfig, request: Request) -> dict[str, object]:
    if not slot.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another edge experiment is running")
    experiment_id = str(uuid4())
    created = False
    try:
        resolved = config.model_dump(mode="json")
        version, provenance = code_identity()
        with request.app.state.session_factory() as session:
            row = EdgeExperiment(
                id=experiment_id,
                status="running",
                strategy_id=config.backtest.strategy_id,
                config=resolved,
                config_hash=canonical_hash(resolved),
                code_version=version,
                code_provenance=provenance,
            )
            session.add(row)
            session.commit()
            created = True
            candles_repository.lock_market(
                session,
                request.app.state.settings.market_exchange,
                config.backtest.symbol,
                config.backtest.interval,
            )
            rows = candles_repository.list_candles(
                session,
                exchange=request.app.state.settings.market_exchange,
                symbol=config.backtest.symbol,
                interval=config.backtest.interval,
                limit=config.backtest.limit,
                start=_utc(config.backtest.start) if config.backtest.start else None,
                end=min(_utc(config.backtest.end), LAST_DEVELOPMENT_CLOSE)
                if config.backtest.end
                else LAST_DEVELOPMENT_CLOSE,
                closed_only=True,
            )
            candles = [_candle_data(item) for item in rows]
            check_research_candles(candles)
            check_research_budget(config, len(candles))
            # Snapshot and hash are committed while the market correction lock is held.
            row.candle_snapshot = [item.model_dump(mode="json") for item in candles]
            row.dataset_hash = runner.engine._dataset_hash(candles) if candles else None
            session.commit()
            result = run_with_timeout(config, candles)
            row.exchange = candles[0].exchange
            row.symbol = config.backtest.symbol.upper()
            row.interval = config.backtest.interval
            row.evaluated_dataset_hash = result["evaluated_dataset_hash"]
            row.oos_start = datetime.fromisoformat(result["windows"][0]["testing_start"])
            row.oos_end = datetime.fromisoformat(result["windows"][-1]["testing_end"])
            # Serialize publication across API workers on this market so two
            # simultaneous completed evaluations cannot both miss the other.
            candles_repository.lock_market(session, row.exchange, row.symbol, row.interval)
            previous = (
                session.scalar(
                    select(func.count())
                    .select_from(EdgeExperiment)
                    .where(
                        EdgeExperiment.id != row.id,
                        EdgeExperiment.exchange == row.exchange,
                        EdgeExperiment.symbol == row.symbol,
                        EdgeExperiment.interval == row.interval,
                        or_(
                            and_(
                                EdgeExperiment.oos_start <= row.oos_end,
                                EdgeExperiment.oos_end >= row.oos_start,
                            ),
                            EdgeExperiment.evaluated_dataset_hash == row.evaluated_dataset_hash,
                            and_(
                                EdgeExperiment.strategy_id == row.strategy_id,
                                EdgeExperiment.dataset_hash == row.dataset_hash,
                            ),
                        ),
                    )
                )
                or 0
            )
            result["previous_attempts"] = previous
            if previous:
                result["warnings"].append("repeated_experiment_on_overlapping_oos_selection_bias")
            same_snapshot_attempts = (
                session.scalar(
                    select(func.count())
                    .select_from(EdgeExperiment)
                    .where(
                        EdgeExperiment.id != row.id,
                        EdgeExperiment.strategy_id == row.strategy_id,
                        EdgeExperiment.dataset_hash == row.dataset_hash,
                    )
                )
                or 0
            )
            if same_snapshot_attempts:
                result["warnings"].append("repeated_experiment_on_same_dataset_selection_bias")
            if provenance != "verified_checkout":
                result["warnings"].append("code_version_not_verified_clean_checkout")
            row.result = result
            row.status = "completed"
            row.completed_at = datetime.now(tz=UTC)
            session.commit()
            return _payload(row)
    except HTTPException:
        raise
    except (ValueError, ArithmeticError, TimeoutError) as error:
        if created:
            with request.app.state.session_factory() as session:
                row = session.get(EdgeExperiment, experiment_id)
                if row is not None:
                    row.status = "error"
                    row.error = str(error)[:1000]
                    row.completed_at = datetime.now(tz=UTC)
                    session.commit()
        status_code = 504 if isinstance(error, TimeoutError) else 422
        raise HTTPException(status_code=status_code, detail=str(error)) from error
    except Exception as error:
        if created:
            with request.app.state.session_factory() as session:
                row = session.get(EdgeExperiment, experiment_id)
                if row is not None:
                    row.status = "error"
                    row.error = str(error)[:1000]
                    row.completed_at = datetime.now(tz=UTC)
                    session.commit()
        raise
    finally:
        slot.release()
