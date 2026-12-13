from fastapi import APIRouter, Depends, HTTPException
from app.services.auth_service import CurrentUser,get_current_user
from app.services import user_memory

router=APIRouter(prefix='/api/me/memory',tags=['Private memory'])


@router.get('')
def memory(user:CurrentUser=Depends(get_current_user)):
    return user_memory.list_memory(user.sub)


@router.delete('')
def clear(user:CurrentUser=Depends(get_current_user)):
    return user_memory.delete_memory(user.sub)


@router.delete('/{memory_id}')
def remove(memory_id:int,user:CurrentUser=Depends(get_current_user)):
    result=user_memory.delete_memory(user.sub,memory_id)
    if result['available'] and not result['deleted']:raise HTTPException(404,'Memory unavailable')
    return result
