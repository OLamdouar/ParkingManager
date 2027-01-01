# Prévient par e-mail les administrateurs de la facturation. N'arrête PAS les dépenses.
resource "google_billing_budget" "main" {
  count           = var.billing_account == "" ? 0 : 1
  provider        = google.billing
  billing_account = var.billing_account
  display_name    = "ParkingManager"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
    # Compter la dépense réelle : sinon les crédits gratuits la cachent et aucune alerte ne part
    credit_types_treatment = "EXCLUDE_ALL_CREDITS"
  }

  amount {
    specified_amount {
      units = tostring(var.budget)
    }
  }

  dynamic "threshold_rules" {
    for_each = [0.25, 0.5, 0.9, 1]
    content {
      threshold_percent = threshold_rules.value
    }
  }

  depends_on = [google_project_service.apis]
}
