output "vm_name" {
  value = module.vm.vm_name
}

output "vm_ip" {
  value = module.vm.vm_ip
}

output "vm_ipv4_addresses" {
  value = module.vm.vm_ipv4_addresses
}

output "vm_vlan" {
  value = module.vm.vm_vlan
}

output "ansible_inventory" {
  value = local_file.ansible_inventory.filename
}
