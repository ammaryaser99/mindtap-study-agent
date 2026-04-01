#!/usr/bin/env python3
"""
Local AI Browsing Agent
Powered by Ollama + Playwright

A lightweight, fully local AI agent that controls a real browser.
It reads page content, decides actions using a local LLM, and pauses
for the user whenever a sensitive screen is detected.
"""

import json
import logging
import re
import sys
import time
import requests
from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

# ── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger("agent")

# ── Config ─────────────────────────────────────────────────────────────────
OLLAMA_URL  = "http://localhost:11434/api/chat"
MODEL       = "llama3.2"   # change to any model: llama3, mistral, gemma3, etc.
MAX_STEPS   = 40
ACTION_DELAY = 1.2          # seconds between actions (be polite to sites)
# ───────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are a local AI browsing agent powered by Ollama.
You control a real web browser. Your job is to navigate pages and read content.

HARD RULES — never break these:
1. Never submit forms, quizzes, tests, or assignments.
2. Never type passwords, usernames, MFA codes, or credentials.
3. Never answer graded questions on behalf of the user.
4. If you see login, password, 2FA, quiz, test, or submit screens:
   return {"action":"stop","reason":"USER_TAKEOVER"}

Available actions (return ONE per turn, as a single JSON line):
  {"action":"goto",   "url":"https://...",               "reason":"..."}
  {"action":"click",  "selector":"<text or CSS>",        "reason":"..."}
  {"action":"type",   "selector":"<CSS>", "value":"...", "reason":"..."}
  {"action":"scroll", "value":"600",                     "reason":"..."}
  {"action":"wait",   "value":"2",                       "reason":"..."}
  {"action":"read",                                      "reason":"..."}
  {"action":"stop",                                      "reason":"..."}

