#!/usr/bin/env python3
"""Part 1a - deploy and manage Cats vs Dogs on Kubernetes.

Sequence follows the question paper exactly:
  1. Deployment with two replicas
  2. Service to expose it
  3. CPU/memory requests and limits
  4. Scale two -> four replicas
  5. Update to a new image version, rolling update
  6. Verify status and prove the app is reachable
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, EVIDENCE, PtyRunner, write_sessions

PART = "part1a"
NS = "cats-dogs"
APP_URL = "http://localhost:30081"
SHOTS = EVIDENCE / PART / "screenshots"


def reset_namespace():
    print("Resetting namespace for a clean, reproducible run...")
    subprocess.run(["kubectl", "delete", "namespace", NS, "--ignore-not-found", "--wait=true"],
                   check=True)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    for old in SHOTS.glob("*.png"):
        old.unlink()
    reset_namespace()
    sessions = []

    # ---- 1a.1 Deployment: two replicas -------------------------------------------------
    s1 = PtyRunner(PART, "1a-1-deployment", "Create a Deployment with two replicas", 2)
    s1.run("cat k8s/1a/00-namespace.yaml", note="the namespace that holds every object in Part 1a")
    s1.run("kubectl apply -f k8s/1a/00-namespace.yaml")
    s1.run("cat k8s/1a/01-deployment.yaml", note="the Deployment: 2 replicas, probes, resource requests/limits")
    s1.run("kubectl apply -f k8s/1a/01-deployment.yaml")
    s1.run(f"kubectl -n {NS} rollout status deployment/cats-dogs --timeout=120s")
    s1.run(f"kubectl -n {NS} get deployments,replicasets,pods -o wide")
    s1.run(f"kubectl -n {NS} describe deployment cats-dogs | sed -n '1,40p'")
    s1.run(f"kubectl -n {NS} logs -l app=cats-dogs --tail=6 --prefix")
    sessions.append(s1.save())

    # ---- 1a.2 Service -----------------------------------------------------------------
    s2 = PtyRunner(PART, "1a-2-service", "Expose the application with a Service", 1)
    s2.run("cat k8s/1a/02-service.yaml", note="NodePort Service: port 80 -> pod 8080, published on 30081")
    s2.run("kubectl apply -f k8s/1a/02-service.yaml")
    time.sleep(2)
    s2.run(f"kubectl -n {NS} get service cats-dogs -o wide")
    s2.run(f"kubectl -n {NS} get endpointslices -l kubernetes.io/service-name=cats-dogs -o wide")
    s2.run(f"kubectl -n {NS} describe service cats-dogs")
    s2.run(f"curl -sS --retry 5 --retry-connrefused --retry-all-errors -o /dev/null -w 'GET {APP_URL}/  -> HTTP %{{http_code}}\\n' {APP_URL}/")
    s2.run(f"curl -sS --retry 5 --retry-connrefused --retry-all-errors {APP_URL}/api/info | python3 -m json.tool")
    s2.shot(str(SHOTS / "1a-2-service-browser.png"), f"{APP_URL}/", "http://localhost:30081/")
    sessions.append(s2.save())

    # ---- 1a.3 Resource requests and limits ---------------------------------------------
    s3 = PtyRunner(PART, "1a-3-resources", "Configure CPU and memory requests and limits", 1)
    s3.run(f"kubectl -n {NS} get deployment cats-dogs -o jsonpath='{{range .spec.template.spec.containers[*]}}{{.name}}: requests={{.resources.requests}} limits={{.resources.limits}}{{\"\\n\"}}{{end}}'")
    s3.run(f"kubectl -n {NS} get pods -l app=cats-dogs -o custom-columns='POD:.metadata.name,CPU_REQ:.spec.containers[0].resources.requests.cpu,MEM_REQ:.spec.containers[0].resources.requests.memory,CPU_LIM:.spec.containers[0].resources.limits.cpu,MEM_LIM:.spec.containers[0].resources.limits.memory'",
           note="every replica carries the same requests and limits")
    s3.run(f"kubectl -n {NS} describe pod -l app=cats-dogs | grep -E 'cpu|memory' | head -8")
    sessions.append(s3.save())

    # ---- 1a.4 Scale two -> four --------------------------------------------------------
    s4 = PtyRunner(PART, "1a-4-scale", "Scale the application from two to four replicas", 1)
    s4.run(f"kubectl -n {NS} get deployment cats-dogs", note="before scaling")
    s4.run(f"kubectl -n {NS} scale deployment cats-dogs --replicas=4")
    s4.run(f"kubectl -n {NS} rollout status deployment/cats-dogs --timeout=120s")
    s4.run(f"kubectl -n {NS} get deployment cats-dogs")
    s4.run(f"kubectl -n {NS} get pods -l app=cats-dogs -o wide")
    sessions.append(s4.save())

    # ---- 1a.5 Rolling update to a new image version ------------------------------------
    s5 = PtyRunner(PART, "1a-5-rollout", "Update to a new image version with a rolling update", 1)
    s5.run(f"kubectl -n {NS} get deployment cats-dogs -o jsonpath='current image: {{.spec.template.spec.containers[0].image}}{{\"\\n\"}}'")
    s5.run("cat k8s/1a/03-deployment-v2.yaml", note="only the image tag and APP_VERSION change; replicas stays at 4")
    s5.run("kubectl apply -f k8s/1a/03-deployment-v2.yaml")
    s5.run(f"kubectl -n {NS} rollout status deployment/cats-dogs --timeout=120s", note="maxUnavailable=0 keeps every request served")
    s5.run(f"kubectl -n {NS} get replicasets -o wide")
    s5.run(f"kubectl -n {NS} rollout history deployment/cats-dogs")
    sessions.append(s5.save())

    # ---- 1a.6 Verify status and accessibility ------------------------------------------
    s6 = PtyRunner(PART, "1a-6-verify", "Verify the deployment and prove the app is reachable", 1)
    s6.run(f"kubectl -n {NS} get deployments")
    s6.run(f"kubectl -n {NS} get pods -o wide")
    s6.run(f"for i in 1 2 3 4 5 6; do curl -sS --retry 5 --retry-connrefused --retry-all-errors http://localhost:30081/api/info | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"served by\",d[\"hostname\"],\"version\",d[\"version\"])'; done",
           note="six requests spread across the four v2 replicas")
    s6.run(f"curl -sS --retry 5 --retry-connrefused --retry-all-errors -o /dev/null -w 'GET /            -> HTTP %{{http_code}}\\n' {APP_URL}/")
    s6.run(f"curl -sS --retry 5 --retry-connrefused --retry-all-errors -o /dev/null -w 'GET /healthz     -> HTTP %{{http_code}}\\n' {APP_URL}/healthz")
    s6.run(f"curl -sS --retry 5 --retry-connrefused --retry-all-errors -o /dev/null -w 'GET /metrics     -> HTTP %{{http_code}}\\n' {APP_URL}/metrics")
    s6.shot(str(SHOTS / "1a-6-final-browser.png"), f"{APP_URL}/", "http://localhost:30081/")
    s6.shot(str(SHOTS / "1a-6-api-info.png"), f"{APP_URL}/api/info", "http://localhost:30081/api/info")
    sessions.append(s6.save())

    write_sessions(PART, sessions)


if __name__ == "__main__":
    main()
