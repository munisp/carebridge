#!/bin/sh
# Run from the project root. Default action validates without changing a cluster.
set -eu
name=carebridge-africa
: "${CONTEXT:?set the intended Kubernetes context}"
: "${IMAGE:?set the registry image with a sha256 digest}"
: "${HOST:?set the HTTPS host}"
echo "$IMAGE" | grep -Eq '^[a-zA-Z0-9._:/-]+@sha256:[a-f0-9]{64}$' || exit 2
echo "$HOST" | grep -Eq '^[a-z0-9.-]+\.[a-z]{2,}$' || exit 2
case "$HOST" in *.invalid) exit 2;; esac
test "$(kubectl config current-context)" = "$CONTEXT"
kube() { kubectl --context "$CONTEXT" -n "$name" "$@"; }
kube get secret "$name-runtime" "$name-tls" -o name >/dev/null
kube get ingressclass apisix >/dev/null
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
values=${VALUES:-chart/values.yaml}
helm lint chart -f "$values"
helm template "$name" chart --namespace "$name" -f "$values" --set-string image="$IMAGE" --set-string hostname="$HOST" >"$tmp"
kube apply --dry-run=server -f "$tmp"
if [ "${1:-validate}" = deploy ]; then
 helm upgrade --install "$name" chart -f "$values" --namespace "$name" --kube-context "$CONTEXT" --atomic --wait --timeout 12m --set-string image="$IMAGE" --set-string hostname="$HOST"
 for resource in $(kube get deployment -l app="$name" -o name); do kube rollout status "$resource" --timeout=2m; done
 curl --fail --max-time 10 "https://$HOST/ready"
fi
