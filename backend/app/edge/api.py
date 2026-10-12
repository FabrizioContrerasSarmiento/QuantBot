"""Synchronous, bounded historical experiments; no trading worker or exchange orders."""

from datetime import UTC, datetime
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import func, select

from app.backtesting.api import _candle_data, _utc
from app.backtesting.repository import code_identity
from app.db.models import EdgeExperiment
from app.edge.runner import EdgeRunner, canonical_hash
from app.edge.schemas import EdgeConfig
from app.market_data.repository import CandleRepository
from app.strategies.registry import registry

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
        try:
            strategies = [
                registry.create(config.backtest.strategy_id, item)
                for item in config.parameter_candidates
            ]
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Unknown strategy") from error
        except ValidationError as error:
            raise HTTPException(
                status_code=422, detail=error.errors(include_context=False)
            ) from error
        resolved = config.model_dump(mode="json")
        resolved["parameter_candidates"] = [item.config_values for item in strategies]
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
            previous = (
                session.scalar(
                    select(func.count())
                    .select_from(EdgeExperiment)
                    .where(
                        EdgeExperiment.strategy_id == config.backtest.strategy_id,
                        EdgeExperiment.dataset_hash == row.dataset_hash,
                        EdgeExperiment.id != row.id,
                    )
                )
                or 0
            )
            session.commit()
            result = runner.run(config, candles, previous_attempts=previous)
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
