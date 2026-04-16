from __future__ import annotations

import argparse
import time

from .config import get_settings
from .dashboard import run_dashboard
from .integrations.wechat import WechatDesktopAdapter
from .integrations.wechat_local import WechatLocalStore
from .integrations.wechat_thirdparty import WechatThirdPartyBridge
from .llm import LLMClient
from .services.knowledge_base import KnowledgeBase
from .services.orchestrator import BotOrchestrator
from .services.profile_analyzer import ProfileAnalyzer
from .services.reply_policy import ReplyPolicy
from .services.reply_generator import ReplyGenerator
from .services.wechat_sync import WechatSyncService
from .storage import Storage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VX Bot MVP CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo_parser = subparsers.add_parser("demo", help="运行演示")
    demo_parser.add_argument("--customer-id", default="demo_customer")
    demo_parser.add_argument("--name", default="演示客户")
    demo_parser.add_argument(
        "--message",
        default="这个产品多少钱，今天能发吗？",
    )
    demo_parser.add_argument(
        "--business-context",
        default="主营私域电商产品，需要先了解客户需求，再进行产品推荐和成交推进。",
    )

    analyze_parser = subparsers.add_parser("analyze-active-chat", help="分析当前微信聊天")
    analyze_parser.add_argument("--customer-id", required=True)
    analyze_parser.add_argument("--name", required=True)

    send_parser = subparsers.add_parser("send-active-reply", help="生成并发送微信回复")
    send_parser.add_argument("--customer-id", required=True)
    send_parser.add_argument("--name", required=True)

    show_parser = subparsers.add_parser("show-customer", help="查看客户历史和画像")
    show_parser.add_argument("--customer-id", required=True)

    subparsers.add_parser("list-pending", help="查看待审核回复")

    approve_parser = subparsers.add_parser("approve-reply", help="确认发送待审核回复")
    approve_parser.add_argument("--pending-id", required=True, type=int)

    cancel_parser = subparsers.add_parser("cancel-reply", help="取消待审核回复")
    cancel_parser.add_argument("--pending-id", required=True, type=int)

    dashboard_parser = subparsers.add_parser("dashboard", help="启动本地网页审核台")
    dashboard_parser.add_argument("--host", default="127.0.0.1")
    dashboard_parser.add_argument("--port", default=8765, type=int)

    subparsers.add_parser("wechat-status", help="查看微信本地消息库接入状态")
    subparsers.add_parser("wechat-thirdparty-status", help="查看第三方解密方案接入状态")
    recent_parser = subparsers.add_parser("wechat-recent-sessions", help="读取最近微信会话")
    recent_parser.add_argument("--limit", default=10, type=int)
    sync_parser = subparsers.add_parser("wechat-sync-once", help="同步一次微信未读会话并生成待审核")
    sync_parser.add_argument("--limit", default=20, type=int)
    watch_parser = subparsers.add_parser("wechat-watch", help="持续监听微信未读私聊并自动生成待审核")
    watch_parser.add_argument("--limit", default=20, type=int)
    watch_parser.add_argument("--interval", type=int, default=None)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    settings = get_settings()
    storage = Storage(settings.database_path)
    storage.ensure_default_name_filters(
        blacklist=settings.ignored_wechat_names,
        whitelist=settings.allowed_wechat_names,
    )
    llm = LLMClient(settings.openai_api_key, settings.openai_model)
    analyzer = ProfileAnalyzer(llm)
    reply_generator = ReplyGenerator(llm, settings.bot_name)
    reply_policy = ReplyPolicy(settings.auto_send_mode)
    orchestrator = BotOrchestrator(storage, analyzer, reply_generator)
    knowledge_base = KnowledgeBase(settings.business_context_path)
    wechat = WechatDesktopAdapter()
    wechat_local = WechatLocalStore(
        data_root=settings.wechat_data_root,
        user_dir=settings.wechat_user_dir,
        decrypted_db=settings.wechat_decrypted_db,
    )
    wechat_thirdparty = WechatThirdPartyBridge(
        settings.wechat_thirdparty_keys_file,
        settings.wechat_thirdparty_python,
    )
    wechat_sync = WechatSyncService(
        orchestrator=orchestrator,
        knowledge_base=knowledge_base,
        state_path=settings.wechat_sync_state_path,
    )

    if args.command == "demo":
        analysis, reply = orchestrator.ingest_customer_message(
            customer_id=args.customer_id,
            display_name=args.name,
            content=args.message,
            business_context=args.business_context,
        )
        orchestrator.save_bot_reply(args.customer_id, reply)

        print("=== 客户画像 ===")
        print(f"摘要: {analysis.summary}")
        print(f"性格倾向: {analysis.personality_traits}")
        print(f"客户标签: {analysis.customer_tags}")
        print(f"优先级: {analysis.priority_level}")
        print(f"阶段: {analysis.stage}")
        print(f"沟通建议: {analysis.recommended_style}")
        print(f"风险标记: {analysis.risk_flags}")
        print()
        print("=== 回复建议 ===")
        print(reply)
        return 0

    if args.command == "analyze-active-chat":
        _ensure_wechat_running(wechat)
        chat_text = _capture_chat_text_or_exit(wechat)
        if not chat_text.strip():
            raise SystemExit("没有抓到聊天文本，请先打开目标聊天并手动选中聊天记录后再执行。")
        analysis, reply = orchestrator.ingest_customer_message(
            customer_id=args.customer_id,
            display_name=args.name,
            content=chat_text,
            business_context=knowledge_base.load_business_context(),
        )
        print("=== 当前聊天抓取 ===")
        print(chat_text or "[未抓到文本，请先手动选中聊天内容]")
        print()
        print("=== 客户画像 ===")
        print(f"摘要: {analysis.summary}")
        print(f"性格倾向: {analysis.personality_traits}")
        print(f"客户标签: {analysis.customer_tags}")
        print(f"优先级: {analysis.priority_level}")
        print(f"阶段: {analysis.stage}")
        print(f"沟通建议: {analysis.recommended_style}")
        print(f"风险标记: {analysis.risk_flags}")
        print()
        print("=== 回复建议 ===")
        print(reply)
        return 0

    if args.command == "send-active-reply":
        _ensure_wechat_running(wechat)
        chat_text = _capture_chat_text_or_exit(wechat)
        if not chat_text.strip():
            raise SystemExit("没有抓到聊天文本，本次不会发送任何回复。请先手动选中聊天记录后再执行。")
        analysis, reply = orchestrator.ingest_customer_message(
            customer_id=args.customer_id,
            display_name=args.name,
            content=chat_text,
            business_context=knowledge_base.load_business_context(),
        )
        decision = reply_policy.decide(analysis, reply)
        print("=== 发送决策 ===")
        print(f"动作: {decision.action}")
        print(f"原因: {decision.reason}")
        print()
        if decision.should_send:
            try:
                wechat.send_reply(args.customer_id, reply)
            except RuntimeError as exc:
                raise SystemExit(str(exc)) from exc
            orchestrator.save_bot_reply(args.customer_id, reply)
            print("=== 已发送回复 ===")
            print(reply)
        else:
            pending_id = orchestrator.create_pending_reply(
                args.customer_id,
                reply,
                decision.reason,
            )
            print("=== 已加入待审核 ===")
            print(f"待审核ID: {pending_id}")
            print("=== 建议回复（未发送）===")
            print(reply)
        print()
        print("=== 客户画像 ===")
        print(f"摘要: {analysis.summary}")
        print(f"性格倾向: {analysis.personality_traits}")
        print(f"客户标签: {analysis.customer_tags}")
        print(f"优先级: {analysis.priority_level}")
        print(f"阶段: {analysis.stage}")
        print(f"沟通建议: {analysis.recommended_style}")
        print(f"风险标记: {analysis.risk_flags}")
        return 0

    if args.command == "show-customer":
        customer, analysis, messages = orchestrator.get_customer_snapshot(args.customer_id)
        if customer is None and not messages:
            raise SystemExit("没有找到这个客户的历史记录。")
        print("=== 客户信息 ===")
        if customer is not None:
            print(f"客户ID: {customer.customer_id}")
            print(f"名称: {customer.display_name}")
            print(f"更新时间: {customer.updated_at}")
        else:
            print(f"客户ID: {args.customer_id}")
        print()
        print("=== 客户画像 ===")
        print(f"摘要: {analysis.summary}")
        print(f"性格倾向: {analysis.personality_traits}")
        print(f"客户标签: {analysis.customer_tags}")
        print(f"优先级: {analysis.priority_level}")
        print(f"阶段: {analysis.stage}")
        print(f"沟通建议: {analysis.recommended_style}")
        print(f"风险标记: {analysis.risk_flags}")
        print()
        print("=== 最近聊天 ===")
        if not messages:
            print("[暂无消息]")
        else:
            for message in messages:
                created_at = message.created_at or "unknown"
                print(f"[{created_at}] {message.sender_role}: {message.content}")
        return 0

    if args.command == "list-pending":
        pending_replies = orchestrator.list_pending_replies()
        print("=== 待审核回复 ===")
        if not pending_replies:
            print("[暂无待审核回复]")
            return 0
        for item in pending_replies:
            print(f"ID: {item.id}")
            print(f"客户ID: {item.customer_id}")
            print(f"创建时间: {item.created_at}")
            print(f"原因: {item.reason}")
            print(f"内容: {item.reply_text}")
            print()
        return 0

    if args.command == "approve-reply":
        _ensure_wechat_running(wechat)
        pending = orchestrator.get_pending_reply(args.pending_id)
        if pending is None:
            raise SystemExit("没有找到这条待审核回复。")
        if pending.status != "pending":
            raise SystemExit(f"这条待审核回复当前状态是 {pending.status}，不能再次发送。")
        try:
            wechat.send_reply(pending.customer_id, pending.reply_text)
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc
        orchestrator.save_bot_reply(pending.customer_id, pending.reply_text)
        orchestrator.mark_pending_reply_sent(args.pending_id)
        print("=== 已确认发送 ===")
        print(f"待审核ID: {pending.id}")
        print(f"客户ID: {pending.customer_id}")
        print(pending.reply_text)
        return 0

    if args.command == "cancel-reply":
        pending = orchestrator.get_pending_reply(args.pending_id)
        if pending is None:
            raise SystemExit("没有找到这条待审核回复。")
        if pending.status != "pending":
            raise SystemExit(f"这条待审核回复当前状态是 {pending.status}，不能取消。")
        orchestrator.cancel_pending_reply(args.pending_id)
        print("=== 已取消待审核回复 ===")
        print(f"待审核ID: {pending.id}")
        print(f"客户ID: {pending.customer_id}")
        return 0

    if args.command == "dashboard":
        run_dashboard(
            orchestrator,
            wechat,
            host=args.host,
            port=args.port,
        )
        return 0

    if args.command == "wechat-status":
        status = wechat_local.detect_status()
        print("=== 微信本地接入状态 ===")
        print(f"数据根目录: {status.data_root}")
        print(f"用户目录: {status.user_dir or '[未定位]'}")
        print(f"密钥信息库: {status.key_info_db or '[未找到]'}")
        print(f"消息库: {status.message_db or '[未找到]'}")
        print(f"会话库: {status.session_db or '[未找到]'}")
        print(f"联系人库: {status.contact_db or '[未找到]'}")
        print(f"解密库: {status.decrypted_db or '[未配置]'}")
        print(f"是否加密: {'是' if status.encrypted else '否'}")
        print(f"当前可直接读取: {'可以' if status.available else '不可以'}")
        print(f"说明: {status.detail}")
        return 0

    if args.command == "wechat-thirdparty-status":
        status = wechat_thirdparty.detect_status()
        print("=== 第三方解密方案状态 ===")
        print(f"wechat-mcp-macos 已安装: {'是' if status.package_installed else '否'}")
        print(f"包位置: {status.package_location}")
        print(f"WeChat 正在运行: {'是' if status.wechat_running else '否'}")
        print(f"WeChat 仍带 runtime 保护: {'是' if status.wechat_runtime_enabled else '否'}")
        print(f"密钥文件路径: {status.keys_file}")
        print(f"密钥文件已存在: {'是' if status.keys_file_exists else '否'}")
        print(f"当前可直接尝试取钥: {'可以' if status.ready_for_extract else '不可以'}")
        print(f"说明: {status.detail}")
        return 0

    if args.command == "wechat-recent-sessions":
        sessions = wechat_thirdparty.read_recent_sessions(limit=args.limit)
        print("=== 最近微信会话 ===")
        if not sessions:
            print("[未读取到会话]")
            return 0
        for item in sessions:
            print(f"会话: {item.get('name') or item.get('username')}")
            print(f"用户名: {item.get('username')}")
            print(f"未读数: {item.get('unread')}")
            print(f"摘要: {item.get('summary')}")
            print(f"时间: {item.get('time_str')}")
            print(f"群聊: {'是' if item.get('is_group') else '否'}")
            print()
        return 0

    if args.command == "wechat-sync-once":
        results = wechat_sync.sync_unread_sessions(wechat_thirdparty, limit=args.limit)
        print("=== 微信同步结果 ===")
        if not results:
            print("[没有发现新的未读私聊，或这些会话已经同步过]")
            return 0
        for item in results:
            print(f"客户: {item.display_name}")
            print(f"用户名: {item.username}")
            print(f"未读数: {item.unread}")
            print(f"最新文本: {item.latest_text}")
            print(f"待审核ID: {item.pending_id}")
            print()
        return 0

    if args.command == "wechat-watch":
        interval = args.interval or settings.wechat_sync_interval_seconds
        if interval <= 0:
            raise SystemExit("监听间隔必须大于 0 秒。")
        print("=== 微信持续监听 ===")
        print(f"轮询间隔: {interval} 秒", flush=True)
        print(f"最近会话扫描数: {args.limit}", flush=True)
        print("按 Ctrl+C 停止监听。", flush=True)
        print(flush=True)
        try:
            while True:
                results = wechat_sync.sync_unread_sessions(wechat_thirdparty, limit=args.limit)
                if results:
                    print("=== 发现新的未读私聊 ===", flush=True)
                    for item in results:
                        print(f"客户: {item.display_name}", flush=True)
                        print(f"用户名: {item.username}", flush=True)
                        print(f"未读数: {item.unread}", flush=True)
                        print(f"最新文本: {item.latest_text}", flush=True)
                        print(f"待审核ID: {item.pending_id}", flush=True)
                        print(flush=True)
                else:
                    print("[本轮没有新的未读私聊]", flush=True)
                time.sleep(interval)
        except KeyboardInterrupt:
            print(flush=True)
            print("已停止微信持续监听。", flush=True)
            return 0

    parser.error("未知命令")
    return 1


def _ensure_wechat_running(wechat: WechatDesktopAdapter) -> None:
    if not wechat.is_running():
        raise SystemExit("未检测到 Mac 微信正在运行，请先打开并登录 WeChat。")


def _capture_chat_text_or_exit(wechat: WechatDesktopAdapter) -> str:
    try:
        return wechat.capture_current_chat_text()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
