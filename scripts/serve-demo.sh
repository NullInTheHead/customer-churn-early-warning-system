#!/usr/bin/env sh
# Always start a clean guest workspace, even if a developer has imported a private snapshot.
set -eu
umask 077
export CHURN_DEMO=1
export DEBUG=0
workdir=$(mktemp -d)
export CHURN_SAMPLE_DATABASE="$workdir/sample.sqlite3"
SECRET_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(64))')
export SECRET_KEY
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py load_snapshot --sample
exec gunicorn app.wsgi:application --bind "${BIND_HOST:-127.0.0.1}:${PORT:-8000}" --workers 1 --threads 3 --timeout 45 --no-control-socket
