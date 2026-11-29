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

- Open the IAP tunnel in one terminal and leave it running: `./scripts/tunnel.sh`. If it prints `no server instance found`, the server VM is down (Spot preemption). *(source: `scripts/tunnel.sh`)*
- In a second terminal, run `./scripts/kubeconfig.sh` (first time or after a rebuild), then `export KUBECONFIG=~/.kube/pcfb.yaml` and `kubectl get nodes`. *(source: `docs/platform.md`)*
- Check ArgoCD sync and health: `kubectl get applications -n argocd`. *(source: `docs/platform.md`)*
- Check the app pods: `kubectl get pods -n pcfb-test`. There is 1 backend replica. Liveness, readiness and startup probes all hit `/api/health`, which never queries the database, so a pod can be Ready while Neon is broken. *(source: `deploy/charts/pcfb/templates/backend.yaml`)*
- Check that the `otel-exporter-otlp-headers` secret exists in the namespace: `kubectl get secret -n pcfb-test otel-exporter-otlp-headers`. It is mounted with `optional: true`, so the pod starts without it but cannot authenticate to the OTLP gateway. *(source: `deploy/charts/pcfb/templates/_helpers.tpl`)*
- Check that cloudflared is running: `kubectl get pods -n cloudflared`. All public traffic enters through the Cloudflare Tunnel, and the frontend only accepts ingress from the cloudflared namespace. *(source: `deploy/charts/pcfb/templates/networkpolicy.yaml`)*

## Likely causes

| Cause | What you'd see |
|---|---|
| Process crashed or restarting | Restarts on the platform; errors in the previous run's logs |
| Host or node lost (e.g. spot preemption) | Node missing or recently recreated |
| Telemetry export failing | Service healthy, export errors in its logs |
| Telemetry backend incident | Every service silent at once |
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
