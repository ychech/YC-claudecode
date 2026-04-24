import subprocess
from pathlib import Path
from config import WORKDIR

def safe_path(p: str) -> Path:
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"禁止访问外部路径: {p}")
    return path

def run_bash(command: str):
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).strip() or "(无输出)"
    except Exception as e:
        return f"执行失败: {e}"

def run_read_file(path: str, limit=None):
    p = safe_path(path)
    if not p.exists():
        return "文件不存在"
    if limit:
        lines = p.read_text(encoding="utf-8").splitlines()[:limit]
        return "\n".join(lines)
    return p.read_text(encoding="utf-8")

def run_write_file(path: str, content: str):
    p = safe_path(path)
    p.parent.mkdir(exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"已写入: {path}"

def run_edit_file(path: str, old_text: str, new_text: str):
    p = safe_path(path)
    content = p.read_text(encoding="utf-8")
    if old_text not in content:
        return "未找到要替换的内容"
    new_content = content.replace(old_text, new_text)
    p.write_text(new_content, encoding="utf-8")
    return f"已修改: {path}"