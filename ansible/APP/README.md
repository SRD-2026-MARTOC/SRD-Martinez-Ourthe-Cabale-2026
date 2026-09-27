# APP-Server: intranet CDG con Nginx

El servidor está definido en `../../terraform/APP` y su nombre en Proxmox ya es
`APP-Server`. Ansible configura también ese hostname dentro del sistema operativo.
El playbook requiere **Rocky Linux 10.2**, acceso SSH, Python 3 y permisos sudo o root.
Verifica la distribución y la versión 10.2 antes de modificar el servidor.
Este ajuste no instala ni actualiza la versión del sistema operativo de la VM.

Publica el HTML y los logos existentes (`index.html`, `ort.png`, `cdg_uy.png`)
en `/usr/share/nginx/cdg-intranet`, configura SELinux si está habilitado y abre
HTTP en la zona predeterminada de firewalld. Permite SSH antes de iniciar el
firewall. Si la interfaz usa otra zona, adaptar las tareas de firewall antes de ejecutar.

Administra `/etc/nginx/nginx.conf` y `/etc/nginx/conf.d/cdg-intranet.conf`,
con copia de respaldo al modificarlos. La intranet es el sitio predeterminado
para acceder por IP. La plantilla `templates/cdg-intranet.conf.j2` reemplaza
el uso del antiguo `files/cdg-intranet.conf`, que se conserva como referencia.
Otros sitios existentes en `conf.d` deben ser compatibles con este sitio predeterminado.

## Preparación

Desde `ansible/APP`, con Ansible instalado en la máquina de control:

```bash
ansible-galaxy collection install -r requirements.yml
```

Completar `ansible_host` y `ansible_user` en `inventory.ini` con los datos reales.
Terraform usa DHCP y el estado actual no informa una IP; obtenerla desde la
consola de Proxmox o la concesión DHCP. No usar la IP de administración de Proxmox.
El playbook se detiene antes de conectarse si quedan valores `PENDIENTE`.

## Validación y ejecución

```bash
ansible-playbook -i inventory.ini playbook.yml --syntax-check
ansible -i inventory.ini cdg_servers -m ansible.builtin.ping
ansible-playbook -i inventory.ini playbook.yml --ask-become-pass
```

Omitir `--ask-become-pass` si se usa root o sudo sin contraseña. Para autenticación
SSH por contraseña agregar `--ask-pass`; no guardar contraseñas en el inventario.
`--check --diff` permite una simulación parcial: en un servidor sin paquetes
instalados algunas tareas dependientes de ellos pueden fallar en ese modo.

La actualización completa del sistema está desactivada por defecto. Para activarla:

```bash
ansible-playbook -i inventory.ini playbook.yml -e '{"update_all_packages": true}'
```

El playbook valida `nginx -t` antes de recargar y comprueba por HTTP el contenido
HTML y ambos logos desde el servidor. Al finalizar, acceder a `http://IP_DEL_SERVIDOR/`
desde un equipo con acceso a la VLAN 50. El nombre `intranet.cdg.uy` requiere un
registro DNS hacia esa IP; este playbook no administra DNS ni configura HTTPS.

Crear o editar estos archivos no ejecuta el despliegue ni modifica Terraform.
