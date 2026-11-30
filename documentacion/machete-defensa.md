# Machete defensa — Obligatorio SRD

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
ansible servidores -m ping --ask-vault-pass             # conectividad
ansible-playbook site.yml --check --diff --ask-vault-pass   # opcional: qué va a cambiar
ansible-playbook site.yml --ask-vault-pass              # hardening + agente Wazuh
cd ../..
```
> Sin `group_vars/all/vault.yml` correr sin `--ask-vault-pass` (no se configura la contraseña de consola).
> La primera corrida **reinicia la VM** (parámetros `audit=1` del kernel); el playbook espera a que vuelva.
> `sshd -T` muestra el archivo, no el daemon: para probar de verdad, intentar un login (root / contraseña / origen no permitido).
> Solo una parte: `--tags ssh` · `auditd` · `firewall` · `wazuh`.
> **Último paso del playbook (cierre):** quita la VPN `192.168.100.0/24` de firewalld y de `AllowUsers`. Desde ahí **SSH solo vía JumpServer `10.0.42.42`**.

Volver a correr el playbook después del cierre (pasa por el JumpServer):
```bash
cd ansible/deploys
ansible-playbook site.yml --ask-vault-pass -e "ansible_ssh_common_args='-o StrictHostKeyChecking=accept-new -o ProxyCommand=\"ssh -i $PWD/../../sysadmin_ed25519 -W %h:%p sysadmin@10.0.42.42\"'"
```

### 1.5 Estado "después"

Después del playbook ya no se entra desde la VPN. **Login vía JumpServer** (usuario de FreeIPA + OTP):
```bash
ssh mario.ourthecabale@10.0.42.42 -p 2242
```
→ en el menú de JumpServer elegir el activo `vm-hardening-dmz` (cuenta `sysadmin`).

Alternativa con la llave (salto SSH por el JumpServer):
```bash
eval "$(ssh-agent -s)" && ssh-add sysadmin_ed25519
ssh -J sysadmin@10.0.42.42 sysadmin@10.0.50.10
```
```bash
sudo firewall-cmd --list-all            # sin servicio ssh abierto, sin cockpit/dhcpv6
sudo firewall-cmd --list-rich-rules     # SSH solo desde 10.0.42.42/32
sudo auditctl -l | grep -E 'identity|logins|perm_mod'   # reglas (passwd/shadow, logins)
sudo auditctl -s | grep enabled         # enabled 2 = reglas inmutables
sudo cat /etc/ssh/sshd_config.d/01-cis-hardening.conf
sudo sshd -T | grep -Ei 'passwordauth|pubkeyauth|permitroot|allowusers'   # allowusers sysadmin@10.0.42.42/32
systemctl status wazuh-agent            # active (running)
```
SSH directo desde la VPN (sin JumpServer) → **debe fallar**:
```bash
ssh -o ConnectTimeout=5 -i sysadmin_ed25519 sysadmin@10.0.50.10   # timeout / rechazado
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
scp -J sysadmin@10.0.42.42 sysadmin@10.0.50.10:/tmp/oscap-despues.html evidencias-hardening/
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

1. Conectar VPN: admin
2. Abrir `http://10.0.42.42`
3. Login **admin** (mario.ourthecabale) → ve activos de servidores
4. Login **común** (pablo.rizzo) → ve menos activos / falla
5. Política: Se importan los usuarios de jumpserver-admins, los cuales tienen diferentes permisos en JS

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

### 4.1 ¿Dónde se configuró cada cosa?

**wazuh-server (`10.0.42.15`)**

