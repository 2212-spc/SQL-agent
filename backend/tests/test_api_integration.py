"""
CSV导出API集成测试

运行方式：
1. 先启动服务: python main.py
2. 再运行测试: python tests/test_api_integration.py
"""

import os
import pytest

# 这些测试依赖本地服务已启动（默认 http://localhost:8000）。
# 为避免在未启动服务的环境中误失败，默认跳过；需要显式开启：
#   set RUN_SQLBOT_API_TESTS=1
if os.getenv("RUN_SQLBOT_API_TESTS", "").strip().lower() not in {"1", "true", "yes", "on"}:
    pytest.skip(
        "API integration tests disabled; set RUN_SQLBOT_API_TESTS=1 and start server",
        allow_module_level=True,
    )

import requests
import json
import time
from pathlib import Path

BASE_URL = "http://localhost:8000"


def test_health():
    """测试健康检查"""
    print("=" * 50)
    print("测试: 健康检查")
    print("=" * 50)

    response = requests.get(f"{BASE_URL}/api/export/health")

    if response.status_code == 200:
        print(f"✅ 状态码: {response.status_code}")
        print(f"响应: {json.dumps(response.json(), indent=2, ensure_ascii=False)}")
        return True
    else:
        print(f"❌ 状态码: {response.status_code}")
        print(f"错误: {response.text}")
        return False


def test_preview():
    """测试预览功能"""
    print("\n" + "=" * 50)
    print("测试: 导出预览")
    print("=" * 50)

    data = {
        "data_sample": [
            {"id": 1, "name": "张三", "amount": 1234.56},
            {"id": 2, "name": "李四", "amount": 7890.12},
            {"id": 3, "name": "王五", "amount": None},
        ],
        "config": {
            "encoding": "utf-8-sig",
            "delimiter": ",",
            "null_handling": "empty"
        }
    }

    response = requests.post(
        f"{BASE_URL}/api/export/preview",
        json=data
    )

    if response.status_code == 200:
        result = response.json()
        print(f"✅ 状态码: {response.status_code}")
        print(f"预览行数: {result.get('total_lines')}")
        print("预览内容:")
        for line in result.get("preview_lines", []):
            print(f"  {line}")
        return True
    else:
        print(f"❌ 状态码: {response.status_code}")
        print(f"错误: {response.text}")
        return False


def test_sql_export(datasource_id: int = 1):
    """测试SQL即时导出"""
    print("\n" + "=" * 50)
    print(f"测试: SQL即时导出 (数据源ID: {datasource_id})")
    print("=" * 50)

    data = {
        "sql": "SELECT * FROM sales LIMIT 10",  # 根据你的表名修改
        "config": {
            "encoding": "utf-8-sig",
            "delimiter": ",",
            "max_rows": 1000
        }
    }

    try:
        response = requests.post(
            f"{BASE_URL}/api/export/datasource/{datasource_id}/csv",
            json=data,
            timeout=30
        )

        if response.status_code == 200:
            # 保存文件
            output_file = Path("test_sql_export.csv")
            output_file.write_bytes(response.content)

            print(f"✅ 状态码: {response.status_code}")
            print(f"导出行数: {response.headers.get('X-Total-Rows', 'N/A')}")
            print(f"文件大小: {len(response.content)} bytes")
            print(f"保存到: {output_file.absolute()}")

            # 显示前几行
            content = response.content.decode('utf-8-sig')
            lines = content.strip().split('\n')[:5]
            print("前几行内容:")
            for line in lines:
                print(f"  {line[:100]}...")
            return True
        else:
            print(f"❌ 状态码: {response.status_code}")
            print(f"错误: {response.text}")
            return False

    except requests.exceptions.ConnectionError:
        print("❌ 连接失败 - 请确保服务已启动 (python main.py)")
        return False
    except Exception as e:
        print(f"❌ 异常: {e}")
        return False


def test_record_export(record_id: int = 1):
    """测试从记录导出"""
    print("\n" + "=" * 50)
    print(f"测试: 从记录导出 (记录ID: {record_id})")
    print("=" * 50)

    try:
        response = requests.get(
            f"{BASE_URL}/api/export/chat/record/{record_id}/csv",
            params={
                "encoding": "utf-8-sig",
                "delimiter": ",",
                "use_display_names": True
            },
            timeout=30
        )

        if response.status_code == 200:
            output_file = Path("test_record_export.csv")
            output_file.write_bytes(response.content)

            print(f"✅ 状态码: {response.status_code}")
            print(f"导出行数: {response.headers.get('X-Total-Rows', 'N/A')}")
            print(f"文件大小: {len(response.content)} bytes")
            print(f"保存到: {output_file.absolute()}")
            return True
        elif response.status_code == 404:
            print(f"⚠️ 记录不存在 (ID: {record_id})")
            print("提示: 请先通过聊天API创建一条带有查询结果的记录")
            return False
        elif response.status_code == 400:
            print(f"⚠️ 记录没有查询结果")
            print(f"详情: {response.text}")
            return False
        else:
            print(f"❌ 状态码: {response.status_code}")
            print(f"错误: {response.text}")
            return False

    except requests.exceptions.ConnectionError:
        print("❌ 连接失败 - 请确保服务已启动 (python main.py)")
        return False
    except Exception as e:
        print(f"❌ 异常: {e}")
        return False


def run_all_tests():
    """运行所有测试"""
    print("\n" + "=" * 60)
    print("   CSV导出API集成测试")
    print("=" * 60)

    results = []

    # 1. 健康检查
    results.append(("健康检查", test_health()))

    # 2. 预览功能
    results.append(("预览功能", test_preview()))

    # 3. SQL导出（需要有数据源）
    # 注意：这个测试需要你先上传了CSV文件
    # results.append(("SQL导出", test_sql_export(datasource_id=1)))

    # 4. 记录导出（需要有聊天记录）
    # 注意：这个测试需要你先创建了带查询结果的聊天记录
    # results.append(("记录导出", test_record_export(record_id=1)))

    # 汇总
    print("\n" + "=" * 60)
    print("   测试结果汇总")
    print("=" * 60)

    passed = 0
    for name, result in results:
        status = "✅ PASSED" if result else "❌ FAILED"
        print(f"  {name}: {status}")
        if result:
            passed += 1

    print(f"\n总计: {passed}/{len(results)} 通过")

    return passed == len(results)


if __name__ == "__main__":
    import sys

    # 检查命令行参数
    if len(sys.argv) > 1:
        cmd = sys.argv[1]
        if cmd == "health":
            test_health()
        elif cmd == "preview":
            test_preview()
        elif cmd == "sql":
            ds_id = int(sys.argv[2]) if len(sys.argv) > 2 else 1
            test_sql_export(ds_id)
        elif cmd == "record":
            record_id = int(sys.argv[2]) if len(sys.argv) > 2 else 1
            test_record_export(record_id)
        else:
            print(f"未知命令: {cmd}")
            print("可用命令: health, preview, sql [ds_id], record [record_id]")
    else:
        run_all_tests()
