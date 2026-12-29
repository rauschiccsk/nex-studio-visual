"""The fence of Skúšač UAT's browser (DEV-978): which names it may open, and the proxy that is its only way out.

Measured on ANDROS 28.12.2026: every UAT name (``uat-*.icc.sk``) leads to this machine; from the machine it answers
200, from a container 403 — the private zone's nginx lets in Tailscale only. A container on ``nex-proxy-net`` does reach
the UAT Traefik and gets the app by its ``Host`` (the checks after a deploy ask it that way, DEV-271) — but that network
also carries every installation's backend and database. So the browser does not join it. It sits alone on an internal
docker network (no gateway: no internet, no host) whose only other member is a proxy; the proxy answers to the allowed
names (docker aliases on that network — another name does not even resolve) and passes them to the Traefik, with the
``Host`` the browser asked for. Any other name it refuses. The guarantee is the network, not a promise in code.

The proxy ends TLS with a throwaway certificate made for the one run: the browser opens the app at its real address
(``https://uat-…``), so secure cookies, redirects and the NEX Manager's launch links behave as they do for a person.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterable
from typing import Optional
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.customers import Customer
from backend.db.models.projects import Project

#: A DNS name in lower case — what an installation's address may be. Anything else is refused before it reaches the
#: proxy's configuration or a docker alias.
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOSTNAME = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(?:\.{_LABEL})+$")

#: The name inside the throwaway certificate — not one of the apps': the browser is told to accept it, nobody else
#: sees it.
CERTIFICATE_NAME = "skusac-fence"


class FenceError(ValueError):
    """The fence cannot be built as asked — an empty or malformed set of names."""


def checked_hosts(hosts: Iterable[str]) -> list[str]:
    """``hosts`` sorted and without repeats, each one a DNS name; raises :class:`FenceError` otherwise — an empty set
    would make a browser that opens nothing, and a malformed name would write into the proxy's configuration."""
    found = sorted({h.strip().lower() for h in hosts if h and h.strip()})
    if not found:
        raise FenceError("Prehliadač Skúšača nemá ani jednu adresu UAT, ktorú by smel otvoriť.")
    wrong = [h for h in found if not _HOSTNAME.match(h)]
    if wrong:
        raise FenceError(f"Adresa {wrong[0]!r} nie je meno stroja — do oplotenia prehliadača ju nepustím.")
    return found


def other_apps(db: Session, customer: Customer, project: Project) -> dict[str, dict[str, str]]:
    """DEV-983 — the customer's other apps running on UAT, by name, each with its frontends' addresses
    (:func:`deploy.uat_addresses`): a card often goes across them — NEX Legal Watch takes its areas from NEX Knowledge.
    The customer is one across projects (:func:`deploy._customer_dir_slug`); the NEX Manager has its own place
    (:func:`deploy.manager_urls`).

    29.12.2026, comparing Skúšač with Dedo's results: the fence let in only the project's own frontends and the NEX
    Manager, NEX Knowledge did not even resolve, and Skúšač read a card's real error as „NEX Knowledge v UAT nie je
    dostupný“."""
    from backend.services import deploy, launch_pairing

    me = deploy._customer_dir_slug(customer)
    rows = db.execute(
        select(Customer, Project).join(Project, Project.id == Customer.project_id).where(Project.id != project.id)
    ).all()
    found = {}
    for other, other_project in sorted(rows, key=lambda row: row[1].name):
        if other_project.id == project.id or other_project.slug == launch_pairing.MANAGER_PROJECT:
            continue
        if deploy._customer_dir_slug(other) != me:
            continue
        if deploy.current_version(db, other.id, "uat"):
            found[other_project.name] = deploy.uat_addresses(other, other_project)
    return found


def allowed_hosts(db: Session, customer: Customer, project: Project) -> list[str]:
    """The names Skúšač may open while it tries *project* at *customer*: every frontend of the customer's UAT
    installation (:func:`deploy.uat_addresses`), the customer's UAT NEX Manager — an app with sign-in by ticket is
    opened from it, and many cards begin there (DEV-391, DEV-728) — and the customer's other apps on UAT
    (:func:`other_apps`, DEV-983). The customer's UAT and nothing else: no other customer, no PROD."""
    from backend.services import deploy

    urls = list(deploy.uat_addresses(customer, project).values())
    manager = deploy.manager_urls(db, "uat").get(deploy._customer_dir_slug(customer))
    if manager:
        urls.append(manager)
    for addresses in other_apps(db, customer, project).values():
        urls += addresses.values()
    return checked_hosts(urlsplit(url).hostname or "" for url in urls)


def proxy_config(hosts: Iterable[str], upstream_host: str, upstream_port: int) -> str:
    """The nginx configuration of the fence's proxy: the allowed names pass to ``upstream_host:upstream_port`` with
    their own ``Host``; any other name gets the connection closed (444) — over https and plain http alike. Written for
    an unprivileged nginx with a read-only root: every path it writes is under ``/tmp``."""
    names = " ".join(checked_hosts(hosts))
    upstream = f"http://{upstream_host}:{int(upstream_port)}"
    return f"""pid /tmp/nginx.pid;
worker_processes 1;
events {{ worker_connections 256; }}
http {{
  client_body_temp_path /tmp/client_body;
  proxy_temp_path /tmp/proxy;
  fastcgi_temp_path /tmp/fastcgi;
  uwsgi_temp_path /tmp/uwsgi;
  scgi_temp_path /tmp/scgi;
  access_log off;
  client_max_body_size 50m;
  map $http_upgrade $connection_upgrade {{ default upgrade; '' close; }}
  ssl_certificate /tmp/fence.crt;
  ssl_certificate_key /tmp/fence.key;
  server {{
    listen 443 ssl default_server;
    listen 80 default_server;
    return 444;
  }}
  server {{
    listen 443 ssl;
    listen 80;
    server_name {names};
    location / {{
      proxy_pass {upstream};
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-Proto https;
      proxy_set_header X-Forwarded-Host $host;
      proxy_http_version 1.1;
      proxy_set_header Upgrade $http_upgrade;
      proxy_set_header Connection $connection_upgrade;
      proxy_read_timeout 300s;
    }}
  }}
}}
"""


def throwaway_certificate(now: Optional[datetime.datetime] = None) -> tuple[str, str]:
    """``(certificate, key)`` in PEM for one run's proxy — self-signed, valid for a day, made fresh each time and kept
    nowhere. It protects nothing (the browser is told to accept it); it lets the browser speak https to the app's real
    address."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = now or datetime.datetime.now(datetime.timezone.utc)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CERTIFICATE_NAME)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return cert.public_bytes(serialization.Encoding.PEM).decode(), key_pem
