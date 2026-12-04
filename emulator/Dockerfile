FROM public.ecr.aws/amazonlinux/amazonlinux:2023-minimal@sha256:def78a1e7b7c3dc3e6a840ec5b70c94dddcb97099117ae1ba34dc7a39b8ba61d AS emulator
COPY rpm.sha256 /tmp/rpm.sha256
RUN cd /tmp && package="aws-emulator-1.0.1046-1-$(uname -m).rpm" \
    && curl -fsSLO "https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/$package" \
    && grep -F "  $package" rpm.sha256 | sha256sum -c - \
    && rpm -i "$package" && rm "$package" rpm.sha256 \
    && mkdir -p /home/emulator/.aws/emulator && chown -R 1000 /home/emulator
USER 1000
ENV HOME=/home/emulator EMULATOR_BIND_ADDRESS=0.0.0.0 EMULATOR_LISTENER_PORT_RANGE=20
ENTRYPOINT ["aws-emulator"]

FROM hashicorp/terraform:1.14.4 AS terraform
FROM public.ecr.aws/aws-cli/aws-cli:2.36.2 AS legacy
FROM public.ecr.aws/aws-cli/aws-cli:2.43.2 AS cli
FROM debian:bookworm-slim@sha256:3783cc01769c7b2b1b83a5c5ad96c815348e28ed7da68e2e3687004faa906251 AS validator
RUN apt-get update && apt-get install -y --no-install-recommends python3 make ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=terraform /bin/terraform /usr/local/bin/terraform
COPY --from=cli /usr/local/aws-cli /usr/local/aws-cli
COPY --from=legacy /usr/local/aws-cli/v2/2.36.2/dist/awscli/botocore/data/athena /opt/emulator-models/athena
RUN ln -s /usr/local/aws-cli/v2/current/bin/aws /usr/local/bin/aws
ENV EMULATOR_ATHENA_MODEL_DIR=/opt/emulator-models EMULATOR_CONFIG_DIR=/home/emulator/.aws/emulator/9297
WORKDIR /repo
CMD ["make", "emulator"]
