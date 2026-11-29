# pcfb-backend: not-reporting (test)

- **Severity:** page · **Owner:** camdenrogers · **Tier:** tier-2
- **Dashboard:** "pcfb-backend (test)" in Grafana, folder "pcfb-backend (test)"

## What fired

Grafana has received no telemetry from `pcfb-backend` in test for 10m. The
OpenTelemetry SDK exports metrics every 60 seconds even with no traffic, so this means the process is
down or can't reach the telemetry backend, not that the service is idle.

This alert covers outages the SLOs can't see: a process that isn't running records no failed
requests, so no error budget is spent.

## First checks

1. Check the telemetry backend's status page. If ingest is degraded, every service alerts at once.
2. Check the workload in test: `kubectl get pods` and `kubectl describe pod` for restarts, crash loops, image pull errors or pending pods.
3. Check the nodes: `kubectl get nodes`. A missing or just-created node means it was lost or replaced.
4. If the service is running but nothing arrives, look for OTLP export errors in its logs: 401/403 means the credentials are missing or rotated; timeouts mean egress is blocked.

From this service's repo:

- Confirm whether the site is actually down: load `https://test.probablycollegefootball.com`. If it serves, suspect telemetry export rather than the app. *(source: `docs/platform.md`)*
- Telemetry goes over OTLP to `https://otel-gateway-616934697611.us-central1.run.app` every 60 s. The `otel-exporter-otlp-headers` secret is `optional: true`. If it is missing, pods still start but export can fail silently. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)*
- Check both nodes: `kubectl get nodes`. If `./scripts/tunnel.sh` fails with `no server instance found`, the pcfb-server Spot VM is down and nothing can be scheduled. *(source: `scripts/tunnel.sh`)*
- Check ArgoCD sync and health of the test app: `kubectl get applications -n argocd`. *(source: `docs/platform.md`)*
- Public traffic flows Cloudflare edge → cloudflared (namespace `cloudflared`) → frontend → backend. Backend only accepts traffic from frontend pods. *(source: `deploy/charts/pcfb/templates/networkpolicy.yaml`)*

## Likely causes

| Cause | What you'd see |
|---|---|
| Process crashed or restarting | Restarts on the platform; errors in the previous run's logs |
| Host or node lost (e.g. spot preemption) | Node missing or recently recreated |
| Telemetry export failing | Service healthy, export errors in its logs |
| Telemetry backend incident | Every service silent at once |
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