| Qué | Archivo | Detalle |
|---|---|---|
| Config general del manager | `/var/ossec/etc/ossec.conf` | ver tabla de abajo |
| Reglas propias (Keycloak, DNS, SOAR) | `/var/ossec/etc/rules/local_rules.xml` | 100200–100205, 100222–100223, 100520–100522 |
| Reglas SSH fuera de horario | `/var/ossec/etc/rules/ssh_after_hours_rules.xml` | 100240, 100241 |
| Decoders propios | `/var/ossec/etc/decoders/dns_keycloak_decoder.xml` | `keycloak-event`, `pf-unbound` |
| Lista de dominios maliciosos | `/var/ossec/etc/lists/dominios-maliciosos` (+ `.cdb` compilado) | 2096 dominios |
| Script que genera la lista | `/usr/local/bin/update-wazuh-domains.py` | URLhaus; manual: `sudo update-wazuh-domains.py --restart` |
| SOAR 1: script | `/var/ossec/active-response/bin/keycloak-revoke.py` | API REST de Keycloak |
| SOAR 1: secreto del cliente | `/var/ossec/active-response/keycloak/client_secret` | cliente `wazuh-soar` (no mostrar) |
| SOAR 1: CA de confianza | `/var/ossec/active-response/keycloak/certs/ca_cdg.pem` | CDG Root CA |
| SOAR 1: log de resultado | `/var/ossec/logs/keycloak-revoke.json` | reingestado → 100520/521/522 |
| SOAR 2: script | `firewall-drop` (nativo, se ejecuta **en el agente** web-server-php) | `/var/ossec/active-response/bin/firewall-drop` |
| Log de respuestas activas | `/var/ossec/logs/active-responses.log` | reglas nativas 651 / 652 |
| Alertas | `/var/ossec/logs/alerts/alerts.json` | |
| SSO SAML del dashboard | `/etc/wazuh-indexer/opensearch-security/config.yml` + `idp-metadata.xml` | realm `cdg`, cliente `wazuh-saml` |
| Rol Keycloak → permiso | `/etc/wazuh-indexer/opensearch-security/roles_mapping.yml` | `soc-analyst`→`all_access`, `auditor`→`kc-readonly` |
| Rol de solo lectura | `/etc/wazuh-indexer/opensearch-security/roles.yml` | `kc-readonly`, `vuln-readonly` |
| Indexer solo en localhost | `/etc/wazuh-indexer/opensearch.yml` | `network.host: "127.0.0.1"` |
| Dashboard | `/etc/wazuh-dashboard/opensearch_dashboards.yml`, `/usr/share/wazuh-dashboard/data/wazuh/config/wazuh.yml` | `run_as: true` |
| Proxy al indexer (gestión vuln.) | `/etc/nginx/conf.d/indexer-proxy.conf` | `10.0.42.15:9443`, solo `10.0.20.30` |

**Bloques de `ossec.conf` (manager)**

| Bloque | Qué configura |
|---|---|
| `<remote>` `connection=secure` (1514/tcp) | Eventos de los agentes |
| `<remote>` `connection=syslog` (514/udp, `allowed-ips 10.0.42.1`) | Logs de pfSense (DNS Unbound) |
| `<ruleset>` → `<list>etc/lists/dominios-maliciosos</list>` | Carga la lista CDB |
| `<ruleset>` → `<decoder_dir>etc/decoders` / `<rule_dir>etc/rules` | Decoders y reglas propias |
| `<command>` `keycloak-revoke` | Ejecutable `keycloak-revoke.py`, sin timeout |
| `<active-response>` `keycloak-revoke` · `location server` · `rules_id 100205` | SOAR 1 |
| `<active-response>` `firewall-drop` · `location local` · `rules_id 100240,100241` · `timeout 60` | SOAR 2 |
| `<localfile>` `json` → `/var/ossec/logs/keycloak-revoke.json` | Reingesta del resultado del SOAR 1 |

```bash
sudo grep -n -A6 '<active-response>' /var/ossec/etc/ossec.conf   # mostrar los SOAR
sudo grep -n 'dominios-maliciosos' /var/ossec/etc/ossec.conf
sudo /var/ossec/bin/wazuh-analysisd -t                          # validar reglas/decoders
sudo /var/ossec/bin/wazuh-logtest                               # probar un log a mano
```

**Agentes**

| Agente | Archivo | Qué tiene |
|---|---|---|
| `iam-ipa` (`10.0.20.20`) | `/var/ossec/etc/ossec.conf` | `<localfile>` `/var/log/keycloak/keycloak.log` (eventos de login/OTP) |
| todos | `/var/ossec/etc/ossec.conf` | `<address>10.0.42.15</address>` (manager) |
| todos (Rocky 10) | `/var/ossec/ruleset/sca/cis_rocky_linux_10.yml` | Política SCA CIS |
| vm-hardening (Ansible) | `ansible/deploys/roles/wazuh_agent/` | Instalación y enrolamiento del agente |

**Keycloak** (`https://keycloack.cdg.uy:8443`, realm `cdg`)

| Qué | Dónde |
|---|---|
| Cliente del SOAR | Clients → `wazuh-soar` (roles `view-users`, `manage-users`) |
| Cliente SSO de Wazuh | Clients → `wazuh-saml` |
| Log que lee Wazuh | `/var/log/keycloak/keycloak.log` (VM IAM) |

**Copias en el repo:** `documentacion/wazuh/` (reglas, decoders, lista, extracto de `ossec.conf`) y `scripts/` (`keycloak-revoke`, `wazuh-dominios`, `vulnmgmt`).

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
