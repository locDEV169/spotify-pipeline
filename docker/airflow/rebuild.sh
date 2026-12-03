#!/usr/bin/env bash
# Rebuild the Airflow image and recreate the container.
#
# `src/` and `docs/sql/` are copied into the image (not mounted). Rebuild after
# those change. `dags/` is bind-mounted, so DAG edits do not need this script.
#
# Windows Docker Desktop: `docker compose build` can exit 0 without building
# (buildx bake). Build the image directly, then start with --no-build.
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root"

docker build -f docker/airflow/Dockerfile -t spotify-pipeline-airflow:local .
docker compose -f docker/airflow/docker-compose.yml up -d --no-build --force-recreate

echo
echo "Container recreated. The DAG starts paused (AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION)."
echo "Do not unpause yet if Charts public/v0 has already moved to a new week:"
echo "a fresh metadata DB will replay the last Monday interval and bronze can fail"
echo "with 'live chart watermark mismatch'."
echo "UI: http://localhost:8080"
