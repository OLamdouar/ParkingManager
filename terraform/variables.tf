variable "project_id" {
  description = "Identifiant du projet Google Cloud"
  type        = string
}

variable "region" {
  description = "Région du réseau, de l'adresse IP et des images"
  type        = string
  default     = "europe-west1"
}

variable "zone" {
  description = "Zone du cluster, dans la région"
  type        = string
  default     = "europe-west1-b"
}

variable "machine_type" {
  description = "Type des machines du cluster"
  type        = string
  default     = "e2-standard-2"
}

variable "max_nodes" {
  description = "Nombre maximum de machines : limite aussi la dépense"
  type        = number
  default     = 3

  validation {
    condition     = var.max_nodes >= 2
    error_message = "Il faut au moins 2 machines."
  }
}

variable "github_repository" {
  description = "Dépôt GitHub qui a le droit de déployer"
  type        = string
  default     = "OLamdouar/ParkingManager"
}

variable "billing_account" {
  description = "Compte de facturation (XXXXXX-XXXXXX-XXXXXX). Vide : pas d'alerte de budget"
  type        = string
  default     = ""
}

variable "budget" {
  description = "Budget mensuel, dans la monnaie du compte de facturation"
  type        = number
  default     = 50
}
