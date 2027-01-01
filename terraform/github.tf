# Déploiement depuis GitHub Actions, sans mot de passe ni clé :
# GitHub prouve son identité avec un jeton de courte durée, que Google vérifie.

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub Actions"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
  }

  # Seulement ce dépôt, et seulement pour un tag de version (v3.1.0)
  attribute_condition = <<-EOT
    assertion.repository == "${var.github_repository}" &&
    assertion.ref_type == "tag" &&
    assertion.ref.startsWith("refs/tags/v")
  EOT

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deployer" {
  account_id   = "parking-manager-deployer"
  display_name = "Déploiement depuis GitHub Actions"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account_iam_member" "github" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}

# Publier les images
resource "google_artifact_registry_repository_iam_member" "deployer" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.deployer.member
}

# Trouver le cluster et s'y connecter. Les droits à l'intérieur viendront du rôle « deployer »
# de k8s/base/rbac.yaml, à relier à ce compte.
resource "google_project_iam_member" "deployer" {
  project = var.project_id
  role    = "roles/container.clusterViewer"
  member  = google_service_account.deployer.member
}
