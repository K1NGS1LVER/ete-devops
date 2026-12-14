# ETE - Cats vs Dogs on Kubernetes: CI/CD, packaging and monitoring

End Trimester Examination practical work (MCA523-5, DevOps). The application is **Cats vs Dogs**
(the Showdown voting app), deployed, packaged, shipped by a pipeline and observed.

## Layout

| Path | What it is |
| --- | --- |
| `app/` | The Cats vs Dogs app (Python stdlib) with a dependency-free Prometheus `/metrics` endpoint |
| `k8s/1a/` | Part 1a: Deployment, Service, resources, scaling, rolling update |
| `k8s/1b/` | Part 1b: ConfigMap, Secret, Job, CronJob, Redis |
| `helm/cats-dogs/` | The Helm chart |
| `k8s/2a/` | Jenkins controller, RBAC and Service |
| `Jenkinsfile` | The CI/CD pipeline (build, test, push, deploy, verify) |
| `part2a/` | Jenkins controller and agent images + configuration as code |
| `k8s/monitoring/` | Prometheus, Alertmanager, Grafana, kube-state-metrics, node-exporter |
| `part3/` | The Node.js app, Dockerfile, Compose file and GitHub Actions workflow |
| `scripts/` | Reproducible evidence capture (real PTY + xterm + Playwright) |
| `kind/` | The kind cluster definition |

## Quick reproduction

```sh
# cluster + app
kind create cluster --config kind/cluster.yaml
docker build -t catsdogs:1.0.0 app && docker build -t catsdogs:2.0.0 app
kind load docker-image --name ete catsdogs:1.0.0 catsdogs:2.0.0
kubectl apply -f k8s/1a/00-namespace.yaml -f k8s/1a/01-deployment.yaml -f k8s/1a/02-service.yaml

# evidence
python3 scripts/run_part1a.py && node scripts/render_terminal.mjs part1a
python3 scripts/run_part1b.py && node scripts/render_terminal.mjs part1b
```
