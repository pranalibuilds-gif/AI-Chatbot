from collections.abc import AsyncIterator
from typing import Protocol

import httpx
from google import genai
from google.genai import errors, types

from app.models.message import Message


class LLMServiceError(Exception):
    def __init__(self, code: str, message: str, status_hint: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_hint = status_hint


class GeminiServiceProtocol(Protocol):
    def stream_reply(
        self, system_instruction: str, history: list[dict[str, str]]
    ) -> AsyncIterator[str]: ...

    async def summarize_history(
        self, existing_summary: str | None, messages_to_condense: list[Message]
    ) -> str: ...


class GeminiService:
    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        client: genai.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self._client = client

    def _get_client(self) -> genai.Client:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise LLMServiceError(
                "not_configured",
                "The AI service is not configured.",
                503,
            )
        self._client = genai.Client(api_key=self.api_key)
        return self._client

    @staticmethod
    def _gemini_history(history: list[dict[str, str]]) -> list[types.Content]:
        contents: list[types.Content] = []
        for turn in history:
            role = turn["role"]
            if role not in {"user", "assistant"}:
                raise LLMServiceError(
                    "invalid_history",
                    "Conversation history contains an unsupported role.",
                    500,
                )
            contents.append(
                types.Content(
                    role="model" if role == "assistant" else "user",
                    parts=[types.Part(text=turn["content"])],
                )
            )
        return contents

    @staticmethod
    def _api_error(error: errors.APIError) -> LLMServiceError:
        if error.code == 429:
            return LLMServiceError(
                "rate_limited",
                "The AI service is rate limiting requests. Please try again shortly.",
                429,
            )
        return LLMServiceError(
            "provider_error",
            "The AI service could not complete the request.",
            502,
        )

    @staticmethod
    def _network_error(error: Exception) -> LLMServiceError:
        return LLMServiceError(
            "timeout"
            if isinstance(error, (TimeoutError, httpx.TimeoutException))
            else "upstream_unavailable",
            "The AI service request timed out."
            if isinstance(error, (TimeoutError, httpx.TimeoutException))
            else "The AI service is temporarily unavailable.",
            504 if isinstance(error, (TimeoutError, httpx.TimeoutException)) else 502,
        )

    async def stream_reply(
        self, system_instruction: str, history: list[dict[str, str]]
    ) -> AsyncIterator[str]:
        client = self._get_client()
        try:
            stream = client.aio.models.generate_content_stream(
                model=self.model,
                contents=self._gemini_history(history),
                config=types.GenerateContentConfig(system_instruction=system_instruction),
            )
            async for response in stream:
                if response.text:
                    yield response.text
        except errors.APIError as error:
            raise self._api_error(error) from error
        except (TimeoutError, httpx.TimeoutException, httpx.RequestError) as error:
            raise self._network_error(error) from error

    async def summarize_history(
        self, existing_summary: str | None, messages_to_condense: list[Message]
    ) -> str:
        client = self._get_client()
        conversation = "\n".join(
            f"{message.role}: {message.content}" for message in messages_to_condense
        )
        summary_input = (
            f"Existing summary:\n{existing_summary or '(none)'}\n\n"
            f"New conversation to incorporate:\n{conversation}"
        )
        try:
            response = await client.aio.models.generate_content(
                model=self.model,
                contents=summary_input,
                config=types.GenerateContentConfig(
                    system_instruction=(
                        "Update the conversation summary. Preserve durable facts, user "
                        "preferences, decisions, and unresolved tasks. Be concise and do not "
                        "invent details."
                    )
                ),
            )
        except errors.APIError as error:
            raise self._api_error(error) from error
        except (TimeoutError, httpx.TimeoutException, httpx.RequestError) as error:
            raise self._network_error(error) from error

        summary = (response.text or "").strip()
        if not summary:
            raise LLMServiceError(
                "empty_summary",
                "The AI service returned an empty conversation summary.",
                502,
            )
        return summary
