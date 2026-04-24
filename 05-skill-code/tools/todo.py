class TodoManager:
    def __init__(self):
        self.items = []

    def update(self, items: list) -> str:
        in_progress = 0
        valid = []
        for it in items:
            status = it.get("status", "pending")
            if status == "in_progress":
                in_progress += 1
            valid.append({
                "id": it["id"],
                "text": it["text"],
                "status": status
            })
        if in_progress > 1:
            raise ValueError("只能有一个进行中任务")
        self.items = valid
        return self.render()

    def render(self):
        lines = ["\n📋 任务列表:"]
        for it in self.items:
            icon = {"done": "[x]", "in_progress": "[>]", "pending": "[ ]"}.get(it["status"], "[ ]")
            lines.append(f"{icon} {it['text']}")
        return "\n".join(lines)

TODO = TodoManager()