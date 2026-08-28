# Project Report: Cloud-Native Python Application Deployment with Kubernetes, HPA, and Prometheus/Grafana

---

## 1. Executive Summary

This project establishes a **production-ready, highly available, and auto-scaling** deployment architecture for a Python Flask web application on Kubernetes. By leveraging containerization best practices, Kubernetes orchestration, dynamic horizontal scaling, and comprehensive observability, the system achieves robust reliability, rapid responsiveness under load, and deep performance visibility.

### Key Achievements
*   **Container Security Hardening:** Implemented multi-stage Docker builds resulting in a lightweight runtime footprint, utilizing a non-root user with a read-only root filesystem and dropped Linux capabilities.
*   **Resilient Kubernetes Orchestration:** Designed with a baseline replica count, rolling updates with zero downtime, and anti-affinity rules to distribute replicas across cluster nodes.
*   **Dynamic Auto-scaling:** Integrated Kubernetes Horizontal Pod Autoscaler (HPA v2) to scale from 2 to 10 replicas based on CPU utilization, backed by a memory utilization safety guardrail.
*   **Automated Observability Stack:** Deployed Prometheus and Grafana within a separate namespace. Prometheus utilizes RBAC-powered dynamic pod and service discovery to gather application and cluster metrics, while Grafana is pre-configured to auto-import a customized real-time application dashboard.

---

## 2. System Architecture

The following diagram illustrates the deployment topology and traffic routing of the cloud-native application:

```
               [ User / Client Requests ]
                           │
                           ▼
                  [ Ingress Controller ]
                           │
          ┌────────────────┴────────────────┐
          │ (Prefix /api)                   │ (Prefix /)
          ▼                                 ▼
   [ python-app Service ]           [ python-app Service ]
   (Port 80 -> Port 8080)           (Port 80 -> Port 8080)
          │                                 │
          └────────────────┬────────────────┘
                           ▼
          ┌────────────────┼────────────────┐
          ▼                ▼                ▼
   [ python-app Pod 1 ] [ python-app Pod 2 ] [ python-app Pod N ] (Scales 2 to 10)
   (port 8080)          (port 8080)          (port 8080)
          ▲                ▲                ▲
          └────────────────┼────────────────┘
                           │ (Metrics Scrape via Headless Service)
                           │
                 [ Prometheus Server ] <── (Port 9090)
                           ▲
                           │ (Prometheus Datasource)
                           │
                  [ Grafana Server ] <─── (Port 3000 / NodePort 30030)
```

---

## 3. Component Deep Dive

### 3.1. Application Layer (Python & Flask)
The backend service is a lightweight Python Flask application optimized for containerized environments and high-concurrency production deployments.

*   **Runtime Environment:** Python 3.12, utilizing `gunicorn` as the WSGI HTTP server configured with 4 workers and a 30-second timeout.
*   **Dependencies:** Minimal dependency graph listed in `requirements.txt` to decrease build times and security vulnerabilities:
    *   `flask==3.0.2`
    *   `prometheus-client==0.20.0`
    *   `gunicorn==21.2.0`
*   **Instrumentation:** Implements `prometheus-client` to expose telemetry data on a dedicated `/metrics` endpoint. The instrumentation records application-specific performance data:
    *   `app_requests_total` (Counter): tracks incoming requests labeled by method, path, and HTTP status code.
    *   `app_request_duration_seconds` (Histogram): records request latency using explicit bucket thresholds (`0.01s` to `5.0s`).
    *   `app_active_requests` (Gauge): counts concurrent active requests in real-time.
    *   `app_errors_total` (Counter): monitors specific application-level exceptions.
    *   `app_info` (Gauge): publishes static metadata such as the application version and running environment.

### 3.2. Containerization (Dockerfile)
To achieve secure, high-performance execution, the `Dockerfile` adheres to modern cloud-native construction standards:

