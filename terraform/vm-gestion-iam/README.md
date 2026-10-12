# IAM-Server: Terraform + Ansible

Esta carpeta adapta el Terraform `vm-gestion-iam` del obligatorio. Crea una nueva VM
Proxmox **IAM-Server**, VLAN **20**, IP **10.0.20.20/24**, gateway/DNS **10.0.20.1**.
Conserva node `proxmox`, pool `SRD`, template `109`, bridge `vmbr0`, disco `disk1` de
50 GB y CPU `x86-64-v3` con 4 cores. La RAM pasa a 8 GB para los tres contenedores.
El módulo original `../modules/proxmox-vm` no existe en la copia: se agregó un módulo
privado en `./modules/proxmox-vm`, sin cambiar los despliegues de otras carpetas.

## Estado separado: importante para preservar la VM existente

El `terraform.tfstate` antiguo corresponde a **vm-hardening, VM ID 110** y al inventario
compartido. Se conserva en disco, fuera del seguimiento de Git. `backend.tf` selecciona **iam-server.tfstate** para esta
VM nueva. Inicializar con **terraform init -reconfigure**, nunca con `-migrate-state` ni
copiando el estado antiguo sobre el nuevo. No importar la VM 110 como IAM-Server.
El backend nuevo evita administrar la VM anterior; `prevent_destroy` agrega protección
contra reemplazos/destrucciones de IAM mientras su recurso permanezca en configuración.

## Requisitos

- Terraform >=1.7; Ansible Core >=2.16 para los hosts Rocky 10 con Python 3.12.
- Template 109 con Rocky 9/10 x86_64, cloud-init, qemu-guest-agent activo, disco `scsi0`
  de tamaño <=50 GB y usuario sysadmin con sudo sin contraseña. Verificar estos datos
  en Proxmox antes de aplicar; si la interfaz de disco difiere, ajustar el módulo privado.
- Clave privada `sysadmin_ed25519` y pública en raíz del repo. No subir la privada a git.
- VLAN 20 permitida en vmbr0/trunk, IP libre, rutas desde el controlador y acceso a DNS,
  NTP, repositorios del SO, Quay y Docker Hub. Confirmar gateway y DNS 10.0.20.1.
- DNS interno con los registros indicados abajo. No se modifica DNS público.
- Completar las redes IPv4 autorizadas para SSH, incluyendo la del controlador Ansible.

## DNS para ort.edu.uy

| Registro interno | Valor |
|---|---|
| iam-server.ort.edu.uy A | 10.0.20.20 |
| keycloak.ort.edu.uy A | 10.0.20.20 |
| ipa-ca.ort.edu.uy A | 10.0.20.20 |
| 20.20.0.10.in-addr.arpa PTR | iam-server.ort.edu.uy. |
| _ldap._tcp.ort.edu.uy SRV | 0 100 389 iam-server.ort.edu.uy. |
| _kerberos._tcp.ort.edu.uy SRV | 0 100 88 iam-server.ort.edu.uy. |
| _kerberos._udp.ort.edu.uy SRV | 0 100 88 iam-server.ort.edu.uy. |
| _kerberos-master._tcp.ort.edu.uy SRV | 0 100 88 iam-server.ort.edu.uy. |
| _kerberos-master._udp.ort.edu.uy SRV | 0 100 88 iam-server.ort.edu.uy. |
| _kpasswd._tcp.ort.edu.uy SRV | 0 100 464 iam-server.ort.edu.uy. |
| _kpasswd._udp.ort.edu.uy SRV | 0 100 464 iam-server.ort.edu.uy. |
| _kerberos.ort.edu.uy TXT | ORT.EDU.UY |

Revisar también los registros sugeridos por el instalador de FreeIPA. Se usa un DNS
externo existente; FreeIPA no instala DNS integrado. Si el DNS interno sirve la zona
ort.edu.uy, conservar los demás nombres que necesiten los clientes. `/etc/hosts` puede
servir para probar la web, pero no reemplaza SRV para descubrir LDAP/Kerberos.

