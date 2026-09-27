module "vm" {
  source = "../modules/proxmox-vm"

  vm_name   = "terransible"
  node_name = "proxmox"
  pool_id   = "SRD"

  cpu_cores        = 4
  cpu_sockets      = 1
  cpu_type         = "x86-64-v3"
  memory_dedicated = 2048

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
