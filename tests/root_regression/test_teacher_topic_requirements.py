from src.core.topic_region_policy import validate_teacher_topic_requirements

def test_teacher_topic_rules_are_scoped_and_applied():
    bad = validate_teacher_topic_requirements('老年人防跌倒健康教育内容优化研究——以南宁市第一人民医院为例', teacher_name='刘舒静', major='护理学')
    assert bad['passed'] is False
    good = validate_teacher_topic_requirements('门诊高血压患者健康教育现状调查与对策——以某医院为例', teacher_name='刘舒静', major='护理学')
    assert good['passed'] is True
