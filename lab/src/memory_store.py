from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from vi_text import normalize_text, split_sentences

PROFILE_FIELDS = {
    'name': 'Tên', 'location': 'Nơi ở hiện tại', 'profession': 'Nghề nghiệp hiện tại',
    'response_style': 'Style trả lời mong muốn', 'interests': 'Mối quan tâm kỹ thuật',
    'favorite_drink': 'Đồ uống yêu thích', 'favorite_food': 'Món ăn yêu thích', 'pet': 'Thú cưng',
}


def estimate_tokens(text: str) -> int:
    """Character estimate shared by both agents; not an API tokenizer."""
    return (len(text.strip()) + 3) // 4


@dataclass
class UserProfileStore:
    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if not isinstance(user_id, str) or not user_id or len(user_id.encode('utf-8')) > 100:
            raise ValueError('User ID must contain 1–100 UTF-8 bytes')
        # Injective even on Windows case-insensitive filesystems; no path separators.
        root = Path(self.root_dir).resolve()
        path = root / user_id.encode('utf-8').hex() / 'User.md'
        if not path.resolve().is_relative_to(root):
            raise ValueError('Profile path escapes root')
        return path

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        return path.read_text(encoding='utf-8') if path.exists() else ''

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8', newline='\n')
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        text = self.read_text(user_id)
        if not search_text or search_text not in text:
            return False
        self.write_text(user_id, text.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.exists() else 0

    def facts(self, user_id: str) -> dict[str, str]:
        text = self.read_text(user_id)
        facts = extract_profile_updates(text)
        for line in text.splitlines():
            match = re.match(r'^- (\w+): (.+)$', line)
            if match and match[1] in PROFILE_FIELDS:
                facts[match[1]] = match[2]
        return facts

    def update_facts(self, user_id: str, updates: dict[str, str]) -> None:
        if updates:
            facts = self.facts(user_id)
            facts.update(updates)
            self.write_text(user_id, '# User profile\n\n' + ''.join(
                f'- {key}: {facts[key]}\n' for key in PROFILE_FIELDS if key in facts))


def extract_profile_updates(message: str) -> dict[str, str]:
    """Limited Vietnamese assertion grammar. Capture values, never dataset answers."""
    facts = {}
    subject = r'(?:mình|tôi|tớ|em)'
    patterns = {
        'name': rf'(?:{subject}\s+tên(?:\s+là)?|tên\s+{subject}\s+là)\s+(.+)',
        'location': rf'(?:{subject}\s+(?:(?:vẫn|hiện|đang|hiện tại|chuyển sang)\s+)*(?:sống\s+)?ở|hiện\s+ở|nơi ở hiện tại là|nơi ở đã cập nhật từ .+? sang)\s+(.+)',
        'profession': rf'(?:{subject}\s+(?:vẫn\s+)?(?:đang\s+)?làm|đang làm|(?:nghề nghiệp|nghề|công việc)(?:\s+của\s+{subject})?\s*(?:hiện tại\s*)?(?:(?:thì\s+)?vẫn\s+)?là|giờ\s+(?:{subject}\s+)?chuyển sang)\s+(.+)',
        'favorite_drink': r'đồ uống yêu thích(?: của mình)? là\s+(.+)',
        'favorite_food': r'món ăn yêu thích(?: của mình)? là\s+(.+)',
        'pet': rf'{subject}\s+nuôi\s+(.+)',
    }
    for sentence in split_sentences(message):
        lower = sentence.casefold()
        if '?' in sentence or re.search(r'\b(nếu|giả sử|có thể|sẽ)\b', lower):
            continue
        if re.search(r'\b(nhắc lại|nhớ lại)\b', lower) and not re.search(r'(?:lần cuối|cho chắc):', lower):
            continue
        clauses = re.split(r',|;|\bchứ\b|\bnhưng\b|\bvà (?=(?:đang làm|mình|tôi|hiện ở))', sentence, flags=re.I)
        # A trailing disclaimer can invalidate the assertion before the comma.
        # Keep only subsequent clauses, which may explicitly restate the real job.
        joke_indices = [i for i, clause in enumerate(clauses) if 'câu đùa' in clause.casefold()]
        if joke_indices:
            clauses = clauses[joke_indices[-1] + 1:]
        for clause in clauses:
            low = clause.casefold()
            if re.search(r'không còn|không sống|không phải|câu đùa|đi họp|bay ra họp|lúc đầu|trước đó', low):
                continue
            for key, pattern in patterns.items():
                match = re.search(pattern, clause, re.I)
                if not match:
                    continue
                value = re.split(r'\s+(?:cho|chứ|dù|trong giai đoạn|mỗi ngày|nữa|và đang|và mình)\b', match[1], maxsplit=1, flags=re.I)[0]
                value = normalize_text(value).strip(' .!:;')
                if key == 'profession' and re.match(r'(?:việc|sạch|benchmark|ở)\b', value, re.I):
                    continue
                if value and value.casefold() not in {'gì', 'đâu', 'như thế nào'}:
                    facts[key] = value
        if re.search(r'trả lời|giải thích|style', lower) and re.search(r'muốn|thích|hãy|vẫn giữ|ưu tiên', lower):
            features = []
            if 'ngắn' in lower or 'gọn' in lower:
                features.append('ngắn gọn')
            bullet = re.search(r'\b\d+\s+bullet\b', sentence, re.I)
            if bullet:
                features.append(bullet[0])
            elif 'bullet' in lower:
                features.append('bullet')
            if 'ví dụ' in lower:
                features.append('có ví dụ thực chiến' if 'thực chiến' in lower else 'có ví dụ thực tế')
            if 'trade-off' in lower:
                features.append('so sánh trade-off')
            if features:
                facts['response_style'] = ', '.join(features)
        interest = re.search(rf'{subject}\s+(?:vẫn\s+)?(?:thích|(?:đang\s+)?quan tâm(?: nhiều)? (?:đến|tới))\s+(.+)', sentence, re.I)
        if interest and not re.search(r'tin này|kiểu|cách|trả lời|giải thích', interest[1], re.I):
            facts['interests'] = interest[1].rstrip('.! ')
    return facts


def summary_data(summary: str) -> dict:
    try:
        data = json.loads(summary)
        if isinstance(data, dict) and 'facts' in data and 'notes' in data:
            return data
    except (ValueError, TypeError):
        pass
    return {'facts': {}, 'notes': []}


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Keep stable facts across compactions plus bounded, deduplicated excerpts."""
    facts, notes = {}, []
    for message in messages:
        if message['role'] == 'summary':
            old = summary_data(message['content'])
            facts.update(old['facts'])
            notes.extend(old['notes'])
        elif message['role'] == 'user':
            updates = extract_profile_updates(message['content'])
            facts.update(updates)
            if not updates:
                excerpt = ' '.join(dict.fromkeys(split_sentences(message['content'])))[:120]
                if excerpt and excerpt not in notes:
                    notes.append(excerpt)
    return json.dumps({'facts': facts, 'notes': notes[-max_items:] if max_items > 0 else []}, ensure_ascii=False)


@dataclass
class CompactMemoryManager:
    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def __post_init__(self):
        if self.threshold_tokens <= 0 or self.keep_messages < 1:
            raise ValueError('Positive threshold and at least one recent message required')

    def append(self, thread_id: str, role: str, content: str) -> None:
        ctx = self.state.setdefault(thread_id, {'messages': [], 'summary': '', 'compactions': 0})
        ctx['messages'].append({'role': role, 'content': content})
        tokens = estimate_tokens(ctx['summary']) + sum(estimate_tokens(m['content']) for m in ctx['messages'])
        if tokens > self.threshold_tokens and len(ctx['messages']) > self.keep_messages:
            older = ctx['messages'][:-self.keep_messages]
            ctx['summary'] = summarize_messages([{'role': 'summary', 'content': ctx['summary']}] + older)
            ctx['messages'] = ctx['messages'][-self.keep_messages:]
            ctx['compactions'] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        ctx = self.state.get(thread_id, {'messages': [], 'summary': '', 'compactions': 0})
        return {**ctx, 'messages': [dict(m) for m in ctx['messages']]}

    def compaction_count(self, thread_id: str) -> int:
        return self.context(thread_id)['compactions']


def offline_answer(message: str, facts: dict[str, str]) -> str:
    """Shared responder: compare memory, not different response models."""
    query = normalize_text(message).casefold()
    if not ('?' in query or re.search(r'nhắc lại|nhớ lại|tóm tắt|mô tả', query)):
        return 'Đã ghi nhận thông tin.'
    cues = {
        'name': ('tên', 'là ai'), 'location': ('ở đâu', 'nơi ở', 'sống', 'đang ở', 'còn ở'),
        'profession': ('nghề', 'công việc'), 'response_style': ('style', 'trả lời', 'kiểu'),
        'interests': ('quan tâm', 'kỹ thuật'), 'favorite_drink': ('đồ uống', 'uống'),
        'favorite_food': ('món ăn',), 'pet': ('nuôi', 'thú cưng'),
    }
    selected = [key for key, words in cues.items() if any(word in query for word in words)]
    if not selected or 'là ai' in query:
        selected = list(PROFILE_FIELDS)
    return '; '.join(f'{PROFILE_FIELDS[key]}: {facts[key]}' for key in selected if key in facts) or 'Mình chưa có thông tin đó trong ngữ cảnh.'
