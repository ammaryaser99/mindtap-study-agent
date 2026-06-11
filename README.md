# Local AI Browsing Agent

A lightweight local AI agent that controls a real Chromium browser through Playwright and uses an Ollama-hosted language model to decide the next browser action.

The goal is to keep browser automation private, inspectable, and under user control. The agent can navigate, read page content, summarize information, and pause when it reaches sensitive screens.

## Features

- Controls Chromium with Playwright.
- Uses local LLMs through Ollama.
- Reads visible page content and summarizes progress in the terminal.
- Pauses on login, MFA, CAPTCHA, quiz, assessment, or submit screens.
- Requires no cloud API key.

## Tech Stack

| Tool | Role |
|---|---|
| Python | Agent runtime |
| Playwright | Browser automation |
| Ollama | Local LLM inference |
| Pydantic | Action schema validation |

## Quick Start

```bash
git clone https://github.com/ammaryaser99/local-ai-browsing-agent.git
cd local-ai-browsing-agent
pip install -r requirements.txt
playwright install chromium
ollama pull llama3.2
python agent.py
```

At startup, type the browsing goal and then enter `END` to let the agent begin.

## Example Goals

```text
Go to https://news.ycombinator.com and summarize the top 5 headlines
END
```

```text
Open https://wikipedia.org, search for Artificial Intelligence, and summarize the first paragraph
END
```

## Safety Behavior

The agent is designed to pause instead of acting on sensitive pages.

| Page condition | Behavior |
|---|---|
| Login or password prompt | Pauses for manual control |
| MFA or CAPTCHA | Pauses for manual control |
| Quiz, test, or graded assessment | Pauses before answering |
| Submit form or payment action | Pauses before submission |

## Configuration

The main settings are defined near the top of `agent.py`:

```python
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.2"
MAX_STEPS = 40
ACTION_DELAY = 1.2
```

## Project Structure

```text
local-ai-browsing-agent/
|-- agent.py
|-- requirements.txt
|-- .gitignore
`-- README.md
```

## Roadmap

- Add screenshot-aware page understanding.
- Improve element selection and action recovery.
- Add task history and memory.
- Provide a small web UI for non-terminal use.

## Author

Ammar Yaser Mahmoud

GitHub: https://github.com/ammaryaser99
LinkedIn: https://linkedin.com/in/ammaryaser99

## License

MIT
