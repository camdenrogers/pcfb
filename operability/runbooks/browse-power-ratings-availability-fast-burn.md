# pcfb-backend: browse-power-ratings-availability-fast-burn (test)

- **Severity:** page · **Owner:** camdenrogers · **Tier:** tier-2
- **Dashboard:** "pcfb-backend (test)" in Grafana, folder "pcfb-backend (test)"

## What fired

More than 7.20% of requests failed with a 5xx over both the last 1h and the last 5m. That's 14.4x the rate a 99.50% / 28d SLO allows: at this pace the whole error budget is gone in 47 hours.

- **Journey affected:** Browse power ratings. Share of requests that don't fail with a 5xx.
- **Routes:** `GET /api/rankings`, `GET /api/teams`, `GET /api/model`

## First checks

1. Open the dashboard and break the problem down by status code: Errors and Latency panels.
2. Open a failing or slow trace (service.name = pcfb-backend) and read the exception or the slowest span.
3. Check the dependencies: postgres, api.collegefootballdata.com. Failed or slow client spans point to the culprit.
4. Did something just change? Compare the alert start time with the last deploy to test.

From this service's repo:

- Probe the test journeys directly: `https://test.probablycollegefootball.com/api/rankings?limit=25`, `/api/teams`, then `/api/predict?team_a={id}&team_b={id}` with two ids from `/api/teams`. *(source: `docs/platform.md`)*
- Do not trust `/api/health` alone. It never queries the database and is excluded from telemetry (`OTEL_PYTHON_EXCLUDED_URLS=api/health`). A green health check says nothing about Postgres or the model. *(source: `deploy/charts/pcfb/templates/backend.yaml`)*
- Hit `/api/model` to confirm an active model run exists, and check its season and data-through date. Predict and rankings depend on a trained model. *(source: `README.md`)*
- Open the tunnel and leave it running: `./scripts/tunnel.sh`. In a second terminal, run `./scripts/kubeconfig.sh`, then `export KUBECONFIG=~/.kube/pcfb.yaml`, then `kubectl get nodes` and `kubectl get applications -n argocd`. *(source: `docs/platform.md`)*
- Check which commit test is running, to correlate with a recent merge: `git fetch && git show origin/env/test:DEPLOYED_SHA`. *(source: `docs/platform.md`)*
- Backend runs `replicas: 1`. Any pod restart or node loss shows up as a full availability drop, not partial errors. *(source: `deploy/charts/pcfb/templates/backend.yaml`)*

## Likely causes

| Cause | What you'd see |
|---|---|
| Bad deploy | Problem starts at a deploy time |
| postgres failing or slow | Failed or slow database spans |
| api.collegefootballdata.com failing or slow | Outbound HTTP panels; failed client spans |
| Unhandled exception in the service | 5xx with exception events on server spans |
| Spot VM preemption of pcfb-server (single control plane, one zone) | Kubernetes API unreachable, about 2 min 15 s in testing. Longer if the zone has no Spot capacity. Pods on that node are offline. *(source: `docs/platform.md`)* |
| No trained model or stale data: chart sets `AUTO_BOOTSTRAP=false` and `REFRESH_INTERVAL_HOURS=0`, so only the `pcfb-refresh` CronJob refreshes data | `/api/model` is empty or stale while `/api/health` is OK. Refresh job failed (`backoffLimit: 2`, `activeDeadlineSeconds: 1800`). *(source: `deploy/charts/pcfb/templates/cronjob.yaml`)* |
| Database (Neon pcfb-test) unreachable or wrong `DATABASE_URL` from secret `database-url-test` | Data endpoints fail while `/api/health` passes, because health doesn't touch the DB. *(source: `deploy/charts/pcfb/templates/externalsecret.yaml`)* |
| CFBD API key invalid or CFBD unavailable (secret `cfbd-api-key`) | Refresh job fails. Serving continues on the last model, with data going stale. *(source: `deploy/charts/pcfb/templates/externalsecret.yaml`)* |
| Cloudflare tunnel down or token invalid | Public URL fails while backend and frontend pods are Ready. *(source: `docs/platform.md`)* |
| OTLP exporter headers secret missing or gateway down | Heartbeat alert fires but the site serves normally. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)* |

## Recovery

- Refresh data and retrain now: `kubectl create job -n pcfb-test refresh-$(date +%s) --from=cronjob/pcfb-refresh`. The docs show this for `pcfb-prod`; swap in the namespace you need. *(source: `docs/platform.md`)*
- Re-sync secrets and restart the backend: `kubectl annotate externalsecret -n pcfb-test pcfb-secrets force-sync=$(date +%s) --overwrite`, then `kubectl rollout restart -n pcfb-test deploy/backend`. *(source: `docs/platform.md`)*
- Fix the DB URL: reset the `pcfb` role password in Neon, run `./scripts/sync-secrets.sh neon test`, then re-sync secrets and restart the backend. *(source: `docs/platform.md`)*
- Fix the tunnel: refresh the token in Cloudflare, run `./scripts/sync-secrets.sh tunnel`, then `kubectl annotate externalsecret -n cloudflared tunnel-token force-sync=$(date +%s) --overwrite` and `kubectl rollout restart -n cloudflared deploy/cloudflared`. *(source: `docs/platform.md`)*
- Lost VMs need no action. The managed instance groups recreate them and they rejoin as the same nodes. Wait, then re-run `./scripts/tunnel.sh`. *(source: `docs/platform.md`)*
- Prod only: roll back by running `git revert` on the latest commit on `env/prod` and pushing. Force pushes are blocked. *(source: `docs/platform.md`)*

## Escalation

1. Service owner: camdenrogers
2. Platform on-call, if the cause is infrastructure (nodes, cluster, network)

---
*Generated by opfactory from `operability/service.yaml`. Add service-specific detail below this line;
it is kept when the factory re-runs.*
