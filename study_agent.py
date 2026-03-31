#!/usr/bin/env python3
"""
Safe MindTap Study Assistant
- Navigates Cengage MindTap courses
- Reads instructions and summaries
- PAUSES for login, quizzes, and submissions
- You control all answers and grading
"""

import json
import re
import sys
import time
import requests
from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# ── Config ─────────────────────────────────────────────────────────────────
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL      = "llama3.2"   # swap to: llama3, mistral, gemma, etc.
MAX_STEPS  = 40
# ───────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """
You are a SAFE study-navigation assistant for Cengage MindTap.
Your ONLY jobs: navigate pages, read instructions, summarize visible content.

HARD RULES — never break these:
1. Do NOT submit quizzes, tests, or assignments.
2. Do NOT type or autofill passwords, usernames, or MFA codes.
3. Do NOT answer graded questions.
4. If the page contains login, password, 2FA, quiz, test, or submit screens
   → return {"action":"stop","reason":"USER_TAKEOVER"}

Available actions:
  goto   {"action":"goto",   "url":"https://...",                        "reason":"..."}
  click  {"action":"click",  "selector":"<button text or CSS selector>", "reason":"..."}
  type   {"action":"type",   "selector":"<CSS>",  "value":"...",         "reason":"..."}
  scroll {"action":"scroll", "value":"600",                               "reason":"..."}
  wait   {"action":"wait",   "value":"2",                                 "reason":"..."}
  read   {"action":"read",                                                "reason":"..."}
  stop   {"action":"stop",                                                "reason":"..."}

