# PipelineSage Kubernetes Deployment Guide (Local Learning Cluster)

## 1. Prerequisites & Local Hardware Constraints
- **Target Cluster**: Single-node `kind` or `minikube` (only after Docker and Compose are verified).
- **Host Hardware Constraint**: Windows laptop with **8 GB RAM** (`Intel i5-1235U`). Keep cluster memory bounded (e.g., `minikube start --memory=2048m --cpus=2` or a single-node `kind` cluster) and tear down the cluster after verification so host RAM stays free.
- **Current Host Status**: `kubectl`, `kind`, and `minikube` are not currently installed on this Windows host, so live cluster apply/rollout verification remains pending until a local cluster tool is installed.

## 2. Create Namespace & Secrets Safely (No Secrets in Git)
```powershell
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml

# Create secret imperatively (do NOT commit real secret YAML files)
kubectl -n pipelinesage create secret generic pipelinesage-secrets `
  --from-literal=POSTGRES_PASSWORD="change_me_local_only" `
  --from-literal=DATABASE_URL="postgresql+psycopg2://postgres:change_me_local_only@pipelinesage-postgres:5432/pipelinesage" `
  --from-literal=GITHUB_PERSONAL_ACCESS_TOKEN=""
```

## 3. Build & Load Local Images (Example for `kind`)
```powershell
docker build -t pipelinesage-backend:local ./backend
docker build --build-arg VITE_API_BASE_URL="" -t pipelinesage-frontend:local ./frontend
kind load docker-image pipelinesage-backend:local pipelinesage-frontend:local
```
*(Setting `VITE_API_BASE_URL=""` lets `nginx.conf` proxy `/api/` and `/health` directly to the Kubernetes `backend:8000` Service.)*

## 4. Deploy Database, Backend & Frontend
```powershell
kubectl apply -f k8s/postgres-pvc.yaml
kubectl apply -f k8s/postgres-deployment.yaml
kubectl apply -f k8s/postgres-service.yaml
kubectl -n pipelinesage rollout status deployment/pipelinesage-postgres

kubectl apply -f k8s/backend-deployment.yaml
kubectl apply -f k8s/backend-service.yaml
kubectl -n pipelinesage rollout status deployment/pipelinesage-backend
kubectl -n pipelinesage exec deployment/pipelinesage-backend -- alembic upgrade head

kubectl apply -f k8s/frontend-deployment.yaml
kubectl apply -f k8s/frontend-service.yaml
kubectl -n pipelinesage rollout status deployment/pipelinesage-frontend
```

## 5. Verification, Rollout Practice & Cleanup
```powershell
# Inspect pods, services, logs, and port-forward
kubectl -n pipelinesage get pods,svc,pvc
kubectl -n pipelinesage logs deployment/pipelinesage-backend --tail=50
kubectl -n pipelinesage port-forward svc/frontend 5173:8080

# Scaling & Rollout / Rollback practice
kubectl -n pipelinesage scale deployment/pipelinesage-backend --replicas=2
kubectl -n pipelinesage rollout history deployment/pipelinesage-backend
kubectl -n pipelinesage rollout undo deployment/pipelinesage-backend

# Cleanup to reclaim laptop RAM
kubectl delete namespace pipelinesage
```
