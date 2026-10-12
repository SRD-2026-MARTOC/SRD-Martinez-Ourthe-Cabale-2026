# IAM Server

Ver [guía de despliegue](../../terraform/vm-gestion-iam/README.md).

## Confianza LDAPS entre Keycloak y FreeIPA

Ansible inicia FreeIPA y PostgreSQL, espera `ipactl status` y lee la CA publica
`/etc/ipa/ca.crt` del contenedor local `iam-freeipa`. No descarga certificados de
una conexion sin verificar ni requiere copiar la CA al controlador Ansible.

La CA se valida como certificado PEM y se escribe en
`/var/lib/iam-server/tls/freeipa-ca.crt` (root:root, 0644), dentro del montaje TLS
existente. Keycloak la carga mediante
`KC_TRUSTSTORE_PATHS=/opt/keycloak/conf/tls/freeipa-ca.crt`.
Se conserva el directorio con propietario 1000 y permisos 0700, y la clave HTTPS
con permisos 0600. No se copia ninguna clave privada de la CA de FreeIPA.

Antes de iniciar Keycloak, Ansible verifica la cadena y el nombre del certificado
de `iam-server.ort.edu.uy:636` con Python (`ssl.create_default_context`) y esa CA.
La conexion se cierra al terminar, con un limite total de 20 segundos y reintentos.
La prueba corre desde la VM, no desde la JVM de Keycloak. Si falla, se detiene;
no se omiten las verificaciones TLS. El cambio de CA notifica el reinicio de Keycloak.
Reejecutar el playbook tras renovaciones de CA para actualizar la copia.
La primera aplicacion de este cambio reinicia Keycloak y puede interrumpirlo brevemente.

Aplicar desde esta carpeta:

```bash
ansible-playbook -i inventory.ini playbook.yml --ask-vault-pass
```

En el realm de aplicacion, configurar User Federation / LDAP con
`ldaps://iam-server.ort.edu.uy:636`, sin StartTLS sobre esa conexion LDAPS.
Dejar Use Truststore SPI en Always si la opcion aparece. Probar Test connection
y Test authentication; despues verificar busqueda/sincronizacion y login de un
usuario. La confianza TLS no configura automaticamente Bind DN, credenciales,
permisos, mappers ni federacion. No usar Directory Manager como cuenta de consulta.

Fuentes: https://www.keycloak.org/server/keycloak-truststore y
https://www.keycloak.org/docs/latest/server_admin/index.html#_ldap
