# Wisecow — Containerized Kubernetes App with TLS & CI/CD

**Wisecow** is a lightweight Bash web server (`wisecow.sh`) that combines `fortune`, `cowsay`, and `netcat` (`nc`) to serve random ASCII cow wisdom over HTTP on port `4499`.

This repository contains the complete production-ready setup for containerizing Wisecow, deploying it on Kubernetes with TLS termination, hardening pod security, and automating builds and deployments via GitHub Actions.

---

## Repository Structure

```text
.
├── .github/
│   └── workflows/
│       └── ci-cd.yml          # GitHub Actions CI (ghcr.io) & CD (kubectl apply)
├── k8s/
│   ├── deployment.yaml        # Hardened 2-replica Deployment (non-root, exec probes)
│   ├── service.yaml           # ClusterIP Service (port 80 -> targetPort 4499)
│   └── ingress-tls.yaml       # NGINX Ingress with TLS termination (wisecow-tls)
├── scripts/
│   ├── log_analyzer.py        # PS2 Objective 3: Apache/Nginx log analyzer
│   ├── app_health_checker.py  # PS2 Objective 4: HTTP/HTTPS app health checker
│   ├── status_server.py       # Sidecar HTTP server exposing /health and /logs
│   └── sample_access.log      # Sample log file for testing log_analyzer.py
├── .dockerignore
├── ARCHITECTURE.md            # Standalone architecture & sequence diagrams
├── Dockerfile                 # Hardened Debian Trixie Slim image
├── LICENSE
├── README.md
└── wisecow.sh                 # Core Bash + netcat web server
```

---

## Architecture & Request Flow

### 1. Component & CI/CD Topology

```mermaid
flowchart LR
    Dev["Developer Push / PR (main)"] --> GHA["GitHub Actions (ci-cd.yml)"]
    GHA -->|"Build & Push (GITHUB_TOKEN)"| GHCR["GitHub Container Registry (ghcr.io)"]
    GHA -->|"kubectl apply (KUBE_CONFIG secret)"| K8s

    subgraph K8s["Kubernetes Cluster (Minikube / k3s / GKE)"]
        Ingress["NGINX Ingress (wisecow-ingress)\nTLS Termination"]
        Secret["TLS Secret (wisecow-tls)"] -.->|"Cert & Key"| Ingress
        Service["Kubernetes Service (wisecow-service)\nClusterIP :80 -> :4499"]
        Pods["Wisecow Pods (Deployment: 2 replicas)\nDebian Trixie Slim + wisecow.sh :4499"]

        Ingress -->|"HTTP :80"| Service
        Service -->|"TCP :4499"| Pods
        GHCR -.->|"Pull Image"| Pods
    end

    User["Client / Browser"] -->|"HTTPS :443 (wisecow.local)"| Ingress
```

### 2. Request & TLS Connection Sequence

```mermaid
sequenceDiagram
    participant Client as Client / Browser
    participant Ingress as NGINX Ingress (wisecow-ingress)
    participant Secret as TLS Secret (wisecow-tls)
    participant Svc as wisecow-service (:80)
    participant Pod as Wisecow Pod (wisecow.sh :4499)

    Client->>Ingress: HTTPS Request (wisecow.local:443)
    Ingress->>Secret: Read TLS Cert & Private Key
    Secret-->>Ingress: TLS 1.3 (ECDSA P-384 + X25519MLKEM768)
    Ingress->>Svc: Forward Decrypted HTTP (:80)
    Svc->>Pod: Route TCP Traffic (:4499)
    Pod-->>Pod: Run fortune | cowsay via nc -lN
    Pod-->>Svc: HTTP/1.1 200 (<pre>cow art</pre>)
    Svc-->>Ingress: HTTP Response
    Ingress-->>Client: Encrypted HTTPS Response
```

---

## Security Hardening & Design Decisions

- **Minimal Base Image (`debian:trixie-slim`):** Keeps image footprint small while providing `glibc` and `apt` packages (`bash`, `cowsay`, `fortune-mod`, `fortunes-min`, `netcat-openbsd`).
- **Windows CRLF Protection:** `Dockerfile` runs `sed -i 's/\r$//' wisecow.sh` so Windows line endings never break `#!/usr/bin/env bash` inside Linux containers.
- **Non-Root Container & Pod SecurityContext:**
  - Container runs as user `wisecow` (`UID 10001` / `GID 10001`).
  - `k8s/deployment.yaml` enforces `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, and `seccompProfile.type: RuntimeDefault`.
- **Non-Blocking Health Probes:** `wisecow.sh` uses a single-threaded `nc -lN` loop where `tcpSocket` probes can block `read line` and trigger false liveness timeouts. Probes use `exec: ["test", "-p", "/app/response"]` to verify the named pipe without interrupting `nc`.
- **TLS 1.3 with Hybrid Post-Quantum Key Exchange:** NGINX Ingress terminates TLS using an ECDSA P-384 (`secp384r1`) certificate in `wisecow-tls` (compatible with Kubernetes `crypto/x509`) and negotiates `TLS_AES_256_GCM_SHA384` with `X25519MLKEM768` on OpenSSL 3.5+ Ingress controllers.

---

## Local Deployment (Docker + Minikube)

### Prerequisites
- Docker, Minikube, `kubectl`, and OpenSSL

### Steps
```bash
# 1. Start Minikube and enable NGINX Ingress
minikube start --driver=docker
minikube addons enable ingress

