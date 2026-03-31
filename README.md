# 🤖 MindTap Study Assistant

A **local AI browser agent** that helps you navigate Cengage MindTap courses using [Ollama](https://ollama.com) (local LLM) + [Playwright](https://playwright.dev/python/) (browser automation).

> ⚠️ **Important:** This tool is a **navigation assistant only**. It does NOT answer quiz questions or submit assignments. You stay in full control of all graded work.

---

## ✨ Features

- 🧭 Navigates to modules and learning sections automatically
- 📖 Reads and summarizes page content
- 🛑 Auto-pauses on login, quiz, and submission screens
- 🔒 Never submits answers or enters credentials
- 👁️ Runs in a **visible browser** so you see everything
- 🖥️ 100% local — no API keys needed (uses Ollama)

---

## 🧰 Requirements

- Python 3.9+
- [Ollama](https://ollama.com) installed and running locally
- A compatible Ollama model (e.g. `llama3.2`)

---

## 🚀 Setup

### 1. Clone the repo

```bash
git clone https://github.com/ammaryaser99/mindtap-study-agent.git
cd mindtap-study-agent
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv venv
source venv/bin/activate        # Mac/Linux
venv\Scripts\activate           # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
playwright install chromium
```

### 4. Pull your Ollama model

```bash
ollama pull llama3.2
```

### 5. Run the agent

```bash
python study_agent.py
```

---

## ⚙️ Configuration

At the top of `study_agent.py`, adjust these settings:

```python
OLLAMA_URL = "http://localhost:11434/api/chat"   # Ollama API endpoint
MODEL = "llama3.2"                               # Ollama model to use
MAX_STEPS = 30                                   # Max actions per run
```

You can also edit the `goal` string at the bottom of the file to describe exactly what course and module to open.

---

## 🔄 How It Works

```
User gives a goal
       ↓
Agent reads page state (URL, text, buttons)
       ↓
Ollama decides next action (JSON)
       ↓
Playwright executes action
       ↓
Sensitive screen? → PAUSE → User takes over
       ↓
Repeat until done
```

---

## 🛡️ Safety Rules

The agent is hardcoded to:

| Trigger | Behavior |
|---|---|
| Login / Password screen | ⛔ Stop and ask you to log in |
| 2FA / MFA screen | ⛔ Stop and wait for you |
| Quiz / Test / Assessment | ⛔ Stop — you answer manually |
| Submit button | ⛔ Ask for your confirmation |
| Score / Grade screen | ⛔ Read only, no interaction |

---

## 📁 Project Structure

```
mindtap-study-agent/
├── study_agent.py       # Main agent script
├── requirements.txt     # Python dependencies
├── .gitignore           # Git ignored files
└── README.md            # This file
```

---

## 🧠 Tech Stack

| Tool | Role |
|---|---|
| [Ollama](https://ollama.com) | Local LLM for decision-making |
| [Playwright](https://playwright.dev/python/) | Browser automation |
| [Pydantic](https://docs.pydantic.dev/) | Action schema validation |
| Python 3.9+ | Language |

---

## 🤝 Contributing

Pull requests are welcome! If you want to add:
- Vision support (screenshots to LLM)
- More action types
- MindTap-specific navigation helpers
- Better JSON parsing

Feel free to open an issue or PR.

---

## 📄 License

MIT License — free to use, modify, and share.

---

## 👤 Author

**Ammar Yaser Mahmoud** — Data Scientist & AI Engineer  
[GitHub](https://github.com/ammaryaser99)
