#!/usr/bin/env python3
"""Part 1b - automation and configuration without touching the image.

  1. A one-time Job
  2. A scheduled CronJob (cleanup)
  3. A ConfigMap injected into the Pod
  4. A Secret made available securely
  5. A Helm chart, with an upgrade after changing a value
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, EVIDENCE, PtyRunner, PortForward, write_sessions

PART = "part1b"
NS = "cats-dogs"
HELM_NS = "cats-dogs-helm"
APP_URL = "http://localhost:30081"
SHOTS = EVIDENCE / PART / "screenshots"


def sh(cmd, check=True, timeout=600):
    return subprocess.run(cmd, shell=True, cwd=str(ROOT), check=check,
                          capture_output=True, text=True, timeout=timeout)


def wait_for_cron_run(label: str, timeout: int = 90) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = subprocess.run(
            ["kubectl", "-n", NS, "get", "jobs", "-l", f"app={label}",
             "-o", "jsonpath={.items[-1].status.succeeded}"],
            capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip() == "1":
            return True
        time.sleep(3)
    return False


def baseline():
    """Rebuild the Part 1a state so this part is reproducible on its own."""
    print("Rebuilding the Part 1a baseline for a clean Part 1b run...")
    sh(f"kubectl delete namespace {NS} --ignore-not-found --wait=true")
    sh(f"kubectl apply -f k8s/1a/00-namespace.yaml -f k8s/1a/03-deployment-v2.yaml -f k8s/1a/02-service.yaml")
    sh(f"kubectl -n {NS} rollout status deploy/cats-dogs --timeout=120s")
    sh(f"kubectl delete namespace {HELM_NS} --ignore-not-found --wait=true", check=False)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    for old in SHOTS.glob("*.png"):
        old.unlink()
    baseline()
    sessions = []

    # ---- 1b.3 ConfigMap (and the Redis that makes shared state real) --------------------
    s1 = PtyRunner(PART, "1b-1-configmap", "Create a ConfigMap and inject it into the Pod", 1)
    s1.run("cat k8s/1b/03-configmap.yaml", note="non-sensitive configuration that lives outside the image")
    s1.run("kubectl apply -f k8s/1b/03-configmap.yaml")
    s1.run(f"kubectl -n {NS} get configmap cats-dogs-config")
    s1.run(f"kubectl -n {NS} describe configmap cats-dogs-config")
    s1.run("cat k8s/1b/02-redis.yaml", note="a shared store, so every replica agrees on the vote counts")
    s1.run("kubectl apply -f k8s/1b/02-redis.yaml")
    s1.run(f"kubectl -n {NS} rollout status deployment/redis --timeout=90s")
    sessions.append(s1.save())

    # ---- 1b.4 Secret -------------------------------------------------------------------
    s2 = PtyRunner(PART, "1b-2-secret", "Create a Secret and make it available securely", 1)
    s2.run("cat k8s/1b/04-secret.yaml", note="sample placeholder credentials, injected with secretKeyRef, never baked into the image")
    s2.run("kubectl apply -f k8s/1b/04-secret.yaml")
    s2.run(f"kubectl -n {NS} get secret cats-dogs-db")
    s2.run(f"kubectl -n {NS} describe secret cats-dogs-db", note="describe shows the keys and byte counts, not the values")
    sessions.append(s2.save())

    # ---- ConfigMap + Secret injection, proven inside the Pod and the browser ------------
    s3 = PtyRunner(PART, "1b-3-inject", "Inject the ConfigMap and Secret into the application", 1)
    s3.run("cat k8s/1b/05-deployment-with-config.yaml", note="envFrom the ConfigMap, secretKeyRef for the credential")
    s3.run("kubectl apply -f k8s/1b/05-deployment-with-config.yaml")
    s3.run(f"kubectl -n {NS} rollout status deployment/cats-dogs --timeout=120s")
    s3.run(
        f'POD=$(kubectl -n {NS} get pod -l app=cats-dogs --sort-by=.metadata.creationTimestamp -o jsonpath="{{.items[-1].metadata.name}}") && '
        'echo "pod: $POD" && '
        'kubectl -n ' + NS + ' exec "$POD" -- sh -c '
        '\'echo "TITLE=$TITLE"; echo "THEME_COLOR=$THEME_COLOR"; echo "VOTE_OPTIONS=$VOTE_OPTIONS"; '
        'echo "DB_USER=$DB_USER"; echo "DB_PASSWORD=<hidden> len=${#DB_PASSWORD} sha256=$(printf %s "$DB_PASSWORD" | sha256sum | cut -c1-12)"\'',
        note="inside the container: ConfigMap values and the Secret (password never printed)")
    s3.run(f"curl -sS --retry 5 --retry-all-errors {APP_URL}/api/info | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"title   :\",d[\"title\"]);print(\"theme   :\",d[\"theme\"]);print(\"options :\",[o[\"id\"] for o in d[\"options\"]]);print(\"storage :\",d[\"storage\"])'")
    s3.shot(str(SHOTS / "1b-3-config-injected.png"), f"{APP_URL}/", f"{APP_URL}/ (ConfigMap title, theme, 3 options)")
    sessions.append(s3.save())

    # ---- 1b.1 Job ----------------------------------------------------------------------
    s4 = PtyRunner(PART, "1b-4-job", "Create a one-time Job and verify completion", 1)
    s4.run(f"curl -sS --retry 5 --retry-all-errors {APP_URL}/api/reset >/dev/null", note="start from zero votes so the seed is visible")
    s4.run("cat k8s/1b/06-job.yaml", note="a background task: wait for the app, seed votes, print the result")
    s4.run("kubectl apply -f k8s/1b/06-job.yaml")
    s4.run(f"kubectl -n {NS} wait --for=condition=complete job/cats-dogs-seed --timeout=90s")
    s4.run(f"kubectl -n {NS} get jobs,pods -o wide | sed -n '1,12p'")
    s4.run(f"kubectl -n {NS} logs job/cats-dogs-seed")
    sessions.append(s4.save())

    # ---- 1b.2 CronJob ------------------------------------------------------------------
    s5 = PtyRunner(PART, "1b-5-cronjob", "Create a CronJob and verify a scheduled run", 1)
    s5.run("cat k8s/1b/07-cronjob.yaml", note="every minute: reset the vote counters (a data-cleanup task)")
    s5.run("kubectl apply -f k8s/1b/07-cronjob.yaml")
    s5.run(f"kubectl -n {NS} get cronjob cats-dogs-cleanup")
    ok = wait_for_cron_run("cats-dogs-cleanup", 90)
    s5.run(f"kubectl -n {NS} get cronjob,jobs -l app=cats-dogs-cleanup", allow_fail=not ok,
           note="the scheduler created a Job by itself" if ok else "no scheduled run observed")
    s5.run(
        f'J=$(kubectl -n {NS} get jobs -l app=cats-dogs-cleanup --sort-by=.metadata.creationTimestamp -o jsonpath="{{.items[-1].metadata.name}}") && '
        'echo "inspecting $J" && kubectl -n ' + NS + ' logs "job/$J"')
    sessions.append(s5.save())

    # ---- 1b.5 Helm install and upgrade -------------------------------------------------
    s6 = PtyRunner(PART, "1b-6-helm", "Package and deploy with Helm, then upgrade a value", 2)
    s6.run("ls helm/cats-dogs helm/cats-dogs/templates")
    s6.run("helm lint helm/cats-dogs")
    s6.run(f"helm install showdown helm/cats-dogs --namespace {HELM_NS} --create-namespace", timeout=240)
    s6.run(f"helm list --namespace {HELM_NS}")
    s6.run(f"kubectl -n {HELM_NS} get deploy,svc,job,cronjob")
    s6.run(
        f"helm upgrade showdown helm/cats-dogs --namespace {HELM_NS} --reuse-values "
        "--set replicaCount=3 --set config.title='Cats vs Dogs (Helm upgrade)'",
        note="change one value: replicaCount 2 -> 3, and a new title", timeout=240)
    s6.run(f"helm history showdown --namespace {HELM_NS}")
    s6.run(f"kubectl -n {HELM_NS} rollout status deploy/showdown-cats-dogs --timeout=120s")
    s6.run(f"kubectl -n {HELM_NS} get pods -l app=cats-dogs -o wide")
    pf = PortForward(HELM_NS)
    try:
        pf.start("svc/showdown-cats-dogs", 18085, 80)
        s6.run("curl -sS --retry 5 --retry-all-errors http://localhost:18085/api/info | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"helm release title:\",d[\"title\"],\"version\",d[\"version\"])'")
        s6.shot(str(SHOTS / "1b-6-helm-upgraded.png"), "http://localhost:18085/",
                "http://localhost:18085/ (Helm release after upgrade)")
    finally:
        pf.stop()
    sessions.append(s6.save())

    write_sessions(PART, sessions)


if __name__ == "__main__":
    main()
