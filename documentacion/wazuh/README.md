# Wazuh — reglas, decoders y respuestas propias

Copiado de `wazuh-server` (10.0.42.15), `/var/ossec/`.

| Archivo | Origen en el server |
|---|---|
| `rules/local_rules.xml` | `etc/rules/local_rules.xml` |
| `rules/ssh_after_hours_rules.xml` | `etc/rules/ssh_after_hours_rules.xml` |
| `decoders/dns_keycloak_decoder.xml` | `etc/decoders/dns_keycloak_decoder.xml` |
| `lists/dominios-maliciosos` | `etc/lists/dominios-maliciosos` (2096 dominios) |
| `../../scripts/wazuh-dominios/update-wazuh-domains.py` | `/usr/local/bin/update-wazuh-domains.py` (genera la lista desde URLhaus; ejecución manual) |
| `../../scripts/keycloak-revoke/keycloak-revoke.py` | `active-response/bin/keycloak-revoke.py` |
| `active-response/ossec.conf-extracto.xml` | bloques de `etc/ossec.conf` |

## Reglas

| Regla | Nivel | Qué detecta | Respuesta |
|---|---|---|---|
| **Keycloak** | | | |
| 100200 | 0 | Evento de Keycloak (base, no alerta) | |
| 100201 | 3 | Login correcto | |
| 100202 | 5 | Login fallido | |
| 100203 | 8 | Login con cuenta deshabilitada/bloqueada | |
| 100204 | 8 | Contraseña OK pero OTP fallido (MITRE T1621) | |
| **100205** | **12** | **3 fallos de OTP en 5 min, mismo usuario** → contraseña comprometida (T1110) | **`keycloak-revoke`**: deshabilita usuario + cierra sesiones |
| **FreeIPA** | | | |
| 100210 | 0 | Evento LDAP de seguridad (base) | |
| 100211 | 5 | Bind LDAP fallido | |
| 100212 | 10 | Cuenta bloqueada por intentos | |
| 100213 | 12 | Bind fallido con cuenta privilegiada (admin / Directory Manager) | |
| **Correlación IAM (UEBA)** | | | |
| 100220 | 10 | 5 fallos del mismo usuario en 2 min (Keycloak + LDAP) → fuerza bruta (T1110.001) | |
| 100221 | 12 | Fallos contra 8 usuarios distintos desde la misma IP → password spraying (T1110.003) | |
| **DNS (pfSense)** | | | |
| 100222 | 0 | Consulta DNS de Unbound (base) | |
| 100223 | 10 | Consulta a dominio de la lista `dominios-maliciosos` (inteligencia) | |
| **SSH fuera de horario** | | | |
| **100240** | **10** | SSH exitoso en web-server-php, lunes a viernes 18:00–08:00 | **`firewall-drop`**: bloquea la IP 60 s |
| **100241** | **10** | SSH exitoso en web-server-php, fin de semana | **`firewall-drop`**: bloquea la IP 60 s |
| **Auditoría de la respuesta (SOAR)** | | | |
| 100520 | 5 | Resultado de `keycloak-revoke` (base) | |
| 100521 | 8 | Usuario contenido OK | |
| 100522 | 12 | Contención incompleta → revisar a mano | |

> 100001 es el ejemplo que trae Wazuh por defecto, no es propia.

## Casos documentados en el obligatorio

**Casos de uso (monitoreo)**
1. **DNS a dominio malicioso:** pfSense Unbound → decoder `pf-unbound` → 100222 → **100223** (lista generada por `update-wazuh-domains.py`)
2. **Contraseña comprometida (MFA):** Keycloak → 100204 (OTP fallido) ×3 → **100205**

**Respuestas activas (SOAR)**
1. **100205** → `keycloak-revoke.py` (deshabilita usuario + cierra sesiones) → log JSON → **100521 / 100522**
2. **100240 / 100241** (SSH fuera de horario en web-server-php) → `firewall-drop` (60 s)

> Las reglas FreeIPA (100210–100213) y de correlación (100220, 100221) existen en el server pero no se usan en el documento: el log de FreeIPA lo toma el decoder JSON genérico, por lo que no disparan.
