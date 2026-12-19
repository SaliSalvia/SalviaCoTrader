"""Live 3-horizon Hot Picks SSE streaming endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/hot-picks", tags=["hot-picks"])


@router.get("/stream")
async def stream_hot_picks(
    request: Request,
    force: bool = Query(default=False),
) -> StreamingResponse:
    engine = request.app.state.hot_picks_engine

    async def event_generator():
        async for chunk in engine.stream_hot_picks(force=force):
            if await request.is_disconnected():
                break
            yield chunk

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
