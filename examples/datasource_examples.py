"""
数据源抽象层使用示例

演示如何使用统一的数据源接口处理CSV和SQL数据库
"""

import sys
from pathlib import Path

# 添加路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.core.datasource_interface import DataSourceMetadata, DataSourceType
from backend.core.datasource_factory import DataSourceRegistry, create_datasource


def example_csv_datasource():
    """示例1: CSV数据源（使用DuckDB）"""
    print("\n" + "=" * 60)
    print("示例1: CSV数据源（基于DuckDB）")
    print("=" * 60)

    # 创建示例CSV文件
    csv_file = Path(__file__).parent / "sample_data.csv"
    csv_content = """id,name,age,city,salary
1,Alice,28,北京,10000
2,Bob,32,上海,15000
3,Charlie,25,深圳,12000
4,Diana,30,广州,13000
5,Eve,27,杭州,11000
"""
    csv_file.write_text(csv_content, encoding='utf-8')
    print(f"✓ 创建示例CSV文件: {csv_file}")

    # 定义数据源元数据
    metadata = DataSourceMetadata(
        id="csv_employees",
        name="员工数据CSV",
        type=DataSourceType.CSV,
        connection_config={
            "file_path": str(csv_file),
            "encoding": "utf-8",
            "delimiter": ",",
            "has_header": True,
        },
        description="员工基础信息",
        tags=["csv", "employees", "demo"]
    )

    # 创建数据源并连接
    ds = create_datasource(metadata, auto_connect=True)
    print(f"✓ 数据源创建成功: {ds}")

    # 获取Schema
    print("\n--- 获取表Schema ---")
    tables = ds.get_tables()
    for table in tables:
        print(f"\n表名: {table.name}")
        print(f"行数: {table.row_count}")
        print(f"列数: {len(table.columns)}")
        print("\n列信息:")
        for col in table.columns:
            print(f"  - {col.name}: {col.data_type.value} (样本值: {col.sample_values})")

    # 执行SQL查询（DuckDB支持完整SQL）
    print("\n--- 执行SQL查询 ---")

    # 查询1: 简单查询
    result1 = ds.execute_query("SELECT * FROM sample_data WHERE age > 27")
    print(f"\n查询1: 年龄>27的员工 ({result1.execution_time_ms:.2f}ms)")
    for row in result1.data:
        print(f"  {row}")

    # 查询2: 聚合查询
    result2 = ds.execute_query("""
        SELECT city, AVG(salary) as avg_salary, COUNT(*) as employee_count
        FROM sample_data
        GROUP BY city
        ORDER BY avg_salary DESC
    """)
    print(f"\n查询2: 各城市平均工资 ({result2.execution_time_ms:.2f}ms)")
    for row in result2.data:
        print(f"  {row['city']}: ¥{row['avg_salary']:.2f} ({row['employee_count']}人)")

    # 查询3: 参数化查询（防止SQL注入）
    result3 = ds.execute_query(
        "SELECT * FROM sample_data WHERE salary > :min_salary",
        params={"min_salary": 12000}
    )
    print(f"\n查询3: 工资>12000的员工 ({result3.execution_time_ms:.2f}ms)")
    for row in result3.data:
        print(f"  {row['name']}: ¥{row['salary']}")

    # 获取样本数据
    print("\n--- 获取样本数据 ---")
    sample = ds.get_sample_data("sample_data", limit=3)
    print(f"前3行数据:")
    for row in sample.data:
        print(f"  {row}")

    # 生成LLM描述
    print("\n--- 生成LLM可读Schema ---")
    llm_schema = ds.get_all_schemas_text(format="llm")
    print(llm_schema)

    # 断开连接
    ds.disconnect()
    print("\n✓ 数据源断开")

    # 清理
    csv_file.unlink()
    print("✓ 清理示例文件")


def example_multi_csv_join():
    """示例2: 多CSV文件JOIN查询"""
    print("\n" + "=" * 60)
    print("示例2: 多CSV文件JOIN（DuckDB特性）")
    print("=" * 60)

    # 创建订单CSV
    orders_file = Path(__file__).parent / "orders.csv"
    orders_content = """order_id,customer_id,product,amount
1,1,Laptop,5000
2,2,Phone,3000
3,1,Mouse,100
4,3,Keyboard,300
"""
    orders_file.write_text(orders_content, encoding='utf-8')

    # 创建客户CSV
    customers_file = Path(__file__).parent / "customers.csv"
    customers_content = """customer_id,customer_name,vip_level
1,Alice,Gold
2,Bob,Silver
3,Charlie,Bronze
"""
    customers_file.write_text(customers_content, encoding='utf-8')

    print("✓ 创建示例文件: orders.csv, customers.csv")

    # 定义多文件数据源
    metadata = DataSourceMetadata(
        id="csv_multi",
        name="订单+客户数据",
        type=DataSourceType.CSV,
        connection_config={
            "files": [
                {"path": str(orders_file), "table_name": "orders"},
                {"path": str(customers_file), "table_name": "customers"},
            ],
            "encoding": "utf-8",
        },
        description="订单和客户多表数据"
    )

    ds = create_datasource(metadata, auto_connect=True)
    print(f"✓ 数据源创建成功: {ds}")

    # 执行JOIN查询
    print("\n--- JOIN查询 ---")
    result = ds.execute_query("""
        SELECT
            o.order_id,
            c.customer_name,
            c.vip_level,
            o.product,
            o.amount
        FROM orders o
        JOIN customers c ON o.customer_id = c.customer_id
        ORDER BY o.amount DESC
    """)

    print(f"订单明细 ({result.execution_time_ms:.2f}ms):")
    for row in result.data:
        print(f"  订单{row['order_id']}: {row['customer_name']}({row['vip_level']}) - {row['product']} ¥{row['amount']}")

    # 聚合分析
    print("\n--- 聚合分析 ---")
    result2 = ds.execute_query("""
        SELECT
            c.vip_level,
            SUM(o.amount) as total_amount,
            COUNT(o.order_id) as order_count
        FROM orders o
        JOIN customers c ON o.customer_id = c.customer_id
        GROUP BY c.vip_level
        ORDER BY total_amount DESC
    """)

    print("VIP等级消费统计:")
    for row in result2.data:
        print(f"  {row['vip_level']}: ¥{row['total_amount']} ({row['order_count']}单)")

    ds.disconnect()

    # 清理
    orders_file.unlink()
    customers_file.unlink()
    print("\n✓ 清理完成")


