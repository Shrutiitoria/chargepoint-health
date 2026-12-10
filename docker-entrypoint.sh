#!/bin/sh
set -e

# Apply database migrations before starting the app. In a multi-replica
# deployment this would run once as a separate release/migration job.
python manage.py migrate --noinput

exec "$@"
