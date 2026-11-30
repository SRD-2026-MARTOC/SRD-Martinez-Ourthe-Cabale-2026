# Machete defensa — Obligatorio SRD

> `<COMPLETAR>` = dato a cargar antes de la defensa.

## Datos rápidos

| Qué | Dónde |
|---|---|
| VM hardening (DMZ) | `10.0.50.10` |
| JumpServer | `http://10.0.42.42` |
| Wazuh manager | `10.0.42.15` |
| Wazuh dashboard | `https://wazuh.cdg.uy` <COMPLETAR puerto> |
| Gestión vulnerabilidades | `10.0.20.30` |
| IdP (Keycloak / FreeIPA) | `iam-ipa` <COMPLETAR URL> |
| Clave SSH | `sysadmin_ed25519` (raíz del repo) |

```bash
ssh -i sysadmin_ed25519 sysadmin@<IP>
```

---

## 1. Hardening

> Todo desde la raíz del repo, con la VPN conectada. VM: `vm-hardening` · `10.0.50.10`.

### 1.1 Desplegar la VM limpia (Terraform)

```bash
cd terraform/app-hardening-dmz
terraform init
terraform destroy          # solo si la VM ya existe y se quiere partir de cero
terraform plan
terraform apply            # crea la VM desde la plantilla 109 + cloud-init
terraform output           # nombre, IP, VLAN
cat ../../ansible/deploys/inventory.ini   # inventario generado por Terraform
ssh-keygen -R 10.0.50.10   # la VM nueva tiene otra huella SSH
cd ../..
```

### 1.2 Estado "antes" (VM base)

```bash
ssh -i sysadmin_ed25519 sysadmin@10.0.50.10
sudo firewall-cmd --list-all        # o: sudo nft list ruleset
sudo auditctl -l                    # vacío / no instalado
ls /etc/ssh/sshd_config.d/          # sin 01-cis-hardening.conf
systemctl status wazuh-agent        # unit not found
```

### 1.3 SCA antes del hardening (OpenSCAP, perfil CIS L1 Server)

En la VM:
```bash
sudo dnf install -y openscap-scanner scap-security-guide
sudo oscap xccdf eval \
  --profile xccdf_org.ssgproject.content_profile_cis_server_l1 \
  --results /tmp/oscap-antes.xml --report /tmp/oscap-antes.html \
  /usr/share/xml/scap/ssg/content/ssg-rl10-ds.xml
sudo grep -o '<score[^>]*>[0-9.]*' /tmp/oscap-antes.xml   # puntaje
sudo chown sysadmin /tmp/oscap-antes.html
```
Traer el reporte (desde el equipo local):
```bash
scp -i sysadmin_ed25519 sysadmin@10.0.50.10:/tmp/oscap-antes.html evidencias-hardening/
```

### 1.4 Ejecutar el hardening (Ansible)

```bash
cd ansible/deploys
ansible servidores -m ping                              # conectividad
ansible-playbook site.yml --check --diff --ask-vault-pass   # opcional: qué va a cambiar
ansible-playbook site.yml --ask-vault-pass              # hardening + agente Wazuh
cd ../..
```
> Sin `group_vars/all/vault.yml` correr sin `--ask-vault-pass` (no se configura la contraseña de consola).
> La primera corrida **reinicia la VM** (parámetros `audit=1` del kernel); el playbook espera a que vuelva.
> `sshd -T` muestra el archivo, no el daemon: para probar de verdad, intentar un login (root / contraseña / origen no permitido).
> Solo una parte: `--tags ssh` · `auditd` · `firewall` · `wazuh`.

### 1.5 Estado "después"

```bash
ssh -i sysadmin_ed25519 sysadmin@10.0.50.10
sudo firewall-cmd --list-all            # sin servicio ssh abierto, sin cockpit/dhcpv6
sudo firewall-cmd --list-rich-rules     # SSH solo desde 192.168.100.0/24 y 10.0.42.42/32
sudo auditctl -l | grep -E 'identity|logins|perm_mod'   # reglas (passwd/shadow, logins)
sudo auditctl -s | grep enabled         # enabled 2 = reglas inmutables
sudo cat /etc/ssh/sshd_config.d/01-cis-hardening.conf
sudo sshd -T | grep -Ei 'passwordauth|pubkeyauth|permitroot|allowusers'
systemctl status wazuh-agent            # active (running)
```
SSH desde un origen no permitido (ej. desde `10.0.20.30`) → debe fallar:
```bash
nc -zv -w 5 10.0.50.10 22
```
Consola de Proxmox: VM → Console → `sysadmin` + contraseña del vault (SSH sigue solo con llave).

