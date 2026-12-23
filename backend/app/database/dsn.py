"""Which PostgreSQL addresses the library accepts: this machine, the database of compose.yaml, or a remote server over TLS."""

import ipaddress
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo


def _is_loopback_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def _is_loopback_host(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in ("localhost", "postgres"):  # "postgres" is the service on the private network of compose.yaml
        return True
    return _is_loopback_ip(normalized)


def _is_supabase_pooler_host(value: str) -> bool:
    normalized = value.strip().lower()
    return (
        normalized.endswith(".pooler.supabase.com")
        and len(normalized) > len(".pooler.supabase.com")
    )


def validate(dsn):
    if not isinstance(dsn, str) or not dsn.strip():
        raise ValueError("Invalid PostgreSQL connection string")
    info = None
    try:
        info = conninfo_to_dict(dsn)
    except (psycopg.Error, ValueError, TypeError):
        info = None
    if info is None:
        raise ValueError("Invalid PostgreSQL connection string")

    raw_host = info.get("host")
    raw_hostaddr = info.get("hostaddr")
    hosts = [part.strip() for part in str(raw_host).split(",")] if raw_host is not None else []
    hostaddrs = [part.strip() for part in str(raw_hostaddr).split(",")] if raw_hostaddr is not None else []

    if any(_is_supabase_pooler_host(host) for host in hosts):
        if not hosts or not all(_is_supabase_pooler_host(host) for host in hosts):
            raise ValueError("Mixed Supabase and non-Supabase PostgreSQL hosts are not allowed")
        if any(addr for addr in hostaddrs):
            raise ValueError("Supabase pooler DSN must not override hostaddr")
        ca = Path(__file__).resolve().with_name("prod-ca-2021.crt")
        if not ca.is_file():
            raise ValueError("Missing Supabase CA certificate")
        rewritten = None
        try:
            rewritten = make_conninfo(dsn, sslmode="verify-full", sslrootcert=str(ca))
        except (psycopg.Error, ValueError, TypeError):
            rewritten = None
        if rewritten is None:
            raise ValueError("Invalid PostgreSQL connection string")
        return rewritten

    has_target = bool(hosts or hostaddrs)
    hosts_all_loopback = (not hosts) or all(bool(h) and _is_loopback_host(h) for h in hosts)
    addrs_all_loopback = all(
        _is_loopback_ip(addr) for addr in hostaddrs if addr
    ) and (bool(hosts) or all(bool(addr) for addr in hostaddrs))
    is_local = has_target and not info.get("service") and hosts_all_loopback and addrs_all_loopback

    if not is_local and info.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        raise ValueError("Remote PostgreSQL requires TLS")
    return dsn
