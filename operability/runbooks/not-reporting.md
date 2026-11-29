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

- Get cluster access. Run `./scripts/tunnel.sh` and leave it running. In a second shell run `./scripts/kubeconfig.sh`, then `export KUBECONFIG=~/.kube/pcfb.yaml`. *(source: `docs/platform.md`)*
- `kubectl get nodes`: both `pcfb-server` and `pcfb-agent` should be Ready. If the API is unreachable, the server Spot VM is likely preempted. In a simulated preemption the API was down for about 2 min 15 s. *(source: `docs/platform.md`)*
- `kubectl get applications -n argocd` to check the sync and health of the test app. *(source: `docs/platform.md`)*
- Check the backend: `kubectl get pods -n pcfb-test`, then `kubectl logs -n pcfb-test deploy/backend`. There is 1 replica. The startup probe allows 24 x 5 s before restarts begin. *(source: `deploy/charts/pcfb/templates/backend.yaml`)*
- Check telemetry auth: `kubectl get externalsecret -n pcfb-test otel-exporter-otlp-headers`. The header secret is `optional: true`, so the pod still starts without it, but OTLP export to the gateway can fail. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)*
- Metrics export every 60 s (`OTEL_METRIC_EXPORT_INTERVAL=60000`), so expect at least a minute of lag before the heartbeat clears. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)*

## Likely causes

| Cause | What you'd see |
|---|---|
| Process crashed or restarting | Restarts on the platform; errors in the previous run's logs |
| Host or node lost (e.g. spot preemption) | Node missing or recently recreated |
| Telemetry export failing | Service healthy, export errors in its logs |
| Telemetry backend incident | Every service silent at once |
| Spot preemption of a node, or no Spot capacity in us-central1-a | Nodes NotReady or the k3s API unreachable; all pods offline while the single server is down *(source: `docs/platform.md`)* |
| No trained model or empty data: in k8s `AUTO_BOOTSTRAP=false` and `REFRESH_INTERVAL_HOURS=0`, so only the `pcfb-refresh` CronJob loads data | `/api/model` has no active run; predict and rankings fail while `/api/health` stays green *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)* |
| Refresh job failing (CFBD API errors, bad `CFBD_API_KEY`, or the 1800 s deadline exceeded) | Failed `pcfb-refresh` jobs in `kubectl get jobs -n pcfb-test`; stale data in `/api/model` *(source: `deploy/charts/pcfb/templates/cronjob.yaml`)* |
| Stale or invalid `DATABASE_URL` / `CFBD_API_KEY` from Secret Manager (ExternalSecret refreshes every 1h) | Backend logs show DB connection or auth errors after a rotation *(source: `deploy/charts/pcfb/templates/externalsecret.yaml`)* |
| Missing `opfactory-ingest-key`, so the OTLP header secret is not built | Heartbeat alert fires while the API responds normally *(source: `deploy/charts/pcfb/templates/otel-externalsecret.yaml`)* |
| Bad commit merged to `main` and auto-published to `env/test` | `DEPLOYED_SHA` on `env/test` changed just before the burn started *(source: `.github/workflows/deploy.yml`)* |

## Recovery

- Reload data and retrain now: `kubectl create job -n pcfb-test refresh-$(date +%s) --from=cronjob/pcfb-refresh`. *(source: `docs/platform.md`)*
- Re-sync secrets and restart the backend: `kubectl annotate externalsecret -n pcfb-test pcfb-secrets force-sync=$(date +%s) --overwrite`, then `kubectl rollout restart -n pcfb-test deploy/backend`. *(source: `docs/platform.md`)*
- If the DB URL is bad: reset the `pcfb` role password in Neon, run `./scripts/sync-secrets.sh neon test`, then apply to pods as above. *(source: `docs/platform.md`)*
- After a preemption, wait. The managed instance group recreates the VM and it rejoins as the same node. If the zone has no Spot capacity, it stays down until capacity returns. *(source: `docs/platform.md`)*
- For a bad deploy, revert through a PR to `main`. `main` is protected, and merging redeploys test. *(source: `CLAUDE.md`)*

## Escalation

1. Service owner: camdenrogers
2. Platform on-call, if the cause is infrastructure (nodes, cluster, network)

---
*Generated by opfactory from `operability/service.yaml`. Add service-specific detail below this line;
it is kept when the factory re-runs.*
