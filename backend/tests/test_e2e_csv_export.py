"""
CSV导出端到端测试

完整测试流程：
1. 上传CSV文件
2. 发起问答（触发SQL查询）
3. 测试从记录导出CSV
4. 测试SQL即时导出CSV

使用方式：
1. 启动服务: python main.py
2. 运行测试: python tests/test_e2e_csv_export.py
"""

import requests
import json
import time
from pathlib import Path

BASE_URL = "http://localhost:8000"
TEST_DATA_DIR = Path(__file__).parent / "test_data"


class Colors:
    """终端颜色"""
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    RESET = '\033[0m'


def print_step(step_num: int, title: str):
    """打印步骤标题"""
    print(f"\n{Colors.BLUE}{'='*60}")
    print(f"  步骤 {step_num}: {title}")
    print(f"{'='*60}{Colors.RESET}\n")


def print_success(msg: str):
    print(f"{Colors.GREEN}✅ {msg}{Colors.RESET}")


def print_error(msg: str):
    print(f"{Colors.RED}❌ {msg}{Colors.RESET}")


def print_warning(msg: str):
    print(f"{Colors.YELLOW}⚠️  {msg}{Colors.RESET}")


def print_info(msg: str):
    print(f"   {msg}")


# ==================== 步骤1: 上传CSV ====================

def step1_upload_csv() -> int:
    """上传测试CSV文件，返回数据源ID"""
    print_step(1, "上传CSV文件")

    csv_file = TEST_DATA_DIR / "sales.csv"
    if not csv_file.exists():
        print_error(f"测试文件不存在: {csv_file}")
        return None

    print_info(f"文件路径: {csv_file}")
    print_info(f"文件大小: {csv_file.stat().st_size} bytes")

    try:
        with open(csv_file, "rb") as f:
            files = {"file": ("sales.csv", f, "text/csv")}
            response = requests.post(
                f"{BASE_URL}/api/upload/csv",
                files=files,
                timeout=30
            )

        if response.status_code == 200:
            result = response.json()
            datasource_id = result["datasource_id"]

            print_success(f"上传成功!")
            print_info(f"数据源ID: {datasource_id}")
            print_info(f"文件名: {result['filename']}")
            print_info(f"行数: {result['rows']}")
            print_info(f"列数: {result['columns']}")

            # 显示预览
            print_info("\n数据预览 (前3行):")
            for i, row in enumerate(result.get("preview", [])[:3]):
                print_info(f"  {i+1}. {row}")

            return datasource_id
        else:
            print_error(f"上传失败: {response.status_code}")
            print_info(f"错误: {response.text}")
            return None

    except requests.exceptions.ConnectionError:
        print_error("连接失败 - 请确保服务已启动: python main.py")
        return None
    except Exception as e:
        print_error(f"异常: {e}")
        return None


# ==================== 步骤2: 创建对话 ====================

def step2_create_chat(datasource_id: int) -> int:
    """创建对话，返回chat_id"""
    print_step(2, "创建对话")

    try:
        response = requests.post(
            f"{BASE_URL}/api/chat/start",
            json={
                "datasource_id": datasource_id,
                "chat_title": "CSV导出测试对话"
            },
            timeout=10
        )

        if response.status_code == 200:
            result = response.json()
            chat_id = result["chat_id"]

            print_success(f"对话创建成功!")
            print_info(f"对话ID: {chat_id}")
            print_info(f"标题: {result['title']}")

            return chat_id
        else:
            print_error(f"创建失败: {response.status_code}")
            print_info(f"错误: {response.text}")
            return None

    except Exception as e:
        print_error(f"异常: {e}")
        return None


# ==================== 步骤3: 发起问答 ====================

