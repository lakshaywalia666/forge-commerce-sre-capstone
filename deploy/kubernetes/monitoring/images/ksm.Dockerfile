FROM scratch
COPY --chmod=0755 bin/ksm /kube-state-metrics
ARG FORGE_RECIPE
LABEL io.forge.lab.addon="kube-state-metrics" io.forge.lab.recipe="${FORGE_RECIPE}"
USER 65534:65534
ENTRYPOINT ["/kube-state-metrics"]
