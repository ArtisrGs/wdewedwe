# VX Bot MVP

这是一个面向私域电商的微信 AI 客服原型骨架，第一版先聚焦 3 件事：

- 记录每一位客户的聊天历史
- 分析客户画像和性格倾向
- 基于上下文生成回复建议

当前版本已经接入了可运行的 Mac 微信半自动链路（本地消息读取 + 审核后桌面自动化发送）。

## 当前功能

- 使用 SQLite 保存客户资料、消息记录、AI 分析结果
- 根据历史消息生成客户画像摘要
- 支持通过 `openai / lmstudio` 两种 provider 做客户分析和回复建议
- provider 不可用时，提供保守的规则兜底分析
- 支持从本地业务资料文件加载产品和成交上下文
- 支持联系人长期记忆层（轻量版）：`long_summary + key_facts`
- 支持按消息阈值增量刷新长期记忆（`MEMORY_UPDATE_EVERY_MESSAGES`，默认 6）
- 支持当前客户历史相关片段检索（轻量版），并注入回复 prompt
- 提供 Mac 微信半自动联调原型
- 支持发送前风控判断和人工审核模式
- 支持查看客户历史聊天与画像
- 支持待审核回复队列和确认发送
- 支持优先级历史客户池和待审核工作台
- 支持检测微信本地消息库接入状态
- 支持检测第三方解密方案是否已具备前置条件
- 支持通过第三方桥接读取最近微信会话
- 支持同步一次微信未读会话并生成待审核回复

## 快速开始

1. 创建虚拟环境并安装依赖

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. 复制环境变量模板

```bash
cp .env.example .env
```

3. 按需填写 `.env`

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key
OPENAI_MODEL=gpt-4.1-mini
LMSTUDIO_BASE_URL=http://127.0.0.1:1234/v1
LMSTUDIO_MODEL=local-model
LMSTUDIO_API_KEY=
BOT_NAME=VX Bot
AUTO_SEND_MODE=review
WECHAT_SYNC_INTERVAL_SECONDS=5
MEMORY_UPDATE_EVERY_MESSAGES=6
IGNORED_WECHAT_NAMES=腾讯新闻,newsapp
ALLOWED_WECHAT_NAMES=
```

LLM Provider 说明：

- `LLM_PROVIDER=openai`：使用 OpenAI（默认）。
- `LLM_PROVIDER=lmstudio`：使用本地 LM Studio（OpenAI-compatible API）。
- LM Studio 配置不完整或不可用时，系统会保守回退到规则兜底，不会放开发送风控。

长期记忆层说明：

- 当前已实现轻量版联系人长期记忆：`long_summary + key_facts`。
- 记忆按“客户新增消息条数阈值”增量刷新，阈值由 `MEMORY_UPDATE_EVERY_MESSAGES` 控制（默认 6）。
- 当前版本还不是知识库 / RAG；不会做向量检索或文档召回。

历史相关片段检索说明（轻量版）：

- 仅在当前客户自己的历史消息中检索相关片段，不会跨客户检索。
- 仅做小规模关键词/意图词轻量筛选，不使用 embedding 或向量数据库。
- 当前用途仅为回复生成前的 prompt 注入，不直接改动发送策略或风控策略。

4. 运行演示

```bash
python3 main.py demo
```

5. 编辑业务资料

```bash
open data/business_context.txt
```

6. 分析当前微信聊天窗口

```bash
python3 main.py analyze-active-chat --customer-id wx_demo --name "微信客户"
```

7. 将 AI 回复发送到当前选中的微信聊天

```bash
python3 main.py send-active-reply --customer-id wx_demo --name "微信客户"
```

8. 查看客户历史和画像

```bash
python3 main.py show-customer --customer-id wx_demo
```

9. 查看待审核回复

```bash
python3 main.py list-pending
```

10. 确认发送某条待审核回复

```bash
python3 main.py approve-reply --pending-id 1
```

11. 取消某条待审核回复

```bash
python3 main.py cancel-reply --pending-id 1
```

12. 启动本地网页审核台

```bash
python3 main.py dashboard
```

然后在浏览器打开 `http://127.0.0.1:8765`
在网页里点击“去发送确认”后，请先把 WeChat 切到前台并打开正确客户聊天，然后点最终发送。
如果系统读到了微信前台窗口标题，还会额外检查标题里是否包含目标客户名，不一致就会拦住发送。
发送确认页里的回复内容可以手动修改，最终发送的会是你编辑后的版本。
审核台首页会显示优先级历史客户池和待审核列表，方便你先处理高优先客户。
审核台首页右上角有“黑名单 / 白名单”入口，后面你可以直接在网页里维护过滤名单。

13. 查看微信本地消息库状态

```bash
python3 main.py wechat-status
```

如果这里显示“消息库是加密格式”，说明程序已经找到了微信本地库，但还不能直接自动识别新消息。
这时还需要一份可读的解密数据库，后面才能继续做真正的自动监听。

14. 查看第三方解密方案状态

```bash
python3 main.py wechat-thirdparty-status
```

这条命令会检查：
- `wechat-mcp-macos` 有没有安装
- 当前 WeChat 是否还带 runtime 保护
- 当前 WeChat 是否在运行
- 默认密钥文件路径是否已经存在

15. 读取最近微信会话

```bash
python3 main.py wechat-recent-sessions --limit 10
```

16. 同步一次微信未读会话

```bash
python3 main.py wechat-sync-once --limit 20
```

这条命令会扫描最近会话里的未读私聊，自动生成待审核回复。

17. 持续监听微信未读私聊

```bash
python3 main.py wechat-watch --limit 20 --interval 5
```

这条命令会每隔几秒自动扫描一次最近会话，发现新的未读私聊后直接生成待审核回复。
如果你想拿另一个号做联调，最方便的方式就是保持这条命令运行，再去给当前电脑上的微信发新消息。
如果你想屏蔽某些系统号或不需要跟进的账号，可以在 `.env` 里的 `IGNORED_WECHAT_NAMES` 里继续追加，多个名字用英文逗号分隔。
如果你想只保留少量指定客户，也可以在 `.env` 里设置 `ALLOWED_WECHAT_NAMES`；不过更推荐直接在网页设置页里维护。

运行第 6、7 步前，请先：

- 打开 Mac 微信并登录
- 把目标客户聊天窗口切到前台
- 在“系统设置 -> 隐私与安全性 -> 辅助功能”里允许终端或 Python 控制电脑

发送模式说明：

- `AUTO_SEND_MODE=review`
  默认推荐。即使生成了回复，也会进入待审核队列，不自动发送。
- `AUTO_SEND_MODE=auto`
  只有低风险场景才会自动发送。

## 项目结构

- `main.py`：命令行入口
- `src/vx_bot/storage.py`：SQLite 持久化
- `src/vx_bot/services/knowledge_base.py`：业务资料加载
- `src/vx_bot/services/reply_policy.py`：发送风控与审核策略
- `src/vx_bot/services/profile_analyzer.py`：客户画像和性格分析
- `src/vx_bot/dashboard.py`：本地网页审核台
- `src/vx_bot/services/reply_generator.py`：回复建议生成
- `src/vx_bot/services/orchestrator.py`：把留痕、分析、回复串起来
- `src/vx_bot/integrations/wechat.py`：Mac 微信桌面自动化发送适配器

## 后续方向

- 接入 Mac 微信自动化
- 增加敏感词和人工审核规则
- 导入你的产品资料、活动策略、成交话术
- 支持客户分层和跟进节奏
