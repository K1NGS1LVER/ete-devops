/*
 * Part 2a - the Jenkins pipeline for Cats vs Dogs.
 *
 * The build environment is declared here, not in the UI: one throwaway Pod per build, a
 * `python` container for the app stages and a rootless `buildkit` container for the image.
 * There is no Docker daemon anywhere.
 *
 * Flow: Checkout -> Validate -> Test -> Build & Push -> Deploy -> Verify.
 * A green build means the image built here is the image now serving traffic.
 */
pipeline {
  agent {
    kubernetes {
      defaultContainer 'python'
      yaml '''
apiVersion: v1
kind: Pod
metadata:
  labels:
    app.kubernetes.io/name: cats-dogs-agent
spec:
  serviceAccountName: jenkins-agent
  securityContext:
    runAsUser: 1000
    runAsGroup: 1000
    fsGroup: 1000
    seccompProfile:
      type: Unconfined
  containers:
    - name: python
      image: kind-registry:5000/ete/agent:1.0.0
      imagePullPolicy: IfNotPresent
      command: ["cat"]
      tty: true
      workingDir: /home/jenkins/agent
      resources:
        requests: {cpu: 200m, memory: 256Mi}
        limits: {cpu: "2", memory: 1Gi}
    - name: buildkit
      image: kind-registry:5000/moby/buildkit:v0.25.0-rootless
      imagePullPolicy: IfNotPresent
      args:
        - --oci-worker-no-process-sandbox
        - --addr
        - tcp://127.0.0.1:1234
      workingDir: /home/jenkins/agent
      env:
        - name: BUILDKIT_HOST
          value: tcp://127.0.0.1:1234
      readinessProbe:
        exec:
          command: ["buildctl", "debug", "workers"]
        initialDelaySeconds: 3
        periodSeconds: 3
      resources:
        requests: {cpu: 200m, memory: 512Mi}
        limits: {cpu: "2", memory: 2Gi}
      securityContext:
        appArmorProfile:
          type: Unconfined
      volumeMounts:
        - name: buildkit-state
          mountPath: /home/user/.local/share/buildkit
  volumes:
    - name: buildkit-state
      emptyDir: {}
'''
    }
  }

  options {
    timestamps()
    ansiColor('xterm')
    timeout(time: 25, unit: 'MINUTES')
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '10'))
    skipDefaultCheckout()
  }

  environment {
    REGISTRY   = 'kind-registry:5000'
    IMAGE      = 'kind-registry:5000/cats-dogs'
    APP_NS     = 'cats-dogs'
    DEPLOYMENT = 'cats-dogs'
  }

  stages {
    stage('Checkout') {
      steps {
        container('python') {
          checkout scm
          sh '''#!/bin/sh
            echo "commit : $(git rev-parse --short HEAD)"
            echo "subject: $(git log -1 --pretty=%s)"
            echo "branch : $(git rev-parse --abbrev-ref HEAD)"
          '''
        }
      }
    }

    stage('Validate') {
      steps {
        container('python') {
          sh 'python3 -m py_compile app/app.py && echo "app.py compiles with no syntax errors"'
        }
      }
    }

    stage('Test') {
      steps {
        container('python') {
          sh '''#!/bin/sh
            set -eu
            PORT=18100 python3 app/app.py >/tmp/app.log 2>&1 &
            PID=$!
            trap 'kill $PID 2>/dev/null || true' EXIT
            for i in $(seq 1 20); do
              curl -sf http://127.0.0.1:18100/healthz >/dev/null && break
              sleep 1
            done
            echo "healthz: $(curl -fsS http://127.0.0.1:18100/healthz)"
            curl -fsS "http://127.0.0.1:18100/api/vote?option=cats" >/dev/null && echo "vote test: OK"
            curl -fsS http://127.0.0.1:18100/metrics | grep -q catsdogs_up && echo "metrics test: OK"
          '''
        }
      }
    }

    stage('Build & Push image') {
      steps {
        container('buildkit') {
          sh '''#!/bin/sh
            set -eu
            echo "building ${IMAGE}:${BUILD_NUMBER}"
            buildctl build \
              --frontend dockerfile.v0 \
              --local context=app \
              --local dockerfile=app \
              --opt filename=Dockerfile \
              --output "type=image,name=${IMAGE}:${BUILD_NUMBER},push=true,registry.insecure=true" \
              --metadata-file .build-meta.json
            DIGEST=$(sed -n 's/.*"containerimage.digest": *"\\(sha256:[0-9a-f]*\\)".*/\\1/p' .build-meta.json)
            echo "pushed ${IMAGE}:${BUILD_NUMBER}"
            echo "digest ${DIGEST}"
          '''
        }
      }
    }

    stage('Deploy') {
      steps {
        container('python') {
          sh '''#!/bin/sh
            set -eu
            echo "deploying ${IMAGE}:${BUILD_NUMBER} to ${APP_NS}/${DEPLOYMENT}"
            kubectl -n "${APP_NS}" set image deployment/"${DEPLOYMENT}" cats-dogs="${IMAGE}:${BUILD_NUMBER}"
            kubectl -n "${APP_NS}" set env deployment/"${DEPLOYMENT}" APP_VERSION="ci-${BUILD_NUMBER}"
            kubectl -n "${APP_NS}" rollout status deployment/"${DEPLOYMENT}" --timeout=180s
            kubectl -n "${APP_NS}" get pods -l app=cats-dogs -o wide
          '''
        }
      }
    }

    stage('Verify') {
      steps {
        container('python') {
          sh '''#!/bin/sh
            set -eu
            kubectl -n "${APP_NS}" port-forward --address 127.0.0.1 svc/cats-dogs 18080:80 >/tmp/pf.log 2>&1 &
            PF=$!
            trap 'kill $PF 2>/dev/null || true' EXIT
            for i in $(seq 1 30); do
              curl -sf http://127.0.0.1:18080/healthz >/dev/null 2>&1 && break
              sleep 1
            done
            echo "serving :"; curl -fsS http://127.0.0.1:18080/api/info | python3 -c 'import sys,json;print("serving version:",json.load(sys.stdin)["version"])'
            curl -fsS -o /dev/null -w "GET / -> HTTP %{http_code}\\n" http://127.0.0.1:18080/
            curl -fsS -o /dev/null -w "GET /metrics -> HTTP %{http_code}\\n" http://127.0.0.1:18080/metrics
          '''
        }
      }
    }
  }

  post {
    always {
      sh 'kubectl -n "${APP_NS}" get deploy,pods || true'
    }
  }
}
