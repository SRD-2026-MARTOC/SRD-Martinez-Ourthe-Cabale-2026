locals {
  ip_address = "10.0.42.42/24"

  # Par de claves de sysadmin, generado en la raíz del repo
  ssh_key_path = abspath("${path.module}/../../sysadmin_ed25519")
}

module "vm" {
  source = "../modules/proxmox-vm"

  vm_name   = "jumpserver-v3"
  node_name = "proxmox"
  pool_id   = "SRD"

  cpu_cores        = 4
  cpu_sockets      = 1
  cpu_type         = "x86-64-v3"
  memory_dedicated = 8192

  agent_enabled = true
  agent_timeout = "3m"

  template_vm_id = 109
  clone_full     = true

  disk_size         = 50
  disk_datastore_id = "disk1"

  network_bridge = "vmbr0"
  vlan_id        = 42

  # IP fija vía cloud-init (el template tiene que tener cloud-init instalado)
  ip_address  = local.ip_address
  ip_gateway  = "10.0.42.1"
  dns_servers = ["172.16.0.1"]

  # Usuario y clave para SSH/Ansible (cloud-init deshabilita el login con contraseña)
  ci_user         = "sysadmin"
  ssh_public_keys = [trimspace(file("${local.ssh_key_path}.pub"))]

  os_type = "l26"
}

# Inventario de Ansible para el playbook de JumpServer. Va en un archivo propio
# para no pisar inventory.ini, que lo genera terraform/app-hardening-dmz.
resource "local_file" "ansible_inventory" {
  filename        = "${path.module}/../../ansible/hardening/inventory-jumpserver.ini"
  file_permission = "0644"
  content = templatefile("${path.module}/inventory.ini.tftpl", {
    host_name = "jumpserver"
    host_ip   = split("/", local.ip_address)[0]
    ssh_key   = local.ssh_key_path
  })
}
