"""Skúšač UAT — the agent that tries a version deployed on a customer's UAT, card by card (DEV-974).

Director 28.12.2026: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu … A každý projekt bude
testovať sám seba.“ This package holds what the agent works with:

* :mod:`.fence` — which names one customer's UAT installations answer to, and the proxy that lets only them through;
* :mod:`.browser` — the fenced browser itself (DEV-978): a container alone on an internal docker network, driven step
  by step from the backend;
* :mod:`.browser_worker` — the script that runs INSIDE that container.
"""
