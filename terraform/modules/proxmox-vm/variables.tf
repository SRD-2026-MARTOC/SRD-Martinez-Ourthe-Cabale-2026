variable "vm_name" {
  description = "Nombre de la VM"
  type        = string
}
 
variable "node_name" {
  description = "Nodo de Proxmox donde se crea la VM"
  type        = string
}
 
variable "pool_id" {
  description = "Pool de Proxmox al que pertenece la VM"
  type        = string
}
 
variable "cpu_cores" {
  description = "Cantidad de cores de CPU"
  type        = number
  default     = 2
}
 
variable "cpu_sockets" {
  description = "Cantidad de sockets de CPU"
  type        = number
  default     = 1
}
 
variable "cpu_type" {
  description = "Tipo de CPU emulada (ej. x86-64-v2-AES, host, kvm64, EPYC, Skylake-Server, etc.)"
  type        = string
  default     = "x86-64-v3"
}
 
variable "memory_dedicated" {
  description = "Memoria dedicada en MB"
  type        = number
  default     = 2048
}
 
variable "agent_enabled" {
  description = "Habilita la espera del QEMU guest agent (requiere que el template lo tenga instalado y arrancando solo). Ponelo en false si el template todavía no lo tiene, para que apply no se cuelgue."
  type        = bool
  default     = true
}
 
variable "agent_timeout" {
  description = "Tiempo máximo que Terraform espera respuesta del guest agent (ej. \"15m\", \"3m\")"
  type        = string
  default     = "15m"
}
 
variable "template_vm_id" {
  description = "VM ID del template de Proxmox del que se clona la VM"
  type        = number
}
 
variable "clone_full" {
  description = "Full clone (true) o linked clone (false)"
  type        = bool
  default     = true
}
 
variable "disk_size" {
  description = "Tamaño del disco principal en GB"
  type        = number
  default     = 50
}
 
variable "disk_datastore_id" {
  description = "Datastore de Proxmox donde se crea el disco"
  type        = string
}
 
variable "network_bridge" {
  description = "Bridge de red de Proxmox"
  type        = string
  default     = "vmbr0"
}
 
variable "vlan_id" {
  description = "VLAN ID de la interfaz de red"
  type        = number
}
 
variable "ip_address" {
  description = "IPv4 de la VM en notación CIDR (ej. 10.0.42.50/24), o \"dhcp\" para asignación automática"
  type        = string
  default     = "dhcp"
 
  validation {
    condition     = var.ip_address == "dhcp" || can(cidrhost(var.ip_address, 0))
    error_message = "ip_address debe ser \"dhcp\" o una IPv4 en notación CIDR, ej. 10.0.42.50/24 (no olvides el /prefijo)."
  }
}
 
variable "ip_gateway" {
  description = "Gateway IPv4 (obligatorio solo si ip_address no es \"dhcp\")"
  type        = string
  default     = null
}
 
variable "dns_servers" {
  description = "Servidores DNS que cloud-init configura en la VM (vacío = no se configuran)"
  type        = list(string)
  default     = []
}
 
variable "ci_user" {
  description = "Usuario que cloud-init configura en la VM (null = el usuario por defecto de la imagen, sin claves)"
  type        = string
  default     = null
}
 
variable "ssh_public_keys" {
  description = "Claves públicas SSH que cloud-init agrega al authorized_keys de ci_user"
  type        = list(string)
  default     = []
}
 
variable "os_type" {
  description = "Tipo de sistema operativo (ver documentación de Proxmox)"
  type        = string
  default     = "l26"
}
 
