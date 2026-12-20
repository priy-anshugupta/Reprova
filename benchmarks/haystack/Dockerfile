FROM reprova-runner:local
USER root
ENV HAYSTACK_TELEMETRY_ENABLED=false HOME=/tmp
RUN pip install --no-cache-dir haystack-ai==3.4.1 && pip check
USER 65534:65534
