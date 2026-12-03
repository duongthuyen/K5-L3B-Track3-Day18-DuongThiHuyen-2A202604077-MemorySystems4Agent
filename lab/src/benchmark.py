from __future__ import annotations

import json
import tempfile
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding='utf-8'))


def recall_points(answer: str, expected: list[str]) -> float:
    normalize = lambda text: unicodedata.normalize('NFC', text).casefold()
    if not expected:
        return 0.0
    hits = sum(normalize(item) in normalize(answer) for item in expected)
    return 1.0 if hits == len(expected) else 0.5 if hits else 0.0


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Five times exact-string recall; proxy only, not semantic evaluation."""
    return 5.0 * recall_points(answer, expected)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {c['user_id'] for c in conversations}
    before = sum(agent.memory_file_size(user) for user in users)
    threads, scores, quality = [], [], []
    for index, conversation in enumerate(conversations):
        user = conversation['user_id']
        thread = f'train-{index}'
        threads.append(thread)
        for message in conversation['turns']:
            agent.reply(user, thread, message)
        for qindex, question in enumerate(conversation['recall_questions']):
            recall_thread = f'recall-{index}-{qindex}'
            threads.append(recall_thread)
            answer = agent.reply(user, recall_thread, question['question'])['response']
            scores.append(recall_points(answer, question['expected_contains']))
            quality.append(heuristic_quality(answer, question['expected_contains']))
    return BenchmarkRow(
        agent_name, sum(agent.token_usage(t) for t in threads),
        sum(agent.prompt_token_usage(t) for t in threads),
        sum(scores) / len(scores) if scores else 0.0,
        sum(quality) / len(quality) if quality else 0.0,
        sum(agent.memory_file_size(u) for u in users) - before,
        sum(agent.compaction_count(t) for t in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    lines = [
        '| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for row in rows:
        lines.append(f'| {row.agent_name} | {row.agent_tokens_only} | {row.prompt_tokens_processed} | {row.recall_score:.4f} | {row.response_quality:.4f} | {row.memory_growth_bytes} | {row.compactions} |')
    return '\n'.join(lines)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    # load_config also creates its state path; keep that inside temporary storage.
    with tempfile.TemporaryDirectory(prefix='memory-lab-') as temporary:
        config = load_config(Path(temporary))
        for label, filename in [('Standard', 'conversations.json'), ('Long-context Stress', 'advanced_long_context.json')]:
            conversations = load_conversations(root / 'lab/raw-data' / filename)
            suite_config = replace(config, base_dir=root, data_dir=root / 'lab/raw-data', state_dir=Path(temporary) / label, live_mode=False)
            rows = [run_agent_benchmark(name, cls(suite_config, force_offline=True), conversations, suite_config)
                    for name, cls in [('Baseline', BaselineAgent), ('Advanced', AdvancedAgent)]]
            print(f'## {label}')
            print(f"Conversations: {len(conversations)}; turns: {sum(len(c['turns']) for c in conversations)}; recall questions: {sum(len(c['recall_questions']) for c in conversations)}")
            print(f'Threshold: {config.compact_threshold_tokens}; keep messages: {config.compact_keep_messages}')
            print(format_rows(rows))
            print()


if __name__ == '__main__':
    main()
