"""
工具定义模块
---------------
把项目中所有可调用的工具，按照 OpenAI Function Calling 的格式定义成 JSON Schema。
LLM 看到这些定义后，就知道：
  1. 有哪些工具可以用
  2. 每个工具是干什么的（description）
  3. 调用时需要传什么参数（properties + required）

返回给 API 时，作为 tools 参数传入：
    client.chat.completions.create(..., tools=PARENT_TOOLS)
"""

# ==================== 基础工具 ====================
# 主代理和子代理都能用的工具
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
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "limit": {"type": "integer", "description": "限制读取行数（可选）"}
                },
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
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "content": {"type": "string", "description": "文件内容"}
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "编辑文件（文本替换）",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "old_text": {"type": "string", "description": "要替换的旧文本"},
                    "new_text": {"type": "string", "description": "替换成的新文本"}
                },
                "required": ["path", "old_text", "new_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "todo",
            "description": "更新单次会话内的任务清单（内存，不持久化）。适合快速制定临时计划。",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "description": "任务数组，每次传入完整列表",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string", "description": "任务唯一标识"},
                                "text": {"type": "string", "description": "任务内容"},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "done"], "description": "任务状态"}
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
            "description": "加载专业知识技能（从 skills/ 目录读取 SKILL.md）",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "技能名称（对应 skills/ 下的子目录名）"}},
                "required": ["name"]
            }
        }
    }
]

# 子代理可用的工具（与基础工具相同）
CHILD_TOOLS = BASE_TOOLS


# ==================== 队友通信工具（仅队友可用）====================
# 队友在独立线程中运行，需要通过 send 工具与其他队友/领导通信
TEAMMATE_SEND_TOOL = {
    "type": "function",
    "function": {
        "name": "team_send",
        "description": "向团队中的另一名成员发送消息",
        "parameters": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "接收者名称"},
                "content": {"type": "string", "description": "消息内容"},
                "msg_type": {"type": "string", "description": "消息类型（message/broadcast）", "enum": ["message", "broadcast"]}
            },
            "required": ["to", "content"]
        }
    }
}

# ==================== 自治工具（s11，队友 + 主代理共用）====================
# 认领任务：队友从任务看板认领无人做的任务
CLAIM_TASK_TOOL = {
    "type": "function",
    "function": {
        "name": "claim_task",
        "description": "从任务看板认领一个无人做且未被阻塞的任务。认领后设置 owner 并将状态改为 in_progress。",
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "要认领的任务ID"}
            },
            "required": ["task_id"]
        }
    }
}

# idle 工具：队友主动进入空闲等待状态
IDLE_TOOL = {
    "type": "function",
    "function": {
        "name": "idle",
        "description": "当你当前没有紧急工作时调用此工具进入空闲状态。空闲期间系统会自动检查新消息和可认领的任务，有新事件时会唤醒你继续工作。",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    }
}

# 队友可用的完整工具集 = 基础工具 + 发消息 + 协议工具 + 自治工具
TEAMMATE_TOOLS = CHILD_TOOLS + [TEAMMATE_SEND_TOOL, CLAIM_TASK_TOOL, IDLE_TOOL] + [
    {
        "type": "function",
        "function": {
            "name": "shutdown_response",
            "description": "响应领导发来的关机请求。收到 shutdown_request 消息后使用此工具回复批准或拒绝。",
            "parameters": {
                "type": "object",
                "properties": {
                    "request_id": {"type": "string", "description": "对应的请求ID"},
                    "approve": {"type": "boolean", "description": "True=批准关机，False=拒绝"},
                    "reason": {"type": "string", "description": "拒绝原因（可选）"}
                },
                "required": ["request_id", "approve"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "plan_request",
            "description": "向领导提交计划审批请求。描述你要执行的计划，等待领导通过 plan_response 审批。",
            "parameters": {
                "type": "object",
                "properties": {
                    "plan": {"type": "string", "description": "计划内容描述"}
                },
                "required": ["plan"]
            }
        }
    }
]


# ==================== 任务图工具（s07）====================
# 持久化到磁盘的结构化任务管理，支持依赖关系
TASK_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "task_create",
            "description": "创建新任务并持久化到磁盘（.tasks/task_N.json）。返回任务 ID。",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "任务标题"},
                    "description": {"type": "string", "description": "任务详细描述（可选）"}
                },
                "required": ["subject"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "task_update",
            "description": "更新任务状态、依赖关系、负责人等。完成一个任务会自动解除其他任务对它的依赖。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "任务ID"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed"], "description": "新状态"},
                    "add_blocked_by": {"type": "array", "items": {"type": "integer"}, "description": "添加前置依赖任务ID（这些任务必须先完成）"},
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
            "description": "列出所有任务，显示状态、依赖关系和分类汇总（可执行/被阻塞/已完成）。",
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
            "description": "获取单个任务的详细信息（完整 JSON）。",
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
            "description": "删除任务（从磁盘移除对应的 JSON 文件）。",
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