*   **Multi-Stage Build Pattern:**
    1.  **Builder Stage (`python:3.12-slim`):** Installs compiler tools and downloads dependencies to a specified prefix directory (`/install`).
    2.  **Runtime Stage (`python:3.12-slim`):** Copies compiled packages from the builder stage into `/usr/local` and includes only the raw application files. This excludes build-time tools, keeping the production image lightweight and reducing the attack surface.
*   **Security Principles Applied:**
    *   **User Privilege Reduction:** Creates a system user/group `appuser:appuser` with UID/GID 1000 and executes the container processes under this non-privileged context.
    *   **Environment Optimizations:** Disables Python byte-code writing (`PYTHONDONTWRITEBYTECODE=1`) and forces unbuffered output streams (`PYTHONUNBUFFERED=1`) for immediate, structured logging.

---

## 4. Kubernetes Infrastructure and Orchestration

### 4.1. Network Isolation (Namespaces)
Resources are logically partitioned into two dedicated namespaces defined in `k8s/base/namespace.yaml` to implement role-based access control (RBAC) and network isolation:
1.  **`python-app`**: Hosts the web application and its scaling infrastructure.
2.  **`monitoring`**: Hosts the Prometheus and Grafana stack, isolating administrative tools from standard application traffic.

### 4.2. Application Deployment (`deployment.yaml`)
The core workloads are defined within a Kubernetes Deployment resource configured for optimal stability:
*   **High Availability Baseline:** Deploys a baseline of 2 replicas to guarantee redundancy.
*   **Rolling Updates:** Implements a zero-downtime rolling update strategy:
    *   `maxSurge: 1`: Launches up to 1 new pod before terminating old ones.
    *   `maxUnavailable: 0`: Ensures 100% of the baseline replica capacity is available at all times during updates.
*   **Pod Anti-Affinity:** Uses preferred anti-affinity targeting the hostname label (`kubernetes.io/hostname`) to spread application replicas across separate physical nodes in the cluster, preventing single-point-of-failure node outages from taking down the application.
*   **Robust Health Checks:**
    *   **Startup Probe:** Permits up to 150 seconds for container initialization (`failureThreshold: 30`, `periodSeconds: 5`) targeting the `/health` endpoint before running other checks.
    *   **Liveness Probe:** Periodically tests the application container's viability (`periodSeconds: 20`, `timeoutSeconds: 5`) targeting `/health`. If three consecutive probes fail, the kubelet restarts the container.
    *   **Readiness Probe:** Frequently monitors if the container is prepared to accept network traffic (`periodSeconds: 10`, `timeoutSeconds: 3`) targeting `/ready`. If failed, the pod is removed from the service endpoints list.
*   **Pod-Level Hardening:**
    *   `runAsNonRoot: true` and explicit system user boundaries (`runAsUser: 1000`, `fsGroup: 1000`).
    *   `readOnlyRootFilesystem: true` restricts writing modifications to the container's file storage. Temporary operations write strictly to a ephemeral Kubernetes `emptyDir` volume mounted on `/tmp`.
    *   `capabilities.drop: ["ALL"]` strips all standard privileges, preventing potential container escape exploits.

### 4.3. Services & Traffic Routing
*   **Main Application Service:** A `ClusterIP` Service exposing port `80` (mapping to container port `8080`), acting as the stable internal access point for frontend proxies.
*   **Headless Service (`python-app-headless`):** Configured with `clusterIP: None`. DNS requests return a list of active pod IPs, allowing Prometheus to discover and scrape individual pods rather than load-balancing requests across a single endpoint.
*   **Ingress (`ingress.yaml`):** Integrates an NGINX Ingress Controller to route external requests to the ClusterIP Service based on domain/path rules.
    *   **In-flight Tuning:** Fine-tuned with connection, read, and write timeouts (`60s`) and custom max body size limits (`8m`).
    *   **Built-in Protection:** Implements request rate-limiting (`limit-rps: "100"`) directly via Ingress controller annotations to guard against basic DDoS and scraping activities.

