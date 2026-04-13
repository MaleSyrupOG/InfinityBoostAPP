"""Prometheus metrics for the Infinity Boost backend."""
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

# HTTP metrics
REQUEST_COUNT = Counter(
    'http_requests_total',
    'Total HTTP requests',
    ['method', 'endpoint', 'status_code']
)
REQUEST_DURATION = Histogram(
    'http_request_duration_seconds',
    'HTTP request duration in seconds',
    ['method', 'endpoint'],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
)
ACTIVE_CONNECTIONS = Gauge(
    'active_connections',
    'Number of active connections'
)
ACTIVE_WEBSOCKETS = Gauge(
    'active_websocket_connections',
    'Number of active WebSocket connections'
)
DB_POOL_SIZE = Gauge(
    'db_pool_size',
    'Database connection pool size'
)
DB_POOL_CHECKED_OUT = Gauge(
    'db_pool_checked_out',
    'Database connections currently checked out'
)
