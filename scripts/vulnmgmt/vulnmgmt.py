#!/usr/bin/env python3
"""
vulnmgmt.py - Gestión de vulnerabilidades sobre Wazuh (Obligatorio SRD - cdg.uy)

Flujo:
  1. Extrae el inventario de vulnerabilidades abiertas del Wazuh Indexer
     (índice wazuh-states-vulnerabilities*).
  2. Enriquece cada CVE con:
       - CISA KEV  -> ¿está siendo explotada activamente? (y si la usa ransomware)
       - FIRST EPSS -> probabilidad de explotación en los próximos 30 días
  3. Clasifica cada hallazgo por:
       - Severidad  (CVSS base que reporta Wazuh)
       - Impacto    (criticidad del activo, definida en config.ini)
       - Explotación (KEV / EPSS)
     y le asigna una prioridad P1..P4 con un SLA de remediación.
  4. Agrupa los hallazgos en ACCIONABLES (host + paquete -> un comando de
     actualización), que es lo que recibe el equipo de infraestructura.
  5. Genera reportes (CSV, HTML, JSON), compara con la corrida anterior
     (nuevas / corregidas) y opcionalmente:
       - escribe eventos JSON para que el agente Wazuh los reingeste (alertas P1)
       - envía un resumen a un webhook de n8n (flujo no-code + IA)

Solo usa la librería estándar de Python (sin pip), pensado para Rocky Linux 10.
"""

import argparse
import configparser
import csv
import fnmatch
import gzip
import html
import json
import logging
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from base64 import b64encode
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

log = logging.getLogger("vulnmgmt")

PRIORITY_ORDER = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}
CRIT_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}

# Paquetes cuya actualización suele requerir reinicio del host o de servicios.
REBOOT_PATTERNS = ["kernel*", "linux-image*", "glibc*", "libc6*", "systemd*",
                   "openssl*", "libssl*", "dbus*", "microcode*", "linux-firmware*"]


# --------------------------------------------------------------------------- #
# Utilidades HTTP
# --------------------------------------------------------------------------- #
def make_ssl_context(verify=True, ca_cert=None):
    if not verify:
        log.warning("Verificación TLS DESACTIVADA - solo para laboratorio")
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    ctx = ssl.create_default_context(cafile=ca_cert or None)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def http_json(url, method="GET", body=None, auth=None, ctx=None, timeout=60, retries=3):
    headers = {"Accept": "application/json", "User-Agent": "cdg-vulnmgmt/1.0"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if auth:
        headers["Authorization"] = "Basic " + b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
    last = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, context=ctx, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode() or "{}")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
            log.debug("Intento %d/%d fallido para %s: %s", attempt, retries, url, e)
            time.sleep(2 * attempt)
    raise RuntimeError(f"No se pudo consultar {url}: {last}")


# --------------------------------------------------------------------------- #
# 1. Extracción desde Wazuh Indexer
# --------------------------------------------------------------------------- #
def get_path(doc, *paths, default=None):
    """Devuelve el primer campo existente (soporta esquemas Wazuh 4.x y 5.x)."""
    for p in paths:
        cur = doc
        ok = True
        for k in p.split("."):
            if isinstance(cur, dict) and k in cur:
                cur = cur[k]
            else:
                ok = False
                break
        if ok and cur not in (None, ""):
            return cur
    return default


def fetch_wazuh_vulns(cfg):
    sec = cfg["indexer"]
    base = sec.get("url").rstrip("/")
    index = sec.get("index", "wazuh-states-vulnerabilities*")
    auth = (sec.get("user"), sec.get("password"))
    ctx = make_ssl_context(sec.getboolean("verify_tls", True), sec.get("ca_cert", None))
    page = sec.getint("page_size", 1000)

    body = {"size": page, "query": {"match_all": {}}}
    res = http_json(f"{base}/{index}/_search?scroll=2m", "POST", body, auth, ctx)
    docs = []
    scroll_id = res.get("_scroll_id")
    hits = res.get("hits", {}).get("hits", [])
    while hits:
        docs.extend(h["_source"] for h in hits)
        res = http_json(f"{base}/_search/scroll", "POST",
                        {"scroll": "2m", "scroll_id": scroll_id}, auth, ctx)
        scroll_id = res.get("_scroll_id", scroll_id)
        hits = res.get("hits", {}).get("hits", [])
    if scroll_id:
        try:
            http_json(f"{base}/_search/scroll", "DELETE", {"scroll_id": scroll_id}, auth, ctx, retries=1)
        except RuntimeError:
            pass
    log.info("Wazuh Indexer: %d documentos de vulnerabilidades", len(docs))
    return docs


