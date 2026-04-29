import math
import statistics
from typing import List, Optional, Dict, Any, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class AnomalySeverity(Enum):
    CRITICAL = 'critical'
    HIGH = 'high'
    MEDIUM = 'medium'
    LOW = 'low'


class TrendDirection(Enum):
    INCREASING = 'increasing'
    DECREASING = 'decreasing'
    STABLE = 'stable'
    UNKNOWN = 'unknown'


@dataclass
class TimeSeriesPoint:
    timestamp: float
    value: float
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class AnomalyResult:
    is_anomaly: bool
    severity: AnomalySeverity
    score: float
    threshold: float
    message: str
    point: Optional[TimeSeriesPoint] = None
    details: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        result = {
            'is_anomaly': self.is_anomaly,
            'severity': self.severity.value,
            'score': self.score,
            'threshold': self.threshold,
            'message': self.message,
            'details': self.details or {}
        }
        if self.point:
            result['point'] = {
                'timestamp': self.point.timestamp,
                'value': self.point.value
            }
        return result


@dataclass
class TrendResult:
    direction: TrendDirection
    slope: float
    confidence: float
    predicted_value: Optional[float] = None
    predicted_timestamp: Optional[float] = None
    details: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'direction': self.direction.value,
            'slope': self.slope,
            'confidence': self.confidence,
            'predicted_value': self.predicted_value,
            'predicted_timestamp': self.predicted_timestamp,
            'details': self.details or {}
        }


class ZScoreAnomalyDetector:
    def __init__(self, threshold: float = 3.0, window_size: int = 30):
        self.threshold = threshold
        self.window_size = window_size
        self._history: List[float] = []
    
    def detect(self, value: float) -> AnomalyResult:
        self._history.append(value)
        
        if len(self._history) > self.window_size:
            self._history = self._history[-self.window_size:]
        
        if len(self._history) < 5:
            return AnomalyResult(
                is_anomaly=False,
                severity=AnomalySeverity.LOW,
                score=0.0,
                threshold=self.threshold,
                message='Not enough data for anomaly detection',
                point=TimeSeriesPoint(timestamp=datetime.now().timestamp(), value=value)
            )
        
        mean = statistics.mean(self._history)
        std_dev = statistics.stdev(self._history) if len(self._history) > 1 else 0.0
        
        if std_dev == 0:
            return AnomalyResult(
                is_anomaly=False,
                severity=AnomalySeverity.LOW,
                score=0.0,
                threshold=self.threshold,
                message='Zero standard deviation, all values are the same',
                point=TimeSeriesPoint(timestamp=datetime.now().timestamp(), value=value)
            )
        
        z_score = abs(value - mean) / std_dev
        
        is_anomaly = z_score > self.threshold
        
        if is_anomaly:
            if z_score > self.threshold * 2:
                severity = AnomalySeverity.CRITICAL
            elif z_score > self.threshold * 1.5:
                severity = AnomalySeverity.HIGH
            else:
                severity = AnomalySeverity.MEDIUM
            
            message = f"Anomaly detected: z-score={z_score:.2f}, threshold={self.threshold}"
        else:
            severity = AnomalySeverity.LOW
            message = f"Value is within normal range: z-score={z_score:.2f}"
        
        return AnomalyResult(
            is_anomaly=is_anomaly,
            severity=severity,
            score=z_score,
            threshold=self.threshold,
            message=message,
            point=TimeSeriesPoint(timestamp=datetime.now().timestamp(), value=value),
            details={
                'mean': mean,
                'std_dev': std_dev,
                'history_size': len(self._history)
            }
        )


class IQRAnomalyDetector:
    def __init__(self, k: float = 1.5, window_size: int = 50):
        self.k = k
        self.window_size = window_size
        self._history: List[float] = []
    
    def detect(self, value: float) -> AnomalyResult:
        self._history.append(value)
        
        if len(self._history) > self.window_size:
            self._history = self._history[-self.window_size:]
        
        if len(self._history) < 10:
            return AnomalyResult(
                is_anomaly=False,
                severity=AnomalySeverity.LOW,
                score=0.0,
                threshold=self.k,
                message='Not enough data for IQR detection',
                point=TimeSeriesPoint(timestamp=datetime.now().timestamp(), value=value)
            )
        
        sorted_values = sorted(self._history)
        n = len(sorted_values)
        
        q1_index = n // 4
        q3_index = (3 * n) // 4
        
        q1 = sorted_values[q1_index]
        q3 = sorted_values[q3_index]
        iqr = q3 - q1
        
        lower_bound = q1 - self.k * iqr
        upper_bound = q3 + self.k * iqr
        
        is_anomaly = value < lower_bound or value > upper_bound
        
        deviation = 0.0
        if iqr > 0:
            if value < lower_bound:
                deviation = (lower_bound - value) / iqr
            elif value > upper_bound:
                deviation = (value - upper_bound) / iqr
        
        if is_anomaly:
            if deviation > 2.0:
                severity = AnomalySeverity.CRITICAL
            elif deviation > 1.0:
                severity = AnomalySeverity.HIGH
            else:
                severity = AnomalySeverity.MEDIUM
            
            message = f"IQR anomaly detected: value={value}, bounds=({lower_bound:.2f}, {upper_bound:.2f})"
        else:
            severity = AnomalySeverity.LOW
            message = f"Value within IQR bounds: value={value}, bounds=({lower_bound:.2f}, {upper_bound:.2f})"
        
        return AnomalyResult(
            is_anomaly=is_anomaly,
            severity=severity,
            score=deviation,
            threshold=self.k,
            message=message,
            point=TimeSeriesPoint(timestamp=datetime.now().timestamp(), value=value),
            details={
                'q1': q1,
                'q3': q3,
                'iqr': iqr,
                'lower_bound': lower_bound,
                'upper_bound': upper_bound,
                'history_size': len(self._history)
            }
        )