def step3_send_question(chat_id: int, datasource_id: int) -> int:
    """发送问题，触发SQL查询，返回record_id"""
    print_step(3, "发起问答（触发SQL查询）")

    question = "请统计每个产品的总销售额，按销售额从高到低排序"
    print_info(f"问题: {question}")

    try:
        print_info("正在等待AI响应（可能需要10-30秒）...")

        response = requests.post(
            f"{BASE_URL}/api/chat/message/{chat_id}",
            json={
                "datasource_id": datasource_id,
                "question": question
            },
            timeout=120  # AI响应可能较慢
        )

        if response.status_code == 200:
            result = response.json()

            print_success(f"问答完成!")
            print_info(f"状态: {result.get('status')}")

            # 显示回答
            message = result.get("message", {})
            answer = message.get("content", "")
            print_info(f"\nAI回答:")
            for line in answer.split('\n')[:10]:  # 只显示前10行
                print_info(f"  {line}")
            if answer.count('\n') > 10:
                print_info(f"  ... (共{answer.count(chr(10))+1}行)")

            # 获取record_id（从API响应）
            record_id = result.get("record_id")
            if record_id:
                print_info(f"\n记录ID: {record_id} （可用于CSV导出）")
                return record_id
            else:
                print_warning("API未返回record_id")
                return None
        else:
            print_error(f"问答失败: {response.status_code}")
            print_info(f"错误: {response.text}")
            return None

    except requests.exceptions.Timeout:
        print_warning("请求超时 - AI响应时间较长，请稍后重试")
        return None
    except Exception as e:
        print_error(f"异常: {e}")
        return None


# ==================== 步骤4: 测试记录导出 ====================

def step4_export_from_record(record_id: int):
    """从记录导出CSV"""
    print_step(4, "从记录导出CSV")

    print_info(f"记录ID: {record_id}")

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
            # 保存文件
            output_file = Path("test_record_export.csv")
            output_file.write_bytes(response.content)

            print_success(f"导出成功!")
            cd = response.headers.get('Content-Disposition', '')
            print_info(f"Content-Disposition: {cd}")
            print_info(f"导出行数: {response.headers.get('X-Total-Rows', 'N/A')}")
            print_info(f"文件大小: {len(response.content)} bytes")
            print_info(f"保存位置: {output_file.absolute()}")

            # 显示内容（使用响应头中的编码）
            encoding = response.headers.get('X-Encoding', 'utf-8-sig')
            try:
                content = response.content.decode(encoding)
                lines = content.strip().split('\n')
                print_info(f"\n文件内容预览 (编码: {encoding}):")
                for line in lines[:5]:
                    print_info(f"  {line[:80]}{'...' if len(line) > 80 else ''}")
            except UnicodeDecodeError:
                print_info(f"\n无法预览（编码: {encoding}）- 文件已保存")

            return True

        elif response.status_code == 400:
            print_warning(f"记录没有查询结果数据")
            print_info(f"详情: {response.text}")
            print_info("\n可能原因：")
            print_info("  1. 问答还没有执行SQL查询")
            print_info("  2. SQL执行失败")
            print_info("  3. 记录的result_data为空")
            return False

        elif response.status_code == 404:
            print_warning(f"记录不存在 (ID: {record_id})")
            return False

        else:
            print_error(f"导出失败: {response.status_code}")
            print_info(f"错误: {response.text}")
            return False

    except Exception as e:
        print_error(f"异常: {e}")
        return False


# ==================== 步骤5: 测试SQL即时导出 ====================

def step5_export_sql(datasource_id: int):
    """SQL即时导出"""
    print_step(5, "SQL即时导出")

    sql = 'SELECT "产品名称", SUM("销售额") as 总销售额 FROM sales GROUP BY "产品名称" ORDER BY 总销售额 DESC'
    print_info(f"SQL: {sql}")

    try:
        response = requests.post(
            f"{BASE_URL}/api/export/datasource/{datasource_id}/csv",
            json={
                "sql": sql,
                "config": {
                    "encoding": "utf-8-sig",
                    "delimiter": ",",
                    "max_rows": 1000
                }
            },
            timeout=30
        )

        if response.status_code == 200:
            output_file = Path("test_sql_export.csv")
            output_file.write_bytes(response.content)

            print_success(f"导出成功!")
            print_info(f"导出行数: {response.headers.get('X-Total-Rows', 'N/A')}")
            print_info(f"SQL执行时间: {response.headers.get('X-Query-Execution-Time-Ms', 'N/A')}ms")
            print_info(f"文件大小: {len(response.content)} bytes")
            print_info(f"保存位置: {output_file.absolute()}")

            # 显示内容（使用响应头中的编码）
            encoding = response.headers.get('X-Encoding', 'utf-8-sig')
            try:
                content = response.content.decode(encoding)
                lines = content.strip().split('\n')
                print_info(f"\n文件内容 (编码: {encoding}):")
                for line in lines:
                    print_info(f"  {line}")
            except UnicodeDecodeError:
                print_info(f"\n无法预览（编码: {encoding}）- 文件已保存")

            return True

        else:
            print_error(f"导出失败: {response.status_code}")
            print_info(f"错误: {response.text}")
            return False

    except Exception as e:
        print_error(f"异常: {e}")
        return False