def normalize(doc):
    cvss = get_path(doc, "vulnerability.score.base")
    try:
        cvss = float(cvss) if cvss is not None else None
    except (TypeError, ValueError):
        cvss = None
    condition = get_path(doc, "vulnerability.scanner.condition", default="") or ""
    m = re.search(r"less than\s+(\S+)", condition, re.I)
    return {
        "agent_id": get_path(doc, "agent.id", "wazuh.agent.id", default="?"),
        "agent": get_path(doc, "agent.name", "wazuh.agent.name", default="desconocido"),
        "os": get_path(doc, "host.os.full", "host.os.name", default=""),
        "os_platform": (get_path(doc, "host.os.platform", "host.os.type", default="") or "").lower(),
        "package": get_path(doc, "package.name", default="?"),
        "version": get_path(doc, "package.version", default=""),
        "fixed_in": m.group(1) if m else "",
        "cve": get_path(doc, "vulnerability.id", default="?"),
        "wazuh_severity": get_path(doc, "vulnerability.severity", default="Unknown"),
        "cvss": cvss,
        "description": (get_path(doc, "vulnerability.description", default="") or "")[:400],
        "reference": get_path(doc, "vulnerability.reference", default=""),
        "detected_at": get_path(doc, "vulnerability.detected_at", default=""),
        "published_at": get_path(doc, "vulnerability.published_at", default=""),
        "under_evaluation": bool(get_path(doc, "vulnerability.under_evaluation", default=False)),
    }


# --------------------------------------------------------------------------- #
# 2. Inteligencia externa: CISA KEV + FIRST EPSS
# --------------------------------------------------------------------------- #
def cached_download(url, path, max_age_h, ctx):
    if os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age_h * 3600:
        with open(path) as f:
            return json.load(f)
    try:
        data = http_json(url, ctx=ctx)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
        return data
    except RuntimeError as e:
        if os.path.exists(path):
            log.warning("Fallo descarga (%s); uso caché vieja %s", e, path)
            with open(path) as f:
                return json.load(f)
        raise


def load_kev(cfg):
    sec = cfg["feeds"]
    cache = os.path.join(sec.get("cache_dir"), "kev.json")
    data = None
    for url in (sec.get("kev_url"), sec.get("kev_fallback_url", "")):
        if not url:
            continue
        try:
            data = cached_download(url, cache, sec.getint("kev_max_age_hours", 12), make_ssl_context())
            break
        except RuntimeError as e:
            log.warning("KEV no disponible en %s: %s", url, e)
    if data is None:
        log.error("Sin datos KEV: la clasificación seguirá solo con CVSS/EPSS")
        return {}
    kev = {}
    for v in data.get("vulnerabilities", []):
        kev[v["cveID"]] = {
            "date_added": v.get("dateAdded", ""),
            "due_date": v.get("dueDate", ""),
            "ransomware": v.get("knownRansomwareCampaignUse", "Unknown") == "Known",
            "action": v.get("requiredAction", ""),
            "name": v.get("vulnerabilityName", ""),
        }
    log.info("CISA KEV: %d CVEs explotadas conocidas (catálogo %s)",
             len(kev), data.get("catalogVersion", "?"))
    return kev


def load_epss(cfg, cves):
    sec = cfg["feeds"]
    cache_path = os.path.join(sec.get("cache_dir"), "epss_cache.json")
    max_age = sec.getint("epss_max_age_hours", 24) * 3600
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path) as f:
            cache = json.load(f)
    now = time.time()
    todo = sorted(c for c in cves if c.startswith("CVE-")
                  and (c not in cache or now - cache[c].get("ts", 0) > max_age))
    ctx = make_ssl_context()
    url = sec.get("epss_url")
    for i in range(0, len(todo), 100):  # la API acepta hasta 100 CVEs por consulta
        chunk = todo[i:i + 100]
        try:
            res = http_json(f"{url}?cve={','.join(chunk)}&limit=100", ctx=ctx)
            found = {d["cve"]: d for d in res.get("data", [])}
            for c in chunk:
                d = found.get(c)
                cache[c] = {"epss": float(d["epss"]) if d else None,
                            "percentile": float(d["percentile"]) if d else None,
                            "date": d.get("date", "") if d else "", "ts": now}
        except RuntimeError as e:
            log.warning("EPSS no disponible para un lote (%s); se sigue sin EPSS", e)
        time.sleep(0.5)
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(cache, f)
    log.info("FIRST EPSS: %d consultados ahora, %d en caché", len(todo), len(cache))
    return cache


