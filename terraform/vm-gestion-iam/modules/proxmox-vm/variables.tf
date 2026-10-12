variable "vm_name" {
  type = string
}

variable "node_name" {
  type = string
}

variable "pool_id" {
  type = string
}

variable "cpu_cores" {
  type = number
}

variable "cpu_sockets" {
  type = number
}

variable "cpu_type" {
  type = string
}

variable "memory_dedicated" {
  type = number
}

variable "agent_enabled" {
  type = bool
}

variable "agent_timeout" {
  type = string
}

variable "template_vm_id" {
  type = number
}

variable "clone_full" {
  type = bool
}

variable "disk_size" {
  type = number
}

variable "disk_datastore_id" {
  type = string
}

variable "network_bridge" {
  type = string
}

variable "vlan_id" {
  type = number
}

variable "ip_address" {
  type = string
}

variable "ip_gateway" {
  type = string
}

variable "dns_servers" {
  type = list(string)
}

variable "ci_user" {
  type = string
}

variable "ssh_public_keys" {
  type = list(string)
}

variable "os_type" {
  type = string
}
