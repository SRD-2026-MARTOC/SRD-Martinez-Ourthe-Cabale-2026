module "vm" {
  source = "../modules/proxmox-vm"

  vm_name   = "jump-server"
  node_name = "proxmox"
  pool_id   = "SRD"

  cpu_cores        = 2
  cpu_sockets      = 1
  cpu_type         = "x86-64-v3"
  memory_dedicated = 1024

  agent_enabled = true
  agent_timeout = "3m"

  template_vm_id = 109
  clone_full     = true

  disk_size         = 50
  disk_datastore_id = "disk1"

  network_bridge = "vmbr0"
  vlan_id        = 42

  os_type = "l26"
}

# La VM ya existía como recurso suelto antes de pasar al módulo; esto evita
# que Terraform la destruya y la vuelva a crear.
moved {
  from = proxmox_virtual_environment_vm.vm
  to   = module.vm.proxmox_virtual_environment_vm.vm
}
