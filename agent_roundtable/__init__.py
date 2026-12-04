"""agent_roundtable（圆桌）—— 多人各带自己套餐的 AI 聊天室，核心引擎。

只用标准库。模块：
  tokens        token 估算（拿不到网关 usage 时的兜底）
  budget        房间 / 席位预算，三阶段：open → converging → closed
  context       每次调用的上下文裁剪（置顶 + 最近若干条，硬上限）
  seats         席位接口；MockSeat（测试）、GatewaySeat（OpenAI 兼容网关，如本机 magpie）
  room          房间状态机：盲答 → 讨论 → 收束 → 终答
  export        把盲答 / 终答导出成通用 JSON（任何一致率 / 评测工具都能读，格式见 docs/EXPORT.md）
  cli           终端里开一个房间
"""

__version__ = "0.1.3"
