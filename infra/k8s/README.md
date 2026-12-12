# Kubernetes (kind)

```bash
kind create cluster --name riskaura --config infra/k8s/kind-config.yaml
for s in gateway feature scoring case realtime; do
  docker build -f infra/docker/service.Dockerfile --build-arg SERVICE=$s -t riskaura-$s:dev .
  kind load docker-image riskaura-$s:dev --name riskaura
done
kubectl apply -f infra/k8s/namespace.yaml
kubectl -n riskaura create secret generic riskaura-secrets \
  --from-literal=JWT_SECRET="$(openssl rand -hex 32)" --from-literal=POSTGRES_PASSWORD="$(openssl rand -hex 16)"
kubectl apply -k infra/k8s
# HPA needs metrics-server:
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl -n kube-system patch deploy metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
```

Autoscaling (HPA, optional KEDA, the 5x spike demo): docs/scaling.md. Gateway is on http://localhost:8000, realtime on ws://localhost:8005. Secrets are created with `kubectl`, never committed.
Status: written without a cluster to test against; validated only for YAML structure (tests/test_k8s_manifests.py).
