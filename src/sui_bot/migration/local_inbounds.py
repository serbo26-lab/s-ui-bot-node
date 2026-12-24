"""Resolve legacy IDs offline and retain the reviewed panel identities for comparison."""

import re
import sqlite3

import aiosqlite

from sui_bot import local_access
from sui_bot.identifiers import positive
from sui_bot.migration.exchange import Package, Plan


def parse_ids(raw: str | None, defaults: tuple[int, ...]) -> list[int]:
    value = (raw or "").strip().lower()
    if value in {"", "-", "default", "none", "null", "нет", "skip", "по умолчанию"}:
        if not defaults:
            raise ValueError("Supply reviewed sui.default_inbounds as default_inbounds")
        return sorted(set(defaults))
    parts = [part for part in re.split(r"[,\s]+", value) if part]
    if not parts or not all(part.isdecimal() for part in parts):
        raise ValueError("Invalid legacy listener list")
    ids = sorted({int(part) for part in parts})
    for i in ids:
        positive(i)
    return ids


def trial_ids(db: sqlite3.Connection, data: Package) -> tuple[int, ...] | None:
    settings = dict(
        db.execute(
            "SELECT key,value FROM app_settings WHERE key IN "
            "('trial_double_vpn_enabled','trial_sui_inbounds')"
        )
    )
    if not settings:
        return data.trial_inbounds
    flag = str(settings.get("trial_double_vpn_enabled", "1")).strip().lower()
    if flag in {"0", "false", "no", "off", "выкл", "нет"}:
        ids: tuple[int, ...] = ()
    elif flag in {"1", "true", "yes", "on", "вкл", "да"}:
        ids = tuple(parse_ids(settings.get("trial_sui_inbounds"), data.default_inbounds))
    else:
        raise ValueError("Invalid trial listener switch")
    if data.trial_inbounds is not None and data.trial_inbounds != ids:
        raise ValueError("Reviewed trial listeners differ from source")
    return ids


def mapped(plan: Plan, rows: list[sqlite3.Row], defaults: tuple[int, ...]) -> Plan:
    if not rows:
        return plan
    if len(rows) != 1 or plan.group is None:
        raise ValueError("Ambiguous or unbound legacy listener selection")
    _, enabled, raw = rows[0]
    if enabled not in (0, 1):
        raise ValueError("Invalid tariff listener switch")
    ids = parse_ids(raw, defaults) if enabled else []
    if plan.group.local_ids is not None and plan.group.local_ids != ids:
        raise ValueError("Reviewed tariff listeners differ from source")
    group = plan.group.model_copy(update={"local_ids": ids})
    return plan.model_copy(update={"group": group})


def selections(db: sqlite3.Connection, data: Package) -> Package:
    rows = list(db.execute("SELECT key,main_inbounds_enabled,sui_inbounds FROM tariff_overrides"))
    plans = []
    for plan in data.plans:
        markers = plan.markers(data.server_code)
        matched = [row for row in rows if row[0] in markers]
        plans.append(mapped(plan, matched, data.default_inbounds))
    result = data.model_copy(update={"plans": tuple(plans), "trial_inbounds": trial_ids(db, data)})
    reviewed(result)
    return result


def reviewed(data: Package) -> dict[str, dict[int, tuple[str, str]]]:
    inventory = {item.id: item for item in data.local_inventory}
    if len(inventory) != len(data.local_inventory):
        raise ValueError("Duplicate local listener identity")
    scopes = {
        "plan:" + p.key: p.group.local_ids
        for p in data.plans
        if p.group and p.group.local_ids is not None
    }
    if data.trial_inbounds is not None:
        scopes["trial"] = list(data.trial_inbounds)
    result: dict[str, dict[int, tuple[str, str]]] = {}
    for scope, ids in scopes.items():
        if ids != sorted(set(ids)):
            raise ValueError("Expected ordered unique listener IDs")
        result[scope] = {}
        for i in ids:
            if i not in inventory or not inventory[i].enable:
                raise ValueError("Missing or disabled listener in local_inventory")
            result[scope][i] = (inventory[i].type, inventory[i].tag)
    return result


async def restore(conn: aiosqlite.Connection, data: Package) -> None:
    for scope, items in reviewed(data).items():
        await local_access.save(conn, data.panel_key, scope, 0, items)
