"""Full transport and Docker test. Opt in with REPROVA_TEST_MCP=1."""

import asyncio
import os
import sys

import pytest

from reprova.demo import fixture
from reprova.service import register
from reprova.trees import materialize


@pytest.mark.skipif(os.getenv("REPROVA_TEST_MCP") != "1", reason="requires mcp extra and Docker")
def test_stdio(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    case, files, variants = fixture("coupons")
    materialize(tmp_path, files)
    path = tmp_path / "case.json"
    path.write_text(case.model_dump_json(exclude_unset=True), encoding="utf8")
    patch = tmp_path / "correct.diff"
    patch.write_bytes(variants["correct"])
    registry = tmp_path / "registry.json"
    config = register(path, [patch], registry)

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "reprova", "mcp", "--registry", str(registry)],
            env={"REPROVA_HOME": str(tmp_path / "evidence")},
        )
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer) as client,
        ):
            await client.initialize()
            assert len((await client.list_tools()).tools) == 6

            async def request(name, **kwargs):
                result = await client.call_tool("reprova_" + name, kwargs)
                assert not result.isError, result.content
                return result.structuredContent

            catalog = await request("catalog")
            assert catalog == config
            catalog.pop("changes")
            job = await request("verify", **catalog, change_id="correct", idempotency_key="check")
            query = dict(run_id=job["run_id"])
            async with asyncio.timeout(240):
                while job["state"] in ("queued", "running"):
                    await asyncio.sleep(0.5)
                    job = await request("status", **query)
            assert job["decision"] == "VERIFIED_FOR_SCOPE", job
            result = await request("evidence", **query)
            assert result["seal"] == config["revision"]
            assert all(row["candidate"] == "PASS" for row in result["rows"])

    asyncio.run(exercise())
