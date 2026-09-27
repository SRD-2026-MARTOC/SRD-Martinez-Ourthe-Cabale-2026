# Validación de compatibilidad con Rocky Linux 10.2

Fecha: 2026-09-27. Objetivo: Rocky Linux 10.2 x86_64, CPU x86-64-v3.

## Alcance

Validación de repositorios oficiales, revisión del instalador JumpServer v5.0.0 y pruebas parciales en contenedor Rocky 10.2. No es una certificación de despliegue completo ni de soporte del fabricante para esta combinación exacta.

Imagen utilizada: `rockylinux/rockylinux:10.2`, digest descargado `sha256:827d37bc128288ccf160ee318bb3cb92d591164cb217e92f8bc61e3982ae1834`.

## Hallazgos y cambios

- La restricción original admitía solamente Rocky 9. Se cambió a Rocky 10.2.
- Se solicita explícitamente `iptables-nft`, disponible en AppStream. Su comando reporta `iptables v1.8.11 (nf_tables)`. No confundir esta compatibilidad iptables con el backend nftables nativo de Docker: las reglas DOCKER-USER requieren el backend iptables.
- Se agregó `python3-dnf` explícitamente. Python 3.12.14 pudo importar `dnf`, `firewall` y `selinux`.
- Todos los paquetes declarados se instalaron correctamente dentro del contenedor, usando BaseOS y AppStream.
- El instalador revisado detecta un comando iptables existente y admite `AUTO_INSTALL=1`. Instala Docker mediante binarios estáticos; la compatibilidad de paquetes Docker RPM para CentOS no demuestra por sí misma el funcionamiento de esta instalación.
- JumpServer publica requisitos genéricos Linux/Red Hat y kernel >=4.0; no se encontró una certificación específica Rocky 10.2 en la página de requisitos consultada.

## Pruebas realizadas

- `ansible-playbook site.yml --syntax-check`: correcto.
- Prueba parcial real con Ansible Core 2.16.3 y conexión `community.docker.docker`: 7 tareas correctas, 0 fallidas. Esta versión local permite la prueba, pero para operación usar una versión de Ansible mantenida con soporte Python 3.12.
- Facts: identificación Rocky 10.2 correcta.
- Módulo `ansible.builtin.dnf`: instalación de la lista de paquetes correcta.
- Módulo `ansible.builtin.blockinfile` con el bloque SSH del playbook: validación `sshd -t` correcta.
- `sshd -T`: se comprobaron `PermitRootLogin no`, `PasswordAuthentication no`, `KbdInteractiveAuthentication no`, `AllowTcpForwarding no` y `AllowUsers rocky`.

## Pendiente en una VM Rocky 10.2

No hay un destino real configurado: el inventario conserva 192.0.2.10 de ejemplo. El contenedor no ejecuta el kernel de Rocky ni permite validar SELinux enforcing, arranque systemd, reglas reales del host, reinicios, instalación completa de JumpServer ni acceso remoto.

En una VM nueva: ejecutar el playbook, verificar respuesta web y login, SELinux enforcing sin AVC que impidan la aplicación, acceso SSH por clave permitido, denegación SSH desde otra red y denegación de los puertos Docker no autorizados. Reiniciar y repetir las pruebas. Ejecutar el playbook por segunda vez para comprobar persistencia de secretos y recuperación de servicios. Mantener HTTP limitado a red privada hasta configurar TLS.

## Fuentes

- Rocky 10.2 y requisitos de CPU: https://docs.rockylinux.org/latest/releases/release_notes/10_2/
- Paquetes: https://download.rockylinux.org/pub/rocky/10.2/
- Imagen oficial del proyecto: https://hub.docker.com/r/rockylinux/rockylinux/tags
- Requisitos JumpServer: https://docs.jumpserver.org/zh/v4/en/installation/setup_linux_standalone/requirements/
- Instalador revisado: https://github.com/jumpserver/installer/tree/v5.0.0
