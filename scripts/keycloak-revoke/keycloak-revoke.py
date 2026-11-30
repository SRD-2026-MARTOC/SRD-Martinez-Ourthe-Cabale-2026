#!/usr/bin/python3

import sys
import json
import ssl
import fcntl
import urllib.request
import urllib.parse
import urllib.error
import re

from pathlib import Path
from datetime import datetime, timezone

# Configuracion de Keycloak
KC_URL = "https://keycloack.cdg.uy:8443"
REALM = "cdg"
CLIENT_ID = "wazuh-soar"

# Configuracion de Wazuh
RULE_ID = "100205"
AGENT_NAME = "iam-ipa"

BASE_DIR = Path("/var/ossec/active-response/keycloak")
SECRET_FILE = BASE_DIR / "client_secret"
LOG_FILE = Path("/var/ossec/logs/keycloak-revoke.json")

# Usuarios autorizados: UUID y username
UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)

# Cuentas que NUNCA se bloquean automaticamente
EXCLUDED_USERS = {
    "9d987be8-69d2-480b-8673-976edfd8eccd",
}
EXCLUDED_USERNAMES = {"admin"}
EXCLUDED_PREFIXES = ("service-account-",)
PROTECTED_GROUPS = {"/admins"}      

#TLS_CONTEXT = ssl.create_default_context()
TLS_CONTEXT = ssl.create_default_context(cafile=str(BASE_DIR / "certs" / "ca_cdg.pem"))


def log(status, **details):
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "script": "keycloak-revoke",
        "version": "2.0",
        "status": status,
        **details
    }

    with LOG_FILE.open("a") as file:
        file.write(json.dumps(event) + "\n")


def request(path, method="GET", data=None,
            json_body=None, token=None):

    headers = {}
    body = None

    if token:
        headers["Authorization"] = f"Bearer {token}"

    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = (
            "application/x-www-form-urlencoded"
        )

    if json_body is not None:
        body = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        KC_URL + path,
        data=body,
        headers=headers,
        method=method
    )

    with urllib.request.urlopen(
        req, context=TLS_CONTEXT, timeout=10
    ) as response:

        content = response.read()

        return (
            response.status,
            json.loads(content) if content else None
        )


def get_token():
    secret = SECRET_FILE.read_text().strip()

    _, response = request(
        f"/realms/{REALM}/protocol/openid-connect/token",
        method="POST",
        data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": secret
        }
    )

    return response["access_token"]


def get_user(user_id, token, expected_username=None):
    _, user = request(
        f"/admin/realms/{REALM}/users/{user_id}",
        token=token
    )

    # Confirmar la identidad antes de actuar
    if user.get("id") != user_id:
        raise ValueError("Unexpected user ID")

    if not user.get("username"):
        raise ValueError("Missing username")

    if expected_username and user["username"] != expected_username:
        raise ValueError("Username mismatch")

    if not isinstance(user.get("enabled"), bool):
        raise ValueError("Invalid account status")

    return user


def is_protected(user, token):
    username = user["username"].lower()

    if username in EXCLUDED_USERNAMES:
        return True

    if username.startswith(EXCLUDED_PREFIXES):
        return True

    if user.get("serviceAccountClientLink"):
        return True

    _, groups = request(
        f"/admin/realms/{REALM}/users/{user['id']}/groups",
        token=token
    )

    return any(
        g.get("path") in PROTECTED_GROUPS
        for g in (groups or [])
    )

def get_sessions(user_id, token):
    _, sessions = request(
        f"/admin/realms/{REALM}/users/{user_id}/sessions",
        token=token
    )

    if not isinstance(sessions, list):
        raise ValueError("Invalid sessions response")

    return len(sessions)


def disable_user(user_id, token):
    status, _ = request(
        f"/admin/realms/{REALM}/users/{user_id}",
        method="PUT",
        json_body={"enabled": False},
        token=token
    )

    if status != 204:
        raise ValueError("Unexpected disable response")

    return status


