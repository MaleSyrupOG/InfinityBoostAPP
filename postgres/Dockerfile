FROM postgres:15-alpine

# Copy SSL certificates
COPY ssl/server.crt /var/lib/postgresql/ssl/server.crt
COPY ssl/server.key /var/lib/postgresql/ssl/server.key

# Set correct permissions (must be 600 for key file)
RUN chown postgres:postgres /var/lib/postgresql/ssl/server.* && \
    chmod 600 /var/lib/postgresql/ssl/server.key && \
    chmod 644 /var/lib/postgresql/ssl/server.crt
