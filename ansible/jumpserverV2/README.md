# JumpServer sobre Rocky Linux 10.2

Playbook para una VM nueva Rocky Linux 10.2 x86_64: hostname `JumpServer`, actualización de paquetes, SELinux enforcing, SSH por clave sin root ni forwarding, firewalld, auditd, chrony, logs persistentes y parámetros básicos del kernel. Instala JumpServer Community v5.0.0 con el instalador oficial, Docker y almacenamiento local. No instala Teleport.

## Prueba de instalación sin hardening (configuración actual)

`group_vars/all.yml` define `jumpserver_hardening_enabled: false`. Los campos exclusivos del hardening están comentados. Este modo instala dependencias, establece `JumpServer` como hostname e instala la aplicación; omite las validaciones de usuario/clave/redes, la prueba de sudo sin contraseña y los cambios de SSH/firewall del playbook. Los parámetros de aplicación y los requisitos de Rocky/CPU/RAM permanecen activos porque son necesarios para instalar.

Con la IP y usuario configurados en `inventory/hosts.ini`:

```bash
ansible-playbook -i inventory/hosts.ini site.yml --ask-pass --ask-become-pass
```

Se conservan las reglas existentes del host; el instalador oficial puede realizar sus ajustes de red Docker. Este modo no revierte hardening ni filtros aplicados por ejecuciones anteriores. Probar en una red de laboratorio: no aplica la lista de redes permitidas para los puertos Docker. La comprobación final verifica HTTP local, no conectividad desde otros equipos.

Para activar el hardening después, descomentar/completar sus variables y cambiar `jumpserver_hardening_enabled: true`. Las instrucciones siguientes de claves y redes corresponden a ese modo.

## Preparación

Requisitos del destino: CPU compatible con x86-64-v3, 4 vCPU, 8 GB RAM y al menos 100 GB de disco disponibles para sistema, imágenes y datos; salida a Internet (repositorios Rocky, GitHub y registros de contenedores). SELinux debe estar habilitado. El usuario `rocky` debe existir y tener sudo sin contraseña. El controlador necesita Ansible y una clave SSH cuyo acceso al host esté verificado en known_hosts.

1. Editar `inventory/hosts.ini`: IP real, usuario e identidad SSH.
2. Completar `group_vars/all.yml`: usuario coincidente con el inventario, clave pública, `jumpserver_admin_cidrs` y `jumpserver_client_cidrs`. Ejemplo: `['192.168.10.0/24']`. Incluir el origen real del controlador (considerar NAT/VPN). No usar `0.0.0.0/0` para administración.
3. Revisar interfaz externa, dominio/IP de acceso y subred Docker para evitar solapamientos. Esta configuración presupone una única interfaz de ingreso. Para múltiples interfaces, extender el filtro antes de desplegar.
4. Opcionalmente fijar el SHA256 verificado del tarball en `jumpserver_installer_checksum`.

```bash
cd /home/sysadmin/SRD-Martinez-Ourthe-Cabale-2026/ansible/jumpserverV2
ansible-galaxy collection install -r requirements.yml
ansible-playbook site.yml --syntax-check
ansible-playbook site.yml
```

Antes de restringir SSH se prueba una conexión nueva, sin contraseñas, y `sudo -n true` usando la identidad del inventario. La prueba presupone conexión SSH directa; adaptar si se usa ProxyJump. Conservar acceso a la consola de la VM durante el primer despliegue. No se reinicia automáticamente tras actualizar el kernel.

## Ejecución después de Terraform/Proxmox

La configuración relacionada está en `../../terraform/jumpserverV2` (no `jumpserver2`). Terraform clona el template indicado por `template_vm_id`; no instala Rocky desde una ISO. Verificar que el template o la VM resultante tenga Rocky Linux 10.2.

Al revisar los valores actuales: 4 cores, 1 socket y CPU `x86-64-v3` son adecuados; `memory_dedicated = 2048` y `disk_size = 50` deben ajustarse antes del despliegue. En `terraform/jumpserverV2/terraform.tfvars`, usar como mínimo:

```hcl
memory_dedicated = 8192
disk_size        = 100
```

Si se amplía el disco clonado, comprobar dentro de Rocky que la partición/LVM y el filesystem también crezcan; ampliar el disco virtual no garantiza espacio utilizable en el sistema invitado.

El bloque `initialization` configura DHCP de forma literal. Actualmente `ip_address` e `ip_gateway` no se usan en el recurso. Como `agent_enabled = false`, no depender de `terraform output vm_ip` para obtener una IP: consultarla en la consola de Proxmox con `ip -4 addr` o en las concesiones DHCP. Para un servidor, conviene una reserva DHCP estable.

Después de `terraform apply` y de terminar la inicialización del sistema:

