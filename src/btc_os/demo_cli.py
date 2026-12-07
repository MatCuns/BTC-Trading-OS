"""Local-only command entry for the gated OKX DEMO journal."""

import asyncio
import json
import re

import httpx
from pydantic import BaseModel, ConfigDict, SecretStr

from btc_os.brokers import DemoRequestRejected
from btc_os.config import Settings
from btc_os.demo_ledger import DemoLedger
from btc_os.demo_orders import DemoIntent, DemoOrderRejected, DemoOrders
from btc_os.okx_demo import DemoCredentials
from btc_os.risk import RiskRejected


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    database: SecretStr
    instrument: str
    credentials: DemoCredentials | None = None
    arm: str = ""
    check_stream: bool = False
    intent: DemoIntent | None = None


async def run(command: Command) -> dict[str, object]:
    if not re.fullmatch(r"BTC-[A-Z0-9_-]{1,60}", command.instrument):
        raise DemoOrderRejected("explicit_btc_instrument_required")
    if command.intent and command.arm != "OKX DEMO":
        raise DemoOrderRejected("explicit_demo_confirmation_required")
    settings = Settings()
    ledger = DemoLedger(
        command.database.get_secret_value(), settings.database_url.get_secret_value()
    )
    try:
        with ledger.locked(bootstrap=command.credentials is None):
            if command.credentials is None:
                if command.intent:
                    raise DemoOrderRejected("demo_credentials_required")
                return {
                    "environment_id": "OKX_DEMO",
                    "live_enabled": False,
                    "journal_initialized": True,
                }
            async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
                runtime = DemoOrders(client, command.credentials, ledger, settings)
                await runtime.account(command.instrument)
                if command.intent is None:
                    result = await runtime.reconcile(command.instrument)
                    if command.check_stream:
                        result["private_stream"] = await runtime.private_stream_status(
                            command.instrument
                        )
                    return result
                result = await runtime.submit(command.instrument, command.intent)
                try:
                    result["reconciliation"] = await runtime.reconcile(command.instrument)
                except (httpx.HTTPError, DemoRequestRejected, DemoOrderRejected):
                    result["reconciliation"] = {
                        "status": "unavailable",
                        "action": "reconcile_before_next_command",
                    }
                return result
    finally:
        ledger.close()


def main() -> None:
    try:
        result = asyncio.run(run(Command.model_validate_json(input())))
        print(json.dumps(result, default=str))
    except Exception as exc:
        # Connection errors and request objects can carry local secrets.
        reason = (
            str(exc)
            if isinstance(exc, DemoOrderRejected | RiskRejected)
            else "okx_" + exc.code
            if isinstance(exc, DemoRequestRejected)
            else type(exc).__name__
        )
        print(
            json.dumps(
                {"ok": False, "environment_id": "OKX_DEMO", "live_enabled": False, "reason": reason}
            )
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
