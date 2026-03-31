#!/usr/bin/env python3
"""
Safe MindTap Study Assistant
- Navigates Cengage MindTap courses
- Reads instructions and summaries
- PAUSES for login, quizzes, submissions
- You control all answers and grading
"""

import json
import re
import time
import requests
from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# ── Config ────────────────────────────────────────────────────────────────────
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL      = "llama3.2"   # change to any model you have: llama3, mistral, etc.
MAX_STEPS  = 30
# ─────────────────────────────────────────────────────────────────────────────


class AgentAction(BaseModel):
    action:   str            = Field(..., description="goto | click | scroll | type | wait | read | stop")
    selector: Optional[str]  = Field(None, description="Button text or CSS selector")
    value:    Optional[str]  = Field(None, description="Text to type, or px to scroll")
    url:      Optional[str]  = Field(None, description="Full URL for goto action")
    reason:   str            = Field(..., description="Why this action was chosen")


class StudyAgent:
    def __init__(self):
        self.page        = None
        self.browser     = None
        self.playwright  = None
        self.messages: List[Dict] = []
        self.step_count  = 0

    # ── Browser ───────────────────────────────────────────────────────────────
    def start_browser(self):
        self.playwright = sync_playwright().start()
        self.browser    = self.playwright.chromium.launch(headless=False, slow_mo=400)
        self.page       = self.browser.new_page()
        self.page.set_default_timeout(15_000)
        self.page.on("dialog", lambda d: (
            print(f"[DIALOG] {d.message}"), d.dismiss()
        ))

    # ── Page state ────────────────────────────────────────────────────────────
    def get_page_state(self) -> str:
        try:
            # Wait for network to settle before reading
            self.page.wait_for_load_state("domcontentloaded", timeout=10_000)
        except Exception:
            pass

        try:
            url   = self.page.url
            title = self.page.title()

            # Skip reading if page is blank
            if url in ("about:blank", ""):
                return "URL: about:blank\nPage not loaded yet."

            body_text = self.page.locator("body").inner_text(timeout=8_000)[:2500]

            # Fixed selector — removed invalid !=  attribute syntax
            elements = self.page.locator(
                "button, a, input:not([readonly]), textarea, [role=button], [role=link]"
            ).all()

            el_summary = []
            for i, el in enumerate(elements[:15]):
                try:
                    text = (el.inner_text() or el.get_attribute("value") or "").strip()[:60]
                    tag  = el.evaluate("e => e.tagName").lower()
                    el_summary.append(f"{i}. <{tag}> '{text}'")
                except Exception:
                    pass

            sensitive_kw = [
                'password', 'sign in', 'log in', '2fa', 'mfa',
                'verification code', 'submit assignment', 'submit quiz',
                'quiz', 'test', 'assessment'
            ]
            is_sensitive = any(kw in body_text.lower() for kw in sensitive_kw)

            state = (
                f"URL: {url}\n"
                f"Title: {title}\n"
                f"Sensitive: {is_sensitive}\n"
                f"Page text (first 2500 chars):\n{body_text}\n\n"
                f"Interactive elements (first 15):\n" + "\n".join(el_summary)
            )
            return state

        except Exception as e:
            return f"Error reading page: {e}"

    # ── Ollama ────────────────────────────────────────────────────────────────
    def ask_ollama(self, state: str, user_goal: str) -> AgentAction:
        system_prompt = """
You are a SAFE study-navigation assistant for Cengage MindTap.
Your ONLY jobs: navigate pages, read instructions, summarize visible content.

HARD RULES — never break these:
1. Do NOT submit quizzes, tests, or assignments.
2. Do NOT type or autofill passwords, usernames, or MFA codes.
3. Do NOT answer graded questions.
4. If the page contains login, password, 2FA, quiz, test, or submit screens
   → return {"action":"stop","reason":"USER_TAKEOVER"}

Available actions:
  goto   {"action":"goto",  "url":"https://...",                         "reason":"..."}
  click  {"action":"click", "selector":"<button text or CSS selector>",  "reason":"..."}
  type   {"action":"type",  "selector":"<CSS selector>", "value":"...",  "reason":"..."}
  scroll {"action":"scroll","value":"600",                                "reason":"..."}
  wait   {"action":"wait",  "value":"2",                                  "reason":"..."}
  read   {"action":"read",                                                 "reason":"..."}
  stop   {"action":"stop",                                                 "reason":"..."}

Return ONLY a single JSON object on ONE line. No markdown, no explanation.
Example: {"action":"goto","url":"https://ng.cengage.com","reason":"Start navigation"}
"""

        # Keep only last 8 messages to avoid token overflow
        self.messages = self.messages[-8:]
        self.messages.append({
            "role": "user",
            "content": f"Goal:\n{user_goal}\n\nCurrent page state:\n{state}\n\nChoose the next single action:"
        })

        try:
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model":   MODEL,
                    "messages": [{"role": "system", "content": system_prompt}] + self.messages,
                    "stream":  False,
                    "options": {"temperature": 0.05}
                },
                timeout=90
            )
            resp.raise_for_status()
            content = resp.json()["message"]["content"].strip()
        except Exception as e:
            print(f"[Ollama error] {e}")
            return AgentAction(action="stop", reason=f"Ollama error: {e}")

        self.messages.append({"role": "assistant", "content": content})
        print(f"   [raw Ollama] {content[:200]}")

        # Try to parse JSON — look for first {...} block
        match = re.search(r'\{[^{}]+\}', content, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
                # Ensure "reason" key exists
                data.setdefault("reason", "no reason given")
                return AgentAction(**data)
            except Exception as e:
                print(f"   [parse error] {e} → raw: {match.group()}")

        return AgentAction(action="stop", reason="Could not parse Ollama response")

    # ── Execute ───────────────────────────────────────────────────────────────
    def execute_action(self, action: AgentAction) -> str:
        try:
            if action.action == "goto":
                if not action.url:
                    return "No URL provided"
                self.page.goto(action.url, wait_until="domcontentloaded", timeout=20_000)
                return f"Navigated to {action.url}"

            elif action.action == "click":
                sel = action.selector or ""
                # First try matching by visible text
                try:
                    loc = self.page.get_by_text(sel, exact=False).first
                    loc.wait_for(state="visible", timeout=4_000)
                    loc.click()
                    return f"Clicked text '{sel}'"
                except Exception:
                    pass
                # Fallback: CSS selector
                self.page.locator(sel).first.click(timeout=4_000)
                return f"Clicked selector '{sel}'"

            elif action.action == "type":
                self.page.locator(action.selector).fill(action.value or "", timeout=4_000)
                return f"Typed into '{action.selector}'"

            elif action.action == "scroll":
                px = int(action.value or 500)
                self.page.evaluate(f"window.scrollBy(0, {px})")
                return f"Scrolled {px}px"

            elif action.action == "wait":
                secs = float(action.value or 2)
                time.sleep(secs)
                return f"Waited {secs}s"

            elif action.action == "read":
                return self.get_page_state()

            elif action.action == "stop":
                return "Stopped"

            else:
                return f"Unknown action: {action.action}"

        except PlaywrightTimeout:
            return "Timeout: element not found or page too slow"
        except Exception as e:
            return f"Action failed: {e}"

    # ── Takeover check ────────────────────────────────────────────────────────
    def check_for_takeover(self, state: str) -> bool:
        s = state.lower()
        hard_stops = [
            'type your password', 'enter password', 'sign in', 'log in',
            '2-step', '2fa', 'mfa', 'verification code',
            'submit assignment', 'submit quiz', 'submit exam',
            'start quiz', 'begin assessment'
        ]
        return any(kw in s for kw in hard_stops)

    # ── Main loop ─────────────────────────────────────────────────────────────
    def run(self, goal: str):
        print(f"\n🎯 Goal: {goal}")
        print("🚀 Starting browser...\n")
        self.start_browser()

        try:
            while self.step_count < MAX_STEPS:
                state = self.get_page_state()

                print(f"{'─'*60}")
                print(f"📍 Step {self.step_count + 1} | URL: {self.page.url}")
                print(f"📄 {state[:300]}...")

                # Hard takeover check
                if self.check_for_takeover(state):
                    print("\n🛑 TAKEOVER REQUIRED — sensitive screen detected!")
                    print("👉 Please handle login / answer manually in the browser.")
                    print("   Press Enter here when you're done to continue...")
                    input()
                    self.step_count = 0   # reset step counter after manual takeover
                    continue

                action = self.ask_ollama(state, goal)
                print(f"🤖 Action: {action.action}  |  Reason: {action.reason}")

                if action.reason == "USER_TAKEOVER" or action.action == "stop":
                    # Check if model flagged a takeover
                    if action.reason == "USER_TAKEOVER":
                        print("\n🛑 Model flagged USER_TAKEOVER.")
                        print("👉 Please take over in the browser, then press Enter...")
                        input()
                        continue
                    print("🏁 Agent finished.")
                    break

                result = self.execute_action(action)
                print(f"✅ {result}")

                self.step_count += 1
                time.sleep(1.2)  # polite delay between actions

        except KeyboardInterrupt:
            print("\n⚠️  Interrupted by user.")
        finally:
            if self.browser:
                print("\n🔒 Closing browser...")
                self.browser.close()
            if self.playwright:
                self.playwright.stop()


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    agent = StudyAgent()

    goal = """
    1. Go to https://ng.cengage.com
    2. If a login screen appears, stop immediately for USER_TAKEOVER
    3. Navigate to Module 5 in MindTap
    4. Scroll to the Learn It section
    5. Open SAM Training Module
    6. Read the instructions for each task
    7. STOP before any quiz, answer, or submit screen
    """

    agent.run(goal)
