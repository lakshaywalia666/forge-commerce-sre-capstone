FROM --platform=$BUILDPLATFORM node:24.22.0-alpine@sha256:44fce696f38ba8c987c4db89954051000bbd05ffd8d8659ba15ed4a8602e937f AS web-build
WORKDIR /build
RUN npm install --global pnpm@11.25.0 --ignore-scripts --no-audit --no-fund
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./
COPY apps/web/package.json apps/web/package.json
COPY apps/storefront/package.json apps/storefront/package.json
RUN --mount=type=cache,id=forge-pnpm,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY apps/storefront/ apps/storefront/
RUN pnpm --dir apps/storefront build

FROM --platform=$BUILDPLATFORM golang:1.27.3-alpine@sha256:f2c872bcee949b7be9c490efd02b48a8a2fbf947cdf533f1c58525ec9d8170fd AS go-build
WORKDIR /build
COPY go.mod go.sum ./
RUN --mount=type=cache,id=forge-go-mod,target=/go/pkg/mod go mod download
COPY cmd/ cmd/
COPY internal/ internal/
ARG TARGETOS
ARG TARGETARCH
RUN --mount=type=cache,id=forge-go-mod,target=/go/pkg/mod --mount=type=cache,id=forge-go-build,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -ldflags='-s -w' -o /out/commerce-api ./cmd/commerce-api && \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -ldflags='-s -w' -o /out/commerce-db ./cmd/commerce-db && \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -ldflags='-s -w' -o /out/commerce-healthcheck ./cmd/commerce-healthcheck && \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -ldflags='-s -w' -o /out/commerce-jobs ./cmd/commerce-jobs

FROM scratch AS runtime
COPY --from=go-build /out/ /
COPY --from=go-build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY --from=web-build /build/apps/storefront/dist/ /web/
ENV COMMERCE_LISTEN_ADDRESS=0.0.0.0:8081
ENV COMMERCE_STOREFRONT_DIR=/web
USER 10001:10001
EXPOSE 8081
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 CMD ["/commerce-healthcheck"]
ENTRYPOINT ["/commerce-api"]

FROM go-build AS go-test-build
ARG TARGETOS
ARG TARGETARCH
RUN --mount=type=cache,id=forge-go-mod,target=/go/pkg/mod --mount=type=cache,id=forge-go-build,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go test -c -o /test/commerce.test ./internal/commerce && \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -o /test/commerce-test ./cmd/commerce-test

FROM runtime AS integration-test
COPY --from=go-test-build /test/ /
HEALTHCHECK NONE
ENTRYPOINT ["/commerce-test"]

FROM runtime AS final
