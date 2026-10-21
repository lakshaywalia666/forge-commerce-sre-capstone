FROM node:24.22.0-alpine@sha256:44fce696f38ba8c987c4db89954051000bbd05ffd8d8659ba15ed4a8602e937f AS frontend-check
WORKDIR /check
RUN npm install --global pnpm@11.25.0 --ignore-scripts --no-audit --no-fund
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./
COPY apps/web/package.json apps/web/package.json
COPY apps/storefront/package.json apps/storefront/package.json
RUN --mount=type=cache,id=forge-ci-pnpm,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY apps/ apps/
ARG CI_RUN_ID=manual
RUN test -n "$CI_RUN_ID" && pnpm check && pnpm test:web && pnpm test:storefront && pnpm build && mkdir /ci && echo passed > /ci/frontend.txt

FROM golang:1.27.3-alpine@sha256:f2c872bcee949b7be9c490efd02b48a8a2fbf947cdf533f1c58525ec9d8170fd AS go-check
WORKDIR /check
RUN apk add --no-cache gcc musl-dev
COPY go.mod go.sum ./
RUN --mount=type=cache,id=forge-ci-mod,target=/go/pkg/mod go mod download
COPY cmd/ cmd/
COPY internal/ internal/
ARG CI_RUN_ID=manual
# These assertions inspect the build container, never operational secret values.
RUN test ! -e /etc/forge && test ! -S /var/run/docker.sock && test ! -e /root/.ssh && test -z "$COSIGN_PASSWORD"
RUN --mount=type=cache,id=forge-ci-mod,target=/go/pkg/mod --mount=type=cache,id=forge-ci-go,target=/root/.cache/go-build \
    test -z "$(gofmt -l cmd internal)" && CGO_ENABLED=1 go test -race -count=1 ./... && go vet ./... && mkdir /ci && echo passed > /ci/go.txt

FROM scratch AS checks
COPY --from=frontend-check /ci/frontend.txt /frontend.txt
COPY --from=go-check /ci/go.txt /go.txt
