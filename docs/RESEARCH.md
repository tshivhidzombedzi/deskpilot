# Research notes (15 December 2026)

Why this project exists and what it is measured against. Vendor claims are marked as such.

## The product that prompted this: OpenAI Skydive

Announced 14 December 2026. A mode in the ChatGPT desktop app for macOS where the assistant
sees the screen and clicks, types and moves between apps while the user speaks or types, and
can be interrupted and redirected mid-task.

- **Speed (OpenAI's claims):** "over 10x faster" than its previous computer use in OpenAI's post;
  press reports cite 17x (Default) and up to 26x (Fastest); OSWorld 2.1 average task time
  roughly 11 min -> 2 min per one outlet. The figures differ between sources.
- **Safety:** pauses for review before actions such as sending a message or permanently deleting
  files; real-time checks intended to halt risky actions; OpenAI says screen images, video and
  audio are not stored or trained on.
- **Availability:** ChatGPT Pro outside the EEA/UK/Switzerland and Business Premium globally;
  macOS first, Windows "in progress". One outlet reports a limited holiday offer for Plus and
  Business Standard that other sources do not mention.
- **Not verified here:** the underlying model name (reports are inconsistent), exact usage hours
  per plan, and whether any API exists. OpenAI's own pages were not reachable from the build
  environment, so everything above is from press coverage.

Sources:
[MacRumors](https://www.macrumors.com/2026/12/14/openai-skydive-real-time-mac-control/),
[The Decoder](https://the-decoder.com/openai-launches-skydive-to-let-chatgpt-control-computers-via-live-video/),
[CNBC](https://www.cnbc.com/2026/12/14/openai-rolls-out-skydive-lets-users-control-computer-by-talking-to-it.html),
[Decrypt](https://decrypt.co/385095/openai-skydive-chatgpt-control-your-computer-real-time),
[Fast Company](https://www.fastcompany.com/91658001/openai-skydive-ai-model-release),
[Forklog](https://forklog.com/en/openai-introduces-skydive-for-computer-control-via-chatgpt/),
[OpenAI Developer Community](https://community.openai.com/t/meet-skydive-use-your-computer-at-the-speed-of-thought/1431315).

## Open-source landscape

Mostly from vendor-written comparison pages; check each repository before relying on it.

| Project | What it is | Licence (as reported) |
|---|---|---|
| Agent S3 (Simular) | Agent framework for Linux/macOS/Windows | Apache-2.0 |
| UI-TARS (ByteDance) | Open-weight GUI model + desktop app | Apache-2.0 for 1.5-7B; UI-TARS-2 weights closed |
| OpenCUA | Open-weight computer-use model | MIT |
| Cua (trycua) | Sandboxes, SDKs and benchmarks, not an agent itself | open source |
| Bytebot | Self-hosted agent in a containerised Linux desktop | open source |
| Browser Use, Agent-E | Browser only | open source |

Sources:
[Simular comparison](https://www.simular.ai/alternatives/gemini-computer-use-alternatives),
[GitHub topic: computer-use](https://github.com/topics/computer-use),
[Turing Post](https://www.turingpost.com/p/computer-use-ai-agents),
[Pinggy guide](https://pinggy.io/amp/blog/control_computer_with_ai_agents/),
[Star History](https://www.star-history.com/blog/computer-use).

## Where DeskPilot sits

| | Skydive | DeskPilot today |
|---|---|---|
| Sees and controls the desktop | yes | yes (untested live) |
| Redirect mid-task by text | yes | yes |
| Take back the mouse to pause | yes | yes |
| Review pause before sensitive actions | yes | yes (model-judged) + step-by-step mode |
| Voice | yes | roadmap |
| On-screen annotations | yes | roadmap |
| Live video, near-real-time speed | yes | no: screenshot per step, seconds per action |
| Windows / Linux | not yet | by design (PyAutoGUI), untested |
| Open source, any plan, auditable log | no | yes |

The honest gap is speed. Skydive streams video to a purpose-built model; a screenshot-per-step
loop cannot match that. DeskPilot's niche is being open, inspectable, cross-platform and
scriptable, so teams can build their own agent workflows on top.

## Design choices taken from the research

- Human stays in the loop by default: approvals, takeover, stop, and an audit log.
- Self-hosted loop (the person's own machine is the compute), using the Claude API's computer
  toolset `computer_toolset_20260801` ([docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool)).
- Anthropic's guidance is to run computer use in a sandboxed VM with minimal privileges; the
  README repeats that.
