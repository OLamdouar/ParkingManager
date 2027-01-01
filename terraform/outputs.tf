output "gateway_ip" {
  description = "Adresse à donner à DuckDNS"
  value       = google_compute_address.gateway.address
}

output "connect" {
  description = "Commande pour connecter kubectl au cluster"
  value       = "gcloud container clusters get-credentials ${google_container_cluster.main.name} --zone ${var.zone} --project ${var.project_id}"
}

output "image_registry" {
  description = "Préfixe des images"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}

output "github_provider" {
  description = "workload_identity_provider du workflow GitHub Actions"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "github_service_account" {
  description = "service_account du workflow GitHub Actions"
  value       = google_service_account.deployer.email
}
