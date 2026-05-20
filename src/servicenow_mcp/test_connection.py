"""Connectivity smoke test: auth + pull one CI record. Run via `./run.sh test`."""

from __future__ import annotations

import asyncio
import sys

from .client import ServiceNowClient
from .config import load_config


async def _check() -> int:
    try:
        cfg = load_config()
    except ValueError as e:
        print(f"FAIL: configuration error: {e}")
        return 2

    print(f"instance:  {cfg.instance_url}")
    print(f"auth mode: {cfg.auth_mode}")
    client = ServiceNowClient(cfg)
    try:
        records = await client.list_records(
            "cmdb_ci", limit=1, fields=["sys_id", "name", "sys_class_name"]
        )
        if records:
            print(f"ok: pulled {len(records)} CI record(s)")
            print(f"sample: {records[0]}")
            return 0
        print(
            "auth ok, but no CIs returned from cmdb_ci "
            "(empty CMDB or restricted permissions)"
        )
        return 0
    except Exception as e:
        print(f"FAIL: {type(e).__name__}: {e}")
        return 1
    finally:
        await client.close()


def main() -> None:
    sys.exit(asyncio.run(_check()))


if __name__ == "__main__":
    main()
