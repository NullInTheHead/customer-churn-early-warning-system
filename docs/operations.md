# Operating Churn Watch

## One snapshot per database

Only a trusted operator can import a file from disk. Use a new private SQLite database each time you replace the model or input snapshot. That keeps old decisions associated with the scores the analyst actually saw. Back up the previous file while the server is stopped. Protect backups and the signing key separately.

```sh
export CHURN_DATABASE="$PWD/private/cohort.sqlite3"
mkdir -p private
python manage.py migrate
python manage.py load_snapshot --csv private/features.csv
python manage.py createsuperuser
```

The sample and CSV import modes are mutually exclusive. The loader checks the entire file before writing a transaction. It rejects duplicate IDs, future labels, unexpected columns and inconsistent activity counts. Use up to 50,000 rows. Use pseudonymous references, never names or emails.

```csv
reference,days_since_visit,events,active_days,recent_events,cart_adds,orders,days_since_order,span_days
RR-1000,1,17,4,3,2,1,10,30
RR-1001,50,7,1,0,1,0,60,0
```

Count only the 60 complete UTC days before scoring. Zero days since visit means the day immediately before the cutoff. Include the last seven days in recent events. Count distinct orders. Set days since order to 60 if no order was observed. Span is the difference between first and last activity dates. Compute the activity eligibility rule upstream as described in the [study](../reports/README.md). A summary row cannot prove that a particular day had at most 200 events.

### Access and retention

The private database is intended for a small analyst team on a trusted machine. Anyone with a valid account can read every visitor in the current snapshot. The review history is private to that account. Keep the development server on loopback. Private hosting would require a persistent datastore with tested backups, rate-limited sign-in, TLS termination, trusted proxy settings, a private high-entropy `SECRET_KEY`, explicit `ALLOWED_HOSTS` and a retention policy. No customer identities or outreach integrations are included.

The sample service creates an empty database in a new temporary directory on each start and randomly generates a signing key. The public URL has no login or file upload. It records a browser-scoped decision history with predefined reasons. Browser sessions expire after 24 hours. Operators running long-lived guest services can run `python manage.py expire_reviews` with the same sample database settings to prune expired rows. On ephemeral services restarts discard sessions. For a persistent review history use private mode.

## Public sample service

On Render select a Python web service and the free plan. Build with `python -m pip install -r requirements.txt` and start with `BIND_HOST=0.0.0.0 scripts/serve-demo.sh`. The service uses the platform port and external hostname. Set the health-check path to `/healthz/`. No secrets need to be copied to the demo. Run `python scripts/smoke.py https://YOUR-SERVICE.onrender.com` against a deployment you own to exercise a new sample session.

The readiness endpoint returns 200 when a matching model snapshot exists and 503 for an unavailable database. A cold start can delay the first request. If a deployment fails, inspect the build and startup logs, check that the verified model and migrations are present, then restore the last passing commit. The sample service has no durable guest data to migrate.

## Boundaries

Scores describe associations in a historical log. There is no validated retention lift, commercial recommendation or guarantee that these thresholds transfer to another store. Test on new time periods, track calibration and compare a controlled intervention with a no-contact group before using scores to inform real outreach.