class MovingAverageTrendAnalyzer:
    def __init__(self, window_size: int = 10, trend_threshold: float = 0.01):
        self.window_size = window_size
        self.trend_threshold = trend_threshold
        self._history: List[TimeSeriesPoint] = []
    
    def add_point(self, timestamp: float, value: float, metadata: Optional[Dict[str, Any]] = None):
        self._history.append(TimeSeriesPoint(timestamp=timestamp, value=value, metadata=metadata))
        
        if len(self._history) > self.window_size * 2:
            self._history = self._history[-self.window_size * 2:]
    
    def analyze(self) -> TrendResult:
        if len(self._history) < 5:
            return TrendResult(
                direction=TrendDirection.UNKNOWN,
                slope=0.0,
                confidence=0.0,
                details={'reason': 'Not enough data points'}
            )
        
        recent_points = self._history[-self.window_size:]
        
        timestamps = [p.timestamp for p in recent_points]
        values = [p.value for p in recent_points]
        
        slope, intercept, r_squared = self._linear_regression(timestamps, values)
        
        if abs(slope) < self.trend_threshold:
            direction = TrendDirection.STABLE
        elif slope > 0:
            direction = TrendDirection.INCREASING
        else:
            direction = TrendDirection.DECREASING
        
        next_timestamp = timestamps[-1] + (timestamps[-1] - timestamps[-2]) if len(timestamps) >= 2 else timestamps[-1] + 1.0
        predicted_value = slope * next_timestamp + intercept
        
        confidence = r_squared
        
        return TrendResult(
            direction=direction,
            slope=slope,
            confidence=confidence,
            predicted_value=predicted_value,
            predicted_timestamp=next_timestamp,
            details={
                'intercept': intercept,
                'r_squared': r_squared,
                'data_points': len(recent_points),
                'window_size': self.window_size
            }
        )
    
    def _linear_regression(self, x: List[float], y: List[float]) -> Tuple[float, float, float]:
        n = len(x)
        
        if n < 2:
            return 0.0, 0.0, 0.0
        
        sum_x = sum(x)
        sum_y = sum(y)
        sum_xy = sum(xi * yi for xi, yi in zip(x, y))
        sum_x_sq = sum(xi ** 2 for xi in x)
        sum_y_sq = sum(yi ** 2 for yi in y)
        
        denominator = n * sum_x_sq - sum_x ** 2
        
        if denominator == 0:
            return 0.0, sum_y / n, 0.0
        
        slope = (n * sum_xy - sum_x * sum_y) / denominator
        intercept = (sum_y - slope * sum_x) / n
        
        y_mean = sum_y / n
        ss_tot = sum((yi - y_mean) ** 2 for yi in y)
        ss_res = sum((yi - (slope * xi + intercept)) ** 2 for xi, yi in zip(x, y))
        
        r_squared = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
        
        return slope, intercept, r_squared


class ExponentialSmoothingPredictor:
    def __init__(self, alpha: float = 0.3):
        self.alpha = alpha
        self._last_smoothed: Optional[float] = None
        self._last_value: Optional[float] = None
    
    def update(self, value: float) -> float:
        if self._last_smoothed is None:
            self._last_smoothed = value
        else:
            self._last_smoothed = self.alpha * value + (1 - self.alpha) * self._last_smoothed
        
        self._last_value = value
        return self._last_smoothed
    
    def predict(self, steps: int = 1) -> List[float]:
        if self._last_smoothed is None:
            return []
        
        predictions = [self._last_smoothed] * steps
        return predictions


