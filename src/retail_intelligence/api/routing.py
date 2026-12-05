"""Share request dependencies and response formatting across API routes."""

from typing import Annotated

import pandas as pd
from fastapi import Depends, HTTPException, Request

from retail_intelligence.api import schemas as s
from retail_intelligence.api.artifacts import ArtifactStore, ArtifactUnavailable, Domain


def _store(request: Request) -> ArtifactStore:
    return request.app.state.artifacts


Store = Annotated[ArtifactStore, Depends(_store)]


def records(frame: pd.DataFrame) -> list[dict]:
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def one_record(frame: pd.DataFrame, artifact: str) -> dict | None:
    if len(frame) > 1:
        raise ArtifactUnavailable(f"{artifact} has multiple records for a unique key.")
    return records(frame)[0] if not frame.empty else None


def source_metadata(store: ArtifactStore, domain: Domain | None) -> dict:
    return {
        "snapshot_id": store.require_snapshot().name,
        "run_id": store.require_run(domain).run_id if domain is not None else None,
    }


def page(frame: pd.DataFrame, params: s.PageQuery) -> dict:
    return {
        "total": len(frame),
        "limit": params.limit,
        "offset": params.offset,
        "items": records(frame.iloc[params.offset : params.offset + params.limit]),
    }


def not_found(message: str) -> HTTPException:
    return HTTPException(404, {"code": "not_found", "message": message})