### 1.6 SCA después del hardening

**OpenSCAP** (mismo perfil, para comparar puntaje):
```bash
sudo oscap xccdf eval \
  --profile xccdf_org.ssgproject.content_profile_cis_server_l1 \
  --results /tmp/oscap-despues.xml --report /tmp/oscap-despues.html \
  /usr/share/xml/scap/ssg/content/ssg-rl10-ds.xml
sudo grep -o '<score[^>]*>[0-9.]*' /tmp/oscap-despues.xml
sudo chown sysadmin /tmp/oscap-despues.html
```
```bash
scp -i sysadmin_ed25519 sysadmin@10.0.50.10:/tmp/oscap-despues.html evidencias-hardening/
```

**Wazuh SCA** (política `cis_rocky_linux_10`, corre al iniciar el agente y cada 12 h):
```bash
sudo systemctl restart wazuh-agent                    # fuerza un nuevo escaneo
sudo grep -i 'sca' /var/ossec/logs/ossec.log | tail   # "Evaluation finished"
```
Dashboard → Endpoints → `app-hardening-dmz` → Configuration Assessment → *CIS Rocky Linux 10 Benchmark* (puntaje y checks).

---

## 2. IAM

| Mostrar | Dónde |
|---|---|
| IdP | Keycloak: <COMPLETAR URL> |
| Usuarios y grupos | FreeIPA → Identity → Users / Groups |
| RBAC | Keycloak → Realm roles / Groups → mapeo a <COMPLETAR app> |
| Autenticación contra IdP | Login en <COMPLETAR> |
| SSO OIDC (no LDAP) | Botón "Login con Keycloak" en <COMPLETAR app> |
| MFA | Keycloak → Authentication → OTP |
| Logging | Keycloak → Realm settings → Events <COMPLETAR destino> |

---

## 3. Acceso administrativo (JumpServer)

1. Conectar VPN: <COMPLETAR cliente/perfil>
2. Abrir `http://10.0.42.42`
3. Login **admin** (<COMPLETAR usuario>) → ve activos de servidores
4. Login **común** (<COMPLETAR usuario>) → ve menos activos / falla
5. Política: <COMPLETAR — grupo IAM → permiso de activos en JumpServer>

---

## 4. SIEM (Wazuh)

| Mostrar | Dónde |
|---|---|
| Agente activo | Dashboard → Agents (`app-hardening-dmz`, `web-server-php`…) |
| Salud del server | Agente → Configuration Assessment (SCA) |
| Caso 1: alerta + respuesta | 3 OTP mal en Keycloak (5 min) → **100205** → `keycloak-revoke` deshabilita usuario → **100521** |
| Caso 2: alerta + respuesta | SSH a web-server-php fuera de horario/finde → **100240/100241** → `firewall-drop` 60 s |
| Caso de uso DNS | `nslookup zhimaly.com 10.0.42.1` → **100223** (decoder `pf-unbound`) |
| Inteligencia | Lista `dominios-maliciosos` (URLhaus, `update-wazuh-domains.py`) + CISA KEV / EPSS (sección 5) |
| Reglas / decoders | `documentacion/wazuh/README.md` (tabla de reglas) |

Ver la respuesta del caso 1 (en wazuh-server):
```bash
sudo tail -3 /var/ossec/logs/keycloak-revoke.json
```
Dashboard → Threat Hunting → filtrar `rule.id: (100205 or 100521 or 100240)`

En el agente:
```bash
sudo systemctl status wazuh-agent
sudo tail -f /var/ossec/logs/ossec.log
```

---

## 5. Vulnerabilidades

**Fuente:** Wazuh → Vulnerability Detection (índice `wazuh-states-vulnerabilities*`)

**Procesamiento:** `scripts/vulnmgmt/vulnmgmt.py` (Python) en `10.0.20.30`
Wazuh → + CISA KEV + FIRST EPSS + criticidad del activo → prioridad P1–P4

```bash
ssh -i sysadmin_ed25519 sysadmin@10.0.20.30
sudo systemctl start vulnmgmt.service
sudo journalctl -u vulnmgmt.service -n 5 -o cat
# → 9992 hallazgos | P1=44 P2=143 P3=7915 P4=1890 | 187 accionables
```

**Salida priorizada** (n vulnerabilidades → pocas acciones):
```bash
cd /var/lib/vulnmgmt/reports/latest
sudo head -20 actions.csv           # host + paquete → comando de update
sudo grep -E '^"?P[12]' actions.csv | wc -l   # solo P1/P2
# report.html → abrir en navegador
```

Config / reglas: `/etc/vulnmgmt/config.ini` (umbrales EPSS, SLA, criticidad de activos)
