# Jenkins build agent for the Cats vs Dogs pipeline.
# Python (to run and test the app), git (checkout), kubectl (deploy), curl/jq (verify).
# No Docker daemon: the image is built by a sibling rootless BuildKit container.
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl jq ca-certificates gettext-base \
 && rm -rf /var/lib/apt/lists/*

ARG KUBECTL_VERSION=v1.37.0
RUN curl -fsSLo /usr/local/bin/kubectl \
      "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/$(dpkg --print-architecture)/kubectl" \
 && chmod 0755 /usr/local/bin/kubectl

# Match the uid the pod template pins and the uid the Jenkins kubernetes plugin uses for jnlp,
# so the shared workspace is writable.
RUN useradd -u 1000 -m -s /bin/bash jenkins
USER 1000
ENV HOME=/home/jenkins
WORKDIR /home/jenkins/agent
