# Build SOMETHING From Scratch — A Step-by-Step Tutorial

Welcome! This is a hands-on course that teaches you to build **SOMETHING**, a personal
AI productivity assistant that runs in your terminal. You'll write every line yourself,
one module at a time, understanding *why* each piece exists before you move on.

By the end you'll have built a real program that:

- Chats with an AI (Gemini, Groq, or Ollama) and streams the reply live
- Reminds you to take breaks and shows motivational quotes as desktop notifications
- Remembers you across sessions using a 3-tier memory system
- Learns facts about you in the background while you chat

## How to use this tutorial

Each lesson is a standalone markdown file. **Do them in order** — later lessons
depend on code you wrote in earlier ones.

Every lesson follows the same shape:

1. **Goal** — what you'll build and what you'll learn
2. **Concepts** — the ideas you need before writing code
3. **Build it** — write the file step by step, with an explanation between each chunk
4. **Checkpoint** — a small test you can run *right now* to prove it works
5. **Recap & Next**

> **Where to build.** This folder (`SOMETHING/`) already contains a finished copy of
> the project — treat it as the **answer key**. Build *your* version in a **separate
> folder** so you're writing from scratch, not editing the finished code. For example:
>
> ```bash
> mkdir ~/my-assistant && cd ~/my-assistant
> ```
>
> Whenever you're stuck, peek at the matching file in `SOMETHING/something/`.

## The build order (and why)

We build from the **leaves of the dependency tree up to the trunk** — each module only
depends on modules you've already written, so you can test as you go.

| # | Lesson | Module | What you learn |
|---|--------|--------|----------------|
| 00 | [Setup](00-setup.md) | — | Virtualenv, dependencies, project layout |
| 01 | [Config](01-config.md) | `config.py` | YAML, deep-merging dicts, safe defaults |
| 02 | [Colors](02-colors.md) | `colors.py` | ANSI escape codes, terminal styling |
| 03 | [The LLM client](03-llm.md) | `llm.py` | HTTP APIs, streaming, the dispatch-table pattern |
| 04 | [Notifications](04-notifier.md) | `notifier.py` | Subprocess calls, dependency injection |
| 05 | [The break timer](05-timer.md) | `timer.py` | Threads, daemon threads, anti-drift scheduling |
| 06 | [Quotes](06-quotes.md) | `quotes.py` | Reusing the thread pattern, static + LLM sources |
| 07 | [System prompts](07-prompts.md) | `prompts.py` | Dynamic prompt building, templates |
| 08 | [The memory system](08-memory.md) | `memory.py` | 3-tier memory, JSON persistence, compression |
| 09 | [The coach](09-coach.md) | `coach.py` | Separation of concerns |
| 10 | [The chat loop](10-cli.md) | `cli.py` | The REPL, wiring everything together |
| 11 | [The entry point](11-main.md) | `main.py` | Bootstrapping, orchestration |
| 12 | [Run & extend](12-running-and-extending.md) | — | Running it, debugging, adding a provider |

## Prerequisites

- **Python 3.10+** (we use `list[dict]` type hints and `int | None` style syntax)
- Comfort with basic Python: functions, dicts, lists, classes
- A terminal on Linux, macOS, or WSL
- One of: a free [Gemini API key](https://aistudio.google.com/apikey), a free
  [Groq API key](https://console.groq.com/keys), or [Ollama](https://ollama.ai) installed

You do **not** need prior experience with threads, HTTP, or LLM APIs — those are what
this tutorial teaches.

Start with **[Lesson 00 — Setup](00-setup.md)**.
