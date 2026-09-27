variable "proxmox_endpoint" {
  description = "URL de la API de Proxmox VE"
  type        = string
}

variable "proxmox_api_token" {
  description = "API token de Proxmox (formato user@realm!tokenid=uuid)"
  type        = string
  sensitive   = true
}

variable "proxmox_insecure" {
  description = "Omitir verificación del certificado TLS de Proxmox"
  type        = bool
  default     = false
}
