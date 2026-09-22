terraform {
  required_providers {
    proxmox = {
      source  = "bpg/proxmox"
      version = "~> 0.113.0" # revisa la última versión estable en el registry
    }
  }
}

provider "proxmox" {
  endpoint  = var.proxmox_endpoint
  api_token = var.proxmox_api_token
  insecure  = var.proxmox_insecure
}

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
        address = "dhcp"
      }
    }
  }

  operating_system {
    type = var.os_type
  }
}
