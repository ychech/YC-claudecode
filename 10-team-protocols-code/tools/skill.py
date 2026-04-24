from pathlib import Path
from config import SKILLS_DIR

#技能加载
class SkillLoader:
    #初始化技能加载器
    def __init__(self, root: Path):
        self.root = root      # 技能文件的根目录
        self.skills = {}      # 字典：{技能名: 技能内容}
        self._load()          # 创建实例时自动加载所有技能

    #自动扫描并加载技能
    def _load(self):
        for f in self.root.rglob("SKILL.md"):  # 递归查找所有 SKILL.md 文件
            name = f.parent.name               # 用父文件夹名作为技能名
            self.skills[name] = f.read_text(encoding="utf-8")  # 读取文件内容

    #获取指定技能
    #是字典 dict 的内置方法get，优雅降级而不是异常中断
    def get(self, name):
        return self.skills.get(name, f"技能 {name} 不存在")


#创建全局实例
skill_loader = SkillLoader(SKILLS_DIR)

#对外提供的便捷函数   ↓↓↓
"""
这是一个包装函数，在技能内容前后加上醒目的标记，方便后续注入到 AI 的系统提示词中。
=== 加载技能: python-expert ===
# Python 专家技能
你是一个资深 Python 开发者...
"""
def load_skill(name: str):
    return f"\n=== 加载技能: {name} ===\n" + skill_loader.get(name)



