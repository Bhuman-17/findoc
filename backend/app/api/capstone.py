"""Authenticated educational policy/portfolio entry points; no supplied SQL/owner."""
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from app.services.auth_service import get_current_user,CurrentUser
from app.services.capstone_service import answer,status
from app.data.capstone import initialize_portfolios
from app.schemas.api import QueryResponse

router=APIRouter(prefix='/api/capstone',tags=['Policy and portfolio evidence'])


class Question(BaseModel):
    model_config=ConfigDict(extra='forbid')
    message:str=Field(min_length=1,max_length=2500)
    mode:Literal['AUTO','RAG','SQL','HYBRID']='AUTO'
    conversation_id:str|None=None


@router.get('/status')
def capstone_status(user:CurrentUser=Depends(get_current_user)):return status(user.sub)


@router.post('/initialize')
def initialize(user:CurrentUser=Depends(get_current_user)):
    return initialize_portfolios(user.sub)


@router.post('/query',response_model=QueryResponse)
def query(request:Question,user:CurrentUser=Depends(get_current_user)):
    try:return answer(request.message,user.sub,mode=request.mode,conversation_id=request.conversation_id)
    except ValueError as exc:raise HTTPException(422,str(exc)) from None
