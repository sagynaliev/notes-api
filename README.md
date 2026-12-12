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

## How to deploy

Prerequisites: a working Kubernetes cluster selected in `kubectl`, and
Argo CD installed and ready in namespace `argocd`. For a local Kind
cluster, start Docker Desktop first.

```bash
kubectl config current-context
kubectl get nodes
kubectl get pods -n argocd
```

If Argo CD is not installed, follow its
[official installation guide](https://argo-cd.readthedocs.io/en/stable/getting_started/).

CI builds and smoke-tests `linux/amd64` and `linux/arm64` images on their
native runners, scans both, and publishes their combined image under the
full commit SHA only on a successful push to `main`. Pull requests test
both platforms without publishing images.

Before deploying a new version:
1. Wait for that `main` commit's CI publication to succeed.
2. Check its tag with
   `docker buildx imagetools inspect ghcr.io/sagynaliev/notes-api:<full-commit-SHA>`.
3. Set `spec.template.spec.containers[0].image` in
   `k8s/deployment.yaml` to that published full SHA, commit the manifest
   change on a branch, and merge its pull request into `main`.
   Changing CI alone does not update running Pods. The manifest commit
   may reference an earlier published application commit.

The Deployment also requires Secret `app-secret`, key `API_KEY`, in
namespace `default`. Check for it with
`kubectl -n default get secret app-secret -o name`. Only if it is absent,
create a local practice key:

```bash
kubectl -n default create secret generic app-secret --from-literal=API_KEY="$(openssl rand -hex 32)"
```

Never commit the Secret or its value. Register the Application:

```bash
kubectl apply -f argocd/application.yaml
kubectl get application notes -n argocd
```

Argo CD follows `main`, reads `k8s/`, and automatically applies the
ConfigMap, Deployment and Service into `default`. Wait for `Synced`
and `Healthy`, then verify the rollout and the deployed image:

```bash
kubectl -n default rollout status deployment/notes --timeout=120s
kubectl -n default get pods -l app=notes
kubectl -n default get deployment notes -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'
kubectl -n default port-forward service/notes 18081:80
```

Keep port-forward running. In another terminal, both requests should
return HTTP 200:

```bash
curl -i http://localhost:18081/healthz
curl -i http://localhost:18081/metrics
```

If an existing practice Application follows `final-prep`, applying the
`main` version of `argocd/application.yaml` switches it back to `main`.
Do this only after its pinned image is published and supports the cluster
architecture. Roll back with the Git procedure below.

### Monitor the Kubernetes deployment

The default monitoring stack below runs a separate Compose app. To show
metrics from Kubernetes instead, keep this port-forward running:

```bash
kubectl -n default port-forward --address 0.0.0.0 service/notes 18081:80
```

This temporary binding is reachable on the local network; stop it when
the demo ends. In another terminal start only the monitoring services:

```bash
docker compose -f monitoring/compose.yaml -f monitoring/compose.k8s.yaml up -d --no-deps --force-recreate prometheus grafana
```

Check http://localhost:9090/targets for job `app` at
`host.docker.internal:18081` with state UP, then open
http://localhost:3000/d/notes-api-red. This monitors the single Pod
selected by port-forward, not every replica. Restart port-forward after
a rollout replaces that Pod.

For the Argo CD UI, keep a separate terminal running:

```bash
kubectl -n argocd port-forward service/argocd-server 18082:443
```

Open https://localhost:18082 and verify `notes` is Synced and Healthy
on `main`. The manifest revision can differ from the application's
build SHA: verify the full image tag in the Deployment and Pods against
the successful CI publication.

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
