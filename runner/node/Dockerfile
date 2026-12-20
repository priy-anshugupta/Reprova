FROM node:22-bookworm AS deps
WORKDIR /opt/reprova
COPY package*.json ./
RUN npm ci --no-audit --no-fund --fetch-retries=4
FROM reprova-runner:local
USER root
COPY --from=deps /usr/local/bin/node /usr/local/bin/node
COPY --from=deps /opt/reprova/node_modules /opt/reprova/node_modules
ENV HOME=/tmp CI=1 NO_COLOR=1
USER 65534:65534
WORKDIR /case
