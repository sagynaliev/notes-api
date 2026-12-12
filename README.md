# Notes API

A small HTTP Notes API built with Python and Flask.

## What it does

The service allows users to check its health, view notes, and create notes.

## How to run

Run the service with:

    ./scripts/run.sh

The service listens on port 8080 by default.

You can use another port with the PORT environment variable:

    PORT=9000 ./scripts/run.sh

## How to test

Run the tests with:

    ./scripts/test.sh

The tests should finish with TESTS: 3/3.

## Endpoints

- `GET /` - service information
- `GET /healthz` - health check
- `GET /notes` - list all notes
- `POST /notes` - create a new note

## Rollback

Argo CD deploys what is on the `main` branch, from the `k8s` folder.
To roll back, undo the commit that deployed the bad version, with a new commit:

    git log --oneline -- k8s/deployment.yaml
    git revert <commit>
    git push

Argo CD deploys the previous version within three minutes. Do not use
`kubectl rollout undo`: self-heal would put the bad version back.


## Monitoring — M6

Start the local monitoring stack:

```bash
docker compose -f monitoring/compose.yaml up -d --build
```

- Application metrics: http://localhost:8080/metrics
- Prometheus target health: http://localhost:9090/targets (job `app` should be UP)
- Grafana dashboard: http://localhost:3000/d/notes-api-red (local anonymous access)

If Docker Desktop reports `operation not permitted` when mounting this repository
from macOS's protected Documents folder, run an identical temporary copy instead:

```bash
monitoring_dir=$(mktemp -d /private/tmp/inf345-monitoring.XXXXXX)
cp -R app monitoring dashboards Dockerfile requirements.txt .dockerignore "$monitoring_dir/"
docker compose -f "$monitoring_dir/monitoring/compose.yaml" up -d --build
```

Keep `monitoring_dir` in that terminal for later recreation or cleanup commands.
This avoids changing macOS privacy settings. Git and the marker still use the
original project repository.

The four panels show requests per second by route, the fraction of 5xx responses,
p95 request duration in seconds, and whether Prometheus can reach the service.
Generate traffic to see the rate and latency panels move:

```bash
for i in $(seq 1 300); do curl -s http://localhost:8080/healthz > /dev/null; done
for i in $(seq 1 30); do curl -s http://localhost:8080/nope > /dev/null; done
```

`dashboards/notes.json` is the dashboard source. Grafana provisions it with the
fixed `prometheus` data source UID. Recreate Grafana to verify it survives:

```bash
docker compose -f monitoring/compose.yaml up -d --force-recreate grafana
```

The Python client records `http_requests_total{method,route,code}` and
`http_request_duration_seconds{method,route}`. Route labels use Flask's matched
route template; unknown URLs share `unmatched`. Request logs are JSON on stdout.
Kubernetes scrape annotations are strings on `spec.template.metadata.annotations`,
with port `8080` and path `/metrics`. The Deployment image remains SHA-pinned;
after publishing the metrics-enabled image, deploy its SHA to enable metrics in
the cluster as well. The M6 workflow tests the current commit's built image.

The `M6` pull-request workflow runs the instructor's full marker, including
real traffic, bounded label cardinality, Prometheus scraping, dashboard queries,
and the Week 11 Terraform checks. To run the local checks (with the lab
repositories next to this project):

```bash
.venv/bin/python ../week12-assignment/mark_m6.py --path . \
  --url http://localhost:8080 --tool terraform \
  --check-iac ../assignment/check_iac.py
```

The marker reads committed files; commit first. Without a local Prometheus
binary, its live scrape check is reported as not checked. The GitHub `M6` job
has the required Linux tools and runs all four blocks.

Stop only this monitoring stack when finished:

```bash
docker compose -f monitoring/compose.yaml down
```

## How to deploy

Prerequisites: Docker Desktop running, kubectl and Kind installed, a
Kind cluster named `inf345`, and Argo CD installed and ready in namespace
`argocd`. Check the selected cluster before deploying:

```bash
kubectl config current-context
kubectl get nodes
kubectl get pods -n argocd
```

### Local practice on the final-prep branch

This branch uses the local `notes-api:final-prep` image. Build and load it
into Kind before syncing:

```bash
docker build --platform linux/arm64 -t notes-api:final-prep .
kind load docker-image notes-api:final-prep --name inf345
```

Use `linux/amd64` instead if the cluster nodes use amd64.

The Deployment requires Secret `app-secret` with key `API_KEY` in namespace
`default`. Only if that Secret does not already exist, create a random
practice key locally:

```bash
kubectl -n default create secret generic app-secret --from-literal=API_KEY="$(openssl rand -hex 32)"
```

Never commit the Secret or its value.

Register the Argo CD Application:

```bash
kubectl apply -f argocd/application.yaml
kubectl get application notes -n argocd
```

The Application follows `final-prep`, reads `k8s/`, and automatically
syncs the ConfigMap, Deployment and Service into namespace `default`.
Wait for `Synced` and `Healthy`, then verify:

```bash
kubectl -n default rollout status deployment/notes --timeout=120s
kubectl -n default get pods -l app=notes
kubectl -n default port-forward service/notes 18081:80
```

Keep port-forward running. In another terminal:

```bash
curl -i http://localhost:18081/healthz
curl -i http://localhost:18081/metrics
```

Both endpoints should return HTTP 200.

This local practice image is not published by CI. For the final
CI-to-GHCR deployment chain, use a published full commit-SHA image
compatible with the cluster architecture. Argo CD must follow the
intended branch. Reverting a deployment commit and pushing that revert
to the watched branch performs a GitOps rollback.
