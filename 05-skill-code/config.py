# 配置文件
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# API
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-chat"

# 路径
WORKDIR = Path.cwd()
SKILLS_DIR = WORKDIR / "skills"

# 系统提示
SYSTEM_PROMPT = f"""
# 环境
你在目录: {WORKDIR}下运行。
# 角色
代码专家
# 可用工具
bash, read_file, write_file, edit_file, todo, task, load_skill。
# 能力提示
请先使用 todo 工具制定计划，再一步步执行。
复杂任务请使用 task 工具委派子代理执行。
需要专业知识时，请使用 load_skill 加载技能。
同一时间只能有一个任务 in_progress
"""
