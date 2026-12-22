from src.core.student_topic_registry import audit_topic_distinctness


def test_same_major_template_title_is_blocked(tmp_path):
    p = tmp_path / 'topics.json'
    p.write_text('{"schema_version":1,"assignments":[{"student_id":"1111111111111","student_name":"甲","major":"护理学","topic":"门诊糖尿病患者健康教育现状调查与对策——以某医院为例"}]}', encoding='utf-8')
    report = audit_topic_distinctness(topic='门诊高血压患者健康教育现状调查与对策——以某医院为例', major='护理学', student_id='2222222222222', registry_path=p)
    assert report['passed'] is False


def test_different_question_and_structure_can_pass(tmp_path):
    p = tmp_path / 'topics.json'
    p.write_text('{"schema_version":1,"assignments":[{"student_id":"1111111111111","student_name":"甲","major":"护理学","topic":"门诊糖尿病患者健康教育现状调查与对策——以某医院为例"}]}', encoding='utf-8')
    report = audit_topic_distinctness(topic='某社区老年人出院延续护理服务流程优化研究', major='护理学', student_id='2222222222222', registry_path=p)
    assert report['passed'] is True
