BASE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "执行终端命令",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文件内容",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "limit": {"type": "integer"}},
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "写入文件",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "编辑文件",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
                "required": ["path", "old_text", "new_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "todo",
            "description": "更新任务列表，传入完整的任务数组（单次会话内快速清单）",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "text": {"type": "string"},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "done"]}
                            },
                            "required": ["id", "text"]
                        }
                    }
                },
                "required": ["items"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "加载技能",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"]
            }
        }
    }
]

CHILD_TOOLS = BASE_TOOLS

TASK_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "task_create",
            "description": "创建新任务，持久化到磁盘",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "任务标题"},
                    "description": {"type": "string", "description": "任务描述"}
                },
                "required": ["subject"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "task_update",
            "description": "更新任务状态、依赖、负责人等",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "任务ID"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed"], "description": "新状态"},
                    "add_blocked_by": {"type": "array", "items": {"type": "integer"}, "description": "添加前置依赖任务ID"},
                    "remove_blocked_by": {"type": "array", "items": {"type": "integer"}, "description": "移除前置依赖任务ID"},
                    "owner": {"type": "string", "description": "负责人"},
                    "description": {"type": "string", "description": "任务描述"}
                },
                "required": ["task_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "task_list",
            "description": "列出所有任务，显示依赖关系和状态汇总",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "task_get",
            "description": "获取单个任务的详细信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "任务ID"}
                },
                "required": ["task_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "task_delete",
            "description": "删除任务",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "任务ID"}
                },
                "required": ["task_id"]
            }
        }
    }
]

PARENT_TOOLS = BASE_TOOLS + TASK_TOOLS + [
    {
        "type": "function",
        "function": {
            "name": "compact",
            "description": "手动压缩对话上下文：保存完整对话到磁盘，并用 LLM 生成摘要替换当前上下文",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "task",
            "description": "子代理任务",
            "parameters": {
                "type": "object",
                "properties": {"task_prompt": {"type": "string"}},
                "required": ["task_prompt"]
            }
        }
    }
]
