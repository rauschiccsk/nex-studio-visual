import os

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings

from backend.constants.paths import TERMINAL_LOG_DIR

#: Environment variable carrying Dedo's PLAINTEXT machine secret (ICCINT-14). Read ONCE, at import, and
#: REMOVED from ``os.environ`` as it is read — see :func:`_take_dedo_plaintext_token`.
DEDO_TOKEN_ENV = "DEDO_API_TOKEN"

#: DEV-320: the colours an account can have — each window of the cockpit shows its account's colour, so several accounts
#: side by side on one desktop (each in its own Chrome profile) are not mixed up. A new account takes the next one in
#: turn; the person changes it in Nastavenia. Distinct in light and dark mode; seven accounts on the Director's desktop.
ACCOUNT_COLORS: tuple[str, ...] = (
    "#2563eb",  # blue
    "#16a34a",  # green
    "#dc2626",  # red
    "#9333ea",  # purple
    "#ea580c",  # orange
    "#0891b2",  # cyan
    "#db2777",  # pink
    "#ca8a04",  # amber
)


def _take_dedo_plaintext_token() -> str:
    """Read Dedo's plaintext secret out of the environment and TAKE IT WITH US — leaving nothing behind.

    This process spawns the AI Agent (``claude`` with an unrestricted Bash tool) and every child inherits
    this process's environment. A secret left in ``os.environ`` is therefore a secret handed to the very
    party Dedo's door exists to keep out: an agent whose build is blocked could read ``DEDO_API_TOKEN`` with
    ``printenv`` and clear its own escalation. So the variable is popped here, at import, long before any
    spawn can happen — the one place that covers EVERY child, including the ones that inherit implicitly.

    It does NOT make the plaintext configuration safe, and nothing can: ``/proc/1/environ`` still shows what
    the process was started with (``unsetenv`` does not rewrite that region), and the agent has a root shell
    in this container. That is why the deployed shape is the DIGEST
    (:data:`Settings.dedo_api_token_sha256`), which leaves nothing here to steal; this path exists for local
    development, where the agent and the attacker are the same person and it does not matter.
    """
    return os.environ.pop(DEDO_TOKEN_ENV, "").strip()


