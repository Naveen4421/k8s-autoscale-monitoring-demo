# Kubernetes Python App — Deployment Guide

A production-ready Kubernetes setup for a Python Flask application with:
- **Auto-scaling** via HorizontalPodAutoscaler (CPU-based)
- **Monitoring** via Prometheus (metrics collection) + Grafana (dashboards)
- **Zero-downtime** rolling deployments
- **Security hardening** (non-root, read-only filesystem, dropped capabilities)

---

## Repository Structure

```
k8s-deployment/
├── app/
│   ├── app.py              # Flask app with Prometheus instrumentation
│   ├── requirements.txt
│   └── Dockerfile          # Multi-stage, non-root build
├── k8s/
│   ├── base/
│   │   ├── namespace.yaml  # python-app + monitoring namespaces
│   │   ├── deployment.yaml # 2 replicas, probes, anti-affinity
│   │   ├── service.yaml    # ClusterIP + headless Services
│   │   └── ingress.yaml    # nginx Ingress with routing rules
│   ├── autoscaling/
│   │   └── hpa.yaml        # HPA: 2–10 replicas, 50% CPU target
│   └── monitoring/
│       ├── prometheus.yaml # Prometheus + RBAC + scrape config
│       └── grafana.yaml    # Grafana + provisioned datasource + dashboard
└── kustomization.yaml      # Apply everything with kubectl apply -k .
```

---

## Prerequisites

| Tool | Version | Purpose |
|------|---------|---------|
| `kubectl` | ≥ 1.28 | Cluster management |
| `Docker` / `podman` | any | Build & push the image |
| **metrics-server** | ≥ 0.6 | Required for HPA |
| **ingress-nginx** | ≥ 1.9 | Required for Ingress |

### Install prerequisites

```bash
# metrics-server
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# ingress-nginx
helm upgrade --install ingress-nginx ingress-nginx \
  --repo https://kubernetes.github.io/ingress-nginx \
  --namespace ingress-nginx --create-namespace
```

---

## Quick Start

### 1. Build & push the Docker image

```bash
# Replace with your registry
IMAGE=your-registry/python-app:1.0.0

docker build -t $IMAGE ./app
docker push $IMAGE
```

### 2. Update the image reference

Edit `k8s/base/deployment.yaml` line 68:
```yaml
image: your-registry/python-app:1.0.0   # ← set your image here
```

### 3. Deploy everything

```bash
kubectl apply -k .
```

### 4. Verify the deployment

```bash
# All pods running
kubectl get pods -n python-app

# Service and Ingress
kubectl get svc,ingress -n python-app

# HPA status
kubectl get hpa -n python-app

# Monitoring stack
kubectl get pods -n monitoring
```

---

## Accessing the Services

| Service | URL |
|---------|-----|
| Application | `http://python-app.example.com` (update Ingress host) |
| Prometheus | `http://<node-ip>:30090` |
| Grafana | `http://<node-ip>:30030` (admin / Grafana@SecurePass1!) |

> For local testing with `minikube`:
> ```bash
> minikube tunnel   # exposes NodePort services on localhost
> ```

---

## Application Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | App info (version, pod name, namespace) |
| `GET /health` | Liveness probe |
| `GET /ready` | Readiness probe |
| `GET /api/items` | Sample data response |
| `GET /api/compute?n=500000` | CPU-intensive (triggers HPA) |
| `GET /api/error` | Intentional 500 error (for dashboard demos) |
| `GET /metrics` | Prometheus scrape endpoint |

---

## Triggering Auto-scaling

The HPA scales based on **CPU utilisation** (target: 50% of the 100m request).

```bash
# Generate CPU load to trigger scale-up
kubectl run load-gen --image=busybox -n python-app --restart=Never -- \
  /bin/sh -c "while true; do \
    wget -q -O- http://python-app/api/compute?n=1000000; \
  done"

# Watch HPA react
kubectl get hpa python-app-hpa -n python-app -w

# Clean up
kubectl delete pod load-gen -n python-app
```

Expected output during load:
```
NAME             REFERENCE               TARGETS   MINPODS   MAXPODS   REPLICAS
python-app-hpa   Deployment/python-app   82%/50%   2         10        4
```

---

## Grafana Dashboard

The dashboard is **automatically provisioned** on Grafana startup. It includes:

| Panel | Metric |
|-------|--------|
| Request Rate | `rate(app_requests_total[1m])` |
| P95 / P99 Latency | `histogram_quantile(0.9x, ...)` |
| Error Rate % | `5xx / total * 100` |
| Active Requests | `app_active_requests` |
| Pod CPU (mCPU) | `container_cpu_usage_seconds_total` |
| Pod Memory (MiB) | `container_memory_working_set_bytes` |
| Replica Count (stat) | `kube_deployment_status_replicas_available` |
| Total Requests 5m | `increase(app_requests_total[5m])` |
| Total Errors 5m | `increase(app_errors_total[5m])` |
| Avg Latency (ms) | `rate(duration_sum) / rate(duration_count)` |

---

## Manifest Summary

### `deployment.yaml`
- **2 replicas** baseline (HPA controls the ceiling of 10)
- Rolling update: `maxSurge=1`, `maxUnavailable=0` → zero-downtime
- Pod anti-affinity spreads pods across nodes
- `resources.requests.cpu: 100m` — HPA denominator
- Liveness, readiness, and startup probes
- Non-root security context + read-only root filesystem

### `service.yaml`
- `ClusterIP` service on port 80 → pod port 8080
- Headless service for Prometheus pod-level scraping

### `ingress.yaml`
- `nginx` ingress class; update `host:` for your domain
- TLS block commented out — uncomment with cert-manager

### `hpa.yaml`
- `autoscaling/v2` API (Kubernetes ≥ 1.23)
- CPU target: **50%**, memory guard-rail: **80%**
- Scale-up: aggressive (up to 2 pods or 100% every 30s)
- Scale-down: conservative (1 pod per 60s, 60s stabilisation window)

### `prometheus.yaml`
- Annotation-based pod discovery (`prometheus.io/scrape: "true"`)
- Scrapes: python-app pods, API server, cAdvisor, service endpoints
- 10 Gi PVC, 15-day TSDB retention

### `grafana.yaml`
- Prometheus datasource auto-provisioned via ConfigMap
- Application dashboard auto-imported on startup
- Credentials via Kubernetes Secret

---

## Production Hardening Checklist

- [ ] Replace `NodePort` services with `ClusterIP` + Ingress
- [ ] Enable TLS on Ingress (cert-manager + Let's Encrypt)
- [ ] Change Grafana admin password in the Secret
- [ ] Set `storageClassName` in PVCs for your cloud provider
- [ ] Deploy Prometheus in HA mode (Thanos / Cortex)
- [ ] Add `NetworkPolicy` manifests to restrict pod-to-pod traffic
- [ ] Enable Kubernetes audit logging
- [ ] Add `PodDisruptionBudget` to guarantee ≥ 1 replica during node drains# k8s-autoscale-monitoring-demo
