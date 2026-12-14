#!/usr/bin/env python3
"""Part 2a - CI/CD with Jenkins.

  1. The pipeline is triggered by a push to GitHub (SCM polling, no manual click).
  2. It builds the app and its Docker image.
  3. It runs an automated test stage.
  4. It pushes the image to a registry.
  5. It deploys the new image to Kubernetes.
  6. The build is green and the new version is serving.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, EVIDENCE, PtyRunner, write_sessions

PART = "part2a"
JENKINS = "http://localhost:30080"
JOB = "cats-dogs-pipeline"
AUTH = ("admin", "admin")
APP_URL = "http://localhost:30081"
SHOTS = EVIDENCE / PART / "screenshots"


def jget(path: str):
    """GET a Jenkins API path with basic auth; JSON-decoded."""
    res = subprocess.run(
        ["curl", "-s", "-g", "-u", f"{AUTH[0]}:{AUTH[1]}", f"{JENKINS}{path}"],
        capture_output=True, text=True)
    try:
        return json.loads(res.stdout)
    except Exception:
        return {}


def last_build() -> dict:
    return jget(f"/job/{JOB}/api/json?tree=lastBuild[number,building,result]").get("lastBuild", {}) or {}


def wait_idle(timeout=300):
    end = time.time() + timeout
    while time.time() < end:
        lb = last_build()
        if lb and not lb.get("building"):
            return lb.get("number", 0)
        time.sleep(3)
    return last_build().get("number", 0)


def wait_for_new_build(pre: int, timeout=240) -> int:
    """Wait for Jenkins to start a build newer than `pre` by itself (SCM poll)."""
    end = time.time() + timeout
    while time.time() < end:
        lb = last_build()
        if lb.get("number", 0) > pre:
            return lb["number"]
        time.sleep(3)
    return 0


def wait_done(num: int, timeout=600) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        b = jget(f"/job/{JOB}/{num}/api/json?tree=number,building,result")
        if b and not b.get("building"):
            return b
        time.sleep(4)
    return jget(f"/job/{JOB}/{num}/api/json?tree=number,building,result")


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    for old in SHOTS.glob("*.png"):
        old.unlink()
    sessions = []

    # ---- Jenkins is deployed and configured as code ------------------------------------
    s1 = PtyRunner(PART, "2a-1-jenkins", "Jenkins controller, RBAC and configuration as code", 1)
    s1.run("cat k8s/2a/03-jenkins.yaml", note="the controller Deployment and NodePort Service")
    s1.run("kubectl -n cicd get deploy,svc,pods -o wide")
    s1.run("cat part2a/jenkins/casc/jenkins.yaml", note="admin user, Kubernetes cloud and the pipeline job, all from one file")
    s1.run(f"curl -s -g -u admin:admin '{JENKINS}/api/json?tree=jobs[name]' | python3 -m json.tool",
           note="the job exists because CasC created it, not a click in the UI")
    s1.run("cat Jenkinsfile", note="the pipeline itself: the build environment and every stage")
    s1.shot_auth(str(SHOTS / "2a-1-jenkins-job.png"), f"{JENKINS}/job/{JOB}/",
                 AUTH[0], AUTH[1], f"{JENKINS}/job/{JOB}/")
    sessions.append(s1.save())

    # ---- A push triggers the build automatically ---------------------------------------
    pre = wait_idle()
    s2 = PtyRunner(PART, "2a-2-auto-trigger", "Push a change and let Jenkins build it automatically", 2)
    s2.run("git remote -v && git log --oneline -1")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    s2.run(f'printf "CI run requested at {stamp}\\n" > ci-build.txt && cat ci-build.txt',
           note="a real change to the repository, so there is something to build")
    s2.run("git add -A && git -c commit.gpgsign=false commit -q -m 'ci: trigger the Cats vs Dogs pipeline' && git log --oneline -1")
    s2.run("git push", note="the push alone must start the build; nothing is clicked")
    print(f"Waiting for Jenkins to poll Git (previous build #{pre})...")
    num = wait_for_new_build(pre, timeout=240)
    cause = ""
    if num:
        for act in jget(f"/job/{JOB}/{num}/api/json?tree=actions[causes[shortDescription]]").get("actions", []):
            for c in act.get("causes", []):
                cause = c.get("shortDescription", cause)
    s2.run(f"curl -s -g -u admin:admin '{JENKINS}/job/{JOB}/api/json?tree=lastBuild[number,building,result]' | python3 -m json.tool",
           note=f"Jenkins started build #{num} on its own" if num else "no automatic build observed")
    sessions.append(s2.save())

    # ---- Wait for the build, show stages and console -----------------------------------
    s3 = PtyRunner(PART, "2a-3-pipeline", "The pipeline: validate, test, build, push, deploy, verify", 4)
    if num:
        result = wait_done(num)
        s3.run(f"curl -s -g -u admin:admin '{JENKINS}/job/{JOB}/{num}/api/json?tree=result,stages[name,status]' | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"result:\",d[\"result\"]);[print(\" \",s[\"status\"].ljust(12),s[\"name\"]) for s in d.get(\"stages\",[])]'")
        s3.run(f"curl -s -g -u admin:admin '{JENKINS}/job/{JOB}/{num}/consoleText' | grep -E 'commit |subject|compiles|healthz|vote test|metrics test|building kind-registry|pushed |digest |deploying|successfully rolled out|serving version|GET /|Finished' | tail -30",
               note="the console proves each stage did real work")
        s3.shot_auth(str(SHOTS / "2a-3-jenkins-build.png"), f"{JENKINS}/job/{JOB}/{num}/",
                     AUTH[0], AUTH[1], f"{JENKINS}/job/{JOB}/{num}/")
        s3.shot_auth(str(SHOTS / "2a-3-jenkins-console.png"), f"{JENKINS}/job/{JOB}/{num}/console",
                     AUTH[0], AUTH[1], f"{JENKINS}/job/{JOB}/{num}/console")
    else:
        s3.run("echo 'no build number captured'", allow_fail=True)
    sessions.append(s3.save())

    # ---- The new image is deployed and serving -----------------------------------------
    s4 = PtyRunner(PART, "2a-4-deploy-verify", "Verify the updated image is deployed and serving", 1)
    s4.run("kubectl -n cats-dogs get deployment cats-dogs -o jsonpath='image={.spec.template.spec.containers[0].image}{\"\\n\"}'")
    s4.run("kubectl -n cats-dogs get pods -l app=cats-dogs -o wide")
    s4.run(f"curl -sS --retry 5 --retry-all-errors {APP_URL}/api/info | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"serving version:\",d[\"version\"]);print(\"served by      :\",d[\"hostname\"])'",
           note="the version is the CI build that just ran")
    s4.run("curl -sS --retry 5 --retry-all-errors localhost:5001/v2/cats-dogs/tags/list | python3 -m json.tool",
           note="the image tag the pipeline pushed to the registry")
    s4.shot(str(SHOTS / "2a-4-app.png"), f"{APP_URL}/", f"{APP_URL}/ (deployed by Jenkins)")
    sessions.append(s4.save())

    write_sessions(PART, sessions)


if __name__ == "__main__":
    main()
