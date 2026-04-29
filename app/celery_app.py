from celery import Celery, Task
from flask import Flask
from typing import Optional
import logging

from app import create_app, db
from config import get_config


logger = logging.getLogger(__name__)


def make_celery(app: Optional[Flask] = None) -> Celery:
    if app is None:
        config_class = get_config()
        app = create_app(config_class=config_class)
    
    celery = Celery(
        app.import_name,
        broker=app.config.get('CELERY_BROKER_URL'),
        backend=app.config.get('CELERY_RESULT_BACKEND'),
        include=[
            'app.tasks.device_tasks',
            'app.tasks.alert_tasks',
            'app.tasks.notification_tasks'
        ]
    )
    
    celery.conf.update(
        accept_content=['json'],
        task_serializer='json',
        result_serializer='json',
        timezone=app.config.get('CELERY_TIMEZONE', 'Asia/Shanghai'),
        enable_utc=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_ignore_result=False,
        task_track_started=True,
        task_time_limit=300,
        task_soft_time_limit=240,
        worker_max_tasks_per_child=1000,
    )
    
    class FlaskTask(Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)
        
        def on_success(self, retval, task_id, args, kwargs):
            logger.info(f"Task {task_id} succeeded")
        
        def on_failure(self, exc, task_id, args, kwargs, einfo):
            logger.error(
                f"Task {task_id} failed: {str(exc)}",
                exc_info=True
            )
        
        def on_retry(self, exc, task_id, args, kwargs, einfo):
            logger.warning(
                f"Task {task_id} retrying: {str(exc)}"
            )
    
    celery.Task = FlaskTask
    
    return celery


celery = make_celery()