## 1. Desplegar o administrar la VM

Para administrar la VM ya creada, conservar el estado local `iam-server.tfstate`.
En otro equipo, recuperar ese estado por un canal privado antes de ejecutar un plan;
un clon del repositorio no incluye estados ni credenciales. No iniciar un despliegue
nuevo contra la VM existente con un estado vacio.

Preparar localmente `terraform.tfvars` con `proxmox_endpoint` y, si corresponde,
`proxmox_insecure`. El token puede proporcionarse mediante `TF_VAR_proxmox_api_token`;
si ya esta definido en `terraform.tfvars`, ese valor tiene precedencia. No se distribuyen
archivos de ejemplo. Desde la raiz del repo:

```bash
cd terraform/vm-gestion-iam
read -rsp 'Token Proxmox: ' TF_VAR_proxmox_api_token
export TF_VAR_proxmox_api_token
terraform init -reconfigure
terraform validate
terraform plan -out=iam.tfplan
# Primera instalacion: solo altas de IAM-Server y su inventario.
# VM existente: solo cambios esperados; no debe intentar crear otra IAM-Server.
# En ambos casos: ninguna baja/modificacion de VM 110.
terraform apply iam.tfplan
unset TF_VAR_proxmox_api_token
```

El inventario se
genera en `ansible/iam-server/inventory.ini`, sin sobrescribir inventarios compartidos.
Mantener privados tfvars, planes, estados y backups; están ignorados para archivos
nuevos. Los estados historicos se retiraron del seguimiento conservando las copias
locales; sus versiones anteriores permanecen en el historial de Git.

## 2. Aplicar hardening e instalar contenedores

Conservar `settings.yml` y `secrets.yml` locales; ambos estan excluidos de Git.
En una instalacion nueva, prepararlos antes de ejecutar:

- `settings.yml`: `iam_domain`, `iam_ipa_fqdn`, `iam_keycloak_fqdn`, `iam_ssh_cidrs`,
  `iam_freeipa_image`, `iam_postgres_image`, `iam_keycloak_image`,
  `iam_tls_cert_src` e `iam_tls_key_src` (ambos vacios para TLS de laboratorio).
- `secrets.yml`: `iam_ipa_password`, `iam_db_password` e `iam_keycloak_password`;
  tres contraseñas distintas de al menos 24 caracteres A-Z, a-z, 0-9, guion y guion bajo.

Cifrar `secrets.yml` con `ansible-vault encrypt secrets.yml` solo si aun esta en texto
plano. Si ya esta cifrado, usar `ansible-vault edit secrets.yml` para editarlo.
No se incluyen archivos de ejemplo. Para reejecutar sobre la VM existente, usar
los archivos locales actuales:

```bash
cd ../../ansible/iam-server
ansible-galaxy collection install -r requirements.yml
chmod 600 settings.yml secrets.yml
# Editar settings.yml: completar iam_ssh_cidrs con la IP/red real del controlador.
ansible -i inventory.ini iam_servers -m ping
ansible-playbook -i inventory.ini playbook.yml --ask-vault-pass
```

El playbook valida IP, memoria, DNS, secretos y acceso SSH antes del hardening. Este
incluye una copia del rol `cis_hardening`: SSH por clave, bloqueo de root/contraseña,
banner, auditd y firewalld. No cambia el rol original. No implica certificación CIS
completa. Conserva la política de auditoría del repo: modo single si se llena el disco
de logs; monitorear /var/log/audit. Los parámetros de kernel/reglas inmutables pueden
necesitar un reinicio programado. Comprobar los servicios después del reinicio.

Podman >=4.4 y Quadlet administran FreeIPA, PostgreSQL y Keycloak mediante systemd.
El arranque automático se configura con WantedBy en Quadlet; no ejecutar enable sobre
las unidades generadas. SELinux permanece activo; container_manage_cgroup permite
systemd dentro de FreeIPA. Chrony mantiene la hora necesaria para Kerberos.

