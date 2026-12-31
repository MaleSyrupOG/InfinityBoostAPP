FROM postgres:15.20-alpine@sha256:9b8a3e9df409af98166c2faa940273f65a7a09fe4d5639c12027106aaaf3f8c1

# Copy SSL certificates
COPY ssl/server.crt /var/lib/postgresql/ssl/server.crt
COPY ssl/server.key /var/lib/postgresql/ssl/server.key

# Set correct permissions (must be 600 for key file)
RUN chown postgres:postgres /var/lib/postgresql/ssl/server.* && \
    chmod 600 /var/lib/postgresql/ssl/server.key && \
    chmod 644 /var/lib/postgresql/ssl/server.crt

# Copy init scripts for creating the least-privilege app_user role.
# The shell script is the entrypoint (runs the SQL with password GUC set).
# The SQL file is placed outside initdb.d to avoid double execution.
COPY init-user.sql /usr/local/share/init-user.sql
COPY init-app-user.sh /docker-entrypoint-initdb.d/10-init-app-user.sh
RUN chmod +x /docker-entrypoint-initdb.d/10-init-app-user.sh
# NOTE: No USER directive here — the official postgres entrypoint starts as root
# to set permissions, then drops to 'postgres' user via gosu. Adding USER postgres
# would break the entrypoint init scripts. Trivy DS002 is a false positive for
# official postgres images.
