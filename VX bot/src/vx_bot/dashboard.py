from __future__ import annotations

from html import escape
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from .integrations.wechat import WechatDesktopAdapter
from .services.orchestrator import BotOrchestrator


class DashboardApp:
    def __init__(
        self,
        orchestrator: BotOrchestrator,
        wechat: WechatDesktopAdapter,
    ) -> None:
        self.orchestrator = orchestrator
        self.wechat = wechat

    def __call__(self, environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "/")
        query = parse_qs(environ.get("QUERY_STRING", ""))

        try:
            if method == "HEAD" and path == "/":
                return self._respond(start_response, "")
            if method == "GET" and path == "/":
                priority_filter = query.get("priority", ["all"])[0]
                body = self.render_home(priority_filter=priority_filter)
                return self._respond(start_response, body)
            if method == "GET" and path.startswith("/customer/"):
                customer_id = path.split("/customer/", 1)[1]
                body = self.render_customer(customer_id)
                return self._respond(start_response, body)
            if method == "GET" and path == "/settings":
                body = self.render_settings()
                return self._respond(start_response, body)
            if method == "POST" and path == "/settings":
                size = int(environ.get("CONTENT_LENGTH") or 0)
                raw_body = environ["wsgi.input"].read(size).decode("utf-8")
                form_data = parse_qs(raw_body)
                blacklist_text = form_data.get("blacklist", [""])[0]
                whitelist_text = form_data.get("whitelist", [""])[0]
                self.orchestrator.storage.save_name_filters(blacklist_text, whitelist_text)
                body = self.render_settings(message="黑名单 / 白名单已保存。")
                return self._respond(start_response, body)
            if method == "GET" and path.startswith("/pending/") and path.endswith("/approve"):
                pending_id = int(path.split("/")[2])
                body = self.render_approve_page(pending_id)
                return self._respond(start_response, body)
            if method == "POST" and path.startswith("/pending/") and path.endswith("/approve"):
                pending_id = int(path.split("/")[2])
                size = int(environ.get("CONTENT_LENGTH") or 0)
                raw_body = environ["wsgi.input"].read(size).decode("utf-8")
                form_data = parse_qs(raw_body)
                edited_reply = form_data.get("edited_reply", [""])[0]
                try:
                    message = self.approve_pending(
                        pending_id,
                        edited_reply=edited_reply,
                    )
                    body = self.render_home(message=message)
                    return self._respond(start_response, body)
                except Exception as exc:
                    body = self.render_approve_page(
                        pending_id,
                        warning=str(exc),
                        edited_reply=edited_reply,
                    )
                    return self._respond(start_response, body, status="400 Bad Request")
            if method == "POST" and path.startswith("/pending/") and path.endswith("/cancel"):
                pending_id = int(path.split("/")[2])
                self.orchestrator.cancel_pending_reply(pending_id)
                body = self.render_home(message=f"已取消待审核回复 #{pending_id}")
                return self._respond(start_response, body)
        except Exception as exc:  # pragma: no cover - UI fallback path
            body = self.render_home(message=f"操作失败：{escape(str(exc))}")
            return self._respond(start_response, body, status="500 Internal Server Error")

        return self._respond(start_response, "<h1>Not Found</h1>", status="404 Not Found")

    def run(self, host: str, port: int) -> None:
        with make_server(host, port, self) as httpd:
            print(f"Dashboard running at http://{host}:{port}")
            httpd.serve_forever()

    def render_home(self, message: str = "", priority_filter: str = "all") -> str:
        blacklist, whitelist = self.orchestrator.storage.get_name_filters()
        all_pending_replies = self.orchestrator.list_pending_replies()
        pending_views = self._build_pending_views(
            self._dedupe_pending_replies(
                [
                    item
                    for item in all_pending_replies
                    if not self._is_filtered_customer_id(item.customer_id, blacklist, whitelist)
                ]
            )
        )
        customer_views = self._build_customer_views(
            [
                customer
                for customer in self.orchestrator.list_customers()
                if not self._is_filtered_customer(customer, blacklist, whitelist)
            ]
        )
        pending_views = sorted(
            pending_views,
            key=lambda item: (self._priority_rank(item["priority"]), -int(item["pending"].id or 0)),
        )
        customer_views = sorted(
            customer_views,
            key=lambda item: (self._priority_rank(item["priority"]), item["sort_key"]),
        )
        filtered_pending_views = [
            item
            for item in pending_views
            if priority_filter == "all" or item["priority"] == priority_filter
        ]
        pending_items = "".join(
            self._render_pending_row(index, item)
            for index, item in enumerate(filtered_pending_views, start=1)
        )
        if not pending_items:
            pending_items = '<tr><td colspan="6">当前筛选下暂无待审核回复</td></tr>'

        return f"""
        <!doctype html>
        <html lang="zh-CN">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <title>VX Bot 审核台</title>
          {self._styles()}
        </head>
        <body>
          <main class="layout">
            <section class="hero">
              <div>
                <p class="eyebrow">VX Bot Review Desk</p>
                <h1>本地审核台</h1>
                <p>下面只显示待审核回复；上方优先级卡片会长期保留所有有过沟通的客户名单，方便回看历史。</p>
              </div>
              <div class="hero-actions">
                <a class="ghost-link" href="/settings">黑名单 / 白名单</a>
                <div class="badge">{len(filtered_pending_views)} 条待审核</div>
              </div>
            </section>
            {f'<section class="notice">{escape(message)}</section>' if message else ''}
            <section class="stats">
              {self._render_priority_card("高优先级", customer_views, "high", priority_filter)}
              {self._render_priority_card("普通优先级", customer_views, "normal", priority_filter)}
              {self._render_priority_card("低优先级", customer_views, "low", priority_filter)}
            </section>
            <section class="panel">
              <h2>待审核回复</h2>
              <table>
                <thead>
                  <tr>
                    <th>序号</th>
                    <th>客户</th>
                    <th>优先级</th>
                    <th>最后回复时间</th>
                    <th>客户最后消息</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>{pending_items}</tbody>
              </table>
            </section>
          </main>
        </body>
        </html>
        """

    def render_approve_page(
        self,
        pending_id: int,
        warning: str = "",
        edited_reply: str = "",
    ) -> str:
        pending = self.orchestrator.get_pending_reply(pending_id)
        if pending is None:
            raise RuntimeError("没有找到这条待审核回复。")
        if pending.status != "pending":
            raise RuntimeError(f"当前状态是 {pending.status}，不能再次发送。")

        customer, analysis, messages = self.orchestrator.get_customer_snapshot(pending.customer_id)
        customer_name = self._format_customer_name(customer, pending.customer_id)
        message_items = "".join(
            f'<li><span>{escape(msg.created_at or "-")}</span><strong>{self._message_role_label(msg.sender_role, customer_name)}</strong><p>{escape(msg.content)}</p></li>'
            for msg in messages[-8:]
        )
        if not message_items:
            message_items = "<li><p>暂无聊天记录</p></li>"

        front_window_title = self._safe_front_window_title()
        title_hint = (
            f"当前检测到的微信前台窗口标题：{escape(front_window_title)}"
            if front_window_title
            else "暂时没有读到微信前台窗口标题，请手动输入客户名确认。"
        )
        reply_value = edited_reply if edited_reply else pending.reply_text

        return f"""
        <!doctype html>
        <html lang="zh-CN">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <title>发送确认 #{pending.id}</title>
          {self._styles()}
        </head>
        <body>
          <main class="layout">
            <section class="hero compact">
              <div>
                <p class="eyebrow">Send Confirmation</p>
                <h1>发送确认 #{pending.id}</h1>
                <p><a href="/">返回审核台</a></p>
              </div>
              <div class="badge warn">谨慎发送</div>
            </section>
            <section class="notice warn">
              发送前请先把 WeChat 切到前台，并手动打开客户 <strong>{customer_name}</strong> 的聊天窗口。
              当前网页审核台只能把内容发送到微信当前激活的输入框，不能自动校验你现在打开的是不是这个客户。
            </section>
            {f'<section class="notice warn">{escape(warning)}</section>' if warning else ''}
            <section class="grid">
              <article class="panel">
                <h2>客户快照</h2>
                <p><strong>客户：</strong>{customer_name}</p>
                <p><strong>摘要：</strong>{escape(analysis.summary)}</p>
                <p><strong>性格倾向：</strong>{escape(analysis.personality_traits)}</p>
                <p><strong>客户标签：</strong>{escape(analysis.customer_tags)}</p>
                <p><strong>优先级：</strong>{escape(analysis.priority_level)}</p>
                <p><strong>沟通建议：</strong>{escape(analysis.recommended_style)}</p>
                <p><strong>风险标记：</strong>{escape(analysis.risk_flags)}</p>
                <ul class="timeline">{message_items}</ul>
              </article>
              <article class="panel">
                <h2>将发送的回复</h2>
                <textarea
                  class="reply-editor"
                  name="edited_reply"
                  form="approve-form"
                  placeholder="你可以在这里修改 AI 建议回复"
                >{escape(reply_value)}</textarea>
                <p><strong>进入待审核原因：</strong>{escape(pending.reason)}</p>
                <p><strong>窗口识别：</strong>{title_hint}</p>
                <form method="post" action="/pending/{pending.id}/approve" class="action-row" id="approve-form">
                  <button type="submit">我已打开正确聊天，立即发送</button>
                </form>
                <form method="post" action="/pending/{pending.id}/cancel" class="action-row">
                  <button type="submit" class="secondary">取消这条待审核</button>
                </form>
              </article>
            </section>
          </main>
        </body>
        </html>
        """

    def render_settings(self, message: str = "") -> str:
        blacklist, whitelist = self.orchestrator.storage.get_name_filters()
        blacklist_text = "\n".join(blacklist)
        whitelist_text = "\n".join(whitelist)
        return f"""
        <!doctype html>
        <html lang="zh-CN">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <title>黑名单 / 白名单设置</title>
          {self._styles()}
        </head>
        <body>
          <main class="layout">
            <section class="hero compact">
              <div>
                <p class="eyebrow">Filter Settings</p>
                <h1>黑名单 / 白名单</h1>
                <p><a href="/">返回审核台</a></p>
              </div>
            </section>
            {f'<section class="notice">{escape(message)}</section>' if message else ''}
            <section class="grid single">
              <article class="panel">
                <h2>设置规则</h2>
                <p>黑名单里的账号会被忽略。白名单有内容时，系统只保留白名单里的账号。</p>
                <form method="post" action="/settings">
                  <label><strong>黑名单</strong></label>
                  <textarea class="reply-editor" name="blacklist" placeholder="一行一个微信名、备注或用户名">{escape(blacklist_text)}</textarea>
                  <label><strong>白名单</strong></label>
                  <textarea class="reply-editor" name="whitelist" placeholder="留空表示不过滤；有内容时只接收这些账号">{escape(whitelist_text)}</textarea>
                  <button type="submit">保存设置</button>
                </form>
              </article>
            </section>
          </main>
        </body>
        </html>
        """

    def render_customer(self, customer_id: str) -> str:
        blacklist, whitelist = self.orchestrator.storage.get_name_filters()
        customer, analysis, messages = self.orchestrator.get_customer_snapshot(customer_id)
        if self._is_filtered_customer(customer, blacklist, whitelist) or self._is_filtered_customer_id(
            customer_id, blacklist, whitelist
        ):
            raise RuntimeError("这个客户已被屏蔽。")
        title = escape(customer.display_name if customer else customer_id)
        message_items = "".join(
            f'<li><span>{escape(msg.created_at or "-")}</span><strong>{escape(msg.sender_role)}</strong><p>{escape(msg.content)}</p></li>'
            for msg in messages
        )
        if not message_items:
            message_items = "<li><p>暂无聊天记录</p></li>"

        return f"""
        <!doctype html>
        <html lang="zh-CN">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <title>{title} - VX Bot 审核台</title>
          {self._styles()}
        </head>
        <body>
          <main class="layout">
            <section class="hero compact">
              <div>
                <p class="eyebrow">Customer Snapshot</p>
                <h1>{title}</h1>
                <p><a href="/">返回审核台</a></p>
              </div>
            </section>
            <section class="grid">
              <article class="panel">
                <h2>客户画像</h2>
                <p><strong>摘要：</strong>{escape(analysis.summary)}</p>
                <p><strong>性格倾向：</strong>{escape(analysis.personality_traits)}</p>
                <p><strong>客户标签：</strong>{escape(analysis.customer_tags)}</p>
                <p><strong>优先级：</strong>{escape(analysis.priority_level)}</p>
                <p><strong>阶段：</strong>{escape(analysis.stage)}</p>
                <p><strong>沟通建议：</strong>{escape(analysis.recommended_style)}</p>
                <p><strong>风险标记：</strong>{escape(analysis.risk_flags)}</p>
              </article>
              <article class="panel">
                <h2>最近聊天</h2>
                <ul class="timeline">{message_items}</ul>
              </article>
            </section>
          </main>
        </body>
        </html>
        """

    def approve_pending(
        self,
        pending_id: int,
        edited_reply: str = "",
    ) -> str:
        pending = self.orchestrator.get_pending_reply(pending_id)
        if pending is None:
            raise RuntimeError("没有找到这条待审核回复。")
        if pending.status != "pending":
            raise RuntimeError(f"当前状态是 {pending.status}，不能再次发送。")
        if not self.wechat.is_running():
            raise RuntimeError("未检测到 WeChat 正在运行。")
        customer, _, _ = self.orchestrator.get_customer_snapshot(pending.customer_id)
        expected_name = self._plain_customer_name(customer, pending.customer_id)
        title_candidates = self._customer_title_candidates(customer, pending.customer_id)
        final_reply = edited_reply.strip()
        if not final_reply:
            raise RuntimeError("回复内容不能为空，请先填写或保留一条有效回复。")
        front_window_title = self._safe_front_window_title()
        if self._should_block_by_title(front_window_title, title_candidates):
            raise RuntimeError(
                f"当前微信窗口标题是“{front_window_title}”，与目标客户“{expected_name}”不一致，请切到正确聊天。"
            )
        if final_reply != pending.reply_text:
            self.orchestrator.update_pending_reply_text(pending_id, final_reply)
        self.wechat.send_reply(pending.customer_id, final_reply)
        self.orchestrator.save_bot_reply(pending.customer_id, final_reply)
        self.orchestrator.mark_pending_reply_sent(pending_id)
        return f"已发送待审核回复 #{pending_id}"

    def _safe_front_window_title(self) -> str:
        try:
            return self.wechat.get_front_window_title()
        except Exception:
            return ""

    def _render_pending_row(self, index: int, item: dict) -> str:
        return f"""
            <tr>
              <td>{index}</td>
              <td>
                <a href="/customer/{escape(item['customer_id'])}">{item['customer_name_html']}</a>
              </td>
              <td>
                <a class="priority-chip {escape(item['priority'])}" href="/?priority={escape(item['priority'])}">
                  {self._priority_label(item['priority'])}
                </a>
              </td>
              <td>{item['last_reply_time_html']}</td>
              <td class="reply">
                <div class="message-preview">{escape(item['last_customer_message'] or "-")}</div>
                <div class="subline">未读 {item['unread_count']} 条</div>
              </td>
              <td>
                <a class="button-link" href="/pending/{item['pending'].id}/approve">去发送确认</a>
                <form method="post" action="/pending/{item['pending'].id}/cancel">
                  <button type="submit" class="secondary">取消</button>
                </form>
              </td>
            </tr>
        """

    @staticmethod
    def _priority_rank(priority: str) -> int:
        return {"high": 0, "normal": 1, "low": 2}.get(priority, 1)

    @staticmethod
    def _priority_label(priority: str) -> str:
        return {"high": "高优先", "normal": "普通", "low": "低优先"}.get(priority, "普通")

    def _render_priority_card(
        self,
        title: str,
        customer_views: list[dict],
        priority: str,
        current_filter: str,
    ) -> str:
        filtered = [item for item in customer_views if item["priority"] == priority]
        names = "".join(
            f'<li><a href="/customer/{escape(item["customer_id"])}">{item["customer_name_html"]}</a></li>'
            for item in filtered[:8]
        ) or "<li>暂无客户</li>"
        active_class = " active" if current_filter == priority else ""
        clear_link = "" if current_filter != priority else '<a class="clear-filter" href="/">查看全部</a>'
        return f"""
          <article class="stat-card{active_class}">
            <a class="card-link" href="/?priority={escape(priority)}">
              <p>{escape(title)}</p>
              <strong>{len(filtered)}</strong>
              <span>{escape(self._priority_label(priority))}历史客户</span>
            </a>
            <details class="stat-details">
              <summary>点开看名单</summary>
              <ul class="stat-list">{names}</ul>
            </details>
            {clear_link}
          </article>
        """

    def _build_pending_views(self, pending_replies) -> list[dict]:
        views = []
        for item in pending_replies:
            customer, analysis, messages = self.orchestrator.get_customer_snapshot(item.customer_id)
            views.append(
                {
                    "pending": item,
                    "customer_id": item.customer_id,
                    "customer_name_html": self._format_customer_name(customer, item.customer_id),
                    "priority": analysis.priority_level,
                    "last_reply_time_html": self._format_last_reply_time(messages),
                    "last_customer_message": item.last_customer_message or self._find_last_customer_message(messages),
                    "unread_count": item.unread_count,
                }
            )
        return views

    def _build_customer_views(self, customers) -> list[dict]:
        views = []
        for customer in customers:
            analysis = self.orchestrator.storage.get_analysis(customer.customer_id)
            views.append(
                {
                    "customer_id": customer.customer_id,
                    "customer_name_html": self._format_customer_name(customer, customer.customer_id),
                    "priority": analysis.priority_level,
                    "sort_key": customer.updated_at or "",
                }
            )
        return views

    def _is_filtered_customer(self, customer, blacklist: tuple[str, ...], whitelist: tuple[str, ...]) -> bool:
        if customer is None:
            return False
        candidates = {
            (customer.customer_id or "").strip(),
            (customer.display_name or "").strip(),
            (customer.note or "").strip(),
        }
        if any(candidate and candidate in blacklist for candidate in candidates):
            return True
        if whitelist:
            return not any(candidate and candidate in whitelist for candidate in candidates)
        return False

    @staticmethod
    def _is_filtered_customer_id(
        customer_id: str,
        blacklist: tuple[str, ...],
        whitelist: tuple[str, ...],
    ) -> bool:
        key = customer_id.strip()
        if key in blacklist:
            return True
        if whitelist:
            return key not in whitelist
        return False

    @staticmethod
    def _dedupe_pending_replies(pending_replies):
        latest_by_customer = {}
        for item in pending_replies:
            current = latest_by_customer.get(item.customer_id)
            if current is None or int(item.id or 0) > int(current.id or 0):
                latest_by_customer[item.customer_id] = item
        return list(latest_by_customer.values())

    @staticmethod
    def _format_customer_name(customer, fallback_customer_id: str) -> str:
        if customer is None:
            return escape(fallback_customer_id)
        display_name = customer.display_name or fallback_customer_id
        note = (customer.note or "").strip()
        if note:
            return f"{escape(display_name)}（{escape(note)}）"
        return escape(display_name)

    @staticmethod
    def _plain_customer_name(customer, fallback_customer_id: str) -> str:
        if customer is None:
            return fallback_customer_id
        note = (customer.note or "").strip()
        return note or (customer.display_name or fallback_customer_id)

    @staticmethod
    def _customer_title_candidates(customer, fallback_customer_id: str) -> list[str]:
        if customer is None:
            return [fallback_customer_id]
        candidates = []
        if customer.note.strip():
            candidates.append(customer.note.strip())
        if customer.display_name.strip():
            candidates.append(customer.display_name.strip())
        if fallback_customer_id not in candidates:
            candidates.append(fallback_customer_id)
        return candidates

    @staticmethod
    def _message_role_label(sender_role: str, customer_name: str) -> str:
        if sender_role == "customer":
            return customer_name
        if sender_role == "assistant":
            return "我方"
        return escape(sender_role)

    @staticmethod
    def _should_block_by_title(window_title: str, candidates: list[str]) -> bool:
        normalized_title = (window_title or "").strip()
        if not normalized_title:
            return False
        if normalized_title in {"微信", "WeChat"}:
            return False
        return not any(candidate and candidate in normalized_title for candidate in candidates)

    @staticmethod
    def _find_last_customer_message(messages) -> str:
        for msg in reversed(messages):
            if msg.sender_role == "customer" and msg.content.strip():
                return msg.content
        return ""

    @staticmethod
    def _format_last_reply_time(messages) -> str:
        for msg in reversed(messages):
            if msg.sender_role == "assistant" and msg.created_at:
                return escape(msg.created_at)
        return '<span class="pending-flag">!</span>'

    @staticmethod
    def _respond(start_response, body: str, status: str = "200 OK"):
        payload = body.encode("utf-8")
        start_response(
            status,
            [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(payload))),
            ],
        )
        return [payload]

    @staticmethod
    def _styles() -> str:
        return """
        <style>
          :root {
            --bg: #f6f2e8;
            --paper: #fffdf8;
            --ink: #1f1f1a;
            --muted: #736b5c;
            --accent: #1d6b57;
            --accent-2: #c96f3b;
            --line: #ddd3c2;
          }
          * { box-sizing: border-box; }
          body {
            margin: 0;
            font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
            color: var(--ink);
            background:
              radial-gradient(circle at top left, rgba(201,111,59,0.18), transparent 24%),
              radial-gradient(circle at top right, rgba(29,107,87,0.16), transparent 22%),
              linear-gradient(180deg, #f8f4ea, #efe7d8);
          }
          .layout { max-width: 1180px; margin: 0 auto; padding: 32px 20px 48px; }
          .hero, .panel, .notice {
            background: rgba(255,253,248,0.92);
            border: 1px solid var(--line);
            border-radius: 22px;
            box-shadow: 0 14px 34px rgba(66, 49, 26, 0.08);
          }
          .hero {
            padding: 26px 28px;
            display: flex;
            justify-content: space-between;
            gap: 20px;
            align-items: center;
            margin-bottom: 18px;
          }
          .hero.compact { margin-bottom: 18px; }
          .eyebrow {
            margin: 0 0 8px;
            color: var(--accent-2);
            text-transform: uppercase;
            letter-spacing: 0.12em;
            font-size: 12px;
          }
          h1, h2 { margin: 0 0 10px; }
          .badge {
            min-width: 132px;
            text-align: center;
            padding: 14px 18px;
            border-radius: 999px;
            background: var(--accent);
            color: #fff;
            font-weight: 700;
          }
          .hero-actions {
            display: flex;
            align-items: center;
            gap: 12px;
          }
          .ghost-link {
            display: inline-block;
            padding: 12px 16px;
            border-radius: 999px;
            border: 1px solid var(--line);
            background: rgba(255,253,248,0.92);
            color: var(--accent);
            text-decoration: none;
            font-weight: 700;
          }
          .notice { padding: 14px 18px; margin-bottom: 18px; color: var(--accent); }
          .notice.warn { color: #8a4b19; background: rgba(255, 244, 226, 0.92); }
          .stats {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 14px;
            margin-bottom: 18px;
          }
          .stat-card {
            padding: 18px 20px;
            border-radius: 18px;
            border: 1px solid var(--line);
            background: rgba(255,253,248,0.92);
            box-shadow: 0 14px 34px rgba(66, 49, 26, 0.08);
          }
          .stat-card.active {
            border-color: rgba(29,107,87,0.45);
            box-shadow: 0 16px 38px rgba(29,107,87,0.12);
          }
          .card-link {
            display: block;
            color: inherit;
            text-decoration: none;
          }
          .stat-card p, .stat-card span { margin: 0; color: var(--muted); }
          .stat-card strong { display: block; font-size: 34px; margin: 8px 0 6px; }
          .stat-details {
            margin-top: 12px;
            border-top: 1px solid var(--line);
            padding-top: 10px;
          }
          .stat-details summary {
            cursor: pointer;
            color: var(--accent);
            font-weight: 600;
          }
          .stat-list {
            list-style: none;
            padding: 8px 0 0;
            margin: 0;
            display: grid;
            gap: 6px;
          }
          .clear-filter {
            display: inline-block;
            margin-top: 10px;
            color: var(--accent-2);
            font-size: 13px;
          }
          .panel { padding: 20px; margin-bottom: 18px; overflow-x: auto; }
          .grid {
            display: grid;
            grid-template-columns: 1fr 1.2fr;
            gap: 18px;
          }
          .grid.single {
            grid-template-columns: 1fr;
          }
          table {
            width: 100%;
            border-collapse: collapse;
            font-size: 14px;
          }
          th, td {
            padding: 12px 10px;
            border-bottom: 1px solid var(--line);
            vertical-align: top;
            text-align: left;
          }
          th { color: var(--muted); font-weight: 600; }
          .reply { min-width: 280px; white-space: pre-wrap; }
          .message-preview {
            white-space: pre-wrap;
            line-height: 1.55;
            margin-bottom: 6px;
          }
          .subline {
            color: var(--muted);
            font-size: 12px;
          }
          form { margin: 0 0 8px; }
          button {
            border: 0;
            border-radius: 12px;
            background: var(--accent);
            color: #fff;
            padding: 10px 14px;
            cursor: pointer;
            font-weight: 600;
          }
          button.secondary { background: #8f8778; }
          .button-link {
            display: inline-block;
            border-radius: 12px;
            background: var(--accent);
            color: #fff;
            padding: 10px 14px;
            text-decoration: none;
            font-weight: 600;
            margin-bottom: 8px;
          }
          .badge.warn { background: var(--accent-2); }
          .priority-chip {
            display: inline-block;
            padding: 6px 10px;
            border-radius: 999px;
            font-size: 12px;
            font-weight: 700;
            text-decoration: none;
          }
          .priority-chip.high { background: #f7d7cd; color: #8a2f18; }
          .priority-chip.normal { background: #efe6c8; color: #6d560d; }
          .priority-chip.low { background: #d9eadf; color: #1c6845; }
          .pending-flag {
            display: inline-flex;
            width: 24px;
            height: 24px;
            align-items: center;
            justify-content: center;
            border-radius: 999px;
            background: #f7d7cd;
            color: #8a2f18;
            font-weight: 800;
          }
          a { color: var(--accent); text-decoration: none; }
          .reply-editor {
            white-space: pre-wrap;
            min-height: 120px;
            width: 100%;
            padding: 16px;
            border-radius: 16px;
            border: 1px solid var(--line);
            background: #fffdfa;
            margin-bottom: 16px;
            font: inherit;
            resize: vertical;
          }
          .action-row { margin-bottom: 12px; }
          input[type="text"] {
            width: 100%;
            margin: 10px 0 12px;
            padding: 12px 14px;
            border-radius: 12px;
            border: 1px solid var(--line);
            background: #fffdfa;
            font-size: 14px;
          }
          .timeline {
            list-style: none;
            padding: 0;
            margin: 0;
            display: grid;
            gap: 12px;
          }
          .timeline li {
            padding: 14px;
            border: 1px solid var(--line);
            border-radius: 16px;
            background: #fffdfa;
          }
          .timeline span {
            display: block;
            color: var(--muted);
            font-size: 12px;
            margin-bottom: 6px;
          }
          .timeline strong { display: inline-block; margin-bottom: 6px; }
          .timeline p { margin: 0; white-space: pre-wrap; }
          @media (max-width: 900px) {
            .stats { grid-template-columns: 1fr; }
            .grid { grid-template-columns: 1fr; }
            .hero { flex-direction: column; align-items: flex-start; }
          }
        </style>
        """


def run_dashboard(
    orchestrator: BotOrchestrator,
    wechat: WechatDesktopAdapter,
    host: str,
    port: int,
) -> None:
    app = DashboardApp(orchestrator, wechat)
    app.run(host, port)
