from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException, BadRequest, Unauthorized, Forbidden, NotFound
from typing import Optional, Dict, Any, Callable
from datetime import datetime
import traceback
import logging
import uuid

from app.utils.response import (
    ApiResponseBuilder, 
    ApiResponse,
    ResponseCode,
    ResponseMessage
)

logger = logging.getLogger(__name__)


class BaseAPIException(Exception):
    status_code: int = 500
    error_code: int = ResponseCode.INTERNAL_ERROR.value
    message: str = ResponseMessage.INTERNAL_ERROR
    
    def __init__(
        self,
        message: Optional[str] = None,
        error_code: Optional[int] = None,
        status_code: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message or self.message)
        self.message = message or self.message
        self.error_code = error_code or self.error_code
        self.status_code = status_code or self.status_code
        self.details = details or {}
        self.timestamp = datetime.utcnow().isoformat() + 'Z'
        self.request_id = str(uuid.uuid4())
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'code': self.error_code,
            'message': self.message,
            'timestamp': self.timestamp,
            'request_id': self.request_id,
            'details': self.details
        }
    
    def to_response(self) -> ApiResponse:
        return ApiResponse(
            code=self.error_code,
            message=self.message,
            data={'details': self.details} if self.details else None,
            request_id=self.request_id
        )


class BadRequestException(BaseAPIException):
    status_code = 400
    error_code = ResponseCode.BAD_REQUEST.value
    message = ResponseMessage.BAD_REQUEST


class UnauthorizedException(BaseAPIException):
    status_code = 401
    error_code = ResponseCode.UNAUTHORIZED.value
    message = ResponseMessage.UNAUTHORIZED


class ForbiddenException(BaseAPIException):
    status_code = 403
    error_code = ResponseCode.FORBIDDEN.value
    message = ResponseMessage.FORBIDDEN


class NotFoundException(BaseAPIException):
    status_code = 404
    error_code = ResponseCode.NOT_FOUND.value
    message = ResponseMessage.NOT_FOUND


class ConflictException(BaseAPIException):
    status_code = 409
    error_code = ResponseCode.CONFLICT.value
    message = ResponseMessage.CONFLICT


class UnprocessableEntityException(BaseAPIException):
    status_code = 422
    error_code = ResponseCode.UNPROCESSABLE_ENTITY.value
    message = ResponseMessage.UNPROCESSABLE_ENTITY


class TooManyRequestsException(BaseAPIException):
    status_code = 429
    error_code = ResponseCode.TOO_MANY_REQUESTS.value
    message = ResponseMessage.TOO_MANY_REQUESTS


class InternalErrorException(BaseAPIException):
    status_code = 500
    error_code = ResponseCode.INTERNAL_ERROR.value
    message = ResponseMessage.INTERNAL_ERROR


class DatabaseException(BaseAPIException):
    status_code = 500
    error_code = ResponseCode.INTERNAL_ERROR.value
    message = ResponseMessage.DATABASE_ERROR


class ValidationException(BaseAPIException):
    status_code = 422
    error_code = ResponseCode.UNPROCESSABLE_ENTITY.value
    message = ResponseMessage.VALIDATION_ERROR
    
    def __init__(
        self,
        message: Optional[str] = None,
        errors: Optional[Dict[str, Any]] = None,
        **kwargs
    ):
        super().__init__(
            message=message,
            details={'errors': errors} if errors else None,
            **kwargs
        )