# --------------------------------------------------------------------------- #
# 3. Clasificación
# --------------------------------------------------------------------------- #
def asset_criticality(cfg, agent):
    if cfg.has_section("asset_criticality"):
        for pattern, level in cfg.items("asset_criticality"):
            if fnmatch.fnmatch(agent.lower(), pattern.lower()):
                return level.strip().lower()
    return cfg.get("policy", "default_criticality", fallback="medium")


def severity_from_cvss(cvss, wazuh_sev):
    if cvss is None:
        return wazuh_sev if wazuh_sev in ("Critical", "High", "Medium", "Low") else "Unknown"
    if cvss >= 9.0:
        return "Critical"
    if cvss >= 7.0:
        return "High"
    if cvss >= 4.0:
        return "Medium"
    return "Low" if cvss > 0 else "None"


def classify(f, cfg):
    pol = cfg["policy"]
    epss_hi = pol.getfloat("epss_high", 0.10)
    epss_mid = pol.getfloat("epss_medium", 0.01)

    sev = f["severity"]
    cvss = f["cvss"] if f["cvss"] is not None else {"Critical": 9.0, "High": 7.0,
                                                   "Medium": 5.0, "Low": 2.0}.get(sev, 5.0)
    crit = CRIT_ORDER.get(f["criticality"], 2)
    epss = f["epss"] or 0.0

    # Nivel de explotación
    if f["kev"]:
        exploit = "Explotada activamente (KEV)"
    elif epss >= epss_hi:
        exploit = "Probable (EPSS alto)"
    elif epss >= epss_mid:
        exploit = "Posible (EPSS medio)"
    else:
        exploit = "Baja / sin evidencia"

    # Árbol de decisión (inspirado en SSVC de CISA)
    if f["kev"] or (epss >= epss_hi and cvss >= 7.0 and crit >= 3):
        prio = "P1"
    elif (epss >= epss_hi
        or (cvss >= 9.0 and epss >= epss_mid)
        or (cvss >= 7.0 and crit == 4 and epss >= epss_mid)):
        prio = "P2"
    elif cvss >= 7.0 or (cvss >= 4.0 and crit >= 3) or epss >= epss_mid:
        prio = "P3"
    else:
        prio = "P4"

    # Puntaje 0-100 para ordenar dentro de cada prioridad
    exploit_factor = 1.0 if f["kev"] else min(1.0, epss / epss_hi) * 0.8
    score = round(cvss / 10 * 40 + exploit_factor * 40 + crit / 4 * 20, 1)
    if f["kev"] and f["kev_ransomware"]:
        score = min(100.0, score + 5)

    f["exploitation"] = exploit
    f["priority"] = prio
    f["risk_score"] = score
    f["sla_days"] = pol.getint(f"sla_{prio.lower()}", {"P1": 7, "P2": 15, "P3": 30, "P4": 90}[prio])
    due = datetime.now(timezone.utc) + timedelta(days=f["sla_days"])
    f["due_date"] = due.strftime("%Y-%m-%d")
    return f


# --------------------------------------------------------------------------- #
# 4. Accionables (lo que recibe infraestructura)
# --------------------------------------------------------------------------- #
def remediation_cmd(platform, os_name, pkg):
    p = f"{platform} {os_name}".lower()
    if any(x in p for x in ("rocky", "rhel", "red hat", "alma", "centos", "fedora", "oracle")):
        return f"dnf upgrade -y {pkg}"
    if any(x in p for x in ("ubuntu", "debian")):
        return f"apt-get install --only-upgrade -y {pkg}"
    if any(x in p for x in ("suse", "sles")):
        return f"zypper update -y {pkg}"
    if "windows" in p:
        return f"Windows Update / actualizar '{pkg}'"
    if "freebsd" in p or "pfsense" in p:
        return f"pkg upgrade {pkg}"
    return f"Actualizar {pkg} con el gestor de paquetes"


