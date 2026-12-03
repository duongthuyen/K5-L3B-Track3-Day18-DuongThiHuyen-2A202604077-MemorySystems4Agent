from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from config import LabConfig, load_config
from memory_store import (
    CompactMemoryManager, UserProfileStore, estimate_tokens,
    extract_profile_updates, offline_answer, summary_data,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Recent messages + compact thread summary + persistent user profile."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / 'profiles')
        self.compact_memory = CompactMemoryManager(
            self.config.compact_threshold_tokens, self.config.compact_keep_messages)
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key)
                   for key in self.compact_memory.state if key[1] == thread_id)

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self.profile_store.update_facts(user_id, extract_profile_updates(message))
        key = (user_id, thread_id)
        self.compact_memory.append(key, 'user', message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(key, 'assistant', response)
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt_tokens
        return {'response': response, 'prompt_tokens': prompt_tokens, 'mode': 'offline'}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        ctx = self.compact_memory.context((user_id, thread_id))
        return (estimate_tokens(self.profile_store.read_text(user_id))
                + estimate_tokens(ctx['summary'])
                + sum(estimate_tokens(m['content']) for m in ctx['messages']))

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        ctx = self.compact_memory.context((user_id, thread_id))
        facts = dict(summary_data(ctx['summary'])['facts'])
        for m in ctx['messages']:
            if m['role'] == 'user':
                facts.update(extract_profile_updates(m['content']))
        # Profile may have a more recent correction from another thread.
        facts.update(self.profile_store.facts(user_id))
        return offline_answer(message, facts)

    def _maybe_build_langchain_agent(self):
        raise NotImplementedError('Optional live mode is outside this offline submission')