---

## 5. Horizontal Pod Autoscaling (HPA)

The HorizontalPodAutoscaler (`k8s/autoscaling/hpa.yaml`) regulates replica counts between **2 and 10** based on real-time resource demand.

```
                  [ Ingress Traffic / Load ]
                              │
                              ▼
                [ CPU Utilisation Exceeds 50% ]
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
           [ Scale-Up Decision ] [ Stabilization Wait ]
                    │                   │
                    ▼                   ▼
           [ Scale 2 -> N Pods ] [ Evaluate Memory (80%) ]
```

### Metrics & Thresholds
*   **Primary Metric (CPU Utilization):** Target threshold is set to **50%** of the requested CPU (100m vCPU, meaning scaling triggers when average usage per pod exceeds 50m).
*   **Secondary Metric (Memory Utilization):** Configured as an informational target threshold of **80%** (102.4Mi of the 128Mi request). This serves as a safety guardrail to scale the application if it becomes memory-bound.

### Autoscale Behavior and Policies (v2 API)
To prevent rapid fluctuations in replica counts (thrashing or flapping), customized scaling behaviors are specified:
*   **Aggressive Scale-up:** Designed to absorb instant traffic spikes:
    *   `stabilizationWindowSeconds: 30` (evaluates metrics over short windows).
    *   Allows adding up to **2 pods** or **100%** of current replicas (whichever is larger) in 30-second cycles.
*   **Conservative Scale-down:** Designed to transition smoothly once demand drops:
    *   `stabilizationWindowSeconds: 60` (observes usage metrics over a 1-minute window to verify load has subsided).
    *   Removes at most **1 pod** per 60 seconds, preventing sudden reduction in capacity.

---

## 6. Observability and Monitoring Architecture

### 6.1. Prometheus Setup (`prometheus.yaml`)
Prometheus is deployed into the `monitoring` namespace to collect and catalog cluster metrics.
*   **Role-Based Access Control (RBAC):** Configured with a `ServiceAccount`, a `ClusterRole`, and a `ClusterRoleBinding` granting read access to cluster APIs (`nodes`, `services`, `endpoints`, `pods`, `ingresses`, and `/metrics` paths).
*   **Dynamic Scrape Targets:**
    *   **`python-app` Job:** Automatically discovers active application pods in the `python-app` namespace matching annotations:
        *   `prometheus.io/scrape: "true"`
        *   `prometheus.io/port: "8080"`
        *   `prometheus.io/path: "/metrics"`
    *   **Kubernetes API Servers Job:** Scrapes native control plane performance metrics.
    *   **cAdvisor Job:** Gathers resource-utilization metrics (CPU, memory, disk, network) for every container running on the cluster nodes.
    *   **Generic Service Endpoints Job:** Captures metrics from other annotated Services in the cluster.
*   **Storage and Retention:** Provisioned with a `10Gi` PersistentVolumeClaim for storage and configured with a 15-day metric retention cycle.

### 6.2. Grafana Provisioning (`grafana.yaml`)
Grafana provides a visual interface for metrics exploration and dashboarding.
*   **Automatic Datasource Provisioning:** A Kubernetes ConfigMap injects the Prometheus endpoint (`http://prometheus.monitoring.svc.cluster.local:9090`) on startup, removing the need for manual configuration.
*   **Provisioned Application Dashboard (`python-app-overview`):** Auto-imported through a JSON model stored in a ConfigMap, rendering a complete, real-time telemetry dashboard.

#### Provisioned Dashboard Panel Layout
The dashboard contains **10 key visualization panels** across three categories:

