import logging
import sys
import os
from datetime import datetime
from typing import Optional, Dict, Any
from pythonjsonlogger import jsonlogger


def setup_logging(
    level: str = 'INFO',
    log_file: Optional[str] = None,
    json_format: bool = False,
    app_name: str = 'community-care-platform'
) -> None:
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    handlers = []
    
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    handlers.append(console_handler)
    
    if log_file:
        log_dir = os.path.dirname(log_file)
        if log_dir and not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)
        
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(numeric_level)
        handlers.append(file_handler)
    
    if json_format:
        formatter = jsonlogger.JsonFormatter(
            '%(asctime)s %(name)s %(levelname)s %(message)s %(module)s %(funcName)s %(lineno)d',
            rename_fields={
                'asctime': 'timestamp',
                'levelname': 'level',
                'funcName': 'function',
                'lineno': 'line'
            },
            add_static_fields={
                'app': app_name,
                'environment': os.getenv('FLASK_ENV', 'development')
            }
        )
    else:
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(module)s:%(funcName)s:%(lineno)d - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
    
    for handler in handlers:
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)
    
    logging.getLogger('werkzeug').setLevel(logging.WARNING)
    logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)
    logging.getLogger('celery').setLevel(logging.INFO)
    
    root_logger.info(f"Logging initialized with level: {level}")


class RequestIdFilter(logging.Filter):
    def __init__(self, request_id: Optional[str] = None):
        super().__init__()
        self._request_id = request_id
    
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = self._request_id or 'N/A'
        return True
    
    def set_request_id(self, request_id: str) -> None:
        self._request_id = request_id


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


class StructuredLogger:
    def __init__(self, name: str):
        self.logger = logging.getLogger(name)
    
    def _log_with_context(
        self,
        level: int,
        message: str,
        context: Optional[Dict[str, Any]] = None,
        exc_info: bool = False
    ) -> None:
        if context:
            context_str = ' | '.join([f'{k}={v}' for k, v in context.items()])
            full_message = f"{message} | {context_str}"
        else:
            full_message = message
        
        self.logger.log(level, full_message, exc_info=exc_info)
    
    def debug(self, message: str, context: Optional[Dict[str, Any]] = None) -> None:
        self._log_with_context(logging.DEBUG, message, context)
    
    def info(self, message: str, context: Optional[Dict[str, Any]] = None) -> None:
        self._log_with_context(logging.INFO, message, context)
    
    def warning(self, message: str, context: Optional[Dict[str, Any]] = None) -> None:
        self._log_with_context(logging.WARNING, message, context)
    
    def error(self, message: str, context: Optional[Dict[str, Any]] = None, exc_info: bool = False) -> None:
        self._log_with_context(logging.ERROR, message, context, exc_info=exc_info)
    
    def critical(self, message: str, context: Optional[Dict[str, Any]] = None, exc_info: bool = False) -> None:
        self._log_with_context(logging.CRITICAL, message, context, exc_info=exc_info)
    
    def exception(self, message: str, context: Optional[Dict[str, Any]] = None) -> None:
        self._log_with_context(logging.ERROR, message, context, exc_info=True)
