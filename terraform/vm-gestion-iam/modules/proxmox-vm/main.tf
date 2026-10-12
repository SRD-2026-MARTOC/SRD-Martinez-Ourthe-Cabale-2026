terraform {
  required_providers {
    proxmox = {
      source  = "bpg/proxmox"
      version = "~> 0.113.0"
    }
  }
}
# Módulo privado de este despliegue; no altera módulos de otras VMs.
resource "proxmox_virtual_environment_vm" "vm" {
  name      = var.vm_name
  node_name = var.node_name
  pool_id   = var.pool_id
  on_boot   = true
  started   = true
  clone {
    vm_id        = var.template_vm_id
    full         = var.clone_full
    datastore_id = var.disk_datastore_id
  }
  cpu {
    cores   = var.cpu_cores
    sockets = var.cpu_sockets
    type    = var.cpu_type
  }
  memory { dedicated = var.memory_dedicated }
  agent {
    enabled = var.agent_enabled
    timeout = var.agent_timeout
  }
  disk {
    datastore_id = var.disk_datastore_id
    interface    = "scsi0"
    size         = var.disk_size
  }
  network_device {
    bridge  = var.network_bridge
    model   = "virtio"
    vlan_id = var.vlan_id
  }
  initialization {
    datastore_id = var.disk_datastore_id
    dns { servers = var.dns_servers }
    ip_config {
      ipv4 {
        address = var.ip_address
        gateway = var.ip_gateway
      }
    }
    user_account {
      username = var.ci_user
      keys     = var.ssh_public_keys
    }
  }
  operating_system { type = var.os_type }
  lifecycle { prevent_destroy = true }
}
output "vm_name" { value = proxmox_virtual_environment_vm.vm.name }
output "vm_ip" { value = split("/", var.ip_address)[0] }
output "vm_vlan" { value = var.vlan_id }
output "vm_ipv4_addresses" { value = proxmox_virtual_environment_vm.vm.ipv4_addresses }
