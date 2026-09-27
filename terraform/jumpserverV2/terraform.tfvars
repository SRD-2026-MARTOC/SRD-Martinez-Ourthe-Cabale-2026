proxmox_endpoint  = "https://10.0.42.100:8006/"
proxmox_api_token = "matias@pam!KQy2e0iZ99D=01cfd1c2-476b-42f9-be3a-f4c159f9e203"
proxmox_insecure  = true

vm_name   = "Jump-ServerV2"
node_name = "proxmox"
pool_id   = "SRD"

cpu_cores        = 4
cpu_sockets      = 1
cpu_type         = "x86-64-v3"
memory_dedicated = 8192

# El template 110 todavía no tiene qemu-guest-agent instalado/habilitado.
# Poné agent_enabled = true una vez que lo instales en el template, si no
# el apply se queda esperando su respuesta hasta agent_timeout.
agent_enabled = false
agent_timeout = "3m"

template_vm_id = 110
clone_full     = true

disk_size         = 80
disk_datastore_id = "disk1"

network_bridge = "vmbr0"
vlan_id        = 42


os_type = "l26"

# Para crear otra VM sin tocar esta (jump-server-v2, vm_id 105):
#
#   terraform workspace new jump-server-v3
#   terraform apply -var="vm_name=jump-server-v3" -var="ip_address=10.0.42.12/24"
#
# El workspace nuevo tiene su propio state, así que no toca ni destruye la
# VM del workspace "default". Como vm_id nunca se fija en el código,
# Proxmox le asigna un ID libre distinto al de las VMs que ya existen.
# Para volver a operar la VM de acá: terraform workspace select default