Return ONLY valid JSON on ONE line. No markdown. No extra text.
Example: {"action":"goto","url":"https://example.com","reason":"Navigate to target"}
"""

# Phrases that trigger immediate user takeover
TAKEOVER_TRIGGERS: List[str] = [
    "type your password", "enter password", "forgot password",
    "sign in", "log in", "create account",
    "2-step verification", "2fa", "mfa", "authenticator app",
    "verification code", "one-time code", "security code",
    "submit assignment", "submit quiz", "submit exam",
    "begin quiz", "start quiz", "begin assessment", "begin exam",
    "captcha", "i'm not a robot",
]


# ── Data model ───────────────────────────────────────────────────────────────
class AgentAction(BaseModel):
    action:   str           = Field(...)
    selector: Optional[str] = Field(None)
    value:    Optional[str] = Field(None)
    url:      Optional[str] = Field(None)
    reason:   str           = Field(default="no reason given")


# ── Terminal UI ───────────────────────────────────────────────────────────────
def print_banner():
    w = 60
    print()
    print("╔" + "═" * w + "╗")
    print("║" + " 🌐  Local AI Browsing Agent — powered by Ollama".center(w) + "║")
    print("║" + f"  Model  : {MODEL}".ljust(w) + "║")
    print("║" + f"  Steps  : up to {MAX_STEPS}".ljust(w) + "║")
    print("║" + f"  Delay  : {ACTION_DELAY}s between actions".ljust(w) + "║")
    print("╚" + "═" * w + "╝")
    print()


def ask_for_goal() -> str:
    """Collect a multi-line goal from the terminal at startup."""
    print_banner()
    print("  What should the agent do?")
    print("  • Type your goal (one or multiple lines).")
    print("  • Type  END   on a new line when finished.")
    print("  • Type  EXIT  to quit.")
    print()

    lines: List[str] = []
    print("  ▶  Your goal:")
    while True:
        try:
            line = input("    > ")
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            sys.exit(0)

        cmd = line.strip().upper()
        if cmd == "EXIT":
            print("Goodbye!")
            sys.exit(0)
        if cmd == "END":
            break
        lines.append(line)

    goal = "\n".join(lines).strip()
    if not goal:
        print("  ⚠️  No goal entered — please try again.\n")
        return ask_for_goal()

    print()
    print("  ✔  Goal saved. Launching browser...")
    print()
    return goal


def pause_for_user(reason: str):
    """Show a takeover banner and wait for user to press Enter."""
    print()
    print("  " + "═" * 56)
    print(f"  🛑  PAUSE — {reason}")
    print("  👉  Take over in the browser, then press Enter to resume.")
    print("  " + "═" * 56)
    input("  [Press Enter when ready] ")
    print()


# ── Core agent ───────────────────────────────────────────────────────────────
class BrowsingAgent:
    def __init__(self):
        self.page        = None
        self.browser     = None
        self.playwright  = None
        self.messages:   List[Dict] = []
        self.step_count: int        = 0

    # ─ Browser lifecycle ──────────────────────────────────────────
    def launch(self):
        self.playwright = sync_playwright().start()
        self.browser    = self.playwright.chromium.launch(
            headless=False,
            slow_mo=350,
            args=["--start-maximized"]
        )
        ctx          = self.browser.new_context(no_viewport=True)
        self.page    = ctx.new_page()
        self.page.set_default_timeout(15_000)
        self.page.on("dialog", lambda d: (log.warning(f"Dialog: {d.message}"), d.dismiss()))
        log.info("Browser launched (Chromium)")

    def close(self):
        log.info("Closing browser...")
        for obj in (self.browser, self.playwright):
            try: obj.close() if hasattr(obj, "close") else obj.stop()
            except Exception: pass

    # ─ Page state ─────────────────────────────────────────────────
    def get_state(self) -> str:
        """Return a structured snapshot of the current page."""
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=10_000)
        except Exception:
            pass

        try:
            url   = self.page.url
            title = self.page.title()

            if url in ("about:blank", ""):
                return "URL: about:blank\nPage not loaded yet."

            body = self.page.locator("body").inner_text(timeout=8_000)[:3000]

            # Collect interactive elements — valid CSS only
            els = self.page.locator(
                "button, a, input:not([readonly]), textarea, [role=button], [role=link]"
            ).all()

            el_lines = []
            for i, el in enumerate(els[:20]):
                try:
                    txt = (el.inner_text() or el.get_attribute("value") or "").strip()[:70]
                    tag = el.evaluate("e => e.tagName").lower()
                    el_lines.append(f"  [{i}] <{tag}> '{txt}'")
                except Exception:
                    pass

            sensitive = any(kw in body.lower() for kw in TAKEOVER_TRIGGERS)

            parts = [
                f"URL     : {url}",
                f"Title   : {title}",
                f"Sensitive: {sensitive}",
                f"\n--- Page text (first 3000 chars) ---\n{body}",
                f"\n--- Interactive elements (first 20) ---",
                *el_lines,
            ]
            return "\n".join(parts)

        except Exception as e:
            return f"Error reading page: {e}"

    # ─ Ollama ───────────────────────────────────────────────────────
    def decide(self, state: str, goal: str) -> AgentAction:
        """Ask the local LLM for the next browser action."""
        self.messages = self.messages[-10:]   # keep last 10 turns
        self.messages.append({
            "role": "user",
            "content": (
                f"Goal:\n{goal}\n\n"
                f"Current page state:\n{state}\n\n"
                "Choose the next single browser action. JSON only."
            )
        })

        try:
            resp = requests.post(
                OLLAMA_URL,
                json={
                    "model":   MODEL,
                    "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + self.messages,
                    "stream":  False,
                    "options": {"temperature": 0.05, "num_predict": 200}
                },
                timeout=120
            )
            resp.raise_for_status()
            raw = resp.json()["message"]["content"].strip()
        except Exception as e:
            log.error(f"Ollama error: {e}")
            return AgentAction(action="stop", reason=f"Ollama error: {e}")

        self.messages.append({"role": "assistant", "content": raw})
        log.debug(f"Ollama raw: {raw[:300]}")
        print(f"   → LLM: {raw[:200]}")

        # Strip markdown fences, then extract first JSON block
        clean = re.sub(r"```(?:json)?\s*", "", raw).replace("```", "").strip()
        match = re.search(r"\{[^{}]+\}", clean, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
                data.setdefault("reason", "no reason given")
                return AgentAction(**data)
            except Exception as e:
                log.warning(f"JSON parse error: {e}  block={match.group()[:150]}")

        return AgentAction(action="stop", reason="Could not parse LLM response as JSON")

    # ─ Action executor ───────────────────────────────────────────────
    def execute(self, action: AgentAction) -> str:
        """Run a single browser action and return a result string."""
        try:
            # goto
            if action.action == "goto":
                if not action.url:
                    return "ERROR: goto needs a url"
                self.page.goto(action.url, wait_until="domcontentloaded", timeout=25_000)
                return f"Navigated → {action.url}"

            # click — try text match first, CSS second
            elif action.action == "click":
                sel = (action.selector or "").strip()
                if not sel:
                    return "ERROR: click needs a selector"
                for attempt in (
                    lambda: (
                        self.page.get_by_text(sel, exact=False).first
                            .tap() or f"Clicked (text) '{sel}'"
                    ),
                ):
                    pass  # see below for cleaner version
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

            # type
            elif action.action == "type":
                if not action.selector:
                    return "ERROR: type needs a selector"
                self.page.locator(action.selector).fill(action.value or "", timeout=6_000)
                return f"Typed into '{action.selector}'"

            # scroll
            elif action.action == "scroll":
                px = int(action.value or 500)
                self.page.evaluate(f"window.scrollBy(0, {px})")
                return f"Scrolled {px}px"

            # wait
            elif action.action == "wait":
                secs = max(0.5, min(float(action.value or 2), 15))
                time.sleep(secs)
                return f"Waited {secs}s"

            # read — re-read page state and log it
            elif action.action == "read":
                snapshot = self.get_state()
                log.info(f"[read snapshot]\n{snapshot[:500]}")
                return "Page state captured (see logs)"

            # stop
            elif action.action == "stop":
                return "Agent stopped by LLM"

            else:
                return f"Unknown action: '{action.action}'"

        except PlaywrightTimeout:
            return "TIMEOUT — element not found or page too slow"
        except Exception as e:
            return f"Action failed: {e}"

    # ─ Sensitive page check ─────────────────────────────────────────
    def is_sensitive(self, state: str) -> bool:
        s = state.lower()
        return any(kw in s for kw in TAKEOVER_TRIGGERS)

    # ─ Main loop ─────────────────────────────────────────────────────
    def run(self, goal: str):
        log.info(f"Goal: {goal[:120]}..." if len(goal) > 120 else f"Goal: {goal}")
        self.launch()

        try:
            while self.step_count < MAX_STEPS:
                state = self.get_state()

                print(f"\n  {─ * 56}")
                print(f"  📍  Step {self.step_count + 1}/{MAX_STEPS}")
                print(f"  🔗  {self.page.url}")
                print(f"  📄  {state[:200].replace(chr(10), ' ')}...")

                # Hard stop on sensitive pages
                if self.is_sensitive(state):
                    pause_for_user("Sensitive screen detected (login / quiz / submit)")
                    self.step_count = 0
                    continue

                # Ask LLM
                action = self.decide(state, goal)
                print(f"  🤖  {action.action.upper()}  →  {action.reason}")

                # LLM flagged takeover
                if action.reason == "USER_TAKEOVER":
                    pause_for_user("LLM flagged a sensitive page")
                    continue

                # Normal finish
                if action.action == "stop":
                    print("  🏁  Agent finished.")
                    break

                # Run action
                result = self.execute(action)
                print(f"  ✅  {result}")
                log.info(f"Step {self.step_count + 1}: {action.action} → {result}")

                self.step_count += 1
                time.sleep(ACTION_DELAY)

            else:
                log.warning(f"Reached MAX_STEPS ({MAX_STEPS}).")
                print(f"  ⚠️  Max steps reached ({MAX_STEPS}). Stopping.")

        except KeyboardInterrupt:
            print("\n  ⚠️  Interrupted by user (Ctrl+C).")
        finally:
            self.close()
            print("  🔒  Done.")


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    goal  = ask_for_goal()
    agent = BrowsingAgent()
    agent.run(goal)
