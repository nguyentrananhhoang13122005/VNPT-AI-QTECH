"""Development only. Runs the six public examples through the unmodified track2 CLI."""

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from check_kit import KIT, ROOT, check, check_kernel
from track2.cli import team_env

sys.path.insert(0, str(ROOT))
from harness.gateway import check_gateway

parser = argparse.ArgumentParser()
parser.add_argument("--attempts", type=int, default=1, choices=[1, 3])
parser.add_argument("--parallel", type=int, default=1, choices=[1, 2, 3, 4])
parser.add_argument("--oracle", action="store_true")
parser.add_argument(
    "--example",
    choices=sorted(
        p.name for p in (KIT / "tasks" / "examples").iterdir() if p.is_dir()
    ),
)
args = parser.parse_args()
check()
if not args.oracle:
    key, url, models = team_env(KIT / ".env.team")
    check_gateway(url, models)
    del key
check_kernel()
job = "example-" + datetime.now().strftime("%Y%m%d-%H%M%S")
env = os.environ.copy()
env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ROOT), env.get("PYTHONPATH"))))
agent = (
    ["-a", "oracle"]
    if args.oracle
    else ["--agent-import-path", "harness.agent:BaselineAgent"]
)
cmd = [
    sys.executable,
    "-m",
    "track2",
    "run",
    "-p",
    "tasks/examples/" + (args.example or ""),
    "-n",
    str(args.parallel),
    "-k",
    str(args.attempts),
    "--job-name",
    job,
    *agent,
]
print("Job", job, flush=True)
subprocess.run(cmd, cwd=KIT, env=env, check=True)
if not args.oracle:
    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).with_name("report.py")),
            str(KIT / "jobs" / job),
            *(["--examples"] if args.attempts == 3 and not args.example else []),
        ],
        check=True,
    )