1. Verificar Rocky 10.2, RAM y espacio disponibles desde la consola de la VM.
2. Preparar en el template o la VM un usuario administrador con clave SSH y sudo sin contraseña. Terraform no define `user_account` ni inyecta una clave en su configuración actual. El playbook requiere que ese acceso ya funcione; los valores de ejemplo usan `rocky`.
3. Comprobar la huella SSH por un canal confiable y realizar una primera conexión desde el controlador para registrar la clave del host en `known_hosts`.
4. Completar `inventory/hosts.ini` con la IP DHCP real, el usuario y el archivo de clave privada. Completar las variables indicadas en Preparación.
5. Desde `ansible/jumpserverV2`, ejecutar `ansible-playbook site.yml`.

El nombre de la VM en Proxmox (`Jump-ServerV2` actualmente) es independiente del hostname del sistema: Ansible establece este último como `JumpServer`. Esta revisión no ejecutó Terraform ni modificó sus recursos o credenciales.

## Acceso y operación

Acceder a `http://IP_DEL_HOST` desde las redes permitidas. El instalador oficial usa inicialmente `admin` / `ChangeMe`: cambiar esa contraseña en el primer ingreso y habilitar MFA. Este perfil proporciona HTTP para una red privada controlada; antes de exponerlo fuera de ella, configurar HTTPS con certificado válido siguiendo la documentación oficial. No considerar HTTP seguro para credenciales en redes no confiables.

El servicio `jumpserver` arranca la aplicación y aplica un filtro DOCKER-USER: sólo permite HTTP desde las redes cliente, bloqueando otros puertos de contenedores desde la interfaz externa. La edición Community se utiliza vía web. SSH del sistema queda limitado a las redes administrativas. Las reglas se instalan antes de inicializar contenedores y se reaplican mediante un override cada vez que Docker arranca. Tras recargar firewalld, ejecutar `sudo systemctl restart jumpserver` para reaplicar y verificar el filtro Docker.

```bash
sudo systemctl status jumpserver
sudo /opt/jumpserver-installer-v5.0.0/jmsctl.sh status
sudo iptables -S DOCKER-USER
sudo iptables -S JMS-ACCESS
sudo sshd -T
getenforce
```

Los secretos generados se conservan en `/opt/jumpserver/config/config.txt` (root, 0600); datos en `/data/jumpserver`. Respaldar ambos de forma protegida: perder SECRET_KEY puede impedir recuperar credenciales cifradas. La marca `.ansible-installed` evita repetir la inicialización después de éxito y permite reintentar instalaciones fallidas. Cambiar la versión no sustituye un procedimiento de actualización con backup: este playbook está destinado a instalaciones nuevas. El modo `--check` es parcial en una VM vacía porque faltan archivos y servicios que crea el instalador.

Las listas de redes se aplican de forma autoritativa al filtro Docker, pero las reglas SSH antiguas de firewalld deben retirarse explícitamente al cambiar las redes administrativas. No reemplaza una auditoría CIS ni el hardening interno de JumpServer. Validar conectividad permitida y denegada desde equipos externos tras instalar y tras reiniciar.

Referencias oficiales:
- https://docs.jumpserver.org/zh/v4/en/installation/setup_linux_standalone/requirements/
- https://docs.jumpserver.org/zh/v4/en/installation/setup_linux_standalone/online_install/
- https://github.com/jumpserver/installer/tree/v5.0.0

## Compatibilidad Rocky 10.2

El playbook admite específicamente Rocky 10.2. Se solicita `iptables-nft` explícitamente (AppStream), que proporciona la interfaz iptables utilizada por Docker y DOCKER-USER; esto no equivale al backend nftables nativo de Docker. No configurar Docker con `firewall-backend=nftables` sin adaptar el filtro. Se incluye `python3-dnf` para el módulo DNF de Ansible.

Ver `VALIDACION-ROCKY-10.2.md` para alcance y resultados de las pruebas. La disponibilidad de paquetes y el análisis del instalador no certifican una instalación completa con SELinux enforcing.

## Diagnóstico de instalación

La instalación se ejecuta de forma síncrona para evitar la capa de ejecución asíncrona que antes ocultaba el error. El comando tiene un límite de 3600 segundos (`jumpserver_install_timeout`) y un bloqueo para impedir dos instaladores simultáneos. Ansible muestra los errores de ejecución y el código de salida; la salida completa del instalador se guarda en la VM en `/var/log/jumpserver-installer/install.log`, dentro de un directorio root 0700 y archivo 0600.

Si falla, revisar desde la VM:

```bash
sudo tail -n 80 /var/log/jumpserver-installer/install.log
```

El archivo puede contener contraseñas o tokens: no compartir el registro completo sin revisarlo. Cada intento sobrescribe el registro anterior después de adquirir el bloqueo. Un código 124 indica que se agotó el tiempo; 75 indica otra instalación activa. Si no existe el registro, el fallo ocurrió antes de iniciar el instalador. La marca `.ansible-installed` sólo se escribe después de una ejecución correcta. No se atribuye una causa al fallo anterior sin su diagnóstico real.
