# Jenkins controller image: LTS core plus a fixed plugin set. Configuration is a file baked
# into the image, outside JENKINS_HOME (the PVC mounts over it and would hide a file there).
FROM jenkins/jenkins:lts-jdk21

ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false -XX:MaxRAMPercentage=60"
ENV CASC_JENKINS_CONFIG=/opt/jenkins/casc.yaml

COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt --verbose

COPY casc/jenkins.yaml /opt/jenkins/casc.yaml
