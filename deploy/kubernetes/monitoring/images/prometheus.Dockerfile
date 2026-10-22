FROM scratch
COPY --chmod=0755 bin/prometheus bin/promtool /bin/
ARG FORGE_RECIPE
LABEL io.forge.lab.addon="prometheus-api" io.forge.lab.recipe="${FORGE_RECIPE}" io.forge.lab.features="metrics,api;no-bundled-web-ui"
USER 65534:65534
ENTRYPOINT ["/bin/prometheus"]
