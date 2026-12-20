FROM reprova-runner:local
USER root
RUN apt-get -o Acquire::Retries=3 update && apt-get install -y --no-install-recommends golang-go && rm -rf /var/lib/apt/lists/*
ENV GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off CGO_ENABLED=0 GOMAXPROCS=2 GOFLAGS="-buildvcs=false" HOME=/tmp
RUN GOCACHE=/opt/go-cache go build testing testing/internal/testdeps encoding/json reflect
USER 65534:65534
WORKDIR /case
