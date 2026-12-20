# Wisecow Architecture & CI/CD Integration

## 1. Component & Network Topology

```mermaid
flowchart LR
    Dev["Developer Push / PR (main)"] --> GHA["GitHub Actions (ci-cd.yml)"]
    GHA -->|"Build & Push (GITHUB_TOKEN)"| GHCR["GitHub Container Registry (ghcr.io)"]
    GHA -->|"kubectl apply (KUBE_CONFIG secret)"| K8s

    subgraph K8s["Kubernetes Cluster (Minikube / K8s)"]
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

## 2. Request & TLS Connection Sequence

```mermaid
sequenceDiagram
    participant Client as Client / Browser
    participant Ingress as NGINX Ingress (wisecow-ingress)
    participant Secret as TLS Secret (wisecow-tls)
    participant Svc as wisecow-service (:80)
    participant Pod as Wisecow Pod (wisecow.sh :4499)

    Client->>Ingress: HTTPS Request (wisecow.local:443)
    Ingress->>Secret: Read TLS Cert & Private Key
    Secret-->>Ingress: TLS Handshake Material
    Ingress->>Svc: Forward Decrypted HTTP (:80)
    Svc->>Pod: Route TCP Traffic (:4499)
    Pod-->>Pod: Run fortune | cowsay via nc -lN
    Pod-->>Svc: HTTP/1.1 200 (<pre>cow art</pre>)
    Svc-->>Ingress: HTTP Response
    Ingress-->>Client: Encrypted HTTPS Response
```
