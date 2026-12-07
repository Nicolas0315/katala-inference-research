# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Use local_infer to choose a proof strategy, then check it with the local Lean kernel."""
import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path

STRATEGIES = {"rfl": "intros; rfl", "simp": "simp", "omega": "omega", "decide": "decide"}
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*")
BASIC_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}


def qualified_name(value):
    if not NAME.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a dotted Lean identifier")
    return value


def model_prompt(goal, hint, choices, premise):
    menu = ", ".join(f"{i}={name}" for i, name in enumerate(choices, 1))
    text = f"Select a Lean 4 proof tactic. Reply with just one digit. Choices: {menu}.\n"
    if premise:
        text += f"reference uses the available theorem {premise}.\n"
    text += f"Goal: {goal}\nHint: {hint}\nDigit:"
    if len(text.encode()) > 2048:
        raise ValueError("goal and hint exceed the inference server's 2048-byte prompt limit")
    return text


async def infer(config, name, prompt):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = json.loads(config.read_text())["mcpServers"][name]
    params = StdioServerParameters(command=server["command"], args=server.get("args", []),
                                   env={"PATH": os.environ["PATH"], **server.get("env", {})})
    async with asyncio.timeout(150), stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            result = await client.call_tool("local_infer", {"prompt": prompt, "max_tokens": 8})
            if result.isError or len(result.content) != 1 or result.content[0].type != "text":
                raise RuntimeError("local_infer did not return a candidate")
            return result.content[0].text.strip()


def select_candidate(reply, choices):
    for i, name in enumerate(choices, 1):
        if reply in (name, str(i)):
            return name
    return None


def compile_lean(args, source, *, initial=False):
    command = [args.lean, "--stdin", "-DwarningAsError=true"]
    if args.project:
        command = [args.lake, "env", *command]
    result = subprocess.run(command, cwd=args.project, input=source, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=max(180, args.timeout) if initial else args.timeout)
    return result.returncode, result.stdout


def proof_axioms(output):
    audit = re.search(r"'katalaCheckedGoal' depends on axioms:\s*\[([^\]]*)\]", output)
    if audit:
        return [name.strip() for name in audit[1].split(",") if name.strip()]
    if "'katalaCheckedGoal' does not depend on any axioms" in output:
        return []
    raise RuntimeError("Lean's axiom report is missing")


def run(args):
    if not args.goal.strip() or len(args.goal.splitlines()) != 1:
        raise ValueError("provide a trusted one-line Lean proposition")
    choices = dict(STRATEGIES)
    if args.premise:
        choices["reference"] = f"exact @{args.premise}"
    prompt = model_prompt(args.goal, args.hint, choices, args.premise)
    header = "".join(f"import {module}\n" for module in ["Std", *args.modules])
    header += "set_option autoImplicit false\nset_option maxHeartbeats 300000\n"
    code, message = compile_lean(args, header + f"#check (show Prop from ({args.goal}))\n", initial=True)
    if code:
        return 2, {"status": "invalid_goal_or_environment", "diagnostic": message[-2000:]}
    reply = asyncio.run(infer(args.config, args.server, prompt))
    selected = select_candidate(reply, choices)
    queue = [selected] if selected else []
    if args.search:
        remaining = (["reference"] if args.premise else []) + list(STRATEGIES)
        queue += [key for key in remaining if key != selected]
    record = {"goal": args.goal, "imports": args.modules, "premise": args.premise,
              "model_reply": reply[:128], "model_choice": selected, "attempts": []}
    for name in queue:
        proof = f"theorem katalaCheckedGoal : ({args.goal}) := by\n  {choices[name]}\n"
        attempt = {"strategy": name, "origin": "model" if name == selected else "search"}
        record["attempts"].append(attempt)
        try:
            code, output = compile_lean(args, header + proof + "#print axioms katalaCheckedGoal\n")
        except subprocess.TimeoutExpired:
            attempt["status"] = "timeout"
            continue
        if code:
            attempt.update(status="rejected", diagnostic=output[-1000:])
            continue
        axioms = proof_axioms(output)
        attempt["axioms"] = axioms
        if set(axioms) - BASIC_AXIOMS:
            attempt["status"] = "extra_axioms"
            continue
        attempt["status"] = "checked"
        return 0, dict(record, status="checked", proof=proof)
    return 1, dict(record, status="unproved" if queue else "invalid_model_choice")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="trusted stdio MCP configuration")
    parser.add_argument("--server", default="katala-infer")
    parser.add_argument("--goal", required=True, help="trusted formal Lean proposition")
    parser.add_argument("--hint", default="", help="optional natural-language guidance")
    parser.add_argument("--search", action="store_true", help="try other fixed strategies after the model choice")
    parser.add_argument("--project", type=Path, help="trusted, already built Lake workspace")
    parser.add_argument("--import", dest="modules", type=qualified_name, action="append", default=[])
    parser.add_argument("--premise", type=qualified_name, help="enable exact application of this named theorem")
    parser.add_argument("--lean", default="lean")
    parser.add_argument("--lake", default="lake")
    parser.add_argument("--timeout", type=int, default=60, help="Lean timeout per strategy in seconds")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    try:
        code, report = run(args)
    except (OSError, ValueError, KeyError, RuntimeError, TimeoutError, subprocess.TimeoutExpired,
            ExceptionGroup) as error:
        code, report = 2, {"status": "execution_error", "diagnostic": str(error)}
    print(json.dumps(report, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
