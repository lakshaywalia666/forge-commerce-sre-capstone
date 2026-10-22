package forge.artifact_test

import rego.v1
import data.forge.artifact

good := {
    "signature_verified": true,
    "expected_source": "abc",
    "release": {
        "schema": "forge-release-v1", "builder": "forge-local-ci/v1", "source_sha256": "abc",
        "images": {platform: {"user": "10001:10001", "entrypoint": ["/commerce-api"], "provenance": true} | platform := {"linux/amd64", "linux/arm64"}[_]},
        "checks": {name: {"status": "passed"} | name := artifact.required_checks[_]},
    },
}

test_complete_release_allowed if { artifact.allow with input as good }
test_unsigned_denied if { not artifact.allow with input as object.union(good, {"signature_verified": false}) }
test_wrong_source_denied if { not artifact.allow with input as object.union(good, {"expected_source": "other"}) }
test_missing_checks_denied if { not artifact.allow with input as json.patch(good, [{"op": "remove", "path": "/release/checks/scan-amd64"}]) }
test_failed_tests_denied if { not artifact.allow with input as json.patch(good, [{"op": "replace", "path": "/release/checks/integration-arm64/status", "value": "failed"}]) }
test_missing_kubernetes_controls_denied if { not artifact.allow with input as json.patch(good, [{"op": "remove", "path": "/release/checks/kubernetes-manifest-controls"}]) }
test_failed_kubernetes_controls_denied if { not artifact.allow with input as json.patch(good, [{"op": "replace", "path": "/release/checks/kubernetes-manifest-controls/status", "value": "failed"}]) }

test_missing_monitoring_config_denied if { not artifact.allow with input as json.patch(good, [{"op": "remove", "path": "/release/checks/kubernetes-monitoring-config-controls"}]) }

test_failed_monitoring_config_denied if { not artifact.allow with input as json.patch(good, [{"op": "replace", "path": "/release/checks/kubernetes-monitoring-config-controls/status", "value": "failed"}]) }
test_missing_architecture_denied if { not artifact.allow with input as json.patch(good, [{"op": "remove", "path": "/release/images/linux~1arm64"}]) }
test_root_image_denied if { not artifact.allow with input as json.patch(good, [{"op": "replace", "path": "/release/images/linux~1amd64/user", "value": "0"}]) }
test_missing_provenance_denied if { not artifact.allow with input as json.patch(good, [{"op": "replace", "path": "/release/images/linux~1amd64/provenance", "value": false}]) }
