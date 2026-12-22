from _bootstrap import ensure_repo_root_on_path
ensure_repo_root_on_path()

# -*- coding: utf-8 -*-
"""
测试知网爬虫API
来源: bikeread/thesis_work_flow 项目
API地址: http://llszone.com:6001/api/search
"""

import json
import urllib.request
import urllib.error
import time
from typing import Dict, Any


def test_cnki_api(
    keyword: str,
    title: str,
    papers_count: str = "15",
    filtered_count: str = "12",
    timeout_seconds: int = 300
) -> Dict[str, Any]:
    """
    测试知网爬虫API

    Args:
        keyword: 搜索关键词
        title: 论文标题
        papers_count: 获取论文数量
        filtered_count: 过滤后数量
        timeout_seconds: 超时时间

    Returns:
        API返回的数据
    """
    print("=" * 60)
    print("测试知网爬虫API")
    print("=" * 60)
    print(f"\n关键词: {keyword}")
    print(f"论文标题: {title}")
    print(f"请求数量: {papers_count}")
    print(f"过滤数量: {filtered_count}")

    try:
        # API地址
        url = "http://llszone.com:6001/api/search"
        print(f"\nAPI地址: {url}")

        # 准备请求数据
        payload_dict = {
            "keyword": keyword,
            "papers_count": papers_count,
            "filtered_count": filtered_count,
            "title": title
        }
        data_bytes = json.dumps(payload_dict, ensure_ascii=False).encode('utf-8')

        # 请求头
        headers = {
            'Content-Type': "application/json; charset=utf-8",
            'Accept': "*/*"
        }

        # 创建请求
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method='POST')

        # 发送请求
        print(f"\n[1] 发送请求...")
        start_time = time.time()
        response = urllib.request.urlopen(req, timeout=timeout_seconds)
        response_time = time.time() - start_time
        print(f"    ✅ 请求成功！耗时: {response_time:.2f}秒")

        # 解析响应
        print(f"\n[2] 解析响应...")
        response_body = response.read()
        response_data = json.loads(response_body.decode('utf-8'))

        # 提取数据
        citations = response_data.get('citations', '')
        paper_details = response_data.get('paper_details', [])

        print(f"    ✅ 获取到 {len(paper_details)} 篇论文详情")

        # 显示参考文献
        if citations:
            print(f"\n[3] 参考文献列表:")
            print("-" * 60)
            # 如果是字符串，按行分割显示
            if isinstance(citations, str):
                lines = citations.strip().split('\n')
                for i, line in enumerate(lines[:10], 1):  # 只显示前10条
                    print(f"  {line}")
                if len(lines) > 10:
                    print(f"  ... 共 {len(lines)} 条")
            elif isinstance(citations, list):
                for i, cite in enumerate(citations[:10], 1):
                    print(f"  [{i}] {cite}")

        # 显示论文详情
        if paper_details:
            print(f"\n[4] 论文详情:")
            print("-" * 60)
            for i, paper in enumerate(paper_details[:5], 1):  # 只显示前5篇
                if isinstance(paper, dict):
                    title = paper.get('title', '未知标题')
                    abstract = paper.get('abstract', '')[:100]
                    print(f"\n  [{i}] {title}")
                    if abstract:
                        print(f"      摘要: {abstract}...")
                elif isinstance(paper, str):
                    print(f"\n  [{i}] {paper[:100]}...")

        print("\n" + "=" * 60)
        print("✅ API测试成功！")
        print("=" * 60)

        return {
            'status': 'success',
            'citations': citations,
            'paper_details': paper_details,
            'response_time': response_time
        }

    except urllib.error.URLError as e:
        print(f"\n❌ 网络错误: {e}")
        return {'status': 'error', 'error_type': 'URLError', 'message': str(e)}
    except urllib.error.HTTPError as e:
        print(f"\n❌ HTTP错误: {e.code} - {e.reason}")
        return {'status': 'error', 'error_type': 'HTTPError', 'message': f"{e.code}: {e.reason}"}
    except json.JSONDecodeError as e:
        print(f"\n❌ JSON解析错误: {e}")
        return {'status': 'error', 'error_type': 'JSONDecodeError', 'message': str(e)}
    except Exception as e:
        print(f"\n❌ 未知错误: {type(e).__name__}: {e}")
        return {'status': 'error', 'error_type': type(e).__name__, 'message': str(e)}


if __name__ == "__main__":
    # 测试参数
    keyword = "乡村振兴 农村产业"
    title = "乡村振兴战略下农村产业发展研究"

    result = test_cnki_api(keyword, title)

    # 保存结果
    if result.get('status') == 'success':
        output_file = r"F:\guokai_paper\thesis-workflow-new-2026-1-29\api_test_result.json"
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\n结果已保存到: {output_file}")

    input("\n按回车键退出...")