def build_actions(findings):
    groups = defaultdict(list)
    for f in findings:
        groups[(f["agent"], f["package"], f["version"])].append(f)
    actions = []
    for (agent, pkg, ver), items in groups.items():
        items.sort(key=lambda x: (PRIORITY_ORDER[x["priority"]], -x["risk_score"]))
        top = items[0]
        needs_reboot = any(fnmatch.fnmatch(pkg, p) for p in REBOOT_PATTERNS)
        actions.append({
            "priority": top["priority"],
            "risk_score": top["risk_score"],
            "agent": agent,
            "criticality": top["criticality"],
            "os": top["os"],
            "package": pkg,
            "installed_version": ver,
            "fixed_in": max((i["fixed_in"] for i in items), default=""),
            "cve_count": len(items),
            "kev_count": sum(1 for i in items if i["kev"]),
            "ransomware": any(i["kev_ransomware"] for i in items),
            "max_cvss": max((i["cvss"] or 0) for i in items),
            "max_epss": max((i["epss"] or 0) for i in items),
            "cves": " ".join(i["cve"] for i in items),
            "command": remediation_cmd(top["os_platform"], top["os"], pkg),
            "reboot": "Sí (planificar ventana)" if needs_reboot else "No / reinicio de servicio",
            "due_date": top["due_date"],
            "sla_days": top["sla_days"],
        })
    actions.sort(key=lambda a: (PRIORITY_ORDER[a["priority"]], -a["kev_count"], -a["risk_score"]))
    return actions


# --------------------------------------------------------------------------- #
# 5. Reportes
# --------------------------------------------------------------------------- #
def finding_key(f):
    return f"{f['agent']}|{f['package']}|{f['cve']}"


def diff_previous(out_dir, findings):
    prev_path = os.path.join(out_dir, "latest", "findings.json")
    if not os.path.exists(prev_path):
        return {"new": len(findings), "fixed": 0, "first_run": True}
    with open(prev_path) as f:
        prev = {finding_key(x) for x in json.load(f)}
    cur = {finding_key(x) for x in findings}
    return {"new": len(cur - prev), "fixed": len(prev - cur), "first_run": False}


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def build_summary(findings, actions, delta, run_ts):
    by_prio = Counter(f["priority"] for f in findings)
    by_sev = Counter(f["severity"] for f in findings)
    by_host = defaultdict(Counter)
    for f in findings:
        by_host[f["agent"]][f["priority"]] += 1
    return {
        "generated_at": run_ts,
        "totals": {
            "findings": len(findings),
            "unique_cves": len({f["cve"] for f in findings}),
            "hosts": len({f["agent"] for f in findings}),
            "actions": len(actions),
            "kev_findings": sum(1 for f in findings if f["kev"]),
            "ransomware_findings": sum(1 for f in findings if f["kev_ransomware"]),
        },
        "by_priority": {p: by_prio.get(p, 0) for p in ("P1", "P2", "P3", "P4")},
        "by_severity": dict(by_sev),
        "by_host": {h: dict(c) for h, c in sorted(by_host.items())},
        "delta": delta,
        "top_actions": actions[:20],
    }


PRIO_COLORS = {"P1": "#b42318", "P2": "#c4320a", "P3": "#b54708", "P4": "#475467"}


def write_html(path, summary, actions, findings):
    e = html.escape
    t = summary["totals"]
    cards = "".join(
        f'<div class="card"><div class="n" style="color:{PRIO_COLORS[p]}">{summary["by_priority"][p]}</div>'
        f'<div class="l">{p}</div></div>' for p in ("P1", "P2", "P3", "P4"))
    hosts = "".join(
        f"<tr><td>{e(h)}</td>" + "".join(f"<td>{c.get(p, 0)}</td>" for p in ("P1", "P2", "P3", "P4")) + "</tr>"
        for h, c in summary["by_host"].items())
    arows = "".join(
        f'<tr><td><span class="b" style="background:{PRIO_COLORS[a["priority"]]}">{a["priority"]}</span></td>'
        f'<td>{e(a["agent"])}<br><small>{e(a["criticality"])}</small></td>'
        f'<td>{e(a["package"])}<br><small>{e(a["installed_version"])}'
        f'{" → " + e(a["fixed_in"]) if a["fixed_in"] else ""}</small></td>'
        f'<td>{a["cve_count"]}{" · <b>KEV " + str(a["kev_count"]) + "</b>" if a["kev_count"] else ""}'
        f'{" · ransomware" if a["ransomware"] else ""}</td>'
        f'<td>{a["max_cvss"]:.1f}</td><td>{a["max_epss"]:.3f}</td>'
        f'<td><code>{e(a["command"])}</code></td><td>{e(a["reboot"])}</td><td>{a["due_date"]}</td></tr>'
        for a in actions)
    kev_rows = "".join(
        f'<tr><td>{e(f["cve"])}</td><td>{e(f["agent"])}</td><td>{e(f["package"])}</td>'
        f'<td>{e(f["kev_name"])}</td><td>{e(f["kev_due"])}</td>'
        f'<td>{"Sí" if f["kev_ransomware"] else "No"}</td></tr>'
        for f in findings if f["kev"])
    d = summary["delta"]
    delta_txt = ("Primera corrida (línea base)" if d["first_run"]
                 else f'{d["new"]} nuevas · {d["fixed"]} corregidas desde el reporte anterior')
    doc = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>Reporte de vulnerabilidades - cdg.uy</title>
