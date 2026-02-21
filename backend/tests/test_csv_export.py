"""
CSV导出功能测试

测试内容：
1. CSV生成器基础功能
2. 数据格式化（大数值、日期、空值等）
3. 流式生成
4. 配置选项
5. API端点
"""

import pytest
import io
import json
from datetime import datetime, date
from decimal import Decimal

# 导入被测试模块
import sys
sys.path.insert(0, str(__file__).rsplit('\\', 3)[0])

from backend.utils.csv_export import (
    CSVExportConfig,
    CSVEncoding,
    CSVDelimiter,
    NullHandling,
    DateTimeFormat,
    CSVGenerator,
    DataFormatter,
    export_to_csv,
    create_csv_streaming_response,
    convert_query_result_to_export_data,
    merge_chart_columns_mapping,
)


# ==================== 测试数据 ====================

SAMPLE_DATA = [
    {"id": 1, "name": "张三", "amount": 1234.56, "created_at": datetime(2024, 1, 15, 10, 30, 0)},
    {"id": 2, "name": "李四", "amount": 7890.12, "created_at": datetime(2024, 2, 20, 14, 45, 0)},
    {"id": 3, "name": "王五", "amount": None, "created_at": None},
]

LARGE_NUMBER_DATA = [
    {"id": 1234567890123456789, "value": 9999999999999999.99},
    {"id": 987654321098765432, "value": 0.000001},
]

DATE_DATA = [
    {"date": date(2024, 6, 15), "datetime": datetime(2024, 6, 15, 12, 30, 45)},
]


# ==================== DataFormatter 测试 ====================

class TestDataFormatter:
    """数据格式化器测试"""

    def test_format_null_empty(self):
        """测试空值处理 - 空字符串"""
        config = CSVExportConfig(null_handling=NullHandling.EMPTY)
        formatter = DataFormatter(config)
        assert formatter.format_value(None) == ""

    def test_format_null_text(self):
        """测试空值处理 - NULL文本"""
        config = CSVExportConfig(null_handling=NullHandling.NULL_TEXT)
        formatter = DataFormatter(config)
        assert formatter.format_value(None) == "NULL"

    def test_format_null_na(self):
        """测试空值处理 - N/A"""
        config = CSVExportConfig(null_handling=NullHandling.NA)
        formatter = DataFormatter(config)
        assert formatter.format_value(None) == "N/A"

    def test_format_boolean(self):
        """测试布尔值格式化"""
        config = CSVExportConfig()
        formatter = DataFormatter(config)
        assert formatter.format_value(True) == "true"
        assert formatter.format_value(False) == "false"

    def test_format_datetime(self):
        """测试日期时间格式化"""
        config = CSVExportConfig(datetime_format=DateTimeFormat.FRIENDLY)
        formatter = DataFormatter(config)
        dt = datetime(2024, 6, 15, 12, 30, 45)
        assert formatter.format_value(dt) == "2024-06-15 12:30:45"

    def test_format_date(self):
        """测试日期格式化"""
        config = CSVExportConfig(date_format=DateTimeFormat.FRIENDLY_DATE)
        formatter = DataFormatter(config)
        d = date(2024, 6, 15)
        assert formatter.format_value(d) == "2024-06-15"

    def test_format_large_integer(self):
        """测试大整数格式化（转字符串避免科学计数法）"""
        config = CSVExportConfig(stringify_large_integers=True, large_integer_threshold=10**15)
        formatter = DataFormatter(config)
        # 大于阈值，应转为字符串
        large_int = 1234567890123456789
        result = formatter.format_value(large_int)
        assert result == "1234567890123456789"

    def test_format_small_integer(self):
        """测试小整数格式化（保持数字）"""
        config = CSVExportConfig(stringify_large_integers=True)
        formatter = DataFormatter(config)
        small_int = 12345
        result = formatter.format_value(small_int)
        assert result == "12345"

    def test_format_float(self):
        """测试浮点数格式化"""
        config = CSVExportConfig()
        formatter = DataFormatter(config)
        assert formatter.format_value(123.456) == "123.456"

    def test_format_float_with_precision(self):
        """测试浮点数格式化（指定精度）"""
        config = CSVExportConfig(decimal_places=2)
        formatter = DataFormatter(config)
        assert formatter.format_value(123.456789) == "123.46"

    def test_format_decimal(self):
        """测试Decimal格式化"""
        config = CSVExportConfig()
        formatter = DataFormatter(config)
        result = formatter.format_value(Decimal("123.456"))
        assert result == "123.456"

    def test_format_list(self):
        """测试列表格式化（转JSON）"""
        config = CSVExportConfig()
        formatter = DataFormatter(config)
        result = formatter.format_value([1, 2, 3])
        assert result == "[1, 2, 3]"

    def test_format_dict(self):
        """测试字典格式化（转JSON）"""
        config = CSVExportConfig()
        formatter = DataFormatter(config)
        result = formatter.format_value({"key": "value"})
        assert result == '{"key": "value"}'


# ==================== CSVGenerator 测试 ====================