class MultiMethodAnomalyDetector:
    def __init__(
        self,
        z_threshold: float = 3.0,
        iqr_k: float = 1.5,
        window_size: int = 30
    ):
        self.z_score_detector = ZScoreAnomalyDetector(threshold=z_threshold, window_size=window_size)
        self.iqr_detector = IQRAnomalyDetector(k=iqr_k, window_size=window_size)
        self._trend_analyzer = MovingAverageTrendAnalyzer(window_size=window_size)
    
    def detect(self, value: float, timestamp: Optional[float] = None) -> Dict[str, Any]:
        ts = timestamp or datetime.now().timestamp()
        
        z_result = self.z_score_detector.detect(value)
        iqr_result = self.iqr_detector.detect(value)
        
        self._trend_analyzer.add_point(ts, value)
        trend_result = self._trend_analyzer.analyze()
        
        z_anomaly = z_result.is_anomaly and z_result.severity in [
            AnomalySeverity.CRITICAL, AnomalySeverity.HIGH
        ]
        iqr_anomaly = iqr_result.is_anomaly and iqr_result.severity in [
            AnomalySeverity.CRITICAL, AnomalySeverity.HIGH
        ]
        
        is_critical = z_anomaly or iqr_anomaly
        
        trend_concern = (
            trend_result.direction == TrendDirection.INCREASING and trend_result.confidence > 0.7
        ) or (
            trend_result.direction == TrendDirection.DECREASING and trend_result.confidence > 0.7
        )
        
        combined_severity = AnomalySeverity.LOW
        if is_critical:
            combined_severity = AnomalySeverity.CRITICAL
        elif trend_concern:
            combined_severity = AnomalySeverity.MEDIUM
        
        messages = []
        if z_anomaly:
            messages.append(f"Z-score anomaly: {z_result.message}")
        if iqr_anomaly:
            messages.append(f"IQR anomaly: {iqr_result.message}")
        if trend_concern:
            messages.append(f"Trend concern: {trend_result.direction.value} (confidence: {trend_result.confidence:.2f})")
        
        return {
            'is_anomaly': is_critical or trend_concern,
            'severity': combined_severity.value,
            'message': ' | '.join(messages) if messages else 'No anomalies detected',
            'timestamp': ts,
            'value': value,
            'z_score_result': z_result.to_dict(),
            'iqr_result': iqr_result.to_dict(),
            'trend_result': trend_result.to_dict(),
            'details': {
                'z_anomaly': z_anomaly,
                'iqr_anomaly': iqr_anomaly,
                'trend_concern': trend_concern
            }
        }


class VitalSignsAnalyzer:
    def __init__(self):
        self._detectors: Dict[str, MultiMethodAnomalyDetector] = {}
        self._baselines: Dict[str, Dict[str, float]] = {
            'heart_rate': {'min': 60, 'max': 100, 'critical_min': 40, 'critical_max': 180},
            'temperature': {'min': 36.0, 'max': 37.5, 'critical_min': 35.0, 'critical_max': 39.0},
            'blood_pressure_systolic': {'min': 90, 'max': 140, 'critical_min': 70, 'critical_max': 180},
            'blood_pressure_diastolic': {'min': 60, 'max': 90, 'critical_min': 40, 'critical_max': 120},
            'respiratory_rate': {'min': 12, 'max': 20, 'critical_min': 8, 'critical_max': 30},
        }
    
    def analyze(
        self,
        sign_type: str,
        value: float,
        timestamp: Optional[float] = None
    ) -> Dict[str, Any]:
        if sign_type not in self._detectors:
            self._detectors[sign_type] = MultiMethodAnomalyDetector()
        
        detector = self._detectors[sign_type]
        result = detector.detect(value, timestamp)
        
        baseline = self._baselines.get(sign_type, {})
        result['baseline_check'] = self._check_baseline(sign_type, value)
        
        return result
    
    def _check_baseline(self, sign_type: str, value: float) -> Dict[str, Any]:
        baseline = self._baselines.get(sign_type, {})
        
        if not baseline:
            return {
                'is_normal': True,
                'is_critical': False,
                'message': 'No baseline configured for this sign type'
            }
        
        is_normal = baseline.get('min', float('-inf')) <= value <= baseline.get('max', float('inf'))
        is_critical = (
            value < baseline.get('critical_min', float('-inf')) or
            value > baseline.get('critical_max', float('inf'))
        )
        
        if is_critical:
            message = f"CRITICAL: {sign_type}={value} is outside critical range"
        elif not is_normal:
            message = f"WARNING: {sign_type}={value} is outside normal range"
        else:
            message = f"NORMAL: {sign_type}={value} is within normal range"
        
        return {
            'is_normal': is_normal,
            'is_critical': is_critical,
            'message': message,
            'normal_range': {
                'min': baseline.get('min'),
                'max': baseline.get('max')
            },
            'critical_range': {
                'min': baseline.get('critical_min'),
                'max': baseline.get('critical_max')
            }
        }
