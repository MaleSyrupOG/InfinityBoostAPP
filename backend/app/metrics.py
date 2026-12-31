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

# What the alarms watch besides the requests: watch() in main.py writes them each time that they are read
PART_UP = Gauge(
    'part_up',
    'Whether each part that the API needs works: 1, or 0',
    ['part']
)
DISK_FREE = Gauge(
    'disk_free_ratio',
    'The part of the disk of the server that is free, from 0 to 1'
)
LAST_COPY = Gauge(
    'last_copy_timestamp_seconds',
    'When scripts/backup.sh made the last good copy. 0: never'
)