| Category | Panel Title | Prometheus Query Formula | Visualization |
| :--- | :--- | :--- | :--- |
| **Traffic** | 1. Request Rate | `sum(rate(app_requests_total[1m])) by (endpoint, method)` | Time-Series |
| | 2. Total Requests (5m) | `sum(increase(app_requests_total[5m]))` | Stat Block |
| **Performance** | 3. Latency (P95/P99) | `histogram_quantile(0.95/0.99, sum(rate(app_request_duration_seconds_bucket[1m])) by (le, endpoint))` | Time-Series |
| | 4. Avg Latency (ms) | `1000 * sum(rate(app_request_duration_seconds_sum[1m])) / sum(rate(app_request_duration_seconds_count[1m]))` | Stat Block |
| **Errors** | 5. Error Rate (%) | `100 * sum(rate(app_requests_total{status_code=~"5.."}[1m])) / sum(rate(app_requests_total[1m]))` | Time-Series |
| | 6. Total Errors (5m) | `sum(increase(app_errors_total[5m]))` | Stat Block |
| **Resources** | 7. Active Requests | `sum(app_active_requests) by (pod)` | Time-Series |
| | 8. Pod CPU Usage | `sum(rate(container_cpu_usage_seconds_total[1m])) by (pod) * 1000` | Time-Series |
| | 9. Pod Memory Usage | `sum(container_memory_working_set_bytes) by (pod) / 1024 / 1024` | Time-Series |
| | 10. Replica Count | `count(up{job="python-app"})` | Stat Block |

---

## 7. Production Hardening and Operational Checklist

While this deployment matches advanced cloud-native design criteria, deploying into an enterprise production environment should satisfy the following checklist:

- [ ] **Ingress Transport Security (TLS):** Deploy `cert-manager` and configure a Let's Encrypt `ClusterIssuer` to auto-provision SSL certificates. Uncomment the `tls` blocks in `ingress.yaml`.
- [ ] **Credential Security Hardening:** Replace default credentials (`admin-user`, `admin-password`) in `grafana.yaml` with a secure, auto-generated secret, and integrate an external Secret Store (e.g., HashiCorp Vault or AWS Secrets Manager via External Secrets Operator).
- [ ] **High-Availability Monitoring:** Deploy Prometheus in High Availability mode (using Thanos, Cortex, or VictoriaMetrics) to ensure metrics are preserved across node failures.
- [ ] **Network Policies:** Implement `NetworkPolicy` manifests to restrict ingress/egress network flows (e.g., only allowing the Ingress Controller to talk to the application pods, and only Grafana/Prometheus to scrape metrics).
- [ ] **Dynamic Storage Class:** Set appropriate `storageClassName` values on the PVCs (`prometheus-pvc` and `grafana-pvc`) corresponding to your cloud provider's high-performance storage blocks (e.g., `gp3` on AWS, `premium-rwo` on GCP).
- [ ] **Pod Disruption Budget (PDB):** Create a PDB for `python-app` specifying `minAvailable: 1` to guarantee replica availability during automated node maintenance or upgrades.

---

## 8. Deployment and Verification Commands

### Step 1: Deploy Manifests
From the root directory of this repository, apply all resources sequentially using Kustomize:
```bash
kubectl apply -k .
```

### Step 2: Track Deployment Status
Monitor the startup sequence across both namespaces:
```bash
# Verify application pods and autoscale parameters
kubectl get pods,svc,ingress,hpa -n python-app

# Verify monitoring server state
kubectl get pods,svc,pvc -n monitoring
```

### Step 3: Performance Load Testing
Generate synthetic CPU load to verify that the Horizontal Pod Autoscaler (HPA) works correctly:
```bash
# Start a temporary load-generation container
kubectl run load-gen --image=busybox -n python-app --restart=Never -- \
  /bin/sh -c "while true; do \
    wget -q -O- http://python-app/api/compute?n=1000000; \
  done"

# Watch the HPA scale-up event (wait ~2-3 minutes)
kubectl get hpa python-app-hpa -n python-app -w

# Delete the load-generation pod after testing
kubectl delete pod load-gen -n python-app
```

---

*Report prepared on August 28, 2026.*
*File reference: `/home/naveen/Desktop/grafana/PROJECT_REPORT.md`*
