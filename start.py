#!/usr/bin/env python
"""
LangGraph SQLBot 一键启动脚本

使用方式:
    # 方式1: 直接运行
    python start.py
    
    # 方式2: 带参数运行
    python start.py --port 8000 --reload
    
    # 方式3: 使用本地模型
    python start.py --llm ollama --model llama3
    
服务启动后访问:
    - API文档: http://localhost:8000/docs
    - 健康检查: http://localhost:8000/health
"""
import os
import sys
import argparse
from pathlib import Path

# 确保项目根目录在路径中
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))


def check_env():
    """检查环境配置"""
    env_file = project_root / ".env"
    
    if not env_file.exists():
        print("⚠️  未找到 .env 文件，正在创建...")
        
        # 创建默认 .env
        default_env = """# LangGraph SQLBot 配置

# LLM配置 (必需)
# 支持: openai, ollama, tongyi, azure, zhipu, deepseek
LLM_TYPE=openai
OPENAI_API_KEY=your-api-key-here
OPENAI_MODEL=gpt-4o-mini
OPENAI_API_BASE=https://api.openai.com/v1

# Ollama配置 (本地模型)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3

# 其他配置
SECRET_KEY=your-secret-key-change-this
DEBUG=true
LANGGRAPH_VERBOSE=true
LOG_LEVEL=INFO
"""
        with open(env_file, 'w', encoding='utf-8') as f:
            f.write(default_env)
        
        print(f"✅ 已创建 .env 文件: {env_file}")
        print("📝 请编辑 .env 文件，填入您的 API 密钥")
        print()
        return False
    
    # 加载环境变量
    try:
        from dotenv import load_dotenv
        load_dotenv(env_file)
    except ImportError:
        print("⚠️  请安装 python-dotenv: pip install python-dotenv")
        return False
    
    # 检查必要的环境变量
    api_key = os.getenv("OPENAI_API_KEY", "")
    llm_type = os.getenv("LLM_TYPE", "openai")
    
    if llm_type == "openai" and (not api_key or api_key == "your-api-key-here"):
        print("❌ 错误: 请在 .env 文件中设置有效的 OPENAI_API_KEY")
        return False
    
    return True


def main():
    parser = argparse.ArgumentParser(description="LangGraph SQLBot 启动脚本")
    parser.add_argument("--host", default="0.0.0.0", help="服务器地址")
    parser.add_argument("--port", type=int, default=8000, help="服务器端口")
    parser.add_argument("--reload", action="store_true", help="开启热重载")
    parser.add_argument("--llm", choices=["openai", "ollama", "tongyi", "azure", "zhipu", "deepseek"],
                       help="LLM类型")
    parser.add_argument("--model", help="模型名称")
    parser.add_argument("--check", action="store_true", help="只检查配置，不启动服务")
    args = parser.parse_args()
    
    # 设置LLM类型
    if args.llm:
        os.environ["LLM_TYPE"] = args.llm
    if args.model:
        if args.llm == "ollama":
            os.environ["OLLAMA_MODEL"] = args.model
        else:
            os.environ["OPENAI_MODEL"] = args.model
    
    print("=" * 50)
    print("🚀 LangGraph SQLBot")
    print("=" * 50)
    print()
    
    # 检查环境
    if not check_env():
        print()
        print("💡 提示: 编辑 .env 文件后重新运行此脚本")
        sys.exit(1)
    
    if args.check:
        print("✅ 配置检查通过")
        sys.exit(0)
    
    # 显示配置信息
    llm_type = os.getenv("LLM_TYPE", "openai")
    if llm_type == "ollama":
        model = os.getenv("OLLAMA_MODEL", "llama3")
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        print(f"🤖 LLM: Ollama ({model}) @ {base_url}")
    else:
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        print(f"🤖 LLM: {llm_type.upper()} ({model})")
    
    print(f"🌐 服务地址: http://{args.host}:{args.port}")
    print(f"📚 API文档: http://localhost:{args.port}/docs")
    print()
    print("-" * 50)
    print()
    
    # 启动服务器
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()









