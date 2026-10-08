output "vm_name" {
  description = "Nombre de la VM"
  value       = proxmox_virtual_environment_vm.vm.name
}
 
locals {
  # IPv4 por interfaz, sin loopback (127.0.0.0/8) ni interfaces que queden vacías
  ipv4_by_interface = {
    for name, ips in zipmap(
      proxmox_virtual_environment_vm.vm.network_interface_names,
      proxmox_virtual_environment_vm.vm.ipv4_addresses
    ) :
    name => [for ip in ips : ip if !startswith(ip, "127.")]
    if length([for ip in ips : ip if !startswith(ip, "127.")]) > 0
  }
}
 
output "vm_ip" {
  description = "Primera IPv4 no-loopback reportada por el guest agent"
  value       = try(flatten(values(local.ipv4_by_interface))[0], null)
}
 
output "vm_ipv4_addresses" {
  description = "IPv4 no-loopback reportadas por el guest agent, agrupadas por interfaz"
  value       = local.ipv4_by_interface
}
 
output "vm_vlan" {
  description = "VLAN configurada en la interfaz de red de la VM"
  value       = var.vlan_id
}
 
