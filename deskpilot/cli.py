from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .agent import Agent
from .brain import DEFAULT_MODEL, ClaudeBrain
from .console import Console
from .desktop import FakeDesktop
from .executor import Executor
from .roles import ROLES


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="deskpilot",
        description="A supervised computer-control agent. Type instructions any time while it works; "
                    "'stop' ends the run; moving your mouse pauses it.",
    )
    p.add_argument("task", nargs="?", help="what to do (asked for if omitted)")
    p.add_argument("--role", choices=sorted(ROLES), default="general")
    p.add_argument("--instructions", help="file of standing instructions added to the system prompt")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], default="high")
    p.add_argument("--max-steps", type=int, default=60)
    p.add_argument("--long-edge", type=int, default=1568, help="screenshot long edge in px (max 2576)")
    p.add_argument("--confirm-all", action="store_true", help="ask before every mouse/keyboard action")
    p.add_argument("--once", action="store_true", help="exit when the task is done instead of asking for more")
    p.add_argument("--dry-run", action="store_true", help="don't touch the real desktop; log actions only")
    p.add_argument("--no-fallbacks", action="store_true", help="don't use server-side refusal fallbacks")
    p.add_argument("--log-dir", default="runs")
    args = p.parse_args(argv)

    console = Console()
    console.start()
    task = args.task or console.ask("What should I do?")
    if not task:
        return 0

    if args.dry_run:
        desktop = FakeDesktop()
    else:
        try:
            from .desktop import PyAutoGuiDesktop
            desktop = PyAutoGuiDesktop()
        except Exception as e:
            console.say(f"Can't control this desktop: {e}\nInstall with: pip install 'deskpilot[desktop]' "
                        "(and grant screen-recording/accessibility permission), or use --dry-run.")
            return 2

    custom = Path(args.instructions).read_text() if args.instructions else ""
    brain = ClaudeBrain(model=args.model, effort=args.effort, role_brief=ROLES[args.role],
                        custom_instructions=custom, use_fallbacks=not args.no_fallbacks)
    log = Path(args.log_dir) / f"run-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    agent = Agent(brain, Executor(desktop, long_edge=args.long_edge, settle=0 if args.dry_run else 0.4),
                  console, max_steps=args.max_steps, confirm_all=args.confirm_all,
                  interactive=not args.once, log_path=log)

    console.say(f"Starting ({args.role}, {args.model}). Type to redirect me, 'stop' to end. Log: {log}")
    try:
        outcome = agent.run(task)
    except KeyboardInterrupt:
        outcome = "stopped"
    except Exception as e:
        if type(e).__name__ == "FailSafeException":  # mouse slammed into a corner
            outcome = "stopped (failsafe corner)"
        else:
            raise
    console.say(f"\nSession ended: {outcome}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
