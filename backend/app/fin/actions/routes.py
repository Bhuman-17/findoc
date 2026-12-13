from fastapi import APIRouter, Depends
from app.services.auth_service import CurrentUser, get_current_user, has_permission
from app.fin.actions.service import FinActionRequest, execute, list_artifacts

router = APIRouter(prefix='/api/fin', tags=['Fin workspace actions'])

@router.get('/artifacts')
def artifacts(pinned: bool = False, conversation_id: str | None = None,
              user: CurrentUser = Depends(get_current_user)):
    return {'artifacts': list_artifacts(user.sub, read_all=has_permission(user, 'docs:read_all'), pinned=pinned, conversation_id=conversation_id)}

@router.post('/actions')
def actions(request: FinActionRequest, user: CurrentUser = Depends(get_current_user)):
    return execute(request, user.sub, read_all=has_permission(user, 'docs:read_all'))
