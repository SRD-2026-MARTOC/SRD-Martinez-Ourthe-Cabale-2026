# Ansible: JumpServer CE + Teleport CE en contenedores (misma VM)

Playbook para desplegar, en la misma VM del homelab, dos soluciones de
bastión/PAM cada una en su propio contenedor Docker:

- **JumpServer CE** (imagen `jumpserver/jms_all`, single-container "all-in-one").
- **Teleport CE** (imagen oficial distroless, un proceso auth+proxy+ssh).

Pensado para comparar ambas alternativas en el marco del obligatorio
(letra: bastión de acceso remoto con integración IAM, RBAC y auditoría).

## Requisitos previos

En la máquina de control (donde corre Ansible):

```bash
python3 -m pip install --user ansible
ansible-galaxy collection install -r requirements.yml
```

En la VM destino: Debian o Ubuntu, acceso SSH con un usuario con sudo,
puertos libres 8080, 8443, 2222 (JumpServer) y 3080, 3025, 3023, 3022
(Teleport). Ajustar `inventory/hosts.ini` con la IP/usuario reales.

## Uso

1. Editar `inventory/hosts.ini` (IP de la VM, usuario, clave SSH).
2. Generar valores propios de `SECRET_KEY`, `BOOTSTRAP_TOKEN` y el token
   estático de Teleport, y reemplazarlos en `group_vars/all.yml`
   (o, mejor, moverlos a un `group_vars/vault.yml` cifrado):
   ```bash
   openssl rand -base64 37   # para SECRET_KEY / tokens
   ansible-vault create group_vars/vault.yml
   ```
3. Correr el playbook:
   ```bash
   ansible-playbook site.yml --ask-become-pass
   ```
4. Verificar:
   ```bash
   docker ps                     # deben verse los contenedores jumpserver y teleport
   docker logs -f jumpserver      # confirmar que terminó de arrancar (puede tardar minutos)
   docker logs -f teleport
   ```
5. Primer acceso:
   - **JumpServer**: `https://<IP-VM>:8443` — usuario/clave inicial `admin` /
     la que pida el primer login (revisar logs si pide setear una).
     SSH interactivo: `ssh -p 2222 <usuario>@<IP-VM>`.
   - **Teleport**: crear el primer usuario dentro del contenedor:
     ```bash
     docker exec -it teleport tctl users add admin --roles=editor,access --logins=root,admin
     ```
     Luego entrar a `https://<IP-VM>:3080/web` con el link de invitación que
     imprime ese comando, o por CLI: `tsh login --proxy=<IP-VM>:3080 --insecure homelab-bastion`.

## Decisiones documentadas (para la justificación técnica del obligatorio)

- **Un contenedor por herramienta**, no todo en un docker-compose único, para
  poder levantar/bajar cada una de forma independiente mientras se comparan,
  y para que el aislamiento de red/puertos quede explícito.
- **JumpServer**: se usa la imagen *all-in-one* (`jms_all`), pensada por el
  proyecto para pruebas rápidas. Para producción, JumpServer recomienda su
  stack multi-contenedor (core/koko/lion/magnus/chen/redis/db separados),
  desplegado con su instalador oficial. Queda como tarea de "hardening" si
  se elige JumpServer como solución final — ver
  https://docs.jumpserver.org/ antes de esa etapa, la estructura de compose
  cambia entre versiones.
- **Teleport**: se despliega en modo combinado (auth+proxy+ssh en un solo
  proceso), válido para un bastión chico de laboratorio. La licencia CE
  restringe SSO vía OIDC/SAML a la edición Enterprise, y el uso comercial
  de la CE a organizaciones de menos de 100 empleados y USD 10M de
  ingresos anuales — dato relevante si el caso ficticio de la letra supera
  ese tamaño (ver conversación previa para el detalle comparativo).
- **Certificados**: ambos quedan con TLS self-signed por defecto. No exponer
  ninguno de los dos directamente a Internet: en la arquitectura del
  obligatorio deben quedar detrás de pfSense, accesibles sólo vía VPN
  (WireGuard/OpenVPN), tal como se documentó para JumpServer.
- **Secretos**: `SECRET_KEY`, `BOOTSTRAP_TOKEN` y el token estático de
  Teleport están como placeholders en `group_vars/all.yml`. Antes de
  cualquier entrega o demo, moverlos a un archivo cifrado con
  `ansible-vault` — dejarlos en texto plano en un repo es justo el tipo de
  hallazgo que un escaneo (Trivy/Wazuh) debería marcar.

## Estructura del proyecto

```
.
├── ansible.cfg
├── inventory/hosts.ini
├── group_vars/all.yml
├── requirements.yml
├── site.yml
└── roles/
    ├── docker/          # instala Docker Engine + compose plugin
    ├── jumpserver/       # despliega jumpserver/jms_all
    └── teleport/         # despliega teleport (auth+proxy+ssh)
```

## Próximos pasos sugeridos

- Sumar un rol `hardening` (ufw/nftables locales, fail2ban, unattended-upgrades)
  para no depender sólo de pfSense como capa de filtrado.
- Integrar Teleport o JumpServer con Keycloak (IAM) una vez decidida cuál
  de las dos queda como solución final — Teleport CE no lo permite (ver
  nota de licencia arriba), por lo que si se necesita SSO real, JumpServer
  es la opción viable dentro del alcance gratuito.
- Agregar tareas de verificación post-despliegue (`ansible.builtin.uri`
  contra los health-checks, y un test de conexión SSH) para poder correr
  el playbook en un pipeline de CI antes de la entrega.
