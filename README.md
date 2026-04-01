# 🌐 Local AI Browsing Agent

A lightweight, **fully local** AI agent that controls a real browser using your own LLM — no cloud, no API keys, no subscriptions.

Built with **[Ollama](https://ollama.com)** (local LLM) + **[Playwright](https://playwright.dev/python/)** (browser automation) + **Python**.

> ⚠️ **Safety first:** The agent navigates and reads pages only. It never submits forms, enters passwords, or answers graded questions. You stay in control of anything sensitive.

---

## ✨ What it does

- 🌐 Opens a real Chromium browser and navigates to any URL
- 🤖 Uses a local LLM (via Ollama) to decide the next action
- 📖 Reads page content and summarizes it in your terminal
- 🛑 **Auto-pauses** on login, 2FA, quiz, CAPTCHA, and submit screens
- ⌨️ Asks you for your goal at startup — no code editing needed
- 🖥️ 100% local — your data never leaves your machine

---

## 🧠 How it works

```
You type a goal in the terminal
         ↓
Agent reads the current page (URL + text + buttons)
         ↓
Ollama (local LLM) decides the next action as JSON
         ↓
Playwright executes it in the real browser
         ↓
Sensitive screen? → PAUSE → You take over
         ↓
Repeat until goal is complete or max steps reached
```

---

## 🧰 Tech Stack

| Tool | Role |
|---|---|
| [Ollama](https://ollama.com) | Runs the LLM locally (llama3.2, mistral, gemma, etc.) |
| [Playwright](https://playwright.dev/python/) | Controls the real Chromium browser |
| [Pydantic](https://docs.pydantic.dev/) | Validates the agent’s action schema |
| Python 3.9+ | Glues everything together |

---

## 🚀 Quick Start

### 1. Clone the repo
```bash
git clone https://github.com/ammaryaser99/mindtap-study-agent.git
cd mindtap-study-agent
```

### 2. Install Python dependencies
```bash
pip install -r requirements.txt
playwright install chromium
```

### 3. Pull a model with Ollama
```bash
ollama pull llama3.2
# or: ollama pull mistral
# or: ollama pull gemma3
```

### 4. Run the agent
```bash
python agent.py
```

The agent will show a banner and ask you what to do — type your goal, then type `END` to start.

---

## ⚙️ Configuration

Edit these lines at the top of `agent.py`:

```python
OLLAMA_URL   = "http://localhost:11434/api/chat"  # Ollama endpoint
MODEL        = "llama3.2"                          # Model to use
MAX_STEPS    = 40                                  # Max actions per run
ACTION_DELAY = 1.2                                 # Seconds between actions
```

---

## 🗣️ Example goals you can type

```
Go to https://news.ycombinator.com and read the top 5 headlines
END
```

```
Open https://wikipedia.org, search for "Artificial Intelligence",
and summarize the first paragraph
END
```

```
Go to https://ng.cengage.com
Navigate to Module 5 in my MindTap course
Scroll to the Learn It section and read the instructions
STOP before any quiz or submit screen
END
```

---

## 🛡️ Safety Rules (hardcoded)

| Trigger detected on page | Agent behavior |
|---|---|
| Login / Password screen | ⛔ Pauses — you log in manually |
| 2FA / MFA / CAPTCHA | ⛔ Pauses — you handle it |
| Quiz / Test / Assessment | ⛔ Pauses — you answer |
| Submit button / form | ⛔ Pauses — you confirm |

---

## 📁 Project Structure

```
mindtap-study-agent/
├── agent.py           ← main agent (renamed & improved)
├── study_agent.py     ← legacy version (kept for reference)
├── requirements.txt
├── .gitignore
└── README.md
```

---

## 🤝 Contributing

Pull requests are welcome! Ideas for improvement:
- Screenshot / vision support
- Better element detection
- Task history and memory
- Web UI instead of terminal
- Support for more Ollama models

---

## 📄 License

MIT — free to use, modify, and share.

---

## 👤 Author

**Ammar Yaser Mahmoud** — AI Engineer & Data Scientist
[GitHub](https://github.com/ammaryaser99) · [LinkedIn](https://linkedin.com/in/ammaryaser99)
