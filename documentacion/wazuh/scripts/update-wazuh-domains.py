#!/usr/bin/env python3
"""Actualiza la lista CDB de dominios maliciosos de Wazuh.

Descarga una o más listas de dominios (formato hosts o un dominio por línea),
las normaliza, quita los dominios permitidos, suma los manuales y escribe
/var/ossec/etc/lists/dominios-maliciosos en formato CDB ("dominio:").

Solo usa la biblioteca estándar (Python 3.6+).

Códigos de salida: 0 = actualizada o sin cambios, 1 = error (la lista vieja no se toca).
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import logging
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

# Fuente por defecto: URLhaus (abuse.ch) filtrada por curbengh. CC0, sin clave,
# actualizada dos veces al día, sin sitios populares. Formato hosts: "0.0.0.0 dominio".
DEFAULT_URLS = ["https://malware-filter.gitlab.io/malware-filter/urlhaus-filter-hosts.txt"]
DEFAULT_OUTPUT = "/var/ossec/etc/lists/dominios-maliciosos"
DEFAULT_ALLOW = "/var/ossec/etc/lists/dominios-permitidos.txt"
DEFAULT_MANUAL = "/var/ossec/etc/lists/dominios-manuales.txt"

MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # corta descargas absurdas
MIN_DOMAINS = 500                      # menos que esto = descarga rota, no se pisa la lista
MAX_SHRINK = 0.5                       # si la lista cae más de la mitad, se sospecha

LOG = logging.getLogger("update-domains")

# Etiquetas LDH (letras, dígitos, guion), al menos un punto, TLD no numérico.
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
HOSTS_SINKS = {"0.0.0.0", "127.0.0.1", "::", "::1"}
IGNORED = {"localhost", "localhost.localdomain", "broadcasthost", "local"}


def normalize(token: str) -> str | None:
    """Devuelve el dominio en minúsculas y sin punto final, o None si no es válido."""
    domain = token.strip().lower().rstrip(".")
    if domain in IGNORED or not DOMAIN_RE.match(domain):
        return None
    try:
        ipaddress.ip_address(domain)
        return None
    except ValueError:
        return domain


def parse_domains(text: str) -> set[str]:
    """Acepta formato hosts ("0.0.0.0 dominio") o un dominio por línea; ignora comentarios."""
    found: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        candidate = parts[1] if parts[0] in HOSTS_SINKS and len(parts) > 1 else parts[0]
        domain = normalize(candidate)
        if domain:
            found.add(domain)
    return found


def read_domain_file(path: str) -> set[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return parse_domains(handle.read())
    except FileNotFoundError:
        return set()


def download(url: str, timeout: int) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "wazuh-domain-updater/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (https verificado por defecto)
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError(f"La descarga supera {MAX_DOWNLOAD_BYTES // 1024 // 1024} MB")
    return data.decode("utf-8", errors="replace")


def render(domains: set[str]) -> str:
    return "".join(f"{d}:\n" for d in sorted(domains))


def current_count(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as handle:
            return sum(1 for line in handle if line.strip())
    except FileNotFoundError:
        return 0


def file_digest(path: str) -> str | None:
    try:
        with open(path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except FileNotFoundError:
        return None


def write_atomic(path: str, content: str, owner: str, mode: int) -> None:
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".dominios-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.chmod(tmp, mode)
        if owner:
            try:
                import shutil
                shutil.chown(tmp, user=owner, group=owner)
            except (LookupError, PermissionError) as exc:
                LOG.warning("No se pudo asignar el dueño '%s' (%s). Revisalo a mano.", owner, exc)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", action="append", help="fuente (repetible). Por defecto: URLhaus filter")
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--allow", default=DEFAULT_ALLOW, help="dominios que nunca deben entrar (falsos positivos)")
    parser.add_argument("--manual", default=DEFAULT_MANUAL, help="dominios propios que siempre deben entrar")
    parser.add_argument("--owner", default="wazuh", help="dueño del archivo ('' para no cambiarlo)")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--min-domains", type=int, default=MIN_DOMAINS)
    parser.add_argument("--restart", action="store_true",
                        help="reinicia wazuh-manager si la lista cambió (interrumpe la recepción de syslog unos segundos)")
    parser.add_argument("--dry-run", action="store_true", help="no escribe nada, solo informa")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")

    fetched: set[str] = set()
    for url in args.url or DEFAULT_URLS:
        try:
            batch = parse_domains(download(url, args.timeout))
        except Exception as exc:  # una fuente caída no debe borrar la lista; se aborta todo
            LOG.error("No se pudo obtener %s: %s", url, exc)
            return 1
        LOG.info("%s: %d dominios válidos", url, len(batch))
        fetched |= batch

    if len(fetched) < args.min_domains:
        LOG.error("Solo %d dominios (mínimo %d): descarga sospechosa. Se mantiene la lista actual.",
                  len(fetched), args.min_domains)
        return 1

    allowed = read_domain_file(args.allow)
    manual = read_domain_file(args.manual)
    final = (fetched - allowed) | manual
    LOG.info("Total: %d (descargados %d, permitidos excluidos %d, manuales %d)",
             len(final), len(fetched), len(fetched & allowed), len(manual))

    previous = current_count(args.output)
    if previous and len(final) < previous * (1 - MAX_SHRINK):
        LOG.error("La lista pasaría de %d a %d dominios (caída mayor al %d%%). Se mantiene la actual.",
                  previous, len(final), int(MAX_SHRINK * 100))
        return 1

    content = render(final)
    if hashlib.sha256(content.encode("utf-8")).hexdigest() == file_digest(args.output):
        LOG.info("Sin cambios.")
        return 0
    if args.dry_run:
        LOG.info("Dry-run: habría escrito %d dominios en %s", len(final), args.output)
        return 0

    try:
        write_atomic(args.output, content, args.owner, 0o660)
    except OSError as exc:
        LOG.error("No se pudo escribir %s: %s", args.output, exc)
        return 1
    LOG.info("Lista actualizada: %s (%d dominios)", args.output, len(final))

    if args.restart:
        LOG.info("Reiniciando wazuh-manager para recompilar la lista...")
        result = subprocess.run(["systemctl", "restart", "wazuh-manager"], check=False)
        if result.returncode != 0:
            LOG.error("El reinicio falló (código %d).", result.returncode)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