Return ONLY one JSON object on ONE line. No markdown, no explanation.
Example: {"action":"goto","url":"https://ng.cengage.com","reason":"Start navigation"}
"""

# Keywords that trigger an immediate user takeover
TAKEOVER_TRIGGERS = [
    "type your password", "enter password", "forgot password",
    "sign in", "log in", "create account",
    "2-step verification", "2fa", "mfa", "authenticator",
    "verification code", "one-time code",
    "submit assignment", "submit quiz", "submit exam",
    "start quiz", "begin quiz", "begin assessment", "begin exam",
]


# ── Action schema ───────────────────────────────────────────────────────────
class AgentAction(BaseModel):
    action:   str           = Field(...)
    selector: Optional[str] = Field(None)
    value:    Optional[str] = Field(None)
    url:      Optional[str] = Field(None)
    reason:   str           = Field(default="no reason given")


# ── Terminal prompt helper ─────────────────────────────────────────────────────
def ask_for_goal() -> str:
    """
    Show a welcome banner and collect the user's goal from the terminal.
    Supports multi-line input: type END on a blank line to finish.
    """
    print()
    print("╔" + "═" * 58 + "╗")
    print("║  🤖  MindTap Study Assistant  —  powered by Ollama          ║")
    print("║  Model : " + MODEL.ljust(48) + "║")
    print("║  Max steps : " + str(MAX_STEPS).ljust(44) + "║")
    print("╚" + "═" * 58 + "╝")
    print()
    print("  Tell the agent what to do.")
    print("  • You can type a single sentence  OR  paste multiple lines.")
    print("  • When done, type  END  on a new line and press Enter.")
    print("  • Type  EXIT  to quit.")
    print()

    lines = []
    print("  Your goal (type END when finished):")
    while True:
        try:
            line = input("  > ")
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            sys.exit(0)

        if line.strip().upper() == "EXIT":
            print("Goodbye!")
            sys.exit(0)

        if line.strip().upper() == "END":
            break

        lines.append(line)

    goal = "\n".join(lines).strip()

    if not goal:
        print("  No goal entered. Please try again.\n")
        return ask_for_goal()   # ask again recursively

    print()
    print(f"  ✔  Goal saved. Starting agent...")
    print()
    return goal


# ── Agent class ────────────────────────────────────────────────────────────
class StudyAgent:
    def __init__(self):
        self.page:       any        = None
        self.browser:    any        = None
        self.playwright: any        = None
        self.messages:   List[Dict] = []
        self.step_count: int        = 0

    # ─────────────────────────────────────────────────────────────
    def start_browser(self):
        self.playwright = sync_playwright().start()
        self.browser    = self.playwright.chromium.launch(
            headless=False,
            slow_mo=400,
            args=["--start-maximized"]
        )
        context      = self.browser.new_context(no_viewport=True)
        self.page    = context.new_page()
        self.page.set_default_timeout(15_000)
        self.page.on("dialog", lambda d: (print(f"[DIALOG] {d.message}"), d.dismiss()))
        print("[browser] Chromium launched.")

    # ─────────────────────────────────────────────────────────────
    def get_page_state(self) -> str:
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=10_000)
        except Exception:
            pass

        try:
            url   = self.page.url
            title = self.page.title()

            if url in ("about:blank", ""):
                return "URL: about:blank\nPage not loaded yet."

            body_text = self.page.locator("body").inner_text(timeout=8_000)[:2500]

            elements = self.page.locator(
                "button, a, input:not([readonly]), textarea, [role=button], [role=link]"
            ).all()

            el_lines = []
            for i, el in enumerate(elements[:15]):
                try:
                    text = (el.inner_text() or el.get_attribute("value") or "").strip()[:60]
                    tag  = el.evaluate("e => e.tagName").lower()
                    el_lines.append(f"  {i}. <{tag}> '{text}'")
                except Exception:
                    pass

            is_sensitive = any(kw in body_text.lower() for kw in TAKEOVER_TRIGGERS)

            return (
                f"URL: {url}\n"
                f"Title: {title}\n"
                f"Sensitive page: {is_sensitive}\n"
                f"Body text (first 2500 chars):\n{body_text}\n\n"
                f"Interactive elements:\n" + "\n".join(el_lines)
            )
        except Exception as e:
            return f"Error reading page: {e}"

    # ─────────────────────────────────────────────────────────────
    def ask_ollama(self, state: str, user_goal: str) -> AgentAction:
        self.messages = self.messages[-8:]
        self.messages.append({
            "role": "user",
            "content": (
                f"Goal:\n{user_goal}\n\n"
                f"Current page state:\n{state}\n\n"
                "What is the next single action? Reply with JSON only."
            )
        })

        try:
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model": MODEL,
                    "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + self.messages,
                    "stream": False,
                    "options": {"temperature": 0.05}
                },
                timeout=90
            )
            resp.raise_for_status()
            content = resp.json()["message"]["content"].strip()
        except Exception as e:
            print(f"[Ollama error] {e}")
            return AgentAction(action="stop", reason=f"Ollama connection error: {e}")

        self.messages.append({"role": "assistant", "content": content})
        print(f"   → Ollama raw: {content[:250]}")

        clean = re.sub(r"```(?:json)?", "", content).replace("```", "").strip()
        match = re.search(r"\{[^{}]+\}", clean, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
                data.setdefault("reason", "no reason given")
                return AgentAction(**data)
            except Exception as e:
                print(f"   → JSON parse error: {e}")

        return AgentAction(action="stop", reason="Could not parse Ollama response as JSON")

    # ─────────────────────────────────────────────────────────────
    def execute_action(self, action: AgentAction) -> str:
        try:
            if action.action == "goto":
                if not action.url:
                    return "ERROR: no URL provided for goto"
                self.page.goto(action.url, wait_until="domcontentloaded", timeout=20_000)
                return f"Navigated → {action.url}"

            elif action.action == "click":
                sel = (action.selector or "").strip()
                if not sel:
                    return "ERROR: no selector for click"
                try:
                    loc = self.page.get_by_text(sel, exact=False).first
                    loc.wait_for(state="visible", timeout=4_000)
                    loc.click()
                    return f"Clicked (text) '{sel}'"
                except Exception:
                    pass
                try:
                    self.page.locator(sel).first.click(timeout=4_000)
                    return f"Clicked (CSS) '{sel}'"
                except Exception as e:
                    return f"Click failed: {e}"

            elif action.action == "type":
                if not action.selector:
                    return "ERROR: no selector for type"
                self.page.locator(action.selector).fill(action.value or "", timeout=6_000)
                return f"Typed into '{action.selector}'"

            elif action.action == "scroll":
                px = int(action.value or 500)
                self.page.evaluate(f"window.scrollBy(0, {px})")
                return f"Scrolled {px}px"

            elif action.action == "wait":
                secs = max(0.5, min(float(action.value or 2), 10))
                time.sleep(secs)
                return f"Waited {secs}s"

            elif action.action == "read":
                summary = self.get_page_state()
                print(f"   [read] {summary[:400]}")
                return "Page state printed above"

            elif action.action == "stop":
                return "Agent stopped"

            else:
                return f"Unknown action: '{action.action}'"

        except PlaywrightTimeout:
            return "TIMEOUT: element not found or page too slow"
        except Exception as e:
            return f"Action failed: {e}"

    # ─────────────────────────────────────────────────────────────
    def needs_takeover(self, state: str) -> bool:
        s = state.lower()
        return any(kw in s for kw in TAKEOVER_TRIGGERS)

    def pause_for_user(self, reason: str):
        print(f"\n{'='*60}")
        print(f"  🛑  USER TAKEOVER  —  {reason}")
        print(f"  👉  Handle it in the browser window, then press Enter here.")
        print(f"{'='*60}")
        input("  [Press Enter to continue] ")
        print()

    # ─────────────────────────────────────────────────────────────
    def run(self, goal: str):
        print(f"🎯 Goal:\n{goal}\n")
        self.start_browser()

        try:
            while self.step_count < MAX_STEPS:
                state = self.get_page_state()

                print(f"\n{'─'*60}")
                print(f"📍 Step {self.step_count + 1}/{MAX_STEPS}   URL: {self.page.url}")
                print(f"📄 Preview: {state[:250]}...")

                if self.needs_takeover(state):
                    self.pause_for_user("Sensitive screen detected on page")
                    self.step_count = 0
                    continue

                action = self.ask_ollama(state, goal)
                print(f"🤖 {action.action.upper()}  →  {action.reason}")

                if action.reason == "USER_TAKEOVER":
                    self.pause_for_user("Model flagged USER_TAKEOVER")
                    continue

                if action.action == "stop":
                    print("🏁 Agent finished.")
                    break

                result = self.execute_action(action)
                print(f"✅  {result}")

                self.step_count += 1
                time.sleep(1.2)

            else:
                print(f"\n⚠️  Reached MAX_STEPS ({MAX_STEPS}). Stopping.")

        except KeyboardInterrupt:
            print("\n⚠️  Interrupted (Ctrl+C).")
        finally:
            print("\n🔒 Shutting down browser...")
            try: self.browser.close()
            except Exception: pass
            try: self.playwright.stop()
            except Exception: pass
            print("Done.")


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    goal = ask_for_goal()          # ← ask user at runtime, not in code
    agent = StudyAgent()
    agent.run(goal)
