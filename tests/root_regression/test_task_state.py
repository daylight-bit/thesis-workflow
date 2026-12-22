from src.core.task_state import derive_task_state, normalize_task_state

def test_two_confirmations_do_not_repeat_on_normal_revision():
    state = derive_task_state(topic_confirmed=True, outline_confirmed=True, revising=True)
    assert state.state == "自动修订中"
    assert state.topic_confirmed and state.outline_confirmed

def test_topic_change_returns_to_topic_confirmation():
    assert derive_task_state(topic_confirmed=False, outline_confirmed=False).state == "题目待确认"
    assert normalize_task_state("ready") == "可提交"
