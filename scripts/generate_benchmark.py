import csv
import random
import datetime
from pathlib import Path

# 配置
ROW_COUNT = 1000
OUTPUT_FILE = Path(__file__).parent.parent / "backend" / "tests" / "test_data" / "sales_benchmark.csv"

# 维度数据
CITIES = ["北京", "上海", "广州", "深圳", "成都", "杭州", "武汉", "西安"]
STORE_TYPES = ["旗舰店", "加盟店", "专柜"]
CATEGORIES = ["电子产品", "家居用品", "服装", "图书"]
PRODUCTS = {
    "电子产品": ["iPhone 15", "MacBook Pro", "iPad Air", "AirPods Pro", "小米 14", "华为 Mate 60"],
    "家居用品": ["Dyson 吸尘器", "小米空气净化器", "IKEA 沙发", "智能马桶盖"],
    "服装": ["Nike 跑鞋", "Uniqlo T恤", "Zara 外套", "Adidas 卫衣"],
    "图书": ["Python编程从入门到实践", "三体", "活着", "百年孤独"]
}
SOURCES = ["线上商城", "线下门店", "分销商", "合作伙伴", None]  # 包含空值

def generate_data():
    data = []
    
    # 1. 插入"桩数据" (用于精确断言)
    # Case 1: 2024-01-01 只有一笔订单，金额固定
    data.append({
        "order_id": "ORD-20240101-0001",
        "date": "2024-01-01",
        "city": "北京",
        "store_type": "旗舰店",
        "category": "电子产品",
        "product_name": "iPhone 15",
        "unit_price": 5999.00,
        "quantity": 1,
        "total_amount": 5999.00,
        "source": "线上商城",
        "remark": "测试桩数据"
    })
    
    # Case 2: 某特定产品的高销量
    data.append({
        "order_id": "ORD-20240102-9999",
        "date": "2024-01-02",
        "city": "上海",
        "store_type": "加盟店",
        "category": "电子产品",
        "product_name": "TestItem_999",
        "unit_price": 100.00,
        "quantity": 1000,
        "total_amount": 100000.00,
        "source": "线下门店",
        "remark": "大额订单"
    })

    # 2. 生成随机数据
    start_date = datetime.date(2023, 1, 1)
    end_date = datetime.date(2024, 12, 31)
    delta_days = (end_date - start_date).days

    for i in range(ROW_COUNT - len(data)):
        date = start_date + datetime.timedelta(days=random.randint(0, delta_days))
        category = random.choice(CATEGORIES)
        product = random.choice(PRODUCTS[category])
        city = random.choice(CITIES)
        store_type = random.choice(STORE_TYPES)
        source = random.choice(SOURCES)
        
        unit_price = round(random.uniform(50, 10000), 2)
        quantity = random.randint(1, 10)
        total_amount = round(unit_price * quantity, 2)
        
        # 随机添加特殊字符到备注
        remark = ""
        if random.random() < 0.1:
            remark = '加急,配送' # 含逗号
        elif random.random() < 0.1:
            remark = '礼品"包装"' # 含引号
        elif random.random() < 0.1:
            remark = '需\n安装' # 含换行
            
        data.append({
            "order_id": f"ORD-{date.strftime('%Y%m%d')}-{str(i+1000).zfill(4)}",
            "date": date.strftime("%Y-%m-%d"),
            "city": city,
            "store_type": store_type,
            "category": category,
            "product_name": product,
            "unit_price": unit_price,
            "quantity": quantity,
            "total_amount": total_amount,
            "source": source,
            "remark": remark
        })
        
    return data

def save_csv(data):
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    
    headers = ["order_id", "date", "city", "store_type", "category", "product_name", 
               "unit_price", "quantity", "total_amount", "source", "remark"]
               
    with open(OUTPUT_FILE, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(data)
        
    print(f"Generated {len(data)} rows to {OUTPUT_FILE}")

if __name__ == "__main__":
    data = generate_data()
    save_csv(data)