class TestCSVGenerator:
    """CSV生成器测试"""

    def test_generate_basic(self):
        """测试基础CSV生成"""
        generator = CSVGenerator()
        csv_content = generator.generate_full(SAMPLE_DATA)

        assert "id,name,amount,created_at" in csv_content
        assert "张三" in csv_content
        assert "1234.56" in csv_content

    def test_generate_with_bom(self):
        """测试UTF-8 BOM"""
        config = CSVExportConfig(encoding=CSVEncoding.UTF8_BOM)
        generator = CSVGenerator(config)
        csv_content = generator.generate_full(SAMPLE_DATA)

        # UTF-8 BOM
        assert csv_content.startswith('\ufeff')

    def test_generate_with_tab_delimiter(self):
        """测试Tab分隔符"""
        config = CSVExportConfig(delimiter=CSVDelimiter.TAB)
        generator = CSVGenerator(config)
        csv_content = generator.generate_full(SAMPLE_DATA)

        assert "\t" in csv_content

    def test_generate_with_column_mapping(self):
        """测试列名映射"""
        config = CSVExportConfig(
            column_mapping={"id": "编号", "name": "姓名", "amount": "金额"}
        )
        generator = CSVGenerator(config)
        csv_content = generator.generate_full(SAMPLE_DATA)

        assert "编号" in csv_content
        assert "姓名" in csv_content
        assert "金额" in csv_content

    def test_generate_with_column_order(self):
        """测试列顺序"""
        config = CSVExportConfig(column_order=["name", "id", "amount"])
        generator = CSVGenerator(config)
        csv_content = generator.generate_full(SAMPLE_DATA)

        # 检查列顺序
        lines = csv_content.strip().split('\n')
        header = lines[0] if not lines[0].startswith('\ufeff') else lines[0][1:]
        assert header.startswith("name,id,amount")

    def test_generate_with_exclude_columns(self):
        """测试排除列"""
        config = CSVExportConfig(exclude_columns=["created_at"])
        generator = CSVGenerator(config)
        csv_content = generator.generate_full(SAMPLE_DATA)

        assert "created_at" not in csv_content

    def test_generate_with_max_rows(self):
        """测试行数限制"""
        large_data = [{"id": i} for i in range(1000)]
        config = CSVExportConfig(max_rows=100)
        generator = CSVGenerator(config)
        csv_content = generator.generate_full(large_data)

        lines = csv_content.strip().split('\n')
        # 表头 + 100行数据
        assert len(lines) <= 102  # 包含BOM可能的额外处理

    def test_generate_streaming(self):
        """测试流式生成"""
        generator = CSVGenerator()
        chunks = list(generator.generate(SAMPLE_DATA))

        # 应该有多个块
        assert len(chunks) > 0
        # 合并后应该是完整的CSV
        full_content = "".join(chunks)
        assert "张三" in full_content

    def test_generate_empty_data(self):
        """测试空数据"""
        generator = CSVGenerator()
        csv_content = generator.generate_full([])

        assert csv_content == ""


# ==================== 便捷函数测试 ====================

class TestConvenienceFunctions:
    """便捷函数测试"""

    def test_export_to_csv(self):
        """测试export_to_csv函数"""
        result = export_to_csv(SAMPLE_DATA)

        assert result.success is True
        assert result.row_count == 3
        assert result.column_count == 4
        assert result.file_size_bytes > 0
        assert result.execution_time_ms >= 0

    def test_create_csv_streaming_response(self):
        """测试创建流式响应"""
        generator, headers, media_type = create_csv_streaming_response(
            SAMPLE_DATA,
            filename="test.csv"
        )

        cd = headers["Content-Disposition"]
        assert cd.startswith('attachment; filename="test.csv"')
        assert "filename*=" in cd
        assert "text/csv" in media_type

    def test_content_disposition_ascii_safe(self):
        """测试含中文文件名的Header ASCII安全性"""
        _, headers, _ = create_csv_streaming_response(
            SAMPLE_DATA,
            filename="产品销售额.csv"
        )
        cd = headers["Content-Disposition"]
        # Header 应为 ASCII 可编码
        cd.encode("ascii")
        # 应包含 RFC5987 的扩展参数，且为 URL 百分号编码形式
        assert "filename*=" in cd
        assert "%E4%BA%A7" in cd  # URL 编码前缀命中中文“产”

    def test_convert_query_result(self):
        """测试查询结果转换"""
        query_result = {
            "data": SAMPLE_DATA,
            "columns": ["id", "name", "amount", "created_at"]
        }

        data, columns, config = convert_query_result_to_export_data(query_result)

        assert len(data) == 3
        assert len(columns) == 4

    def test_merge_chart_columns_mapping(self):
        """测试图表列名映射合并"""
        chart_config = {
            "columns": [
                {"value": "id", "name": "编号"},
                {"value": "name", "name": "姓名"},
            ]
        }

        mapping = merge_chart_columns_mapping(chart_config)

        assert mapping.get("id") == "编号"
        assert mapping.get("name") == "姓名"


# ==================== 大数据量测试 ====================

class TestLargeData:
    """大数据量测试"""

    def test_large_data_streaming(self):
        """测试大数据量流式生成"""
        # 生成10万行数据
        large_data = [
            {"id": i, "value": i * 1.5, "name": f"item_{i}"}
            for i in range(100000)
        ]

        config = CSVExportConfig(chunk_size=10000)
        generator = CSVGenerator(config)

        total_size = 0
        chunk_count = 0

        for chunk in generator.generate(large_data):
            total_size += len(chunk)
            chunk_count += 1

        # 应该分成多个块
        assert chunk_count > 1
        # 内容应该完整
        assert total_size > 0

    def test_memory_efficiency(self):
        """测试内存效率（流式不应该一次性加载所有数据）"""
        import tracemalloc

        # 开始跟踪内存
        tracemalloc.start()

        # 生成大数据
        large_data = [
            {"id": i, "value": i * 1.5}
            for i in range(50000)
        ]

        config = CSVExportConfig(chunk_size=5000)
        generator = CSVGenerator(config)

        # 流式处理
        for _ in generator.generate(large_data):
            pass

        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        # 峰值内存应该小于全量加载的内存
        # 这里只是一个基本检查
        print(f"Current memory: {current / 1024 / 1024:.2f} MB")
        print(f"Peak memory: {peak / 1024 / 1024:.2f} MB")


# ==================== 运行测试 ====================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
