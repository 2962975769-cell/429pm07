from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
from datetime import datetime
import logging
import json
import redis

from app.timeseries.analyzer import (
    MultiMethodAnomalyDetector,
    VitalSignsAnalyzer,
    MovingAverageTrendAnalyzer,
    AnomalySeverity
)
from app.services.event_bus import EventBus, EventType, get_event_bus

logger = logging.getLogger(__name__)


class TimeSeriesService:
    TIMESERIES_KEY_PREFIX = 'ts:'
    METADATA_KEY_PREFIX = 'ts:meta:'
    ANALYZER_KEY_PREFIX = 'ts:analyzer:'
    
    def __init__(self, redis_url: str = 'redis://localhost:6379/0', event_bus: Optional[EventBus] = None):
        self.redis_client = redis.from_url(redis_url, decode_responses=True)
        self.event_bus = event_bus or get_event_bus()
        self._vital_signs_analyzer = VitalSignsAnalyzer()
        self._analyzers: Dict[str, MultiMethodAnomalyDetector] = {}
        self._trend_analyzers: Dict[str, MovingAverageTrendAnalyzer] = {}
    
    def record_data_point(
        self,
        series_key: str,
        value: float,
        timestamp: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
        device_id: Optional[int] = None,
        elderly_id: Optional[int] = None
    ) -> Dict[str, Any]:
        ts = timestamp or datetime.now().timestamp()
        
        data_point = {
            'timestamp': ts,
            'value': value,
            'metadata': metadata or {},
            'device_id': device_id,
            'elderly_id': elderly_id
        }
        
        redis_key = f"{self.TIMESERIES_KEY_PREFIX}{series_key}"
        
        try:
            self.redis_client.zadd(
                redis_key,
                {json.dumps(data_point, ensure_ascii=False): ts}
            )
            
            self.redis_client.zremrangebyrank(redis_key, 0, -10000)
            
            logger.debug(f"Recorded data point: series={series_key}, value={value}, ts={ts}")
            
        except Exception as e:
            logger.error(f"Failed to record data point: {e}")
        
        analysis_result = self._analyze_data_point(
            series_key=series_key,
            value=value,
            timestamp=ts,
            data_point=data_point
        )
        
        return analysis_result
    
    def _analyze_data_point(
        self,
        series_key: str,
        value: float,
        timestamp: float,
        data_point: Dict[str, Any]
    ) -> Dict[str, Any]:
        if series_key not in self._analyzers:
            self._analyzers[series_key] = MultiMethodAnomalyDetector()
        
        if series_key not in self._trend_analyzers:
            self._trend_analyzers[series_key] = MovingAverageTrendAnalyzer()
        
        analyzer = self._analyzers[series_key]
        result = analyzer.detect(value, timestamp)
        
        self._trend_analyzers[series_key].add_point(timestamp, value)
        trend_result = self._trend_analyzers[series_key].analyze()
        result['trend_analysis'] = trend_result.to_dict()
        
        if result['is_anomaly'] and result['severity'] in ['critical', 'high']:
            self._publish_anomaly_event(series_key, result, data_point)
        
        if trend_result.confidence > 0.7 and trend_result.direction.value != 'stable':
            self._publish_trend_event(series_key, trend_result.to_dict(), data_point)
        
        return result
    
    def _publish_anomaly_event(
        self,
        series_key: str,
        analysis_result: Dict[str, Any],
        data_point: Dict[str, Any]
    ):
        try:
            event_data = {
                'series_key': series_key,
                'value': data_point['value'],
                'timestamp': data_point['timestamp'],
                'device_id': data_point.get('device_id'),
                'elderly_id': data_point.get('elderly_id'),
                'anomaly_type': analysis_result.get('severity'),
                'details': analysis_result,
                'metadata': data_point.get('metadata', {})
            }
            
            self.event_bus.publish(
                EventType.TIMESERIES_ANOMALY_DETECTED,
                data=event_data,
                priority='high'
            )
            
            logger.warning(
                f"Anomaly detected: series={series_key}, "
                f"value={data_point['value']}, "
                f"severity={analysis_result.get('severity')}"
            )
            
        except Exception as e:
            logger.error(f"Failed to publish anomaly event: {e}")
    
    def _publish_trend_event(
        self,
        series_key: str,
        trend_result: Dict[str, Any],
        data_point: Dict[str, Any]
    ):
        try:
            event_data = {
                'series_key': series_key,
                'current_value': data_point['value'],
                'timestamp': data_point['timestamp'],
                'device_id': data_point.get('device_id'),
                'elderly_id': data_point.get('elderly_id'),
                'trend_direction': trend_result.get('direction'),
                'slope': trend_result.get('slope'),
                'confidence': trend_result.get('confidence'),
                'predicted_value': trend_result.get('predicted_value'),
                'metadata': data_point.get('metadata', {})
            }
            
            self.event_bus.publish(
                EventType.TIMESERIES_TREND_CHANGED,
                data=event_data,
                priority='normal'
            )
            
            logger.debug(
                f"Trend detected: series={series_key}, "
                f"direction={trend_result.get('direction')}, "
                f"confidence={trend_result.get('confidence')}"
            )
            
        except Exception as e:
            logger.error(f"Failed to publish trend event: {e}")
    
    def get_series_data(
        self,
        series_key: str,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        redis_key = f"{self.TIMESERIES_KEY_PREFIX}{series_key}"
        
        try:
            if start_time is not None and end_time is not None:
                results = self.redis_client.zrangebyscore(
                    redis_key,
                    start_time,
                    end_time,
                    start=0,
                    num=limit
                )
            else:
                results = self.redis_client.zrange(
                    redis_key,
                    -limit,
                    -1
                )
            
            data_points = []
            for result in results:
                try:
                    data_points.append(json.loads(result))
                except json.JSONDecodeError:
                    continue
            
            return data_points
            
        except Exception as e:
            logger.error(f"Failed to get series data: {e}")
            return []
    
    def analyze_vital_sign(
        self,
        sign_type: str,
        value: float,
        timestamp: Optional[float] = None,
        device_id: Optional[int] = None,
        elderly_id: Optional[int] = None
    ) -> Dict[str, Any]:
        series_key = f"vital:{sign_type}:{elderly_id or device_id}"
        
        analysis_result = self._vital_signs_analyzer.analyze(
            sign_type=sign_type,
            value=value,
            timestamp=timestamp
        )
        
        baseline_check = analysis_result.get('baseline_check', {})
        
        if baseline_check.get('is_critical'):
            if series_key not in self._analyzers:
                self._analyzers[series_key] = MultiMethodAnomalyDetector()
            
            data_point = {
                'timestamp': timestamp or datetime.now().timestamp(),
                'value': value,
                'metadata': {'sign_type': sign_type},
                'device_id': device_id,
                'elderly_id': elderly_id
            }
            
            self._publish_anomaly_event(
                series_key=series_key,
                analysis_result={
                    'is_anomaly': True,
                    'severity': AnomalySeverity.CRITICAL.value,
                    'message': baseline_check.get('message'),
                    **analysis_result
                },
                data_point=data_point
            )
        
        return analysis_result
    
    def get_series_stats(self, series_key: str) -> Dict[str, Any]:
        data_points = self.get_series_data(series_key, limit=1000)
        
        if not data_points:
            return {
                'series_key': series_key,
                'count': 0,
                'message': 'No data points found'
            }
        
        values = [p['value'] for p in data_points]
        
        try:
            import statistics
            
            stats = {
                'series_key': series_key,
                'count': len(values),
                'min': min(values),
                'max': max(values),
                'mean': statistics.mean(values),
                'median': statistics.median(values),
                'std_dev': statistics.stdev(values) if len(values) > 1 else 0,
                'first_timestamp': data_points[0]['timestamp'] if data_points else None,
                'last_timestamp': data_points[-1]['timestamp'] if data_points else None
            }
            
            return stats
            
        except Exception as e:
            logger.error(f"Failed to calculate series stats: {e}")
            return {
                'series_key': series_key,
                'count': len(values),
                'error': str(e)
            }
    
    def clear_series(self, series_key: str) -> bool:
        redis_key = f"{self.TIMESERIES_KEY_PREFIX}{series_key}"
        
        try:
            self.redis_client.delete(redis_key)
            
            if series_key in self._analyzers:
                del self._analyzers[series_key]
            if series_key in self._trend_analyzers:
                del self._trend_analyzers[series_key]
            
            logger.info(f"Cleared time series: {series_key}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to clear series: {e}")
            return False


_timeseries_service_instance: Optional[TimeSeriesService] = None


def get_timeseries_service(redis_url: str = None, event_bus: Optional[EventBus] = None) -> TimeSeriesService:
    global _timeseries_service_instance
    
    if _timeseries_service_instance is None:
        from flask import current_app
        if redis_url is None:
            try:
                redis_url = current_app.config.get('REDIS_URL', 'redis://localhost:6379/0')
            except RuntimeError:
                redis_url = 'redis://localhost:6379/0'
        
        _timeseries_service_instance = TimeSeriesService(redis_url, event_bus)
    
    return _timeseries_service_instance