def example_sql_datasource():
    """示例3: SQL数据库数据源（需要实际数据库）"""
    print("\n" + "=" * 60)
    print("示例3: SQL数据库数据源（SQLite演示）")
    print("=" * 60)

    # 使用SQLite作为演示（无需额外安装）
    import sqlite3
    db_file = Path(__file__).parent / "demo.db"

    # 创建示例数据库
    conn = sqlite3.connect(db_file)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT,
            price REAL,
            stock INTEGER
        )
    """)

    products = [
        (1, "Laptop", "Electronics", 5000.0, 50),
        (2, "Phone", "Electronics", 3000.0, 100),
        (3, "Desk", "Furniture", 800.0, 30),
        (4, "Chair", "Furniture", 300.0, 60),
    ]
    cursor.executemany("INSERT OR REPLACE INTO products VALUES (?, ?, ?, ?, ?)", products)
    conn.commit()
    conn.close()

    print(f"✓ 创建示例SQLite数据库: {db_file}")

    # 创建数据源
    metadata = DataSourceMetadata(
        id="sqlite_demo",
        name="产品数据库",
        type=DataSourceType.SQLITE,
        connection_config={
            "database_path": str(db_file),
        },
        description="产品信息数据库"
    )

    ds = create_datasource(metadata, auto_connect=True)
    print(f"✓ 数据源创接成功: {ds}")

    # 获取Schema
    print("\n--- 数据库Schema ---")
    tables = ds.get_tables()
    for table in tables:
        print(f"\n表: {table.name}")
        for col in table.columns:
            pk_mark = " [主键]" if col.primary_key else ""
            print(f"  - {col.name}: {col.data_type.value} ({col.native_type}){pk_mark}")

    # 查询数据
    print("\n--- 查询数据 ---")
    result = ds.execute_query("""
        SELECT category, SUM(price * stock) as total_value
        FROM products
        GROUP BY category
        ORDER BY total_value DESC
    """)

    print("各类别库存总价值:")
    for row in result.data:
        print(f"  {row['category']}: ¥{row['total_value']:,.2f}")

    # 测试参数化查询
    result2 = ds.execute_query(
        "SELECT * FROM products WHERE price > :min_price AND stock > :min_stock",
        params={"min_price": 1000, "min_stock": 40}
    )
    print(f"\n高价高库存产品 ({result2.row_count}个):")
    for row in result2.data:
        print(f"  {row['name']}: ¥{row['price']} (库存: {row['stock']})")

    ds.disconnect()

    # 清理
    db_file.unlink()
    print("\n✓ 清理完成")


def example_datasource_registry():
    """示例4: 数据源注册和管理"""
    print("\n" + "=" * 60)
    print("示例4: 数据源注册中心")
    print("=" * 60)

    # 查看注册的数据源类型
    print("已注册的数据源类型:")
    for ds_type in DataSourceRegistry.get_registered_types():
        print(f"  - {ds_type.code}: {ds_type.display_name} ({ds_type.category})")

    # 查看注册中心统计
    print("\n注册中心统计:")
    stats = DataSourceRegistry.get_stats()
    for key, value in stats.items():
        print(f"  {key}: {value}")

    # 创建并缓存多个数据源
    print("\n创建并缓存数据源...")

    csv_file = Path(__file__).parent / "test.csv"
    csv_file.write_text("id,value\n1,100\n2,200", encoding='utf-8')

    metadata = DataSourceMetadata(
        id="test_csv",
        name="测试CSV",
        type=DataSourceType.CSV,
        connection_config={"file_path": str(csv_file)}
    )

    ds = create_datasource(metadata, auto_connect=True, use_cache=True)
    print(f"✓ 创建数据源: {ds.metadata.id}")

    # 从缓存获取
    ds_cached = DataSourceRegistry.get_datasource("test_csv")
    print(f"✓ 从缓存获取: {ds_cached is not None}")
    print(f"✓ 是同一个实例: {ds is ds_cached}")

    # 查看缓存的数据源
    print(f"\n当前缓存的数据源: {DataSourceRegistry.get_cached_datasource_ids()}")

    # 清理
    DataSourceRegistry.clear_cache()
    csv_file.unlink()
    print("✓ 清理完成")


def main():
    """运行所有示例"""
    print("\n" + "=" * 60)
    print("数据源抽象层 - 使用示例")
    print("=" * 60)

    try:
        # 示例1: CSV单文件
        example_csv_datasource()

        # 示例2: CSV多文件JOIN
        example_multi_csv_join()

        # 示例3: SQL数据库
        example_sql_datasource()

        # 示例4: 注册中心
        example_datasource_registry()

        print("\n" + "=" * 60)
        print("✓ 所有示例运行成功！")
        print("=" * 60)

    except Exception as e:
        print(f"\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
