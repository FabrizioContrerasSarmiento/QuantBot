"""Synchronous, bounded historical experiments; no trading worker or exchange orders."""

from datetime import UTC, datetime
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import and_, func, or_, select

from app.backtesting.api import _candle_data, _utc
from app.backtesting.repository import code_identity
from app.db.models import EdgeExperiment
from app.edge.runner import EdgeRunner, canonical_hash
from app.edge.schemas import EdgeConfig
from app.market_data.repository import CandleRepository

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
        "snapshot_available": row.candle_snapshot is not None,
        "code_version": row.code_version,
        "code_provenance": row.code_provenance,
        "result": row.result if include_result else None,
        "error": row.error,
        "created_at": _utc(row.created_at).isoformat(),
        "completed_at": _utc(row.completed_at).isoformat() if row.completed_at else None,
    }


@router.get("")
def list_experiments(
    request: Request, limit: int = Query(default=10, ge=1, le=50)
) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        rows = session.scalars(
            select(EdgeExperiment)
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
        return _payload(row)


@router.get("/{experiment_id}/candles")
def get_snapshot(experiment_id: str, request: Request) -> dict[str, object]:
    with request.app.state.session_factory() as session:
        row = session.get(EdgeExperiment, experiment_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Experiment not found")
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
                end=_utc(config.backtest.end) if config.backtest.end else None,
                closed_only=True,
            )
            candles = [_candle_data(item) for item in rows]
            # Snapshot and hash are committed while the market correction lock is held.
            row.candle_snapshot = [item.model_dump(mode="json") for item in candles]
            row.dataset_hash = runner.engine._dataset_hash(candles) if candles else None
            session.commit()
            result = runner.run(config, candles)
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
    except (ValueError, ArithmeticError) as error:
        if created:
            with request.app.state.session_factory() as session:
                row = session.get(EdgeExperiment, experiment_id)
                if row is not None:
                    row.status = "error"
                    row.error = str(error)[:1000]
                    row.completed_at = datetime.now(tz=UTC)
                    session.commit()
        raise HTTPException(status_code=422, detail=str(error)) from error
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
