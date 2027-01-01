# API de Google Cloud utilisées par le projet
resource "google_project_service" "apis" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "compute.googleapis.com",
    "container.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

data "google_project" "this" {
  depends_on = [google_project_service.apis]
}

# --- Réseau ---

resource "google_compute_network" "main" {
  name                    = "parking-manager"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.apis]
}

resource "google_compute_subnetwork" "main" {
  name                     = "parking-manager"
  network                  = google_compute_network.main.id
  region                   = var.region
  ip_cidr_range            = "10.10.0.0/20"
  private_ip_google_access = true

  secondary_ip_range {
    range_name    = "pods"
    ip_cidr_range = "10.20.0.0/16"
  }
  secondary_ip_range {
    range_name    = "services"
    ip_cidr_range = "10.30.0.0/20"
  }
}

# Adresse fixe de la gateway : c'est elle que le nom DuckDNS désigne
resource "google_compute_address" "gateway" {
  name       = "parking-manager-gateway"
  region     = var.region
  depends_on = [google_project_service.apis]
}

# --- Images ---

resource "google_artifact_registry_repository" "images" {
  repository_id = "parking-manager"
  location      = var.region
  format        = "DOCKER"
  description   = "Images de ParkingManager"
  depends_on    = [google_project_service.apis]
}

# --- Cluster ---

# Identité des machines : seulement les droits dont elles ont besoin
resource "google_service_account" "nodes" {
  account_id   = "parking-manager-nodes"
  display_name = "Machines du cluster ParkingManager"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "nodes" {
  project = var.project_id
  role    = "roles/container.defaultNodeServiceAccount"
  member  = google_service_account.nodes.member
}

resource "google_artifact_registry_repository_iam_member" "nodes" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = google_service_account.nodes.member
}

resource "google_container_cluster" "main" {
  name       = "parking-manager"
  location   = var.zone # une seule zone : moins cher, suffisant pour une démonstration
  network    = google_compute_network.main.id
  subnetwork = google_compute_subnetwork.main.id

  # Les machines sont décrites plus bas : celles créées par défaut sont supprimées aussitôt.
  # Option dépréciée, mais s'en passer demande une version très récente de GKE.
  remove_default_node_pool = true
  initial_node_count       = 1

  # Permet `terraform destroy` à la fin du projet
  deletion_protection = false

  ip_allocation_policy {
    cluster_secondary_range_name  = "pods"
    services_secondary_range_name = "services"
  }

  # Dataplane V2 applique les NetworkPolicy, sans k8s/addons/network-policies.yaml
  datapath_provider = "ADVANCED_DATAPATH"

  release_channel {
    channel = "REGULAR"
  }

  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  depends_on = [google_project_service.apis]
}

resource "google_container_node_pool" "main" {
  name               = "main"
  cluster            = google_container_cluster.main.id
  initial_node_count = 2

  autoscaling {
    min_node_count = 2
    max_node_count = var.max_nodes
  }

  node_config {
    machine_type    = var.machine_type
    disk_type       = "pd-balanced"
    disk_size_gb    = 30
    service_account = google_service_account.nodes.email
    oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]

    # Les pods n'ont pas accès à l'identité de la machine
    workload_metadata_config {
      mode = "GKE_METADATA"
    }
    shielded_instance_config {
      enable_secure_boot          = true
      enable_integrity_monitoring = true
    }
  }

  # Changer le nombre de départ recréerait les machines
  lifecycle {
    ignore_changes = [initial_node_count]
  }

  depends_on = [
    google_project_iam_member.nodes,
    google_artifact_registry_repository_iam_member.nodes,
  ]
}
