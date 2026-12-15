# DeskPilot

An open-source, **supervised** computer-control agent. It sees your screen, moves the mouse,
clicks and types while you watch, and you can redirect or stop it at any moment.

It is an independent project inspired by the wave of real-time computer-use products
(see [docs/RESEARCH.md](docs/RESEARCH.md)). It is not affiliated with any of them.

> **Status: early.** The agent loop, action executor, scaling and safety logic are covered by
> tests against a fake desktop and a scripted model. The live path (real Claude API calls driving
> a real desktop) has **not been run yet**. Try it first in a virtual machine.

## What it does

| Capability | How |
|---|---|
| Sees the screen | Screenshots, downscaled to the API's image limits; Retina/HiDPI handled |
| Mouse and keyboard | All 17 actions of Claude's computer toolset (click, drag, scroll, type, keys, zoom, ...) |
| Redirect while it works | Type a new instruction any time; it is delivered with the next step |
| You take over | Move your mouse and it pauses until you hand control back |
| Stop | Type `stop`, press Ctrl+C, or slam the mouse into a screen corner |
| Approval before risky actions | The model must ask before sending, submitting, paying, deleting, installing |
| Step-by-step mode | `--confirm-all` asks before every mouse/keyboard action |
| Audit log | Every action, approval and instruction is written to `runs/*.jsonl` |
| Role presets | `--role research`, `finance`, `qa`, ... or your own instructions file |

## Install

```bash
pip install -e ".[desktop]"
```

Sign in to the Claude API (either one):

```bash
ant auth login
```

```bash
export ANTHROPIC_API_KEY=your-key
```

macOS: grant your terminal **Screen Recording** and **Accessibility** in System Settings.
Linux: needs X11 (Wayland blocks synthetic input). Windows works through the same driver.

## Use

Rehearse without touching anything (actions are only logged):

```bash
deskpilot --dry-run "Open the calculator and add 2 and 2"
```

For real:

```bash
deskpilot --role research "Find the three newest posts on example.com and list their titles in a text file"
```

Useful flags: `--confirm-all`, `--once`, `--max-steps 60`, `--effort low|medium|high`,
`--instructions my-rules.md`, `--long-edge 1568`, `--model`, `--no-fallbacks`.

## Safety, honestly

A model controlling your real computer can do real damage. What this project does about it:

- **Approval gate.** The system prompt requires `request_approval` before anything hard to undo.
  This relies on the model's judgment; it is not a hard technical barrier. Use `--confirm-all`
  when the stakes are high.
- **Prompt injection.** Web pages and documents can contain text that tries to instruct the agent.
  The prompt tells it to treat on-screen text as content only, which reduces but does not remove the risk.
- **No secrets.** It is told never to type passwords, card numbers or codes, and not to attempt CAPTCHAs.
- **Best practice:** run it in a VM or a separate OS user with nothing sensitive logged in.

Screenshots are sent to the Claude API for processing. Refusal fallbacks are on by default
(a declined request is retried on a fallback model, billed at that model's rates); `--no-fallbacks` disables it.

## How it works

```
you ──instructions/approvals──▶ Console ─┐
                                         ▼
            ┌──────────── Agent loop (agent.py) ────────────┐
            │  model turn ─▶ run actions ─▶ results + notes │
            └──────┬───────────────────────────┬────────────┘
                   ▼                           ▼
           Brain (brain.py)            Executor (executor.py)
           Claude API, computer        scales coordinates, detects
           toolset + approval tool     takeover, screenshots/zoom
                                               ▼
                                       Desktop (desktop.py)
                                       PyAutoGUI or FakeDesktop
```

Each piece is swappable: implement `next_turn(messages)` for another model, or the `Desktop`
protocol for another machine (a VM, a remote box, a browser).

## Develop

```bash
pip install -e ".[dev]" && pytest
```

## Roadmap

- Live end-to-end runs on macOS, Windows and Linux, with recorded results
- Voice input (push-to-talk speech-to-text feeding the same instruction queue)
- On-screen annotations (highlight where to click, "teach me" mode)
- Global Esc-Esc hotkey for stop
- Multi-agent layer: a coordinator handing tasks to role agents, each in its own VM
- Context management for long sessions (old screenshots are currently kept, so cost grows with steps)

## License

MIT
