from dataclasses import dataclass, asdict
from typing import Any, Optional, Dict, List, Union
from datetime import datetime, date
from enum import Enum
from flask import jsonify, Response


class ResponseCode(Enum):
    SUCCESS = 0
    CREATED = 1
    ACCEPTED = 2
    
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    CONFLICT = 409
    UNPROCESSABLE_ENTITY = 422
    TOO_MANY_REQUESTS = 429
    
    INTERNAL_ERROR = 500
    SERVICE_UNAVAILABLE = 503
    GATEWAY_TIMEOUT = 504


class ResponseMessage:
    SUCCESS = "操作成功"
    CREATED = "创建成功"
    UPDATED = "更新成功"
    DELETED = "删除成功"
    ACCEPTED = "请求已接受"
    
    BAD_REQUEST = "请求参数错误"
    UNAUTHORIZED = "未授权访问"
    FORBIDDEN = "权限不足"
    NOT_FOUND = "资源不存在"
    CONFLICT = "资源冲突"
    UNPROCESSABLE_ENTITY = "请求无法处理"
    TOO_MANY_REQUESTS = "请求过于频繁"
    
    INTERNAL_ERROR = "服务器内部错误"
    SERVICE_UNAVAILABLE = "服务暂时不可用"
    GATEWAY_TIMEOUT = "网关超时"
    DATABASE_ERROR = "数据库操作失败"
    VALIDATION_ERROR = "数据验证失败"


@dataclass
class ApiResponse:
    code: int
    message: str
    data: Optional[Any] = None
    timestamp: str = None
    request_id: Optional[str] = None
    pagination: Optional[Dict[str, Any]] = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow().isoformat() + 'Z'
    
    def to_dict(self) -> Dict[str, Any]:
        result = {
            'code': self.code,
            'message': self.message,
            'timestamp': self.timestamp,
        }
        
        if self.data is not None:
            result['data'] = self._serialize_data(self.data)
        
        if self.request_id is not None:
            result['request_id'] = self.request_id
        
        if self.pagination is not None:
            result['pagination'] = self.pagination
        
        return result
    
    def _serialize_data(self, data: Any) -> Any:
        if data is None:
            return None
        
        if isinstance(data, (str, int, float, bool)):
            return data
        
        if isinstance(data, (datetime, date)):
            return data.isoformat()
        
        if isinstance(data, list):
            return [self._serialize_data(item) for item in data]
        
        if isinstance(data, dict):
            return {k: self._serialize_data(v) for k, v in data.items()}
        
        if hasattr(data, '__dict__'):
            return self._serialize_data(data.__dict__)
        
        return str(data)
    
    def to_json(self) -> Response:
        return jsonify(self.to_dict())


class ApiResponseBuilder:
    @staticmethod
    def success(
        data: Any = None,
        message: str = ResponseMessage.SUCCESS,
        request_id: str = None,
        pagination: Dict[str, Any] = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.SUCCESS.value,
            message=message,
            data=data,
            request_id=request_id,
            pagination=pagination
        )
    
    @staticmethod
    def created(
        data: Any = None,
        message: str = ResponseMessage.CREATED,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.CREATED.value,
            message=message,
            data=data,
            request_id=request_id
        )
    
    @staticmethod
    def paginated(
        items: List[Any],
        total: int,
        page: int,
        per_page: int,
        pages: int,
        message: str = ResponseMessage.SUCCESS,
        request_id: str = None
    ) -> ApiResponse:
        pagination = {
            'total': total,
            'page': page,
            'per_page': per_page,
            'pages': pages,
            'has_next': page < pages,
            'has_prev': page > 1
        }
        return ApiResponse(
            code=ResponseCode.SUCCESS.value,
            message=message,
            data=items,
            request_id=request_id,
            pagination=pagination
        )
    
    @staticmethod
    def error(
        code: int,
        message: str,
        data: Any = None,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=code,
            message=message,
            data=data,
            request_id=request_id
        )
    
    @staticmethod
    def bad_request(
        message: str = ResponseMessage.BAD_REQUEST,
        errors: Any = None,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.BAD_REQUEST.value,
            message=message,
            data={'errors': errors} if errors else None,
            request_id=request_id
        )
    
    @staticmethod
    def unauthorized(
        message: str = ResponseMessage.UNAUTHORIZED,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.UNAUTHORIZED.value,
            message=message,
            request_id=request_id
        )
    
    @staticmethod
    def forbidden(
        message: str = ResponseMessage.FORBIDDEN,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.FORBIDDEN.value,
            message=message,
            request_id=request_id
        )
    
    @staticmethod
    def not_found(
        message: str = ResponseMessage.NOT_FOUND,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.NOT_FOUND.value,
            message=message,
            request_id=request_id
        )
    
    @staticmethod
    def conflict(
        message: str = ResponseMessage.CONFLICT,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.CONFLICT.value,
            message=message,
            request_id=request_id
        )
    
    @staticmethod
    def unprocessable_entity(
        message: str = ResponseMessage.UNPROCESSABLE_ENTITY,
        errors: Any = None,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.UNPROCESSABLE_ENTITY.value,
            message=message,
            data={'errors': errors} if errors else None,
            request_id=request_id
        )
    
    @staticmethod
    def internal_error(
        message: str = ResponseMessage.INTERNAL_ERROR,
        details: Any = None,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.INTERNAL_ERROR.value,
            message=message,
            data={'details': str(details)} if details else None,
            request_id=request_id
        )
    
    @staticmethod
    def validation_error(
        message: str = ResponseMessage.VALIDATION_ERROR,
        errors: Any = None,
        request_id: str = None
    ) -> ApiResponse:
        return ApiResponse(
            code=ResponseCode.UNPROCESSABLE_ENTITY.value,
            message=message,
            data={'errors': errors} if errors else None,
            request_id=request_id
        )
