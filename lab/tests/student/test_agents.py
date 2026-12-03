from __future__ import annotations

import unicodedata
from dataclasses import replace
from pathlib import Path
import pytest
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore, estimate_tokens, extract_profile_updates
import benchmark


def make_config(tmp_path: Path):
    return replace(load_config(tmp_path), state_dir=tmp_path / 'state',
                   compact_threshold_tokens=120, compact_keep_messages=2, live_mode=False)


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / 'profiles')
    assert store.read_text('new') == ''
    store.write_text('An', 'Cần Thơ và Cần Thơ')
    store.write_text('an', 'Hội An')
    assert store.edit_text('An', 'Cần Thơ', 'Vinh')
    assert UserProfileStore(store.root_dir).read_text('An') == 'Vinh và Cần Thơ'
    assert store.read_text('an') == 'Hội An'
    assert not store.edit_text('An', 'Tokyo', 'Seoul')
    assert store.file_size('An') == len('Vinh và Cần Thơ'.encode('utf-8'))
    for user in ('../../secret', r'..\secret', 'C:/secret', 'a/b', 'a_b'):
        assert store.path_for(user).resolve().is_relative_to(store.root_dir.resolve())
    assert store.path_for('a/b') != store.path_for('a_b')


def test_compact_trigger(tmp_path: Path) -> None:
    manager = CompactMemoryManager(120, 2)
    manager.append('long', 'user', 'Tôi tên là Thu Hà. Tôi sống ở Vinh.')
    texts = [('Một đoạn trao đổi kỹ thuật về bộ nhớ và truy xuất. ' * 20) + str(i) for i in range(12)]
    for text in texts:
        manager.append('long', 'user', text)
    ctx = manager.context('long')
    assert ctx['compactions'] >= 2
    assert 'Thu Hà' in ctx['summary'] and 'Vinh' in ctx['summary']
    assert ctx['messages'] == [{'role': 'user', 'content': text} for text in texts[-2:]]
    assert estimate_tokens(ctx['summary']) < sum(estimate_tokens(t) for t in texts[:-2])
    assert manager.context('other') == {'messages': [], 'summary': '', 'compactions': 0}
    ctx['messages'].clear()
    assert len(manager.context('long')['messages']) == 2


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    base, advanced = BaselineAgent(config, True), AdvancedAgent(config, True)
    for agent in (base, advanced):
        agent.reply('reader', 'learn', 'Tôi tên là Thu Hà. Tôi sống ở Vinh.')
        assert 'Thu Hà' in agent.reply('reader', 'learn', 'Tên tôi là gì?')['response']
    restarted = AdvancedAgent(config, True)
    answer = restarted.reply('reader', 'fresh', 'Tên tôi và nơi ở hiện tại là gì?')['response']
    assert 'Thu Hà' in answer and 'Vinh' in answer
    assert 'Thu Hà' not in base.reply('reader', 'fresh', 'Tên tôi là gì?')['response']
    assert base.memory_file_size('reader') == 0


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    base, advanced = BaselineAgent(config, True), AdvancedAgent(config, True)
    for index in range(25):
        text = 'Phân tích độ trễ truy xuất và chi phí lưu trữ dữ liệu. ' * 15 + str(index)
        for agent in (base, advanced):
            agent.reply('reader', 'long', text)
    assert advanced.compaction_count('long') > 0
    assert 0 < advanced.prompt_token_usage('long') < base.prompt_token_usage('long')
    assert base.token_usage('long') == advanced.token_usage('long')


@pytest.mark.parametrize('agent_class', [BaselineAgent, AdvancedAgent])
def test_reused_thread_label_does_not_leak_users(tmp_path, agent_class):
    agent = agent_class(make_config(tmp_path), True)
    agent.reply('A', 'shared', 'Tôi tên là Thu Hà.')
    agent.reply('B', 'shared', 'Tôi tên là Gia Bảo.')
    answer = agent.reply('A', 'shared', 'Tên tôi là gì?')['response']
    assert 'Thu Hà' in answer and 'Gia Bảo' not in answer


def test_newer_profile_correction_overrides_old_thread(tmp_path):
    agent = AdvancedAgent(make_config(tmp_path), True)
    agent.reply('person', 'old', 'Tôi sống ở Vinh. Tôi làm giáo viên.')
    agent.reply('person', 'new', 'Tôi không còn ở Vinh, giờ tôi chuyển sang sống ở Hội An.')
    agent.reply('person', 'new', 'Tôi không còn làm giáo viên, giờ chuyển sang kỹ sư dữ liệu.')
    before = agent.profile_store.read_text('person')
    for text in ('Tôi đang ở Vinh phải không?', 'Tokyo chỉ là nơi đi họp, tôi không sống ở đó.',
                 'Ca sĩ chỉ là câu đùa, nghề của tôi vẫn là kỹ sư dữ liệu.'):
        agent.reply('person', 'new', text)
    assert agent.profile_store.read_text('person') == before
    answer = agent.reply('person', 'old', 'Nơi ở và nghề hiện tại của tôi là gì?')['response']
    assert 'Hội An' in answer and 'kỹ sư dữ liệu' in answer
    assert 'Vinh' not in answer and 'giáo viên' not in answer and 'Tokyo' not in answer


def test_prompt_and_turn_accounting_exactly_once(tmp_path):
    agent = AdvancedAgent(make_config(tmp_path), True)
    message = 'Tôi tên là Thu Hà.'
    result = agent.reply('u', 't', message)
    assert result['prompt_tokens'] == estimate_tokens(agent.profile_store.read_text('u')) + estimate_tokens(message)
    assert agent.token_usage('t') == estimate_tokens(message) + estimate_tokens(result['response'])
    assert agent.prompt_token_usage('unseen') == agent.compaction_count('unseen') == 0


def test_unicode_and_non_dataset_location():
    text = unicodedata.normalize('NFD', 'Tôi tên là Ánh Tuyết. Tôi sống ở Lisbon.')
    facts = extract_profile_updates(text)
    assert facts['name'] == 'Ánh Tuyết' and facts['location'] == 'Lisbon'
    assert extract_profile_updates('Nếu tôi sống ở Tokyo thì sao?') == {}
    assert extract_profile_updates('Tôi đang ở Lisbon phải không?') == {}
    assert benchmark.recall_points(unicodedata.normalize('NFD', 'ÁNH TUYẾT'), ['Ánh Tuyết']) == 1


def test_benchmark_main_repeats_cleanly(capsys):
    benchmark.main()
    first = capsys.readouterr().out
    benchmark.main()
    assert capsys.readouterr().out == first
    assert 'Standard' in first and 'Stress' in first


def test_joke_assertion_is_not_saved(tmp_path):
    agent = AdvancedAgent(make_config(tmp_path), True)
    agent.reply('u', 't', 'Mình làm kiến trúc sư.')
    agent.reply('u', 't', 'Mình làm ca sĩ, nhưng đó chỉ là câu đùa.')
    answer = agent.reply('u', 'fresh', 'Mình làm nghề gì?')['response']
    assert 'kiến trúc sư' in answer and 'ca sĩ' not in answer