# 2. Build and load the Wisecow image
docker build -t wisecow:latest .
minikube image load wisecow:latest

# 3. Generate a self-signed ECDSA P-384 TLS certificate and Secret (include localhost SAN)
openssl req -x509 -nodes -days 365 -newkey ec -pkeyopt ec_paramgen_curve:secp384r1 \
  -keyout wisecow.key -out wisecow.crt \
  -subj "/CN=wisecow.local/O=wisecow" \
  -addext "subjectAltName=DNS:localhost,DNS:wisecow.local,IP:127.0.0.1"

kubectl create secret tls wisecow-tls --key=wisecow.key --cert=wisecow.crt

# 4. Deploy manifests (for local image, set image to wisecow:latest & imagePullPolicy: IfNotPresent)
kubectl apply -f k8s/
kubectl set image deployment/wisecow wisecow=wisecow:latest
kubectl patch deployment wisecow -p '{"spec":{"template":{"spec":{"containers":[{"name":"wisecow","imagePullPolicy":"IfNotPresent"}]}}}}'
kubectl rollout status deployment/wisecow

# 5. Access locally in your browser
# HTTPS via NGINX Ingress (port 9443 avoids Windows Hyper-V reserved port 8443):
kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 9443:443
# Open https://localhost:9443

# Or direct HTTP to the Service:
kubectl port-forward svc/wisecow-service 4499:80
# Open http://localhost:4499
```

---

## Remote Kubernetes Deployment (k3s VM)

To host Wisecow on a remote Linux VM with **k3s** and NGINX Ingress:

1. **Install k3s and NGINX Ingress on the VM:**
   ```bash
   curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="--disable=traefik --tls-san=<VM_EXTERNAL_IP>" sh -
   kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.12.0/deploy/static/provider/baremetal/deploy.yaml
   ```
2. **Allow HTTP/HTTPS (`80`/`443`) and Kubernetes API (`6443`)** in your VM firewall, then create the `wisecow-tls` Secret and apply `k8s/` as shown above.

---

## CI/CD Pipeline (GitHub Actions)

The workflow in [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) runs on pushes and pull requests to `main`:
1. **Build & Push (`build-and-push`):** Builds the Docker image with Buildx and pushes `ghcr.io/<owner>/<repo>:latest` and `:<sha>` on `main` using `GITHUB_TOKEN`.
2. **Continuous Deployment (`deploy`):** On pushes to `main`, if the `KUBE_CONFIG` repository secret (base64-encoded `kubeconfig`) is configured, it substitutes the image tag in `k8s/deployment.yaml`, runs `kubectl apply -f k8s/`, and waits for `kubectl rollout status deployment/wisecow`.

### Required GitHub Setup
1. The image in `k8s/deployment.yaml` is set to `ghcr.io/sanjeev-kumar78/accuknox-wisecow:latest` (and `ci-cd.yml` automatically lowercases `github.repository` for GHCR).
2. Add a repository secret named `KUBE_CONFIG` containing your base64-encoded `kubeconfig` (with `127.0.0.1` replaced by your VM's external IP).

---

## Problem Statement 2 — Automation Scripts (Python)

Both scripts in `scripts/` use only the Python standard library (no extra `pip` packages required).

### 1. Log File Analyzer ([`scripts/log_analyzer.py`](scripts/log_analyzer.py))
Parses Apache/Nginx access logs for HTTP status code distribution, total **404** errors, most requested pages, and top client IP addresses.

```bash
python scripts/log_analyzer.py scripts/sample_access.log
```

### 2. Application Health Checker ([`scripts/app_health_checker.py`](scripts/app_health_checker.py))
Checks one or more HTTP/HTTPS endpoints, classifies each as `UP` (`2xx`/`3xx`) or `DOWN` (`4xx`/`5xx`, timeout, or connection error), measures latency, and optionally polls continuously (`--interval`) or appends logs (`--log-file`). Exits `0` if all targets are `UP` and `1` otherwise.

```bash
# Single check (use -k / --insecure for self-signed TLS certs)
python scripts/app_health_checker.py -k https://localhost:9443

# Continuous monitoring every 10s with log output
python scripts/app_health_checker.py --interval 10 --log-file health.log https://example.com
```

### 3. Live Routes via Sidecar ([`scripts/status_server.py`](scripts/status_server.py))
Runs as a lightweight sidecar container (`wisecow-status`, port `8080`) in the same Pod as `wisecow.sh` (`4499`), routed through NGINX Ingress so evaluators can inspect everything in a browser:
- `/` → Wisecow ASCII art (`wisecow.sh:4499`)
- `/health` (and `/health?format=json`) → Live `app_health_checker.py` check against `http://127.0.0.1:4499/`
- `/logs` (and `/logs?format=json`, `/logs?source=sample`) → Processed `log_analyzer.py` report plus the last 20 raw access log lines
