FROM python:3.12.16-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

# Create non-root user and logs directory
RUN useradd -m -u 1000 appuser && install -d -o appuser -g appuser /app/logs /app/uploads

# Only for the tests (local/checks.yaml): the image of the server, which is the last one, does not have what they need
FROM base AS test
COPY requirements-test.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements-test.txt
COPY --chown=appuser:appuser . .
USER appuser

FROM base

# Copy application code
COPY --chown=appuser:appuser . .

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "10", "--timeout-keep-alive", "130", "--ws-max-size", "65536"]
