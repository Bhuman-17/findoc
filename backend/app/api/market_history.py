"""Price history for answer charts: daily closes of one verified Indian listing (signed-in users only)."""
from fastapi import APIRouter, Depends, Query

from app.services.auth_service import CurrentUser, get_current_user

router = APIRouter(prefix='/api/market', tags=['Market data'])


@router.get('/history')
def history(symbol: str = Query(..., min_length=1, max_length=24, pattern=r'^[A-Za-z0-9&._^=-]+$'),
            days: int = Query(366, ge=7, le=1830), user: CurrentUser = Depends(get_current_user)):
    from app.data import instruments
    if instruments.is_instrument(symbol):          # indices (points), commodities, USD-INR
        return instruments.history(symbol, days)
    from app.data.public_history import daily_closes
    return daily_closes(symbol, min(days, 740))


@router.get('/overview')
def market_overview(user: CurrentUser = Depends(get_current_user)):
    """Indices (with intraday), sectors and catalog top movers for Markets & news and chat (signed-in only)."""
    from app.data.market_overview import overview
    return overview()
