FROM quay.io/argoproj/argocd:v3.5.6@sha256:8e5cc5bb008df8a09dba439462e58c94c55b7735888d3ebde0c25fc05e4e5335
USER 0:0
# Core profile: no LFS repositories, Pebble integration, or bundled browser UI.
# The original tools are removed from the merged filesystem, not scan exclusions.
RUN rm /usr/bin/pebble /usr/local/bin/git-lfs && git config --system --remove-section filter.lfs
COPY --chmod=0755 bin/argocd bin/helm bin/kustomize /usr/local/bin/
ARG FORGE_RECIPE
LABEL io.forge.lab.addon="argocd-core" io.forge.lab.recipe="${FORGE_RECIPE}" io.forge.lab.features="core,helm,kustomize;no-lfs,no-pebble,no-ui"
USER 999:999
