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

- Filter the backend telemetry in Grafana Cloud by `service.name=pcfb-backend` and `deployment.environment.name=test`. Traces, metrics and logs go there over OTLP. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)*
- `/api/health` is excluded from traces (`OTEL_PYTHON_EXCLUDED_URLS`). Judge the burn from `/api/predict`, `/api/rankings`, `/api/teams` and `/api/model`, not from health. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)*
- Probe the journeys on test directly: `https://test.probablycollegefootball.com/api/rankings?limit=25`, then `/api/teams`, then `/api/predict?team_a={id}&team_b={id}`. *(source: `docs/platform.md`)*
- Check that a model exists and how fresh it is: `GET /api/model` returns the active run, its data-through date and backtest metrics. If no model is loaded, predict and rankings cannot be served. *(source: `README.md`)*
- Find the deployed commit, then check whether the burn began when test was last published: `git fetch && git show origin/env/test:DEPLOYED_SHA`. *(source: `docs/platform.md`)*

## Likely causes

| Cause | What you'd see |
|---|---|
| Bad deploy | Problem starts at a deploy time |
| postgres failing or slow | Failed or slow database spans |
| api.collegefootballdata.com failing or slow | Outbound HTTP panels; failed client spans |
| Unhandled exception in the service | 5xx with exception events on server spans |
| Spot VM preempted. There is a single server in one zone; while it is down nothing can be scheduled and pods on it are offline. | Not-reporting alert plus availability burn. In the preemption test the k3s API was unreachable for about 2 min 15 s and the agent was Ready again in about 60 s. If the zone has no Spot capacity, the VM stays down. *(source: `docs/platform.md`)* |
| OTLP headers secret missing or invalid, so telemetry export fails while the app itself serves normally. | Heartbeat alert fires but the test site responds normally. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)* |
| No model or empty database. In-cluster `AUTO_BOOTSTRAP` is `false` and `REFRESH_INTERVAL_HOURS` is `0`, so only the `pcfb-refresh` CronJob builds a model. | `/api/model`, `/api/predict` and `/api/rankings` fail or return empty while `/api/health` is OK. This happens after a rebuild or a failed refresh job. *(source: `deploy/charts/pcfb/templates/cronjob.yaml`)* |
| Stale or wrong `DATABASE_URL`, `CFBD_API_KEY` or `ADMIN_TOKEN`, for example after a Neon password reset or a Secret Manager change. The ExternalSecret only refreshes every hour. | Data endpoints error while health stays green. The refresh job fails if CFBD auth breaks. *(source: `deploy/charts/pcfb/templates/externalsecret.yaml`)* |
| Bad deploy. Every merge to `main` publishes a new SHA to `env/test`, and ArgoCD deploys it. | Burn starts right after a change to `origin/env/test:DEPLOYED_SHA`. *(source: `.github/workflows/deploy.yml`)* |
| Cloudflare Tunnel token invalid or cloudflared down. | Site unreachable from outside while the pods in `pcfb-test` are healthy. *(source: `docs/platform.md`)* |

## Recovery

- Preempted VM: wait. The managed instance group recreates it and it rejoins as the same node. Confirm with `kubectl get nodes`. No rebuild is needed if only the VMs were lost. *(source: `docs/platform.md`)*
- Missing data or model: run a refresh job now with `kubectl create job -n pcfb-test refresh-$(date +%s) --from=cronjob/pcfb-refresh`. The job deadline is 1800 s and the CronJob forbids concurrent runs. *(source: `docs/platform.md`)*
- Secrets: fix the value (`put <name>`, or `./scripts/sync-secrets.sh neon test` for the database URL). Then run `kubectl annotate externalsecret -n pcfb-test pcfb-secrets force-sync=$(date +%s) --overwrite` and `kubectl rollout restart -n pcfb-test deploy/backend`. *(source: `docs/platform.md`)*
- Tunnel token: run `./scripts/sync-secrets.sh tunnel`, then `kubectl annotate externalsecret -n cloudflared tunnel-token force-sync=$(date +%s) --overwrite` and `kubectl rollout restart -n cloudflared deploy/cloudflared`. *(source: `docs/platform.md`)*
- Bad deploy on test: revert the change through a PR to the protected `main` branch. Merging redeploys test. Do not force-push. *(source: `CLAUDE.md`)*
- Do not promote to prod while test is burning. `promote-prod.yml` promotes whatever SHA is running on test. *(source: `.github/workflows/promote-prod.yml`)*

## Escalation

1. Service owner: camdenrogers
2. Platform on-call, if the cause is infrastructure (nodes, cluster, network)

---
*Generated by opfactory from `operability/service.yaml`. Add service-specific detail below this line;
it is kept when the factory re-runs.*
