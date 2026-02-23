import json
from typing import Any

from groq import Groq

from app.config import Settings


class GroqService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = Groq(api_key=settings.groq_api_key)

    def ping(self) -> tuple[str, str]:
        completion = self._client.chat.completions.create(
            model=self._settings.groq_model,
            temperature=0,
            max_tokens=120,
            messages=[
                {"role": "system", "content": "You are concise and factual."},
                {"role": "user", "content": "Respond with: Groq connection successful."},
            ],
        )
        content = completion.choices[0].message.content or ""
        return self._settings.groq_model, content.strip()

    def summarize_profile(self, profile: dict[str, Any]) -> str:
        completion = self._client.chat.completions.create(
            model=self._settings.groq_model,
            temperature=0.2,
            max_tokens=260,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You summarize professional profiles for recruiters. "
                        "Return 4-6 lines with role, strengths, and fit signals."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Summarize this profile:\n{json.dumps(profile, ensure_ascii=False)}",
                },
            ],
        )
        return (completion.choices[0].message.content or "").strip()

    def query_to_filters(self, query: str) -> dict[str, Any]:
        completion = self._client.chat.completions.create(
            model=self._settings.groq_model,
            temperature=0,
            max_tokens=320,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Convert natural-language talent search into strict JSON filters. "
                        "Use keys exactly: role, seniority, skills_any, skills_all, locations, "
                        "industries, years_experience_min, years_experience_max, salary_min, "
                        "salary_max, keywords. "
                        "Rules: never invent facts; if not explicit in query, use null for scalars "
                        "and [] for arrays. For person-name lookups, keep filters null/[] and put "
                        "the original name tokens in keywords."
                    ),
                },
                {"role": "user", "content": query},
            ],
        )
        raw = completion.choices[0].message.content or "{}"
        return json.loads(raw)

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_choice: str = "auto",
    ) -> dict[str, Any]:
        """Run one chat completion step with tools. Returns the assistant message."""
        completion = self._client.chat.completions.create(
            model=self._settings.groq_model,
            temperature=0.2,
            max_tokens=1024,
            messages=messages,
            tools=tools,
            tool_choice=tool_choice,
        )
        msg = completion.choices[0].message
        return {
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                }
                for tc in (msg.tool_calls or [])
            ],
        }
