package forge.artifact

import rego.v1

default allow := false

required_checks := {"source-secrets", "unit-race-frontend", "dependency-vulns", "integration-amd64", "integration-arm64", "scan-amd64", "scan-arm64", "sbom-amd64", "sbom-arm64", "scan-platform-binding", "negative-controls", "kubernetes-manifest-controls", "kubernetes-monitoring-config-controls"}

allow if {
    input.signature_verified == true
    input.release.schema == "forge-release-v1"
    input.release.builder == "forge-local-ci/v1"
    input.release.source_sha256 == input.expected_source
    count(input.release.images) == 2
    every platform in {"linux/amd64", "linux/arm64"} {
        image := input.release.images[platform]
        image.user == "10001:10001"
        image.entrypoint == ["/commerce-api"]
        image.provenance == true
    }
    every name in required_checks {
        input.release.checks[name].status == "passed"
    }
}
