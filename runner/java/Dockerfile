FROM reprova-runner:local
USER root
RUN apt-get -o Acquire::Retries=3 update && apt-get install -y --no-install-recommends openjdk-21-jdk-headless junit5 && rm -rf /var/lib/apt/lists/*
ENV HOME=/tmp
USER 65534:65534
WORKDIR /case
