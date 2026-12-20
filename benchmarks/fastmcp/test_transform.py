import asyncio
from copy import deepcopy
from pathlib import Path

import tool_transform
from fastmcp.tools import Tool
from tool_transform import ArgTransform, TransformedTool


def build():
    def record(config: dict = None) -> int:
        config["events"].append("visit")
        return len(config["events"])

    return TransformedTool.from_tool(
        Tool.from_function(record), transform_args={"config": ArgTransform(default={"events": []})}
    )


async def exercise(tool):
    first = await tool.run(arguments={})
    second = await tool.run(arguments={})
    return [first.content[0].text, second.content[0].text]


def test_repeat():
    assert asyncio.run(exercise(build())) == ["1", "1"], "default leaked across calls"


def test_schema():
    tool = build()
    schema = deepcopy(tool.parameters)
    asyncio.run(exercise(tool))
    assert tool.parameters == schema, "schema was mutated"


def test_explicit():
    assert (
        Path(tool_transform.__file__).resolve()
        == Path(__file__).with_name("tool_transform.py").resolve()
    )
    tool = build()
    assert tool.parameters["properties"]["config"]["default"] == {"events": []}
    result = asyncio.run(tool.run(arguments={"config": {"events": ["existing"]}}))
    assert result.content[0].text == "2"
