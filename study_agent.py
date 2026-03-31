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
from playwright.sync_api import sync_playwright, TimeoutError

# Config
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "llama3.2"  # or your preferred model
MAX_STEPS = 30


class AgentAction(BaseModel):
    action: str = Field(..., description="goto, click, scroll, type, wait, read, stop")
    selector: Optional[str] = Field(None, description="CSS selector or button text")
    value: Optional[str] = Field(None, description="Text to type or scroll amount")
    url: Optional[str] = Field(None, description="URL to navigate")
    reason: str = Field(..., description="Why this action?")


class StudyAgent:
    def __init__(self):
        self.page = None
        self.browser = None
        self.messages: List[Dict] = []
        self.step_count = 0

    def start_browser(self):
        playwright = sync_playwright()
        self.browser = playwright.start().chromium.launch(headless=False, slow_mo=500)
        self.page = self.browser.new_page()
        self.page.on("dialog", lambda dialog: print(f"DIALOG: {dialog.message}"))

    def get_page_state(self) -> str:
        """Get safe page summary without sensitive data"""
        try:
            url = self.page.url
            title = self.page.title()
            body_text = self.page.locator("body").inner_text()[:2000]

            buttons = self.page.locator("button, a, input[readonly!=true], [role=button]").all()
            button_summary = "\n".join([
                f"- '{b.inner_text().strip()[:50]}' ({b.get_attribute('id') or b.get_attribute('class') or 'no-id'})"
                for b in buttons[:10]
            ])

            sensitive_keywords = ['password', 'login', '2fa', 'submit', 'quiz', 'test', 'assessment']
            is_sensitive = any(kw in body_text.lower() for kw in sensitive_keywords)

            state = f"""
URL: {url}
Title: {title}
Sensitive screen detected: {is_sensitive}
Main content: {body_text}
Buttons/links: {button_summary}
"""
            return state.strip()

        except Exception as e:
            return f"Error reading page: {e}"

    def ask_ollama(self, state: str, user_goal: str) -> AgentAction:
        """Ask Ollama for next action"""
        system_prompt = """
You are a SAFE study assistant for Cengage MindTap.
Your job: navigate to modules, read instructions, summarize content.

RULES:
1. Never submit quizzes, tests, or assignments
2. Never enter login credentials
3. Never answer questions
4. STOP and say "USER_TAKEOVER" if you see:
   - Submit button
   - Quiz/Test/Assessment
   - Login/Password screen
   - 2FA/MFA
   - Final submission

Allowed actions ONLY:
- goto: Navigate to URL
- click: Click safe navigation button
- scroll: Scroll page
- type: Type navigation text (never passwords)
- wait: Pause 1-5 seconds
- read: Read current page
- stop: Finished

Respond ONLY with valid JSON.
"""

        self.messages.extend([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Goal: {user_goal}\n\nPage state:\n{state}"}
        ])

        response = requests.post(
            OLLAMA_URL,
            json={
                "model": MODEL,
                "messages": self.messages[-10:],
                "stream": False,
                "options": {"temperature": 0.1}
            },
            timeout=60
        ).json()

        content = response["message"]["content"]
        self.messages.append({"role": "assistant", "content": content})

        json_match = re.search(r'\{.*\}', content, re.DOTALL)
        if json_match:
            try:
                action_data = json.loads(json_match.group())
                return AgentAction(**action_data)
            except:
                pass

        return AgentAction(action="stop", reason="Could not parse response")

    def execute_action(self, action: AgentAction) -> str:
        """Execute safe action"""
        try:
            if action.action == "goto":
                self.page.goto(action.url, wait_until="domcontentloaded")
                return f"Navigated to {action.url}"

            elif action.action == "click":
                button = self.page.get_by_text(action.selector, exact=False).first
                if button.is_visible(timeout=2000):
                    button.click()
                    return f"Clicked '{action.selector}'"
                else:
                    self.page.locator(action.selector or "button").first.click()
                    return f"Clicked selector {action.selector}"

            elif action.action == "type":
                self.page.locator(action.selector).fill(action.value)
                return f"Typed '{action.value}'"

            elif action.action == "scroll":
                self.page.evaluate(f"window.scrollBy(0, {action.value or 500})")
                return f"Scrolled {action.value}px"

            elif action.action == "wait":
                time.sleep(int(action.value or 2))
                return f"Waited {action.value}s"

            elif action.action == "read":
                return self.get_page_state()

            else:
                return "Unknown action"

        except TimeoutError:
            return "Element not found - try different selector"
        except Exception as e:
            return f"Action failed: {e}"

    def check_for_takeover(self, state: str) -> bool:
        """Detect when user must take over"""
        takeover_keywords = [
            'password', 'login', '2fa', 'mfa', 'submit',
            'quiz', 'test', 'assessment', 'grade', 'score'
        ]
        return any(kw in state.lower() for kw in takeover_keywords)

    def run(self, goal: str):
        """Main agent loop"""
        print(f"🎯 Goal: {goal}")
        print("🚀 Starting browser...")

        self.start_browser()

        try:
            while self.step_count < MAX_STEPS:
                state = self.get_page_state()
                print(f"\n📍 Step {self.step_count + 1}")
                print(f"🔗 URL: {self.page.url}")
                print(f"📄 Page preview: {state[:200]}...")

                if self.check_for_takeover(state):
                    print("🛑 TAKEOVER: Sensitive screen detected!")
                    print("Please login/answer manually, then press Enter to continue...")
                    input()
                    continue

                action = self.ask_ollama(state, goal)
                print(f"🤖 Agent: {action.action} - {action.reason}")

                result = self.execute_action(action)
                print(f"✅ Result: {result}")

                self.step_count += 1

                if action.action in ["stop", "USER_TAKEOVER"]:
                    print("🏁 Agent finished.")
                    break

                time.sleep(1)

        finally:
            if self.browser:
                print("\n🔒 Closing browser...")
                self.browser.close()


if __name__ == "__main__":
    agent = StudyAgent()

    goal = """
    1. Go to https://ng.cengage.com and open my MindTap course
    2. Navigate to Module 5, scroll to "Learn It" section
    3. Open SAM Training Module
    4. Read instructions, play videos if needed
    5. PAUSE before any quiz or submit screen
    """

    agent.run(goal)
