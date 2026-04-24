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

# 压缩配置
COMPACT_THRESHOLD = 2000    # token 阈值，超过触发 auto_compact
KEEP_RECENT = 3              # micro_compact 保留最近几轮 tool result
TRANSCRIPT_DIR = WORKDIR / ".transcripts"

# 系统提示
SYSTEM_PROMPT = f"""
# 环境
你在目录: {WORKDIR}下运行。
# 角色
代码专家
# 可用工具
bash, read_file, write_file, edit_file, todo,
task_create, task_update, task_list, task_get, task_delete,
background_run, background_check,
task, load_skill, compact。
# 能力提示
复杂工作使用 task_create 创建带依赖的任务图，任务持久化到磁盘。
简单清单使用 todo 工具制定计划。
耗时长操作（npm install, pytest, docker build）使用 background_run 丢到后台执行，不阻塞。
后台任务完成后会自动通知你结果。
复杂任务请使用 task 工具委派子代理执行。
需要专业知识时，请使用 load_skill 加载技能。
上下文过长时可使用 compact 工具手动压缩对话。
"""
