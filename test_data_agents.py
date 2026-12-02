"""Run the supplied validation questions against both configured data agents."""

import asyncio
import os
import re
from pathlib import Path

from azure.identity import DeviceCodeCredential
from dotenv import load_dotenv

from fabric_data_agent_mcp_client import FABRIC_SCOPE, FabricDataAgentMcpClient


TEST_CASES = (
    (
        "Program data agent",
        "PROGRAM_DATA_AGENT_URL",
        (
            ("What was our spend across all projects in 2025?", 88_010_271),
            ("What is total year funding in 2026?", 297_000_000),
        ),
    ),
    (
        "Funding order agent",
        "FUNDING_ORDER_AGENT_URL",
        (
            ("What is Executed funding YTD 2026?", 346_000_000),
            ("What is Pending w/ customer for Year 2026?", 26_000_000),
            ("What is number of Pending Opportunities for year 2026?", 284),
        ),
    ),
)

NUMBER_PATTERN = re.compile(
    r"(?<![\w.])\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(billion|million|thousand|[kmb])?(?!\w)",
    re.IGNORECASE,
)
UNIT_MULTIPLIERS = {
    "": 1,
    "k": 1_000,
    "thousand": 1_000,
    "m": 1_000_000,
    "million": 1_000_000,
    "b": 1_000_000_000,
    "billion": 1_000_000_000,
}


def contains_expected_value(answer: str, expected_value: int) -> bool:
    """Check for the expected number, including common currency abbreviations."""
    for match in NUMBER_PATTERN.finditer(answer):
        number = float(match.group(1).replace(",", ""))
        multiplier = UNIT_MULTIPLIERS[(match.group(2) or "").lower()]
        if round(number * multiplier) == expected_value:
            return True
    return False


async def run_tests() -> int:
    load_dotenv(Path(__file__).with_name(".env"))

    tenant_id = os.getenv("TENANT_ID")
    if not tenant_id:
        raise RuntimeError("TENANT_ID is missing from the project .env file")

    configured_agents = []
    for agent_name, url_variable, questions in TEST_CASES:
        url = os.getenv(url_variable)
        if not url:
            raise RuntimeError(f"{url_variable} is missing from the project .env file")
        configured_agents.append((agent_name, url, questions))

    credential = DeviceCodeCredential(tenant_id=tenant_id)
    failures = 0
    try:
        print("Authenticating to Fabric...", flush=True)
        credential.get_token(FABRIC_SCOPE)
        for agent_name, url, questions in configured_agents:
            print(f"\n=== {agent_name} ===")
            client = FabricDataAgentMcpClient(
                data_agent_url=url,
                tenant_id=tenant_id,
                credential=credential,
            )
            for question, expected_value in questions:
                print(f"\nQuestion: {question}")
                print(f"Expected value: {expected_value:,}")
                try:
                    answer = await client.ask(question)
                except Exception as error:
                    failures += 1
                    print(f"ERROR: {type(error).__name__}: {error}")
                    continue

                matches = contains_expected_value(answer, expected_value)
                print(f"Result: {'PASS' if matches else 'CHECK'}")
                print(f"Answer: {answer}")
                if not matches:
                    failures += 1
    finally:
        credential.close()

    total = sum(len(cases) for _, _, cases in configured_agents)
    passed = total - failures
    print(f"\nSummary: {passed}/{total} expected-value checks passed.")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_tests()))
