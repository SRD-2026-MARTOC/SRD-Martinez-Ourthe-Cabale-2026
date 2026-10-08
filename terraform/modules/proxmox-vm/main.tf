resource "proxmox_virtual_environment_vm" "vm" {
  name      = var.vm_name
  node_name = var.node_name
  pool_id   = var.pool_id
 
  cpu {
    cores   = var.cpu_cores
    sockets = var.cpu_sockets
    type    = var.cpu_type
  }
 
  memory {
    dedicated = var.memory_dedicated
  }
 
  agent {
    enabled = var.agent_enabled
    timeout = var.agent_timeout
  }
 
  scsi_hardware = "virtio-scsi-pci"
  boot_order    = ["scsi0"]
 
  reboot_after_update = true
 
  clone {
    vm_id = var.template_vm_id
    full  = var.clone_full
  }
 
  disk {
    interface    = "scsi0"
    size         = var.disk_size
    datastore_id = var.disk_datastore_id
    file_format  = "raw" # LVM-thin no soporta qcow2
  }
 
  network_device {
    model   = "virtio"
    bridge  = var.network_bridge
    vlan_id = var.vlan_id
  }
 
  initialization {
    datastore_id = var.disk_datastore_id
    interface    = "ide2"
 
    ip_config {
      ipv4 {
        address = var.ip_address
        gateway = var.ip_address == "dhcp" ? null : var.ip_gateway
      }
    }
 
    dynamic "user_account" {
      for_each = var.ci_user != null ? [1] : []
      content {
        username = var.ci_user
        keys     = var.ssh_public_keys
      }
    }
 
    dynamic "dns" {
      for_each = length(var.dns_servers) > 0 ? [1] : []
      content {
        servers = var.dns_servers
      }
    }
  }
 
  operating_system {
    type = var.os_type
  }
}
 
