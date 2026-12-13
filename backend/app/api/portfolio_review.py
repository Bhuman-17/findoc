"""Portfolio Review API: the caller's own portfolios only (owner taken from the token, never the request)."""
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.services import portfolio_review as svc
from app.services.auth_service import CurrentUser, get_current_user

router = APIRouter(prefix='/api/portfolio-review', tags=['Portfolio review'])


@router.get('')
def portfolios(user: CurrentUser = Depends(get_current_user)):
    return {'portfolios': svc.list_portfolios(user.sub)}


@router.post('/samples')
def load_samples(user: CurrentUser = Depends(get_current_user)):
    from app.data.capstone import initialize_portfolios
    try:
        initialize_portfolios(user.sub)
    except ValueError as exc:
        raise HTTPException(403, str(exc)) from None
    return {'portfolios': svc.list_portfolios(user.sub)}


@router.get('/{portfolio_id}')
def review(portfolio_id: int, user: CurrentUser = Depends(get_current_user)):
    result = svc.review(user.sub, portfolio_id)
    if result is None:
        raise HTTPException(404, 'Portfolio not found')
    return result


@router.post('/upload', status_code=201)
async def upload(file: UploadFile = File(...), name: str = Form('My portfolio', max_length=150),
                 risk_category: Literal['Low', 'Medium', 'High'] = Form('Medium'),
                 user: CurrentUser = Depends(get_current_user)):
    raw = await file.read(svc.MAX_BYTES + 1)
    try:
        parsed = svc.parse_holdings(file.filename or '', raw)
    except svc.PortfolioFileError as exc:
        raise HTTPException(422, str(exc)) from None
    try:
        pid = svc.save_portfolio(user.sub, name=name.strip() or 'My portfolio', risk_category=risk_category, holdings=parsed['holdings'])
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    result = svc.review(user.sub, pid)
    return {**result, 'notes': parsed['notes']}
