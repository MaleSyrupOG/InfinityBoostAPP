#!/bin/bash
# Set correct permissions on SSL key file
chmod 600 /var/lib/postgresql/ssl/server.key
chown postgres:postgres /var/lib/postgresql/ssl/server.key
chown postgres:postgres /var/lib/postgresql/ssl/server.crt
