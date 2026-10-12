terraform {
  required_version = ">= 1.7, < 2.0"
  # Estado nuevo: terraform.tfstate corresponde a vm-hardening (ID 110).
  # Inicializar con -reconfigure, NUNCA -migrate-state.
  backend "local" {
    path = "iam-server.tfstate"
  }
}
