from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from config import LabConfig, load_config
from memory_store import estimate_tokens, extract_profile_updates, offline_answer


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


class BaselineAgent:
    """Offline agent with history scoped to each (user, thread) pair."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[tuple[str, str], SessionState] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline((user_id, thread_id), message)

    def token_usage(self, thread_id: str) -> int:
        return sum(s.token_usage for (_, tid), s in self.sessions.items() if tid == thread_id)

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(s.prompt_tokens_processed for (_, tid), s in self.sessions.items() if tid == thread_id)

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(thread_id, SessionState())
        session.messages.append({'role': 'user', 'content': message})
        prompt_tokens = sum(estimate_tokens(m['content']) for m in session.messages)
        facts = {}
        for m in session.messages:
            if m['role'] == 'user':
                facts.update(extract_profile_updates(m['content']))
        response = offline_answer(message, facts)
        session.messages.append({'role': 'assistant', 'content': response})
        session.token_usage += estimate_tokens(message) + estimate_tokens(response)
        session.prompt_tokens_processed += prompt_tokens
        return {'response': response, 'prompt_tokens': prompt_tokens, 'mode': 'offline'}

    def _maybe_build_langchain_agent(self):
        raise NotImplementedError('Optional live mode is outside this offline submission')
