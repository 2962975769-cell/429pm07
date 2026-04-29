from contextlib import contextmanager
from typing import Any, Optional, Callable, TypeVar, Tuple
from functools import wraps
import logging
from flask_sqlalchemy import SQLAlchemy


logger = logging.getLogger(__name__)

T = TypeVar('T')


class DatabaseContext:
    def __init__(self, db: SQLAlchemy):
        self.db = db
    
    @contextmanager
    def transaction(self):
        try:
            yield self.db.session
            self.db.session.commit()
            logger.debug("Database transaction committed successfully")
        except Exception as e:
            self.db.session.rollback()
            logger.error(f"Database transaction rolled back due to error: {str(e)}")
            raise
    
    @contextmanager
    def auto_rollback(self):
        try:
            yield
        except Exception as e:
            self.db.session.rollback()
            logger.error(f"Operation failed, session rolled back: {str(e)}")
            raise
    
    def safe_commit(self) -> Tuple[bool, Optional[Exception]]:
        try:
            self.db.session.commit()
            return True, None
        except Exception as e:
            self.db.session.rollback()
            logger.error(f"Commit failed, rolled back: {str(e)}")
            return False, e
    
    def safe_flush(self) -> Tuple[bool, Optional[Exception]]:
        try:
            self.db.session.flush()
            return True, None
        except Exception as e:
            self.db.session.rollback()
            logger.error(f"Flush failed, rolled back: {str(e)}")
            return False, e


def transactional(db: SQLAlchemy):
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            try:
                result = func(*args, **kwargs)
                db.session.commit()
                return result
            except Exception as e:
                db.session.rollback()
                logger.error(f"Transactional operation failed: {str(e)}")
                raise
        return wrapper
    return decorator


def with_db_session(db: SQLAlchemy, rollback_on_error: bool = True):
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            try:
                result = func(*args, **kwargs)
                return result
            except Exception as e:
                if rollback_on_error:
                    db.session.rollback()
                    logger.error(f"Database operation failed, rolled back: {str(e)}")
                raise
        return wrapper
    return decorator


class DatabaseOperationResult:
    def __init__(
        self,
        success: bool,
        data: Any = None,
        error: Optional[Exception] = None,
        message: Optional[str] = None
    ):
        self.success = success
        self.data = data
        self.error = error
        self.message = message or ("操作成功" if success else "操作失败")
    
    def __bool__(self) -> bool:
        return self.success
    
    def unwrap(self) -> Any:
        if not self.success:
            raise self.error or RuntimeError(self.message)
        return self.data
    
    def to_dict(self) -> dict:
        return {
            'success': self.success,
            'data': self.data,
            'message': self.message,
            'error': str(self.error) if self.error else None
        }


def execute_db_operation(
    db: SQLAlchemy,
    operation: Callable[[], Any],
    commit: bool = True,
    rollback_on_error: bool = True
) -> DatabaseOperationResult:
    try:
        result = operation()
        
        if commit:
            db.session.commit()
        
        return DatabaseOperationResult(
            success=True,
            data=result,
            message="操作成功"
        )
    except Exception as e:
        if rollback_on_error:
            try:
                db.session.rollback()
            except Exception as rollback_error:
                logger.error(f"Rollback failed: {str(rollback_error)}")
        
        logger.error(f"Database operation failed: {str(e)}")
        
        return DatabaseOperationResult(
            success=False,
            error=e,
            message=f"操作失败: {str(e)}"
        )