def register_error_handlers(app: Flask) -> None:
    
    @app.errorhandler(BaseAPIException)
    def handle_api_exception(error: BaseAPIException):
        logger.warning(
            f"API Exception [{error.error_code}]: {error.message} | "
            f"Request: {request.method} {request.path} | "
            f"Request ID: {error.request_id}"
        )
        
        response = error.to_response().to_json()
        response.status_code = error.status_code
        return response
    
    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        request_id = str(uuid.uuid4())
        
        mapping: Dict[int, Callable] = {
            400: ApiResponseBuilder.bad_request,
            401: ApiResponseBuilder.unauthorized,
            403: ApiResponseBuilder.forbidden,
            404: ApiResponseBuilder.not_found,
            409: ApiResponseBuilder.conflict,
            422: ApiResponseBuilder.unprocessable_entity,
            429: ApiResponseBuilder.error,
        }
        
        builder = mapping.get(error.code, ApiResponseBuilder.internal_error)
        
        if error.code == 429:
            response = builder(
                ResponseCode.TOO_MANY_REQUESTS.value,
                ResponseMessage.TOO_MANY_REQUESTS,
                request_id=request_id
            ).to_json()
        else:
            response = builder(
                message=error.description or ResponseMessage.SUCCESS,
                request_id=request_id
            ).to_json()
        
        response.status_code = error.code
        
        logger.warning(
            f"HTTP Exception [{error.code}]: {error.description} | "
            f"Request: {request.method} {request.path} | "
            f"Request ID: {request_id}"
        )
        
        return response
    
    @app.errorhandler(Exception)
    def handle_uncaught_exception(error: Exception):
        request_id = str(uuid.uuid4()[:8])
        
        logger.critical(
            f"Uncaught Exception: {str(error)} | "
            f"Request: {request.method} {request.path} | "
            f"Request ID: {request_id}",
            exc_info=True
        )
        
        if app.config.get('DEBUG', False):
            details = {
                'exception_type': type(error).__name__,
                'exception_message': str(error),
                'traceback': traceback.format_exc()
            }
        else:
            details = {
                'request_id': request_id,
                'hint': '请联系管理员，提供此请求ID以便排查问题'
            }
        
        response = ApiResponseBuilder.internal_error(
            message=ResponseMessage.INTERNAL_ERROR,
            details=details,
            request_id=request_id
        ).to_json()
        response.status_code = 500
        
        return response
    
    @app.errorhandler(400)
    def bad_request(error):
        return handle_http_exception(error)
    
    @app.errorhandler(401)
    def unauthorized(error):
        return handle_http_exception(error)
    
    @app.errorhandler(403)
    def forbidden(error):
        return handle_http_exception(error)
    
    @app.errorhandler(404)
    def not_found(error):
        return handle_http_exception(error)
    
    @app.errorhandler(405)
    def method_not_allowed(error):
        request_id = str(uuid.uuid4()[:8])
        response = ApiResponseBuilder.error(
            code=405,
            message=f"方法不允许: {request.method}",
            request_id=request_id
        ).to_json()
        response.status_code = 405
        return response
    
    @app.errorhandler(500)
    def internal_server_error(error):
        return handle_uncaught_exception(error)


def handle_jwt_errors(jwt):
    from flask_jwt_extended.exceptions import (
        JWTDecodeError,
        NoAuthorizationError,
        InvalidHeaderError,
        RevokedTokenError,
        FreshTokenRequired,
        CSRFError
    )
    from jwt import ExpiredSignatureError, InvalidSignatureError, DecodeError
    
    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        request_id = str(uuid.uuid4()[:8])
        response = ApiResponseBuilder.unauthorized(
            message="令牌已过期，请重新登录",
            request_id=request_id
        ).to_json()
        response.status_code = 401
        return response
    
    @jwt.invalid_token_loader
    def invalid_token_callback(error_string):
        request_id = str(uuid.uuid4()[:8])
        response = ApiResponseBuilder.unauthorized(
            message=f"令牌无效: {error_string}",
            request_id=request_id
        ).to_json()
        response.status_code = 401
        return response
    
    @jwt.unauthorized_loader
    def unauthorized_callback(error_string):
        request_id = str(uuid.uuid4()[:8])
        response = ApiResponseBuilder.unauthorized(
            message=f"未授权: {error_string}",
            request_id=request_id
        ).to_json()
        response.status_code = 401
        return response
    
    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        request_id = str(uuid.uuid4()[:8])
        response = ApiResponseBuilder.unauthorized(
            message="令牌已被撤销",
            request_id=request_id
        ).to_json()
        response.status_code = 401
        return response
