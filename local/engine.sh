#!/bin/sh
# For the dedicated Windows WSL distribution only.
set -eu
[ "${WSL_DISTRO_NAME:-}" = InfinityBoost-Local ] || { echo "Wrong WSL distribution" >&2; exit 1; }
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
unset DOCKER_CONTEXT
export DOCKER_HOST=unix:///var/run/docker.sock
if ! docker info >/dev/null 2>&1; then
    # Keep docker-proxy out of the launching terminal's process group on WSL.
    setsid dockerd --host="$DOCKER_HOST" >/var/log/ib-dockerd.log 2>&1 </dev/null &
    for i in $(seq 1 30); do
        docker info >/dev/null 2>&1 && break
        sleep 1
    done
fi
docker info >/dev/null
if [ "$(docker info --format '{{.Name}}')" = docker-desktop ]; then
    echo "Use a separate WSL engine. Disable Docker Desktop integration for this distribution." >&2
    exit 1
fi
exec python3 local/manage.py "$@"
