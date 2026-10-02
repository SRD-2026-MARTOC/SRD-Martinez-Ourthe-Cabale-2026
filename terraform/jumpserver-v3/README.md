# JumpServer: despliegue con Terraform + Ansible

Crea la VM `jumpserver-v3` en Proxmox con Terraform y luego instala JumpServer Community (v4.10.19) con Ansible, aplicando el hardening CIS básico.

| Dato | Valor |
|---|---|
| IP | `10.0.42.42/24` (VLAN 42, gateway `10.0.42.1`) |
| Recursos | 4 vCPU, 8 GB RAM, 50 GB disco |
| Usuario SSH | `sysadmin` (solo con clave) |
| Web | `http://10.0.42.42` |

## Requisitos

- Terraform y Ansible (ansible-core 2.15 o superior) instalados.
- Colección `ansible.posix`: `ansible-galaxy collection install ansible.posix`
- La clave `sysadmin_ed25519` (y su `.pub`) en la raíz del repo. No está en git: pedírsela al equipo.
- `terraform.tfvars` con el endpoint y el token de la API de Proxmox.
- Template 109 en Proxmox con cloud-init y qemu-guest-agent.
- Salida a internet desde la VLAN 42 (se descarga de GitHub y Docker Hub).

## Paso a paso

### 1. Crear la VM

```bash
cd terraform/jumpserver-v3
terraform init
terraform plan        # revisar: 1 VM + el inventario de Ansible
terraform apply
```

Además de la VM, Terraform genera `ansible/hardening/inventory-jumpserver.ini`.

### 2. Probar la conexión

```bash
cd ../../ansible/hardening
ansible -i inventory-jumpserver.ini jumpservers -m ping
```

Si responde `pong`, seguir. Si no, esperar un minuto (cloud-init puede no haber terminado) y reintentar.

### 3. Instalar JumpServer

```bash
ansible-playbook -i inventory-jumpserver.ini jumpserver.yml
```

El playbook aplica el hardening y luego instala JumpServer. La tarea "Instalar JumpServer y sus dependencias sin interacción" tarda entre 15 y 30 minutos. Es normal que parezca quieta.

### 4. Seguir el avance (opcional)

En otra terminal:

```bash
ssh -i sysadmin_ed25519 sysadmin@10.0.42.42      # desde la raíz del repo
sudo tail -f /var/log/jumpserver-installer/install.log
```

Al final del log aparece `Fin: ...; código: 0` si todo salió bien.

Otros comandos útiles (ver la dificultad 9 por qué se usa la ruta completa de docker):

```bash
sudo /usr/local/bin/docker ps --format "table {{.Names}}\t{{.Status}}"
sudo /usr/local/bin/docker exec jms_postgresql psql -U postgres -d jumpserver -tc "select count(*) from django_migrations;"
```

### 5. Entrar

Abrir `http://10.0.42.42`. Usuario inicial `admin` / `ChangeMe`; JumpServer pide cambiar la contraseña en el primer ingreso.

## Volver a ejecutar

El playbook se puede correr de nuevo sin problema: conserva `config.txt` (con la contraseña de la base) y no reinstala si ya terminó bien.

Para reinstalar desde cero en la misma VM, borrar **juntos** `/opt/jumpserver` y `/data/jumpserver`, y el marcador `/opt/jumpserver-installer-v4.10.19/.ansible-installed`. Lo más simple es `terraform destroy` + `terraform apply`.

## Dificultades que encontramos

1. **Poca RAM.** La VM tenía 2 GB y el instalador pide unos 8 GB. El playbook frena al inicio con "JumpServer requiere EL x86_64 con 4 CPU y 7500 MB de RAM". Solución: 8 GB en `main.tf`.

2. **VLAN equivocada.** La VM estaba en la VLAN 50 con una IP de la red 42, así que quedaba sin red. Solución: `vlan_id = 42`.

3. **Inventario pisado.** Terraform escribía `inventory.ini`, que también usa `app-hardening-dmz`, y borraba los otros hosts. Solución: el JumpServer usa su propio archivo, `inventory-jumpserver.ini`.

4. **Versión 5.0.0 sin imágenes.** Las imágenes Community de v5.0.0 no están en Docker Hub. Solución: usar v4.10.19.

5. **`get_url` falla en Rocky 10.** Con Python 3.12 en la VM, el módulo `get_url` de Ansible viejo da error. Solución: descargar el instalador con `curl`.

6. **Contraseña de la base desincronizada.** Si se borra `config.txt` pero quedan los datos de postgres, la contraseña nueva no coincide y la instalación queda esperando para siempre. Solución: el playbook lo detecta y frena con un mensaje claro.

7. **Instalación colgada en `upgrade_db`.** El instalador ejecuta `docker exec -i`, que espera a que se cierre la entrada estándar. Bajo Ansible esa entrada nunca se cierra, así que quedaba colgado aunque la migración ya hubiera terminado. Solución: correr el instalador con `< /dev/null`.

8. **"Ya hay una instalación en curso".** Tras cortar una instalación colgada, algún proceso hijo seguía vivo y mantenía tomado el lock del script. Solución: el lock ya no se hereda a los procesos del instalador (`9>&-`). Si vuelve a pasar: `sudo fuser -k /var/log/jumpserver-installer/install.lock`.

9. **`sudo docker`: command not found.** El instalador pone docker en `/usr/local/bin`, y `sudo` en Rocky no busca en esa carpeta. Solución: usar `sudo /usr/local/bin/docker`.

10. **Cosas que parecen error y no lo son:**
    - `docker logs jms_core` muestra `sleep 365d`: durante la instalación el contenedor solo espera a que le ejecuten comandos.
    - Postgres muestra `relation "assets_platform" does not exist`: son consultas que se hacen antes de crear las tablas, solo al principio.