# ==================== 后台任务工具（s08）====================
# 将耗时操作丢到守护线程执行，不阻塞 Agent 主循环
BACKGROUND_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "background_run",
            "description": "在后台线程运行命令（不阻塞主循环），适合 npm install、pytest、docker build 等耗时操作。任务完成后会自动通知 agent。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的 shell 命令"}
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "background_check",
            "description": "查看后台任务状态。不传 task_id 则查看所有任务。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "任务ID（可选，不传则查看全部）"}
                },
                "required": []
            }
        }
    }
]


# ==================== 团队管理工具（s09）====================
# 创建队友、发送消息、查看收件箱等
TEAM_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "team_spawn",
            "description": "创建新队友并启动其独立 agent loop。队友会在后台线程中运行，拥有自己的工作上下文和工具集。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "队友名称（唯一标识）"},
                    "role": {"type": "string", "description": "角色描述，如 coder、tester、reviewer"},
                    "prompt": {"type": "string", "description": "给队友的初始指令/任务描述"}
                },
                "required": ["name", "role", "prompt"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "team_send",
            "description": "向指定队友发送消息。消息会写入对方的 JSONL 收件箱，对方在下一轮 LLM 调用前自动读取。",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "接收者名称"},
                    "content": {"type": "string", "description": "消息内容"}
                },
                "required": ["to", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "team_broadcast",
            "description": "向团队内除自己外的所有成员广播消息。",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "广播内容"}
                },
                "required": ["content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "team_inbox",
            "description": "读取并清空指定队友（或自己）的收件箱。不传 name 则默认读取 lead 的收件箱。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "队友名称（可选，默认 lead）"}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "team_list",
            "description": "列出团队名册和所有队友的当前状态。",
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
            "name": "team_shutdown",
            "description": "请求指定队友优雅关闭（设置停止标志，队友完成当前轮次后退出）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "队友名称"}
                },
                "required": ["name"]
            }
        }
    }
]


# ==================== 协议工具（s10）====================
# 团队协议：shutdown + plan approval，统一的 request-response 模式
PROTOCOL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "shutdown_request",
            "description": "向指定队友发起优雅关机请求。队友会收到 shutdown_request 消息，通过 shutdown_response 工具回复批准或拒绝。",
            "parameters": {
                "type": "object",
                "properties": {
                    "teammate_name": {"type": "string", "description": "目标队友名称"}
                },
                "required": ["teammate_name"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "shutdown_response",
            "description": "响应关机请求。收到 shutdown_request 消息后使用此工具回复。",
            "parameters": {
                "type": "object",
                "properties": {
                    "request_id": {"type": "string", "description": "对应的请求ID"},
                    "approve": {"type": "boolean", "description": "True=批准关机，False=拒绝"},
                    "reason": {"type": "string", "description": "拒绝原因（可选）"}
                },
                "required": ["request_id", "approve"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "plan_request",
            "description": "向领导提交计划审批请求。领导收到后会通过 plan_response 工具审批。",
            "parameters": {
                "type": "object",
                "properties": {
                    "plan": {"type": "string", "description": "计划内容描述"}
                },
                "required": ["plan"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "plan_response",
            "description": "审批队友提交的计划。收到 plan_request 消息后使用此工具回复批准或拒绝。",
            "parameters": {
                "type": "object",
                "properties": {
                    "request_id": {"type": "string", "description": "对应的计划请求ID"},
                    "approve": {"type": "boolean", "description": "True=批准，False=拒绝"},
                    "feedback": {"type": "string", "description": "审批反馈/修改建议（可选）"}
                },
                "required": ["request_id", "approve"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "protocol_list",
            "description": "列出所有协议请求的状态（关机请求和计划审批）。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    }
]


# ==================== 主代理专用工具 ====================
# 只有主代理能用，子代理没有的特权工具
PARENT_TOOLS = BASE_TOOLS + TASK_TOOLS + BACKGROUND_TOOLS + TEAM_TOOLS + PROTOCOL_TOOLS + [CLAIM_TASK_TOOL] + [
    {
        "type": "function",
        "function": {
            "name": "compact",
            "description": "手动压缩对话上下文：保存完整对话到磁盘（.transcripts/），并用 LLM 生成摘要替换当前上下文。",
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
            "description": "委派子代理执行复杂任务。子代理有独立的上下文和工具集，返回精简结果。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_prompt": {"type": "string", "description": "交给子代理的具体任务描述"}
                },
                "required": ["task_prompt"]
            }
        }
    }
]
