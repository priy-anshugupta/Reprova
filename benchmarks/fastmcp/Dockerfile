FROM reprova-runner:local
USER root
ENV HOME=/tmp FASTMCP_HOME=/tmp/fastmcp
RUN pip install --no-cache-dir fastmcp==4.1.7 && pip check
USER 65534:65534
