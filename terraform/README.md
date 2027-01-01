# Infrastructure Google Cloud

Crée le réseau, le cluster GKE, une adresse IP fixe, le dépôt d'images, l'accès de GitHub Actions
et une alerte de budget. L'application elle-même se déploie ensuite avec `k8s/`.

Il faut `gcloud`, `terraform` et un projet Google Cloud avec la facturation activée.

```bash
gcloud auth login
gcloud auth application-default login
cp terraform.tfvars.example terraform.tfvars   # puis y mettre l'identifiant du projet
terraform init
terraform plan     # montre ce qui sera créé, sans rien créer
terraform apply    # crée tout : la facturation commence ici
```

L'état de Terraform reste sur cette machine (`terraform.tfstate`, ignoré par Git). Ne pas le perdre :
sans lui, Terraform ne sait plus ce qu'il a créé.

## Mettre l'application en ligne

Il faut aussi Docker, et un nom de domaine qui mène à l'adresse `gateway_ip` (ici DuckDNS, gratuit).

```bash
gcloud components install gke-gcloud-auth-plugin
terraform output connect          # commande à lancer : connecte kubectl au cluster
python scripts/setup_cluster.py --gke --ip ADRESSE --domain NOM.duckdns.org   # depuis la racine du dépôt
kubectl apply -k k8s                       # images de Docker Hub
kubectl apply -f gke/deployer.yaml         # GitHub Actions a le droit de mettre à jour
kubectl -n istio-system get certificate    # READY : certificat reçu de Let's Encrypt
```

Ensuite, chaque tag de version met le site à jour : voir « Mise en ligne automatique » dans le [README](../README.md).

kubectl garde ce cluster comme cible. Revenir au cluster local : `kubectl config use-context docker-desktop`.

## Tout supprimer

Kubernetes crée lui-même des disques et un répartiteur de charge, que Terraform ne connaît pas.
Les supprimer d'abord, sinon ils restent facturés. **Les données sont perdues.**

```bash
kubectl config current-context    # vérifier que c'est bien le cluster GKE
kubectl delete namespace parking-manager
kubectl -n istio-system delete service istio-ingressgateway
kubectl get pv                    # attendre que la liste soit vide
terraform destroy
```
