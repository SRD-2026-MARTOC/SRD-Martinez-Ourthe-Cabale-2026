output "vm_name" {
  description = "Nombre de la VM"
  value       = proxmox_virtual_environment_vm.vm.name
}

output "vm_ip" {
  description = "Primera IPv4 no-loopback reportada por el guest agent"
  value = try(
    [for ip in flatten(proxmox_virtual_environment_vm.vm.ipv4_addresses) : ip if ip != "127.0.0.1"][0],
    null
  )
}

output "vm_ipv4_addresses" {
  description = "Todas las IPv4 reportadas por el guest agent, agrupadas por interfaz"
  value       = proxmox_virtual_environment_vm.vm.ipv4_addresses
}

output "vm_vlan" {
  description = "VLAN configurada en la interfaz de red de la VM"
  value       = var.vlan_id
}