class ProdMachine(BaseModel):
    """A machine a customer's PROD may run on besides this one, and how its Traefik routes an installation (DEV-275).

    31.10.2026 the Director moved ICC's production to MAGER, and the cockpit could name and route a new installation
    only the way ANDROS does: ``<customer>-<app>.isnex.eu``, the network ``nex-proxy-net`` and the plain entrypoint
    ``web`` behind ANDROS's nginx. MAGER (Máger Dedo, 31.10.2026) reaches its installations by names in ``icc.sk``
    over Tailscale, on the network ``nex-ts-net``, through the TLS entrypoint ``websecure`` with certificates of the
    resolver ``cf``, and its routers carry the suffix ``-sec``."""

    #: How the machine is named on screen.
    label: str
    #: The zone of the installations' names: ``<customer>-<app>.<zone>``.
    zone: str
    #: The external Docker network the machine's Traefik reaches the installations on.
    network: str
    #: The Traefik entrypoint the installations' routers listen on.
    entrypoint: str
    #: The certificate resolver of the routers; empty = TLS ends before Traefik (ANDROS: nginx and Cloudflare).
    certresolver: str = ""
    #: What follows ``<customer>-<app>`` in the routers' names; the services keep the plain name.
    router_suffix: str = ""
    #: DEV-279: the machine's backup reads only the installations' folders — an app's data outside its database
    #: belongs in its installation's folder, not in a Docker volume (MAGER: the backup runs as icc, without root).
    data_in_installation: bool = False
    #: DEV-405: the address the installations' names lead to — the machine in Tailscale. The cockpit makes sure every
    #: name of an installation leads there before the installation starts (it creates a missing record in the zone's
    #: DNS itself). Empty = the names on this machine are not the cockpit's to look after.
    address: str = ""


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    database_url: str = "postgresql+pg8000://nexstudiovisual:nexstudiovisual@localhost:9215/nexstudiovisual"
    #: DEV-660 — the pool of the cockpit's engine (``backend.db.session.build_engine``). It never makes a checkout wait:
    #: the cockpit queries synchronously on the asyncio loop, and a wait there froze the whole cockpit on 07.12.2026
    #: while coroutines held every connection. Beyond the kept connections it opens more at once (−1 = no cap); the
    #: database's max_connections (100) is the bound, and it refuses at once. The timeout applies only to a capped pool.
    db_pool_size: int = 10
    db_max_overflow: int = -1
    db_pool_timeout_seconds: float = 30.0
    test_database_url: str = "postgresql+pg8000://nexstudiovisual:nexstudiovisual@localhost:9215/nexstudiovisual_test"
    secret_key: str = "change-me-in-production"
    # DECLARED, NOT HONOURED — read this before wiring anything to them. The container images
    # hardcode the ports: the backend CMD is `uvicorn --port 9176` and nginx serves 9177, and the
    # healthcheck hardcodes 9176 too. Setting BACKEND_PORT / FRONTEND_PORT in an .env or a compose
    # file changes NOTHING, and there is not even a failure to notice — the container keeps listening
    # where it always did and the healthcheck keeps passing. They survive as the value other code
    # READS when it needs to know where the app listens; they do not decide it. Changing where it
    # listens means editing the Dockerfile CMD and the nginx config, not this.
    backend_port: int = 9176
    frontend_port: int = 9177
    vite_api_base_url: str = "http://localhost:9213"
    cors_origins: list[str] = [
        "http://localhost:9214",
        "http://127.0.0.1:9214",
    ]

    # GitHub integration
    github_token: str = Field(
        default="",
        description="GitHub personal access token for repository validation API calls",
    )
    # DEV-84: the repository tab — how long GitHub's answer about a repository's CI runs is shared by every window
    # (one question per repository, not one per person), and how many of the newest runs it lists (GitHub's page cap).
    ci_runs_cache_seconds: int = 30
    ci_runs_listed: int = 100
    # DEV-942: a fix of the red main branch is checked on GitHub before its task ends. The cockpit waits as long as the
    # workflow's own jobs may run (their `timeout-minutes`, GitHub's 360 for a job naming none) plus the time a run may
    # wait for the project's runner; the fixed wait below only when the workflow file cannot be read. How often it asks
    red_fix_check_timeout_seconds: int = 2700
    red_fix_check_queue_seconds: int = 900
    red_fix_check_poll_seconds: float = 30.0
    # DEV-378: the „Inštalácie“ page — how long the cockpit waits for an installation to say whether it lives, and how
    # long the answer is shared (one question per installation, not one per window, so a customer's server is spared).
    installation_status_timeout_seconds: float = 8.0
    # DEV-383, DEV-705: the poetry the cockpit re-locks a poetry project's server with when it upgrades nex-app-kit is
    # the release that made the project's lock, each in its own environment under this directory (1.8.5 made ahead in
    # the image — the Dockerfile; any other the first time a project needs it); how long a lock and an install may take.
    poetry_versions_dir: str = "/opt/poetry-versions"
    poetry_lock_timeout_seconds: int = 300
    poetry_install_timeout_seconds: int = 300
    #: DEV-354 — how long the Príprava brief waits for what a library upgrade brought (git + the change notes).
    library_upgrades_cap_seconds: int = 60
    #: DEV-1329 — how long GitHub's answer about the releases of nex-app-kit and nex-shared (tags, CHANGELOG) is shared
    #: by the version proposal, the upgrade offers and the status endpoints: „Nová verzia“ asks after every click.
    library_releases_cache_seconds: int = 300
    installation_status_cache_seconds: int = 120
    # DEV-395: the texts check of a multilingual app at Verifikácia — how long fetching the kit's checker from GitHub
    # and the parsing may take, and how much source it reads at most (a checkout larger than that is not measured).
    app_texts_fetch_timeout_seconds: int = 20
    app_texts_check_timeout_seconds: int = 120
    app_texts_max_source_bytes: int = 50_000_000
    # DEV-85: the watch of every project's main branch (the red mark of the repository tab) — how often it looks and
    # whether it runs at all (off in tests: the app's real life cycle would ask GitHub). DEV-704: it tells no Telegram.
    ci_watch_interval_seconds: int = 60
    ci_watch_enabled: bool = True
    # DEV-435: the CI runners' own Docker stays bounded — once a day the cockpit prunes what went unused for longer than
    # this (recent cache stays, CI stays fast); off in tests (the app's real life cycle). The server's own build cache
    # is not touched (DEV-166, DEV-305).
    ci_runner_cache_retention_enabled: bool = True
    ci_runner_cache_retention_interval_seconds: int = 24 * 3600
    # DEV-484: after a start, a due pruning waits this long — a deploy's own checks run undisturbed first.
    ci_runner_cache_retention_grace_seconds: int = 300
    ci_runner_cache_keep_hours: int = 72
    # DEV-823: after the age, the runner's build cache is cut down to this size — what was used longest ago goes first.
    # 19.12.2026 a busy day left almost nothing older than 72 hours: 34 runners held 222 GB of cache.
    ci_runner_cache_max_gb: int = 3
    # DEV-201: how long a version passed by the Auditor waits for the CI of its last commit before the wait is given up
    # (said out loud). Measured 23.10.2026: NEX Inbox's CI took up to 100 minutes, its jobs waiting for the only runner.
    ci_pending_cap_hours: int = 6
    # DEV-271: the shared ICC Traefik on ``nex-proxy-net`` (its web entrypoint) — what the internet reaches every
    # installation on ANDROS through, minus the edge. The checks after a deploy ask it with the installation's name in
    # ``Host``: the edge refuses a container (Cloudflare's WAF, the private zone's nginx lets in Tailscale only).
    uat_traefik_host: str = "nex-uat-traefik"
    # DEV-274: the machines a customer's PROD may run on besides this one — {ssh name: the machine}. The cockpit
    # reaches them with DOCKER_HOST=ssh://<name> and its own Docker-only key; this machine is the empty value.
    # DEV-275: each with the naming and routing of its own Traefik (MAGER: Máger Dedo, 31.10.2026).
    prod_machines: dict[str, ProdMachine] = {
        "mager": ProdMachine(
            label="MAGER",
            zone="icc.sk",
            network="nex-ts-net",
            entrypoint="websecure",
            certresolver="cf",
            router_suffix="-sec",
            data_in_installation=True,
            address="100.109.5.21",
        )
    }
    #: DEV-1000 — the machine a new customer's PROD is offered on: a key of ``prod_machines`` ("" = this machine).
    #: Director 29.12.2026: „…90% našich aplikácii majú server MAGER, preto nech default bude MAGER a nie ANDROS.“
    #: Checked against the machines by ``prod_machines.default``.
    default_prod_machine: str = "mager"
    #: DEV-658 — this machine (ANDROS) with the naming and routing of its own installations and Vizuál previews.
    #: Every app is reached over Tailscale only, named in ``icc.sk`` on whichever machine it runs (Director
    #: 07.12.2026: „všetko pod icc.sk“): a name gets its own ``A`` record to the machine in Tailscale (the zone's
    #: catch-all leads to a web hosting), made by the cockpit like on MAGER (DEV-405). nginx ends TLS with
    #: ``*.icc.sk`` and lets in Tailscale only; Traefik routes by ``Host`` on ``nex-proxy-net``, entrypoint ``web``.
    this_machine: ProdMachine = ProdMachine(
        label="ANDROS",
        zone="icc.sk",
        network="nex-proxy-net",
        entrypoint="web",
        address="100.107.134.104",
    )
    #: DEV-658 — the zones this machine named installations in before: ``isnex.eu`` (public, through Cloudflare) and
    #: ``int.isnex.eu`` (Tailscale, DEV-42). A redeploy moves a routing the cockpit wrote in one of them to the zone
    #: above.
    this_machine_former_zones: tuple[str, ...] = ("int.isnex.eu", "isnex.eu")
    # DEV-405: the names of an installation on another machine. Public DNS is asked over HTTPS (a public resolver, not
    # this machine's, whose cache may still hold the zone's catch-all answer); a missing name is created in Cloudflare
    # with the cockpit's own key (DNS of the zone only — entered by the Director, never handed to an agent).
    public_dns_url: str = "https://cloudflare-dns.com/dns-query"
    public_dns_timeout_seconds: float = 10.0
    cloudflare_api_url: str = "https://api.cloudflare.com/client/v4"
    cloudflare_dns_token: str = Field(default="", repr=False)
    cloudflare_timeout_seconds: float = 20.0
    # DEV-409: the narrow public entry of an installation — a Cloudflare tunnel the cockpit sets up with a key of its
    # own that edits the account's tunnels only (entered by the Director beside the DNS key, with the account's id);
    # its name lives in the zone below and is written with the DNS key. The tunnel's connector runs in the
    # installation, from an image of a fixed version; the entry is checked from outside by a service on the internet.
    cloudflare_account_id: str = ""
    cloudflare_tunnel_token: str = Field(default="", repr=False)
    public_ingress_zone: str = "icc.sk"
    cloudflared_image: str = "cloudflare/cloudflared:2025.4.0"
    public_ingress_check_url: str = "https://check-host.net"
    public_ingress_check_timeout_seconds: float = 90.0
    # DEV-305: the disk of the machine the cockpit builds on. 04.11.2026 the first PROD of NEX Knowledge filled MAGER's
    # system disk while it built a 4.4 GB image, and the Postgres of a customer's app on the same disk restarted. A
    # build takes about 2.5× its image (the build stage, the image, the compressed layers — measured on MAGER
    # 04.11.2026), and the reserve stays free for the databases beside it. (What a deploy leaves is cleaned by DEV-124
    # and ICCINT-154 / DEV-166 — deploy_build_cache_max_gb below.)
    deploy_build_space_factor: float = 2.5
    deploy_disk_reserve_gb: int = 10
    # DEV-425: how long building and starting an app may take — a deploy on any machine, and in Verifikácia the start
    # of the whole stack and the deploy rehearsal. A backstop against a build or an app that hangs, not a measure of
    # work: 15 minutes came on 16.06.2026 over builds of 1–2 minutes (CR-NS-098) and Verifikácia copied it; another
    # machine got 45 minutes on 25.09.2026 when NEX Inbox did not fit (ICCINT-151). Orthodox Hermenia's backend image
    # of 6–8 GB with its model would not fit 15 minutes on ANDROS's line at its first build (DEV-424). A long build
    # takes nothing down: the running version keeps serving while the new image is built (DEV-68). Director
    # 18.11.2026: „Súhlasím“.
    deploy_build_timeout_seconds: int = 2700
    # DEV-644: a step of a deploy gets its usual time from the last this many successful deploys of the same project to
    # the same machine (else of any project there), and is said to take longer than usual once it passes the usual time
    # by both this factor and this margin — a step of 20 s taking 31 is not news, one of 6 min taking 12 is.
    deploy_estimate_history: int = 5
    deploy_step_longer_factor: float = 1.5
    deploy_step_longer_margin_seconds: int = 120
    uat_traefik_port: int = 80
    # DEV-978 — the fenced browser of Tester UAT. It runs alone on an internal docker network whose only other member is
    # a proxy: the proxy lets through the names of ONE customer's UAT installations to the Traefik above, nothing else —
    # no internet, no PROD, no NEX Studio Visual. EMPTY on purpose, like ``build_sandbox_image``: the browser image is
    # then ``nex-studio-visual-skusac-browser:v<app_version>``, built by the deploy from
    # docker/skusac-browser/Dockerfile (the official Playwright image and its Python package, one version). The proxy's
    # image is pinned.
    skusac_browser_image: str = ""
    skusac_proxy_image: str = "nginx:1.27-alpine"
    skusac_browser_memory: str = "2g"
    skusac_browser_cpus: str = "2"
    skusac_browser_pids: int = 512
    skusac_browser_tmp_mb: int = 1024
    #: How long the browser may take to start, one step of it (open, click, …) to answer, and an action to find its
    #: element ready — a button that stays disabled answers after this, not after the whole step.
    skusac_browser_start_seconds: int = 90
    skusac_browser_step_seconds: int = 45
    skusac_browser_action_seconds: int = 15
    #: The most characters of a page's text and of its accessibility tree one answer carries.
    skusac_text_limit: int = 20000
    #: DEV-1069 — how much of a downloaded file Tester reads: a text file up to this is read whole (its text then cut to
    #: ``skusac_text_limit``), a longer one in its first part; any other file is said by its kind and size.
    skusac_download_read_kb: int = 1024
    #: DEV-1075 — the longest a program of the test set may prepare a card's data in the app's UAT backend.
    skusac_data_program_seconds: int = 300
    #: DEV-1309 — how much longer than its program the run of an app's program as a file may take in the container:
    #: laying out its files in a temporary folder and removing them after it.
    skusac_app_program_margin_seconds: int = 30
    #: DEV-1017 — how many e-mails one answer of the tool ``mail`` carries (the newest), and how much of each text.
    skusac_mail_count: int = 6
    skusac_mail_text_chars: int = 3000
    # DEV-1017 — the test mailbox of UAT on this machine (:mod:`backend.services.uat_mailbox`): it takes every e-mail an
    # app in UAT sends and passes none on. Its name is its address for apps (an alias on the UAT Traefik's network), the
    # name of its certificate (certbot's, under ``uat_mailbox_certificates``) and of its page for people. The image is
    # pinned; NEX Studio Visual reads it by its container's name, on the same network.
    uat_mailbox_image: str = "axllent/mailpit:v1.35.1"
    uat_mailbox_name: str = "uat-mailbox.icc.sk"
    uat_mailbox_smtp_port: int = 1025
    uat_mailbox_web_port: int = 8025
    uat_mailbox_container: str = "uat-mailbox"
    uat_mailbox_certificates: str = "/etc/letsencrypt"
    uat_mailbox_keep_days: int = 30
    uat_mailbox_max_messages: int = 20000
    uat_mailbox_memory: str = "256m"
    uat_mailbox_timeout_seconds: float = 15.0
    # DEV-1128 — the mail server of UAT on this machine (:mod:`backend.services.uat_mail_server`): it keeps every e-mail
    # in its recipient's mailbox, relays none, and gives every mailbox over IMAP — an app in UAT downloads from it what
    # Tester UAT sends (the tool ``send_mail``). Its name is its container's and its alias on the UAT Traefik's network;
    # it has no name in DNS and no published port. The image is pinned; its two ports are those of GreenMail's test
    # setup it is started with (``greenmail.setup.test.smtp`` / ``…imap``), measured live 30.12.2026.
    uat_mail_server_image: str = "greenmail/standalone:2.1.5"
    uat_mail_server_name: str = "uat-mail-server"
    uat_mail_server_smtp_port: int = 3025
    uat_mail_server_imap_port: int = 3143
    uat_mail_server_memory: str = "384m"
    uat_mail_server_pids: int = 256
    uat_mail_server_tmp_mb: int = 64
    #: How long one e-mail Tester sends may take; how long a server just started may take to listen, asked again after
    #: each pause.
    uat_mail_server_timeout_seconds: float = 15.0
    uat_mail_server_start_seconds: float = 30.0
    uat_mail_server_retry_seconds: float = 1.0
    #: Who the e-mail Tester sends is from — an address of the test mailbox (``@uat_mailbox_name``), so an app's answer
    #: to it stays in UAT too.
    uat_mail_server_sender: str = "tester-uat"
    # DEV-1073 — the test bank of UAT on this machine (:mod:`backend.services.uat_bank`): it answers an app in UAT as
    # UniCredit BusinessNet Connect does (WebDAV: statements, payment files, status files) and never reaches a real
    # bank. It runs this backend's own image (:func:`build_sandbox.sandbox_image`) with
    # :mod:`backend.services.uat_bank_server`; its name is its container's and its alias on the UAT Traefik's network,
    # no name in DNS and no published port. What it keeps (the files of every installation and its OpenPGP keys) is in
    # the Docker volume, so a new version of the cockpit starts it again without losing them.
    uat_bank_name: str = "uat-bank"
    uat_bank_port: int = 8080
    uat_bank_volume: str = "nex-studio-visual-uat-bank"
    uat_bank_memory: str = "256m"
    uat_bank_pids: int = 128
    uat_bank_tmp_mb: int = 64
    #: The bank's rule (NEX DualBook ``pgp.check_key``): RSA keys valid for at most one year — the test bank makes them
    #: for :attr:`uat_bank_key_days` and makes new ones when fewer than :attr:`uat_bank_renew_days` are left.
    uat_bank_key_bits: int = 3072
    uat_bank_key_days: int = 365
    uat_bank_renew_days: int = 30
    #: How long one exchange of the cockpit with the test bank may take (making a key takes seconds).
    uat_bank_timeout_seconds: float = 120.0
    #: The password of the technical user an app in UAT signs in with — the test bank takes any; it is no secret.
    uat_bank_password: str = "uat-skusobna-banka"
    #: DEV-1073 — the format folder a statement Tester puts in the bank goes to (BusinessNet Connect keeps camt.053 of
    #: version 2 so; NEX DualBook reads every format folder unless its setting names one).
    uat_bank_statement_folder: str = "camt053v2"
    # DEV-1304 — the test Plane of UAT on this machine (:mod:`backend.services.uat_plane`): it answers an app in UAT as
    # Plane's REST API does (a workspace for each installation, one project, its states, labels, issues, comments) and
    # never reaches a real Plane. It runs this backend's own image with :mod:`backend.services.uat_plane_server`; its
    # name is its container's and its alias on the UAT Traefik's network, no name in DNS and no published port. What it
    # keeps is in the Docker volume, so a new version of the cockpit starts it again without losing it.
    uat_plane_name: str = "uat-plane"
    uat_plane_port: int = 8080
    uat_plane_volume: str = "nex-studio-visual-uat-plane"
    uat_plane_memory: str = "128m"
    uat_plane_pids: int = 64
    uat_plane_tmp_mb: int = 16
    #: The project every installation's workspace has — its identifier (the tickets' keys ``SKUS-1``) and its name.
    uat_plane_project: str = "SKUS"
    uat_plane_project_name: str = "Skúšky UAT"
    #: How long one exchange of the cockpit with the test Plane may take.
    uat_plane_timeout_seconds: float = 30.0
    # DEV-980 — the agent Tester UAT: each card is tried by its own short session of the agent (a fresh context and a
    # fresh browser), so one card's pages never crowd another's. The caps are the rule of when to stop: a card ends
    # after its time or its number of steps, the run after its time; a card cut off says so and the run goes on.
    skusac_model: str = "sonnet"
    skusac_effort: str = "high"
    skusac_card_seconds: int = 900
    skusac_card_steps: int = 150
    skusac_run_seconds: int = 4 * 3600
    #: DEV-1088 — how far ahead a card may put off its last check (to what the app does at a later time, the next run
    #: of a schedule on a whole hour, say); the run tries the other cards meanwhile, then comes back to it.
    skusac_come_back_minutes: int = 75
    #: DEV-1094 — how many times one card may be put off in a run: what shows only at the next run of a schedule after
    #: the first (a person taken out of a group before it) needs the card put off again when it is finished.
    skusac_come_backs_per_card: int = 3
    #: DEV-1331 — the agent that judges the group of a card whose only evidence is a result Tester recorded before it
    #: said the kind of its reason: one question with nothing to act with (``claude_agent.ask_once``), a model family
    #: (never a version), its time, how many cards one pass asks it about — the rest wait for the next pass — and how
    #: often a pass goes (the loop ``_uat_triage_loop`` of ``backend.main``; off in the tests, which ask no agent).
    uat_triage_model: str = "sonnet"
    uat_triage_timeout_seconds: int = 180
    uat_triage_cards_at_once: int = 20
    uat_triage_enabled: bool = True
    uat_triage_interval_seconds: int = 600
    #: DEV-1331 — where a fault of NEX Studio Visual itself goes, found by the sorting of the cards after Tester
    #: UAT (group 5; ``backend.services.vendor_report``): ``plane_module`` — a ticket in the cockpit's module of the
    #: Plane this installation has; ``http`` — a POST to the intake of the cockpit's vendor (``vendor_report_url``,
    #: with ``vendor_report_token`` when set); ``none`` — nowhere, the faults stay in the cockpit. A failed attempt
    #: is tried again after ``vendor_report_retry_seconds``, doubled each time, at most ``vendor_report_attempts``.
    vendor_report_mode: str = "plane_module"
    vendor_report_url: str = ""
    vendor_report_token: str = Field(default="", repr=False)
    vendor_report_attempts: int = 8
    vendor_report_retry_seconds: int = 60
    #: DEV-1395 — how often the tickets of the faults not fixed yet are read for the version that fixes them (their
    #: label „Verzia: NEX Studio Visual X.Y.Z“): one listing of the cockpit's module, spared for Plane's window.
    vendor_fix_read_seconds: int = 600
    #: Who solves a problem of the cockpit itself — the ``Robí:`` line and the ``Zodpovedný`` label of its tickets
    #: in Plane (the Poradca's and the faults found after Tester UAT).
    cockpit_doer: str = "Andros Dedo"
    #: DEV-999 — how many runs go at once is the setting „Tester UAT — behy naraz“ in Nastavenia
    #: (``system_setting.DEFAULT_SETTINGS["skusac_max_runs"]``); a waiting run asks it again whenever a run ends and
    #: at least this often, so a change applies without a restart.
    skusac_queue_recheck_seconds: float = 10.0
    #: DEV-1333 — how often work paused at its boundary for an update of NEX Studio Visual asks whether the pause still
    #: stands: withdrawn (the update gave up), it goes on at once; the restart the update brings ends it otherwise.
    update_pause_poll_seconds: float = 5.0
    #: DEV-1333 — how long a pause stands past the update's own wait before it is taken for the rest of an update that
    #: died without withdrawing it: the restart of the backend after the wait fits in it.
    update_pause_restart_margin_seconds: int = 600
    skusac_agent_memory: str = "1g"
    skusac_agent_pids: int = 256
    #: The largest file of a version's test set the browser uploads into a form.
    skusac_upload_mb: int = 20
    #: DEV-1289 — the most personal rows of Tester's accounts in one table of an app it keeps to put back after a card.
    skusac_personal_rows_most: int = 5000
    # DEV-210: how long the measured history of builds behind the forecast of an agent's work is held — the task plan
    # asks for it at every new message of a build, and the history moves only when a build does.
    build_forecast_history_ttl_seconds: int = 600
    # DEV-215: how many CI runners each project gets on ANDROS — every one a pair with a Docker of its own, all under
    # the project's one label, so its jobs go to whichever is free. 23.10.2026 NEX Inbox's jobs waited up to 34 min for
    # its only runner while the agent pushed after every task. Measured 24.10.2026: peak load 20.5 of 80 cores in a
    # week, never less than 163 GiB of memory free — a second pair for every project fits with room to spare.
    ci_runners_per_project: int = 2
    # DEV-226: how long a started runner may take to get a session of its own on GitHub. GitHub keeps the replaced
    # runner's session up to ~3 min (measured 19.10.2026) and reports the runner „online“ meanwhile; 26.10.2026 the new
    # nex-websites runners got theirs 65 s and 125 s after the start, and a job queued in that gap waited 14 min.
    ci_runner_session_wait_seconds: int = 300
    # DEV-232: the least time between the launch check's two looks at the services — before the app is probed and after
    # it answered. A service Docker restarts between them is crashing even when the second look catches it running;
    # 26.10.2026 one look in ten caught a service that exits at once „running“, and early restarts come 0.1–1.6 s apart.
    smoke_crash_window_seconds: float = 10.0
    # DEV-94: what the cockpit writes into the Knowledge Base goes to GitHub — how long one exchange with GitHub may
    # take, and how often commits that did not get there are sent again (off in tests: it would reach for GitHub).
    kb_publish_timeout_seconds: int = 30
    kb_publish_interval_seconds: int = 300
    kb_publish_enabled: bool = True
    # DEV-152: how often the cockpit looks for builds that wait on the Manažér longer than the interval in Nastavenia
    # (off in tests: the app's real life cycle would send Telegram messages).
    build_reminder_check_seconds: int = 3600
    build_reminders_enabled: bool = True
    # DEV-622, DEV-624: how often what happened in the cockpit is told to Plane — the tickets of versions that reached
    # Hotovo to In Review, a ticket „Nefunguje v UAT“ whose change works closed (off in tests: the app's real life cycle
    # would write to Plane).
    plane_follow_interval_seconds: int = 60
    plane_follow_enabled: bool = True
    # DEV-935 — how long a run over many tickets (the sync of the version labels) waits when Plane says it gets too
    # many requests (429) before it tries the same ticket again; how many times it tries one ticket.
    plane_rate_limit_pause_seconds: int = 60
    plane_rate_limit_tries: int = 3
    # DEV-1384 — the requests of the cockpit's Plane key share one window, as Plane counts it (it says how many are left
    # in every answer, so the size of the window is learned, not written here): a request waits for room at most
    # ``plane_budget_wait_seconds`` — else it is refused as Plane refuses it (429). A run in the background over many
    # tickets (the PROD deploy's tickets finished later, the merge of the preparation tickets) fills at most
    # ``plane_background_share`` of the window, so a person's request still finds room. Plane's window is a minute
    # (``API_KEY_RATE_LIMIT`` on MAGER, „N/minute“).
    plane_rate_window_seconds: int = 60
    plane_budget_wait_seconds: int = 20
    plane_background_share: float = 0.5
    # DEV-1384 — what a register is made of (the project, columns, labels, modules) is read once for every gateway and
    # kept this long; what is looked for and not found is read anew. The relations of a ticket („Závisí od“) are kept
    # ``plane_relations_seconds`` — „Nová verzia“ asks for them at every mark.
    plane_vocabulary_seconds: int = 300
    plane_relations_seconds: int = 60
    # DEV-1384 — what Plane refused for its load when a version's ticket moved is finished by the Plane-follow loop: a
    # pass for at most ``plane_followup_pass_seconds``; a failure other than Plane's load waits
    # ``plane_followup_retry_seconds``, doubled each time, at most ``plane_followup_attempts`` times — then it is
    # logged.
    plane_followup_pass_seconds: int = 80
    plane_followup_retry_seconds: int = 300
    plane_followup_attempts: int = 8
    # DEV-1344 — what a PROD deploy did not get into Plane (the version's tickets Done, the labels of finished versions
    # away, a fast fix's ticket Done) is finished by the Plane-follow loop: the deploy itself tries for at most
    # ``prod_plane_inline_seconds``, a pass of the loop for ``prod_plane_pass_seconds`` with its requests in the
    # background's share of the key's window (DEV-1384); both stop at Plane's first 429 and the next pass goes on. A
    # failure other than Plane's load waits ``prod_plane_retry_seconds``, doubled each time, at most
    # ``prod_plane_attempts`` times — then the Manažér is told what is left on the deploy's record.
    prod_plane_inline_seconds: int = 60
    prod_plane_pass_seconds: int = 80
    prod_plane_retry_seconds: int = 300
    prod_plane_attempts: int = 8
    # DEV-1346: how long the Plane-follow loop's round over the graduated versions whose Plane label still names the
    # number before the graduation waits for Plane; what is not done by then is done on the next pass.
    graduation_label_cap_seconds: int = 120
    # DEV-154: below this many measured versions the orientačná cena says it rests on too few to be firm.
    price_estimate_min_samples: int = 5
    # DEV-86: NS Code — the largest file it shows (a bigger one says so instead of loading the browser), how many lines
    # a text search lists, and how much of each line.
    ns_code_max_file_bytes: int = 1_000_000
    ns_code_search_limit: int = 200
    ns_code_search_line_chars: int = 300
    # DEV-87: how often NS Code asks whether the agent changed something — the list is cheap, a file is fetched again
    # only when its stamp moved.
    ns_code_refresh_seconds: int = 10
    # DEV-180: how long the cockpit's commit of a version's documents may take in a project — the project's pre-commit
    # check (type-check and eslint of every frontend) runs inside it. 15 s killed Career Asistent's at 18 s.
    project_commit_timeout_seconds: int = 300

    # Claude CLI configuration
    claude_config_dir: str = "/root/.claude"
    claude_cli_path: str = "claude"

    # Build sandbox (ICCINT-16 STEP 2) — the image the Príprava/Návrh/Programovanie build turns run inside, a sibling of
    # THIS backend image (it needs the same git/gh/node tooling and the same mounted ``claude`` binary).
    # EMPTY on purpose: :func:`backend.services.build_sandbox.sandbox_image` then derives
    # ``nex-studio-visual-backend:v<app_version>``, i.e. the tag the deploy script actually built for the
    # running version. A literal default broke the former Konzultácia sidecar — it named a tag that did not
    # exist on this host, so every consult silently lost its guarantee. Set BUILD_SANDBOX_IMAGE to pin
    # something else. The on/off switch is the ``BUILD_SANDBOX`` env (default on), read at turn time.
    build_sandbox_image: str = ""

    # Poradca (ICCINT-167, docs/specs/poradca.md §4.1): the folder with conversation logs, question sockets
    # and an empty file for overlaying secrets. The backend must have it mounted at THE SAME path as the
    # host — the ``--mount`` source of the question container is resolved by docker on the host.
    poradca_data_dir: str = "/opt/data/nex-studio-visual/poradca"
    # Cap of a single Poradca question in seconds (design §3: 15 minutes).
    poradca_question_timeout: int = 900
    #: DEV-724 — how many modules of the DEV register the board's extras ask Plane about at once (Plane allows 100
    #: requests a minute per key; a board shows at most a few dozen projects).
    project_board_plane_parallel: int = 8
    # DEV-58 — the project's release check (release_smoke_test.sh) in Verifikácia: its temporary files go into a
    # folder the Docker daemon sees at the SAME path (a script mounts them into containers) — mounted into the
    # cockpit's backend in the PROD compose like ``poradca_data_dir``. And a disk guard: the check is stopped when
    # it has taken more than the budget since it began, or when the server has less than the floor left
    # (04.10.2026 a project's tests filled ANDROS's root disk).
    release_smoke_tmp_root: str = "/opt/data/nex-studio-visual/smoke"
    # DEV-989 — the whole output of the last release check of each project, one file per project, kept on the durable
    # log volume: the record of a failed check carries only the lines that tell what failed, and the Auditor reads the
    # rest here instead of running a check that may take hours once more just to see its output.
    release_acceptance_log_dir: str = str(TERMINAL_LOG_DIR / "release-acceptance")
    # DEV-990 — when the ceiling of the Auditor's Verifikácia turn cuts it off, the same session is woken once to give
    # its verdict from what it found: the silence limit of that short turn (its ceiling is the usual multiple).
    auditor_verdict_after_ceiling_seconds: int = 180
    # DEV-991 — how long the cockpit lets a project's release check run in Verifikácia when no workflow of the project
    # runs it (with one, the workflow's own limit counts: Shopping Assistant's check takes ~108 min of its 150).
    release_acceptance_timeout_seconds: int = 900
    # DEV-413 — the copy of the other projects' documentation a sandboxed build turn gets read-only
    # (``backend/services/project_docs.py``): mounted into the cockpit's backend in the PROD compose at THE SAME path,
    # like ``poradca_data_dir``, because the sandbox's ``--mount`` source is resolved by docker on the host.
    project_docs_dir: str = "/opt/data/nex-studio-visual/project-docs"
    # DEV-534 — screenshots the Manažér pastes into the conversation with the Staviteľ, one folder per project and
    # version (``backend/services/conversation_images.py``): never in the project, deleted when the version is done or
    # cancelled. Mounted into the cockpit's backend in the PROD compose at THE SAME path, like ``project_docs_dir``,
    # because a sandboxed build turn gets its project's folder read-only and docker resolves the source on the host.
    conversation_images_dir: str = "/opt/data/nex-studio-visual/conversation-images"

    # DEV-166: how much build cache a deploy target keeps after a deploy (GB) — the cleanup removes only what is above
    # it, least recently used first, so the next build of an unchanged project does not start from nothing. Sized for
    # MAGER (97,9 GB disk, alarm at 15 % free): the last builds of NEX Inbox (~2,8 GB) and NEX Manager, with room.
    deploy_build_cache_max_gb: int = 8
    release_smoke_disk_budget_bytes: int = 30 * 1024**3
    release_smoke_min_free_bytes: int = 20 * 1024**3
    # DEV-70 — what a verification turn needs from this server's Docker is prepared by the cockpit, not fetched by the
    # agent: the Auditor's browser image stays on the server under the cockpit's own tag (removing the public name
    # then only untags it), and a turn that sees the host Docker may not pull or prune. 11.10.2026 the Auditor pulled
    # and removed this 2.56 GB image five times; each pull filled ANDROS's internet line for about twenty minutes.
    audit_browser_image: str = "mcr.microsoft.com/playwright:v1.50.1-noble"
    audit_browser_pin: str = "nex-studio-visual/audit-browser:v1.50.1-noble"
    audit_browser_pull_timeout: int = 3600
    # The role profiles the cockpit writes for turns outside the sandbox — inside the backend container, never in a
    # project the turn could edit.
    agent_profile_dir: str = "/tmp/nex-agent-profiles"
    # DEV-52 — screenshots (DEV-389: and documents) the Manažér attaches to a question for Poradca: one file, how many
    # in one question, and all of one question together (they travel base64 in the question, a third larger). The
    # cockpit's nginx (frontend/nginx.conf, client_max_body_size) must let the largest request through — a test compares
    # them.
    poradca_attachment_max_bytes: int = 5 * 1024 * 1024
    poradca_attachments_max_count: int = 5
    poradca_attachments_max_total_bytes: int = 15 * 1024 * 1024
    # DEV-511 — the documents from the internet a new project lists (reference_docs): one file at most, the whole
    # download of one at most (seconds), how many redirects one may take, and who the cockpit says it is — a browser:
    # the bank's site answered 403 to a tool and 200 to a browser (measured 25.11.2026).
    reference_max_bytes: int = 50 * 1024 * 1024
    reference_timeout_seconds: int = 120
    reference_max_redirects: int = 5
    reference_user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )

    # Backstop timeout (seconds) for a single headless ``claude -p`` invocation
    # driven by the F-007 orchestrator (CR-NS-018 fix-round). Since agent
    # dispatch is asynchronous, this only guards a *hung* agent, so it is
    # generous. The orchestrator overrides it per stage (build is longer);
    # this is the default + the env-tunable knob.
    claude_invoke_timeout: int = 900

    # DEV-830 — how long „Prekontroluj teraz“ waits for its one tiny turn of Claude before it tells the person.
    subscription_check_timeout_seconds: int = 90

    # Public base URL of the NEX Studio frontend, used only to build the
    # ``/cockpit`` deep link in presence-aware Telegram notifications
    # (CR-NS-018 Phase 5a). Empty → the notification omits the link.
    app_public_url: str = ""

    # The time zone of the people who use the cockpit — the Director's clock (DEV-59: „V kokpite má byť také isté
    # časové pásmo ako tu u mňa“). Every time the backend writes for a person goes through
    # backend.core.local_time; the database's default zone is set from it (migration 114); the PROD compose gives
    # the containers the same ``TZ``.
    display_timezone: str = "Europe/Bratislava"

    # Filesystem location of the .dedo-channel Dedo↔agent message bus (Director
    # observation #6). The agent → Dedo ``framework_issue`` escalation writes an
    # audit-trail file into ``<dir>/inbox/``. Env-configurable (DEDO_CHANNEL_DIR)
    # because in v3 ``/opt/projects`` is an isolated per-instance workspace that
    # does NOT contain nex-studio, so the legacy hardcoded path resolves to
    # nothing there (SAME reachability class as the #5-fixed notify script) —
    # Dedo mounts the real ``.dedo-channel`` in and points this at the mount.
    dedo_channel_dir: str = "/opt/projects/nex-studio-visual/.dedo-channel"

    # NOTE: operational timeouts (Claude stream / design doc / task plan,
    # GitHub API), conversation history limit, design-doc max chars,
    # token expiry, port registry bounds and path templates are all
    # resolved at request time from the ``system_settings`` table —
    # look in :mod:`backend.services.system_setting.DEFAULT_SETTINGS`
    # for the initial values. Edit them via Settings UI without a
    # rebuild.

    # Knowledge Base path (mounted read-only from host)
    knowledge_base_path: str = "/home/icc/knowledge"
    #: Beží slučka, ktorá dorovnáva RAG index so Znalostnou bázou? (ICCINT-111)
    #: V testoch sa vypína: ``TestClient(app)`` spúšťa SKUTOČNÝ životný cyklus aplikácie, takže by slučka
    #: siahala na ostrý Qdrant — presne to spôsobilo incident 11.09.2026.
    kb_index_sync_enabled: bool = True

    # Maximum size in bytes the ``GET /kb-documents/{id}/content``
    # endpoint will return. Larger files are rejected with HTTP 422 to
    # protect the backend (and client) from accidentally loading huge
    # markdown / log dumps. 5 MB is generous for hand-written docs and
    # well below the threshold where rendering becomes painful.
    kb_content_max_bytes: int = 5 * 1024 * 1024

    # Filesystem location for the credentials store. Deliberately OUTSIDE
    # the KB root (``/home/icc/knowledge/``) so credentials cannot be
    # picked up by any RAG indexer or kb_sync seed. Mounted as a Docker
    # volume in production. Owner = process user, mode 0700. Backup is
    # an infrastructure-layer concern (restic include path); not handled
    # here.
    credentials_storage_path: str = "/opt/data/nex-studio-visual/credentials"

    # Maximum size in bytes for any single credentials file (read or write).
    # Same rationale as ``kb_content_max_bytes``.
    credentials_content_max_bytes: int = 5 * 1024 * 1024

    # DEV-44: the largest file the Manažér may attach for the AI Agent (a sample e-mail, an invoice, an
    # export). It is held in memory once while it is stored, so the cap protects the backend too.
    private_file_max_bytes: int = 25 * 1024 * 1024

    # DEV-116: a PROD deploy backs the installation's database up before it replaces the containers. How many of
    # those backups stay next to the installation, and how much of the target disk must remain free besides the
    # database's own size — a backup that fills the customer's disk would stop the installation it protects.
    predeploy_backup_keep: int = 5
    predeploy_backup_min_free_bytes: int = 1024**3

    # DEV-291: a PROD deploy that fails after its containers were replaced returns to the previous version when the
    # database kept its migration revision. How long reading that revision may take, and the whole return (files back,
    # the previous version started from its images, the check that it answers).
    database_revision_timeout: int = 60
    deploy_return_timeout: int = 900

    # DEV-117: Plane, the ICC ticket register. The cockpit writes there under its OWN account and key, never a
    # Dedo's or a person's. An empty address or key makes the cockpit say plainly that it has no access to Plane.
    plane_url: str = ""
    plane_api_token: str = Field(default="", repr=False)
    plane_workspace: str = "icc"
    # The register of development work — every application's tickets, each in the module named after it.
    plane_dev_project: str = "DEV"

    # KB access matrix per Shuhari role.
    # Mirrors NEX Command's ``KB_ACCESS`` config (M2 feature parity, 2026-05-07).
    # * "*"          — full access (every category)
    # * concrete prefixes — read access to those category trees
    # * "shu" gets icc/ + shuhari/ baseline; assigned project paths are
    #   added dynamically by ``backend.utils.kb_access._add_assigned_projects``.
    kb_access_ri: list[str] = ["*"]
    kb_access_ha: list[str] = [
        "icc/",
        "shuhari/",
        "infrastructure/",
        "projects/",
        "customers/",
        "templates/",
    ]
    kb_access_shu: list[str] = ["icc/", "shuhari/"]

    # RAG / Qdrant configuration (M3 milestone of feature parity audit).
    # Mirrors NEX Command's RAG constants. Qdrant runs on the shared ICC
    # infra port 9130 (CLAUDE.md ICC Port Registry); Ollama on 9132 with
    # the ``nomic-embed-text`` embedding model. Chunking parameters
    # match NEX Command exactly so re-indexing produces identical
    # collections and search results carry over 1:1.
    #
    # DEPLOYMENT — the two URLs below are the BARE-METAL defaults (backend
    # started on the host, as in local dev and the CI test job). They are
    # deliberately NOT container-aware: inside the backend container
    # ``localhost`` is the container itself, where neither Qdrant nor Ollama
    # runs, so a containerized deployment MUST override them via the env vars
    # ``QDRANT_URL`` / ``OLLAMA_URL`` in its compose file (the addresses depend
    # on how that instance reaches the shared infra — a docker network alias,
    # the host gateway, …, which is an operator decision, not a code default).
    # Until they are set, KB *search* cannot work — but it now SAYS so: the
    # reader raises :class:`backend.rag.reader.RagUnavailableError` and the
    # ``/rag`` routes answer HTTP 503 naming the service and the address,
    # instead of the old behaviour where an unreachable index was swallowed
    # into an empty result list and read as "nothing matched". Browsing the KB
    # from disk (``/knowledge/*``) is unaffected either way.
    #
    # An EMPTY value is honoured as "not configured" and reported as such —
    # use it to state plainly that this instance has no vector index.
    qdrant_url: str = "http://localhost:9130"
    ollama_url: str = "http://localhost:9132"
    embed_model: str = "nomic-embed-text"
    rag_api_timeout: int = 30
    rag_chunk_max_chars: int = 1000
    rag_chunk_overlap: int = 200

    # Claude Code OAuth token — surfaced as an env var by the Claude CLI
    # environment. ICC uses Claude MAX OAuth rather than the Anthropic
    # API (CLAUDE.md §7.1, DECISIONS.md D-001). The backend does not
    # consume the token itself; the CLI subprocess does. Declared here
    # so pydantic's strict ``extra='forbid'`` default tolerates the
    # ``.env`` entry without downgrading to ``extra='ignore'``.
    claude_code_oauth_token: str = Field(
        default="",
        description=(
            "Claude Code OAuth token from the CLI environment. "
            "Declared so Settings tolerates it in .env; not consumed "
            "by the backend directly."
        ),
    )

    # Dedo's machine identity (ICCINT-14, charter §4.5) — TWO fields, ONE of which should be used in a
    # deployment. What opens Dedo's OWN door (``/api/v1/dedo/*``) is never a user account and never a JWT:
    # a user login would be the impersonation the charter forbids, and a JWT-shaped value could be replayed
    # against the USER doors, which is the one crossing this design exists to prevent.
    #
    # EMPTY IS THE DEFAULT AND MEANS "CLOSED", not "open": with neither field configured the whole router
    # answers 503 and nothing behind it can be reached.
    #
    # PREFER THE DIGEST (``DEDO_API_TOKEN_SHA256``). This process also runs the AI Agent — with a Bash tool,
    # as root, in this very container — so ANYTHING this container holds, the agent can read
    # (``/proc/1/environ`` keeps the value the process started with even after ``os.environ.pop``, and a
    # mounted secret file is one ``cat`` away). A verifier is all the door needs: it must recognise Dedo's
    # secret, not possess it. With only the SHA-256 digest here, reading everything this container has
    # yields nothing that opens the door — the boundary is enforced by the token, which is what charter §4.5
    # demands, instead of by the agent not thinking to look.
    dedo_api_token_sha256: str = Field(
        default="",
        description=(
            "SHA-256 hex digest of Dedo's machine token (ICCINT-14) — the RECOMMENDED configuration: the "
            "server verifies, it does not hold the secret. Empty = fall back to dedo_api_token."
        ),
    )

    # The PLAINTEXT secret — LOCAL DEVELOPMENT ONLY. Still honoured (it is the shape ICCINT-14 was
    # specified in, and it is the convenient one for a local run), but weaker than the digest for the
    # reason above: the value is inside the process the agent runs in. It is taken out of ``os.environ``
    # at import (see :func:`_take_dedo_plaintext_token`) so no child process inherits it, and
    # :mod:`backend.core.agent_env` strips it again at every agent spawn — but neither of those can undo
    # ``/proc/1/environ``. Never generated here, never written to the repository, never logged or echoed.
    dedo_api_token: str = Field(
        default="",
        description=(
            "Opaque random secret for Dedo's machine identity (ICCINT-14), plaintext. Prefer "
            "dedo_api_token_sha256. Empty = Dedo's door is closed. Never a JWT, never committed, never logged."
        ),
    )

    app_version: str = "0.1.0"

    # Frontend Vite build version — written to ``.env`` by the
    # ``.githooks/post-commit`` hook so the sidebar footer reflects each
    # commit. Consumed by Vite at frontend build time, not by the
    # backend. Declared here so pydantic's strict ``extra='forbid'``
    # default tolerates the ``.env`` entry without downgrading to
    # ``extra='ignore'`` — same pattern as ``claude_code_oauth_token``.
    vite_app_version: str = Field(
        default="0.1.0",
        description=(
            "Frontend Vite build version stamped into .env by the "
            "post-commit hook. Not consumed by the backend directly."
        ),
    )

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


# Dedo's plaintext secret is taken from the environment BEFORE the settings object is built and is passed
# in explicitly, so pydantic never has to re-read a variable that is (deliberately) no longer there. Passed
# only when non-empty: an empty kwarg would override a value legitimately set in a dev ``.env``.
_dedo_plaintext_token = _take_dedo_plaintext_token()

settings = Settings(**({"dedo_api_token": _dedo_plaintext_token} if _dedo_plaintext_token else {}))
