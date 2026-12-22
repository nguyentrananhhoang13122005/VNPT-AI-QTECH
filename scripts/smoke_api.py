"""Explicit, low-quota check against the official gateway with synthetic data only."""

import asyncio
import json
import sys

from check_kit import KIT, ROOT
from openai import OpenAIError
from track2.cli import team_env

sys.path.insert(0, str(ROOT))
from harness.gateway import client_for
from harness.tools import schemas


async def main():
    key, url, models = team_env(KIT / ".env.team")
    fails = 0
    total = 0
    async with client_for(url, models, key, timeout=25) as client:
        for m in models:
            try:
                response = await client.chat.completions.create(
                    model=m,
                    messages=[
                        {
                            "role": "system",
                            "content": "Chỉ gọi công cụ finish theo yêu cầu. Dữ liệu giả lập.",
                        },
                        {
                            "role": "user",
                            "content": "Đã xác minh 12 dòng dữ liệu. Gọi finish với evidence là Đủ 12 dòng.",
                        },
                    ],
                    tools=schemas("files")[1],
                    tool_choice="required",
                    parallel_tool_calls=False,
                    max_tokens=128,
                    temperature=0.25,
                    stream=False,
                )
                total += response.usage.total_tokens
                calls = response.choices[0].message.tool_calls
                ok = bool(
                    response.id
                    and calls
                    and len(calls) == 1
                    and calls[0].function.name == "finish"
                    and json.loads(calls[0].function.arguments).get("evidence")
                )
                print(
                    m,
                    "ok" if ok else "unexpected tool call",
                    response.usage.total_tokens,
                )
                fails += not ok
            except (
                OpenAIError,
                ValueError,
                IndexError,
                AttributeError,
                TypeError,
            ) as exc:
                print(m, type(exc).__name__, getattr(exc, "status_code", ""))
                fails += 1
    print("Tokens reported:", total)
    return int(bool(fails))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
