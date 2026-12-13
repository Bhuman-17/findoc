"""Stable client errors retain `detail`; diagnostic internals never leave the API."""
import logging
import uuid
from typing import Any
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

logger=logging.getLogger(__name__)


class ErrorInfo(BaseModel):
    code:str
    request_id:str


class ErrorResponse(BaseModel):
    detail:str|list[dict[str,Any]]|dict[str,Any]
    error:ErrorInfo


ERROR_RESPONSES={401:{'model':ErrorResponse,'description':'Missing, expired or invalid Auth0 API access token'},
                 403:{'model':ErrorResponse,'description':'Authenticated identity is not permitted to perform this operation'},
                 422:{'model':ErrorResponse,'description':'Invalid request; original body and private inputs omitted'},
                 500:{'model':ErrorResponse,'description':'Unexpected application error; use request ID for support'}}


def _response(request,status,detail,headers=None):
    request_id=getattr(request.state,'request_id',None) or uuid.uuid4().hex
    code={400:'invalid_request',401:'authentication_required',403:'permission_denied',404:'not_found',
          413:'payload_too_large',422:'validation_error',429:'rate_limited',503:'service_unavailable'}.get(status,'application_error')
    return JSONResponse(status_code=status,content={'detail':detail,'error':{'code':code,'request_id':request_id}},
        headers={**(headers or {}),'X-Request-ID':request_id,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


async def unexpected_error(request:Request,exc:Exception):
    logger.error('Application request failed: %s',type(exc).__name__,extra={'request_id':getattr(request.state,'request_id',None)})
    return _response(request,500,'The request could not be completed. Please retry or provide the request ID for support.')


def install_error_handlers(app):
    @app.exception_handler(HTTPException)
    async def http_error(request:Request,exc:HTTPException):
        # Internal errors are generic even if an older route included its exception.
        detail=exc.detail if exc.status_code<500 else 'The requested service is unavailable. Please retry or provide the request ID for support.'
        return _response(request,exc.status_code,detail,exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request:Request,exc:RequestValidationError):
        errors=[{k:e[k] for k in ('loc','msg','type') if k in e} for e in exc.errors()]
        return _response(request,422,errors)

    app.add_exception_handler(Exception,unexpected_error)
