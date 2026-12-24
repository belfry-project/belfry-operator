# quay.io/operator-framework/ansible-operator rebuilt with current Go, Go modules,
# UBI and Python packages: https://github.com/belfry-project/image-mirror
FROM ghcr.io/belfry-project/ansible-operator:v1.42.3-belfry.2@sha256:4108d22aa7f5d2e2ad94d9a0fe51acb870b99e5487fa4f351a337f9a0a07a4a4

USER root
RUN microdnf update -y && \
    microdnf install -y openssl

USER 1001

ARG DEFAULT_AWX_VERSION
ARG OPERATOR_VERSION
ENV DEFAULT_AWX_VERSION=${DEFAULT_AWX_VERSION}
ENV OPERATOR_VERSION=${OPERATOR_VERSION}

# Replace the labels inherited from the base image; the build adds
# org.opencontainers.image.source and .revision for this repository.
LABEL org.opencontainers.image.title="belfry-operator" \
      org.opencontainers.image.description="Kubernetes operator that deploys and manages Belfry" \
      org.opencontainers.image.version="${OPERATOR_VERSION}" \
      org.opencontainers.image.revision="" \
      org.opencontainers.image.created=""

COPY requirements.yml ${HOME}/requirements.yml
RUN ansible-galaxy collection install -r ${HOME}/requirements.yml \
 && chmod -R ug+rwx ${HOME}/.ansible

COPY watches.yaml ${HOME}/watches.yaml
COPY roles/ ${HOME}/roles/
COPY playbooks/ ${HOME}/playbooks/

ENTRYPOINT ["/tini", "--", "/usr/local/bin/ansible-operator", "run", \
    "--watches-file=./watches.yaml", \
    "--reconcile-period=0s" \
    ]