def revoke_sessions(user_id, token):
    status, _ = request(
        f"/admin/realms/{REALM}/users/{user_id}/logout",
        method="POST",
        token=token
    )

    if status != 204:
        raise ValueError("Unexpected logout response")

    return status


def main():
    message = json.loads(sys.stdin.readline())

    if message.get("command") != "add":
        return

    alert = message["parameters"]["alert"]
    data = alert.get("data", {})

    rule = str(alert.get("rule", {}).get("id", ""))
    agent = alert.get("agent", {}).get("name", "")
    realm = data.get("kc_realm", "")
    user_id = data.get("kc_userid", "").lower()
    expected_username = data.get("kc_username") or None

    context = {
        "rule_id": rule,
        "agent": agent,
        "realm": realm,
        "user_id": user_id,
        "alert_id": alert.get("id", "")
    }

    # Validaciones de seguridad
    if rule != RULE_ID or agent != AGENT_NAME or realm != REALM:
        log("SKIPPED",
            reason="Invalid rule, agent or realm",
            **context)
        return

    if not UUID_RE.match(user_id) or user_id in EXCLUDED_USERS:
        log("SKIPPED",
            reason="Invalid or excluded user",
            **context)
        return

    # Evitar ejecuciones simultaneas
    lock_file = BASE_DIR / f"{user_id}.lock"

    with lock_file.open("a+") as lock:

        try:
            fcntl.flock(
                lock.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )

        except BlockingIOError:
            log("SKIPPED",
                reason="Concurrent response",
                **context)
            return

        token = get_token()

        # Verificacion obligatoria de identidad
        user = get_user(user_id, token, expected_username)
        context["username"] = user["username"]
        if is_protected(user, token):
            log("SKIPPED",
                reason="Protected account",
                **context)
            return

        enabled_before = user["enabled"]

        errors = []

        # Registrar errores sin exponer credenciales
        def attempt(stage, operation):
            try:
                return operation()

            except urllib.error.HTTPError as error:
                errors.append({
                    "stage": stage,
                    "http_status": error.code
                })

            except Exception as error:
                errors.append({
                    "stage": stage,
                    "error_type": type(error).__name__
                })

            return None

        sessions_before = attempt(
            "get_sessions_before",
            lambda: get_sessions(user_id, token)
        )

        # Evitar repetir una contencion ya completada
        if enabled_before is False and sessions_before == 0:

            log(
                "ALREADY_CONTAINED",
                enabled_before=False,
                enabled_after=False,
                sessions_before=0,
                sessions_after=0,
                **context
            )

            return

        # Deshabilitar la cuenta
        disable_status = None

        if enabled_before:
            disable_status = attempt(
                "disable_user",
                lambda: disable_user(user_id, token)
            )

        # Revocar sesiones incluso si falla el bloqueo
        logout_status = attempt(
            "revoke_sessions",
            lambda: revoke_sessions(user_id, token)
        )

        # Verificar estado final
        enabled_after = attempt(
            "verify_user",
            lambda: get_user(user_id, token)["enabled"]
        )

        sessions_after = attempt(
            "verify_sessions",
            lambda: get_sessions(user_id, token)
        )

        contained = (
            enabled_after is False
            and sessions_after == 0
        )

        if contained and not errors:
            status = "SUCCESS"

        elif contained:
            status = "CONTAINED_WITH_ERRORS"

        else:
            status = "PARTIAL"

        log(
            status,
            enabled_before=enabled_before,
            enabled_after=enabled_after,
            sessions_before=sessions_before,
            sessions_after=sessions_after,
            disable_http_status=disable_status,
            logout_http_status=logout_status,
            errors=errors,
            **context
        )

        if errors or not contained:
            sys.exit(1)


if __name__ == "__main__":

    try:
        main()

    except urllib.error.HTTPError as error:
        log("ERROR", http_status=error.code)
        sys.exit(1)

    except Exception as error:
        log("ERROR", error_type=type(error).__name__)
        sys.exit(1)