Los tres contenedores usan la red del host; firewalld controla ingreso. PostgreSQL
escucha solo en **127.0.0.1:5432**. Keycloak corre `start` con PostgreSQL y HTTPS, sin
modo dev. FreeIPA usa raíz de solo lectura y datos persistentes, sin privileged.
Se reserva **9443** para Keycloak para evitar conflicto con servicios internos de IPA.

| Servicio | Acceso |
|---|---|
| FreeIPA | https://iam-server.ort.edu.uy |
| Keycloak | https://keycloak.ort.edu.uy:9443 |

Firewall: 80/443, 389/636 TCP; 88/464 TCP+UDP; 9443 TCP. SSH solo desde iam_ssh_cidrs.
No se abre 53, 5432 ni gestión de Keycloak. Aplicar ACL de red del laboratorio para
limitar qué VLANs consumen IAM. La primera inicialización puede tardar 30 minutos.

## Credenciales, certificados y datos

Administrador inicial: `admin` en ambos servicios. FreeIPA usa iam_ipa_password también
para Directory Manager. Keycloak usa iam_keycloak_password para su administrador de
bootstrap; crear un administrador permanente y eliminar el temporal luego de ingresar.

Keycloak genera TLS autofirmado de laboratorio por defecto (365 días). Confiar ese
certificado en clientes o proporcionar iam_tls_cert_src e iam_tls_key_src de una CA
interna. La CA debe estar instalada en el trust store de la VM para la prueba HTTPS.
FreeIPA crea su propia CA. No se desactiva TLS globalmente.

Secretos en /etc/iam-server/*.env, permisos 0600, creados solo una vez. Cambiar el Vault
no rota claves ya inicializadas: usar el procedimiento del servicio y actualizar los
archivos coordinadamente. Datos persistentes en /var/lib/iam-server/freeipa y postgres;
certificados en /var/lib/iam-server/tls. Las reejecuciones no eliminan volúmenes.

Para backups consistentes, usar una ventana de parada para respaldar esos directorios,
/etc/iam-server y las unidades Quadlet, o pg_dump para PostgreSQL. Respaldos contienen
secretos y claves CA: almacenarlos protegidos. No cambiar dominio/realm tras inicializar.
Las etiquetas almalinux-9 y postgres:17 son mutables: fijar referencias @sha256 para una
entrega reproducible. No hay autoactualización. Probar restauración antes de upgrades.

## Comprobar el despliegue

```bash
sudo systemctl status iam-freeipa iam-postgres iam-keycloak
sudo podman exec iam-freeipa ipactl status
sudo podman exec iam-postgres pg_isready -U keycloak -d keycloak
sudo journalctl -u iam-freeipa -u iam-keycloak -n 100
sudo firewall-cmd --list-all
sudo ss -lntup
```

Desde un cliente con DNS interno, abrir ambos HTTPS y verificar login. El playbook
espera `ipactl status` y el endpoint OIDC de Keycloak para detectar fallas de arranque.
Si falla, revisar logs antes de reintentar; no borrar volúmenes para solucionar errores.

Este despliegue instala ambos servicios. La federación LDAP FreeIPA → Keycloak no se
configura automáticamente: usar después un realm de aplicación, cuenta LDAP dedicada,
LDAPS con CA de IPA confiada en Keycloak, modo READ_ONLY, atributo uid y base
`cn=users,cn=accounts,dc=ort,dc=edu,dc=uy`.

## Referencias

- [FreeIPA container](https://github.com/freeipa/freeipa-container)
- [Keycloak containers](https://www.keycloak.org/server/containers)
- [Podman Quadlet](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)

La validación local no comprueba el template ni la red real. Durante la preparación no
se ejecutan apply ni playbooks contra la infraestructura.