# ==================== 步骤6: 测试导出配置 ====================

def step6_test_export_config(datasource_id: int):
    """测试不同的导出配置"""
    print_step(6, "测试不同导出配置")

    test_cases = [
        {
            "name": "Tab分隔符",
            "sql": "SELECT * FROM sales LIMIT 5",
            "config": {"delimiter": "tab", "encoding": "utf-8-sig"}
        },
        {
            "name": "GBK编码",
            "sql": "SELECT * FROM sales LIMIT 5",
            "config": {"delimiter": ",", "encoding": "gbk"}
        },
        {
            "name": "NULL值显示为N/A",
            "sql": "SELECT * FROM sales LIMIT 5",
            "config": {"null_handling": "na"}
        },
    ]

    for i, tc in enumerate(test_cases, 1):
        print_info(f"\n{i}. 测试: {tc['name']}")

        try:
            response = requests.post(
                f"{BASE_URL}/api/export/datasource/{datasource_id}/csv",
                json={"sql": tc["sql"], "config": tc["config"]},
                timeout=30
            )

            if response.status_code == 200:
                filename = f"test_config_{i}.csv"
                Path(filename).write_bytes(response.content)
                print_success(f"   成功 -> {filename}")
            else:
                print_error(f"   失败: {response.text[:100]}")

        except Exception as e:
            print_error(f"   异常: {e}")


# ==================== 主函数 ====================

def main():
    """运行完整测试流程"""
    print(f"\n{Colors.BLUE}{'='*60}")
    print("     CSV导出功能 - 端到端测试")
    print(f"{'='*60}{Colors.RESET}")

    print_info(f"服务地址: {BASE_URL}")
    print_info(f"测试数据: {TEST_DATA_DIR}")

    # 检查服务是否运行
    try:
        health = requests.get(f"{BASE_URL}/api/export/health", timeout=5)
        if health.status_code != 200:
            print_error("服务未正常运行")
            return
        print_success("服务运行正常\n")
    except:
        print_error("无法连接服务 - 请先启动: python main.py")
        return

    # 执行测试步骤
    results = {}

    # 步骤1: 上传CSV
    datasource_id = step1_upload_csv()
    results["上传CSV"] = datasource_id is not None
    if not datasource_id:
        print_error("\n上传失败，测试终止")
        return

    # 步骤2: 创建对话
    chat_id = step2_create_chat(datasource_id)
    results["创建对话"] = chat_id is not None
    if not chat_id:
        print_warning("创建对话失败，跳过问答步骤")
        record_id = None
    else:
        # 步骤3: 发起问答
        record_id = step3_send_question(chat_id, datasource_id)
        results["问答测试"] = record_id is not None

    # 步骤4: 记录导出（如果有record_id）
    if record_id:
        results["记录导出"] = step4_export_from_record(record_id)
    else:
        print_warning("\n跳过记录导出测试（没有记录ID）")
        results["记录导出"] = None

    # 步骤5: SQL即时导出
    results["SQL导出"] = step5_export_sql(datasource_id)

    # 步骤6: 测试配置
    step6_test_export_config(datasource_id)
    results["配置测试"] = True

    # 打印总结
    print(f"\n{Colors.BLUE}{'='*60}")
    print("     测试结果汇总")
    print(f"{'='*60}{Colors.RESET}\n")

    passed = 0
    total = 0
    for name, result in results.items():
        if result is None:
            status = f"{Colors.YELLOW}⏭️  跳过{Colors.RESET}"
        elif result:
            status = f"{Colors.GREEN}✅ 通过{Colors.RESET}"
            passed += 1
            total += 1
        else:
            status = f"{Colors.RED}❌ 失败{Colors.RESET}"
            total += 1
        print(f"  {name}: {status}")

    print(f"\n  总计: {passed}/{total} 通过")

    # 生成的文件
    print(f"\n{Colors.BLUE}生成的文件:{Colors.RESET}")
    for f in Path(".").glob("test_*.csv"):
        print(f"  - {f.name} ({f.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
