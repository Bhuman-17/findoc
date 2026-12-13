"""Read-only operator metadata; never a way to read private document content."""
from fastapi import APIRouter,Depends
from app.services.auth_service import CurrentUser,require_role
from app.services.prompt_contracts import catalog

router=APIRouter(prefix='/api/ops',tags=['Operations'])


@router.get('/prompt-catalog')
def prompt_catalog(user:CurrentUser=Depends(require_role('Admin'))):
    """Version/owner/hash inventory. Raw prompts and private inputs are omitted."""
    return catalog()
