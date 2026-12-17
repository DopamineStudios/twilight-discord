# Twilight Discord

Twilight Discord is the free, open-source Discord AI chatbot for accessing Twilight AI inside Discord, built to feel fast, capable, and approachable, powered by [**Twilight API**](https://github.com/DopamineStudios/twilight-api) (our AI API service) and compatible with any other OpenAI-compatible provider, built on the [Dopamine Framework](https://framework.dopaminestudios.in/).

A **Dopamine Studios** Project.

---

## Invite Twilight

Add Twilight to your server or start a DM from the [official website](https://twilight.dopaminestudios.in/).

Questions, suggestions, or issues? Join the support server [here](https://discord.gg/xT4RVAADeU).

---

## Quick Setup

Follow these steps to set up and run Twilight Discord locally:

1. **Clone the repository:**
   ```bash
   git clone https://github.com/DopamineStudios/twilight-discord.git
   cd twilight-discord
   ```

2. **Configure environment variables:**
   Copy [`.env.example`](.env.example:1) to `.env` and configure your credentials:
   ```bash
   cp .env.example .env
   ```
   Open `.env` and set your `DISCORD_TOKEN` (and adjust any optional AI or model settings if needed).

3. **Install dependencies (using [`uv`](pyproject.toml:19)):**
   ```bash
   uv sync
   ```

4. **Run the bot:**
   ```bash
   uv run python3 main.py
   ```
   
<small> NOTE: The project and its instructions have been built and tested for Linux. If using a Microslop Winshit operating system, please don't bother us with any issues you may face; they will be ignored and deleted.

---

## How to talk to Twilight

| Where | How |
|:------|:-----------------------------------------------------------|
| **DMs** | Send a message directly, no mention needed. |
| **Servers** | `@Twilight` in a message, or reply to one of its messages. |

It reads reply context, so quoting a message gives her useful background. Attach images or files when you want it to look at something. It supports common image and document types.

---

## Features

### AI Chat

* **OpenAI-Compatible Backends:** Fully modularised architecture supporting OpenAI-compatible APIs, optimized for local LLM setups.

* **Streaming replies:** Answers update live as they are generated using advanced Discord UI components, so you are not left staring at a blank message.

* **Status/Thinking indicators:** Status messages reflect what it is working on during response generation.

* **Attachments:** Send images or files in the same message as your prompt; Twilight analyses them in context.

* **Privacy-focused memory:** It remembers the current conversation while you keep chatting. History is only stored temporarily and resets after an hour of inactivity.

* **Reply-aware context:** Replying to its messages (or quoting others) gives it the quoted text automatically.

### Commands

* `/clear dm` — Clear conversation history in a DM.

* `/clear server` — Clear conversation history for the server (admin only).

* `/ping` — Latency, uptime, and bot diagnostics.

---

## Why Twilight?

| Feature | **Twilight** | **Typical Corporate AI Bots** |
|:--------|:-------------:|:-----------------------------:|
| **Completely free to use** | ✅ | ❌ |
| **No paywalls or credits** | ✅ | ❌ |
| **Open source** | ✅ | ❌ |
| **Works in DMs and servers** | ✅ | ✅ |
| **File & image understanding** | ✅ | ❌ / paid |
| **Streaming responses** | ✅ | ❌ |
| **Session memory (privacy-friendly)** | ✅ | ❌ |
| **24/7 hosted uptime** | ✅ | ✅ |
| **Zero data-selling policy** | ✅ | ❌ |
| **User-first philosophy** | ✅ | ❌ |
| **Actually fun to talk to** | ✅ | ❌ |

---

## History

Twilight is Dopamine Studios second try at a Discord AI chatbot. The first one was with Dopamine, but local LLMs weren't good enough back then. Twilight was created as the cloud AI chatbot, but now that local AI is good enough, it has been migrated to a local model through Twilight API.

## License

This project is open source under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. If you modify Twilight and run it as a network service, you must share your modified source under the same license.