<style>
body{{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:32px;color:#101828;background:#fff}}
h1{{margin:0 0 4px}} .sub{{color:#475467;margin-bottom:24px}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}}
.card{{border:1px solid #eaecf0;border-radius:10px;padding:14px 20px;min-width:110px}}
.n{{font-size:28px;font-weight:700}} .l{{color:#475467;font-size:13px}}
table{{border-collapse:collapse;width:100%;margin:12px 0 28px;font-size:13px}}
th,td{{border-bottom:1px solid #eaecf0;padding:7px 8px;text-align:left;vertical-align:top}}
th{{background:#f9fafb}} code{{font-size:12px;background:#f2f4f7;padding:2px 4px;border-radius:4px}}
.b{{color:#fff;border-radius:6px;padding:2px 7px;font-weight:600;font-size:12px}}
small{{color:#667085}}
</style></head><body>
<h1>Reporte de vulnerabilidades</h1>
<div class="sub">Corporación de Generación S.A. · generado {e(summary["generated_at"])} · {delta_txt}</div>
<div class="cards">{cards}
<div class="card"><div class="n">{t["kev_findings"]}</div><div class="l">en CISA KEV</div></div>
<div class="card"><div class="n">{t["hosts"]}</div><div class="l">servidores</div></div>
<div class="card"><div class="n">{t["unique_cves"]}</div><div class="l">CVEs únicos</div></div>
<div class="card"><div class="n">{t["actions"]}</div><div class="l">accionables</div></div></div>
<h2>Criterio de priorización</h2>
<p><b>P1</b> ({summary["sla"]["P1"]} días): en CISA KEV, o EPSS alto + CVSS ≥ 7 en activo crítico/alto.
<b>P2</b> ({summary["sla"]["P2"]} días): EPSS alto, o CVSS ≥ 9 (o ≥ 7 en activo crítico) con EPSS ≥ 0,01.
<b>P3</b> ({summary["sla"]["P3"]} días): CVSS ≥ 7, CVSS ≥ 4 en activo alto/crítico, o EPSS medio.
<b>P4</b> ({summary["sla"]["P4"]} días): resto.</p>
<h2>Vulnerabilidades explotadas activamente (CISA KEV)</h2>
<table><tr><th>CVE</th><th>Servidor</th><th>Paquete</th><th>Nombre</th><th>Fecha límite CISA</th><th>Ransomware</th></tr>
{kev_rows or '<tr><td colspan="6">Ninguna</td></tr>'}</table>
<h2>Accionables para Infraestructura</h2>
<table><tr><th>Prio</th><th>Servidor</th><th>Paquete</th><th>CVEs</th><th>CVSS máx</th><th>EPSS máx</th>
<th>Acción</th><th>Reinicio</th><th>Vence</th></tr>{arows}</table>
<h2>Resumen por servidor</h2>
<table><tr><th>Servidor</th><th>P1</th><th>P2</th><th>P3</th><th>P4</th></tr>{hosts}</table>
<p><small>Fuentes: Wazuh Vulnerability Detection, CISA Known Exploited Vulnerabilities Catalog, FIRST EPSS.</small></p>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)


def write_wazuh_events(path, findings, run_ts):
    """Un evento JSON por hallazgo P1/P2, para que el agente Wazuh lo reingeste."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for x in findings:
            if x["priority"] not in ("P1", "P2"):
                continue
            f.write(json.dumps({"vulnmgmt": {
                "run": run_ts, "priority": x["priority"], "agent": x["agent"],
                "cve": x["cve"], "package": x["package"], "cvss": x["cvss"],
                "epss": x["epss"], "kev": "yes" if x["kev"] else "no",
                "ransomware": "yes" if x["kev_ransomware"] else "no",
                "criticality": x["criticality"], "due_date": x["due_date"]}}) + "\n")


def post_webhook(url, summary, token=None):
    req = urllib.request.Request(url, data=json.dumps(summary).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          **({"X-Vulnmgmt-Token": token} if token else {})})
    with urllib.request.urlopen(req, context=make_ssl_context(), timeout=30) as r:
        log.info("Webhook n8n: HTTP %s", r.status)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Gestión de vulnerabilidades Wazuh + KEV + EPSS")
    ap.add_argument("-c", "--config", default="/etc/vulnmgmt/config.ini")
    ap.add_argument("--input-json", help="Usar un volcado JSON en vez de consultar el Indexer (pruebas)")
    ap.add_argument("--no-webhook", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    cfg = configparser.ConfigParser(interpolation=None)
    if not cfg.read(args.config):
        log.error("No se pudo leer %s", args.config)
        return 2

    out_root = cfg.get("output", "dir")
    os.makedirs(cfg.get("feeds", "cache_dir"), exist_ok=True)
    run_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if args.input_json:
        with open(args.input_json) as f:
            raw = json.load(f)
        docs = [h.get("_source", h) for h in (raw.get("hits", {}).get("hits", raw) if isinstance(raw, dict) else raw)]
    else:
        docs = fetch_wazuh_vulns(cfg)

    findings = [normalize(d) for d in docs]
    kev = load_kev(cfg)
    epss = load_epss(cfg, {f["cve"] for f in findings})

    for f in findings:
        k = kev.get(f["cve"])
        e = epss.get(f["cve"], {})
        f["severity"] = severity_from_cvss(f["cvss"], f["wazuh_severity"])
        f["criticality"] = asset_criticality(cfg, f["agent"])
        f["kev"] = bool(k)
        f["kev_ransomware"] = bool(k and k["ransomware"])
        f["kev_name"] = k["name"] if k else ""
        f["kev_due"] = k["due_date"] if k else ""
        f["epss"] = e.get("epss")
        f["epss_percentile"] = e.get("percentile")
        classify(f, cfg)

    findings.sort(key=lambda x: (PRIORITY_ORDER[x["priority"]], -x["risk_score"]))
    actions = build_actions(findings)
    delta = diff_previous(out_root, findings)
    summary = build_summary(findings, actions, delta, run_ts)
    summary["sla"] = {p: cfg.getint("policy", f"sla_{p.lower()}", fallback=d)
                      for p, d in (("P1", 7), ("P2", 15), ("P3", 30), ("P4", 90))}

    run_dir = os.path.join(out_root, run_ts[:10] + "_" + run_ts[11:19].replace(":", ""))
    latest = os.path.join(out_root, "latest")
    os.makedirs(run_dir, exist_ok=True)
    os.makedirs(latest, exist_ok=True)

    fcols = ["priority", "risk_score", "agent", "criticality", "os", "package", "version", "fixed_in",
             "cve", "severity", "cvss", "epss", "epss_percentile", "exploitation", "kev",
             "kev_ransomware", "kev_due", "sla_days", "due_date", "detected_at", "reference"]
    acols = ["priority", "risk_score", "agent", "criticality", "os", "package", "installed_version",
             "fixed_in", "cve_count", "kev_count", "ransomware", "max_cvss", "max_epss",
             "command", "reboot", "sla_days", "due_date", "cves"]
    for d in (run_dir, latest):
        write_csv(os.path.join(d, "findings.csv"), findings, fcols)
        write_csv(os.path.join(d, "actions.csv"), actions, acols)
        write_html(os.path.join(d, "report.html"), summary, actions, findings)
        with open(os.path.join(d, "summary.json"), "w") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
    # findings.json de 'latest' se escribe al final: sirve de base para el próximo diff
    with open(os.path.join(latest, "findings.json"), "w") as f:
        json.dump(findings, f, ensure_ascii=False)

    if cfg.has_option("output", "wazuh_events_log"):
        write_wazuh_events(cfg.get("output", "wazuh_events_log"), findings, run_ts)

    hook = cfg.get("n8n", "webhook_url", fallback="").strip()
    if hook and not args.no_webhook:
        try:
            post_webhook(hook, summary, cfg.get("n8n", "token", fallback="").strip() or None)
        except Exception as e:  # el reporte local ya quedó generado
            log.error("No se pudo enviar a n8n: %s", e)

    log.info("Listo: %s | P1=%d P2=%d P3=%d P4=%d | KEV=%d | accionables=%d",
             run_dir, *(summary["by_priority"][p] for p in ("P1", "P2", "P3", "P4")),
             summary["totals"]["kev_findings"], len(actions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
