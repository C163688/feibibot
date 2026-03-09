# HoshinoBot/hoshino/modules/group_daily_analysis/__init__.py

import asyncio
import os
import re
from typing import Optional
import datetime

import hoshino
import nonebot
from hoshino import Service, priv, R
from hoshino.typing import CQEvent

# 导入重构后的模块
from .core.configer import ConfigManager
from .reports.generators import ReportGenerator
from .utils.helpers import MessageAnalyzer
from .utils.pdf_utils import PDFInstaller

# --- 全局变量初始化 ---
sv = Service(
    name="group-daily-analysis",
    manage_priv=priv.SUPERUSER,
    visible=True,
    enable_on_default=True,
    bundle="工具",
    help_="""
[/群分析] - 分析本群的聊天记录(默认昨晨5点至今晨5点)
[/群分析 0] - 分析今天的聊天记录
[/群分析 2] - 分析过去2天的聊天记录
[/群分析 4-5] - 分析过去4至5天的聊天记录
[/分析设置] - 查看当前群聊的分析设置
[/启用群分析] - 为本群开启或关闭分析功能
[/设置分析格式 image/pdf/text] - 设置本群的报告输出格式
[/设置自动分析时间 09:00] - 设置本群的每日自动分析时间 (24小时制)
[/开启/关闭自动分析] - 开启或关闭本群的每日自动分析
[/重载分析配置] - 重载config.json配置
[/测试自动分析] - 手动触发一次本群的自动分析
""".strip(),
)

PLUGIN_ROOT = os.path.dirname(__file__)

config_manager = ConfigManager(plugin_root=PLUGIN_ROOT)
report_generator = ReportGenerator(config_manager, plugin_root=PLUGIN_ROOT)
message_analyzer = MessageAnalyzer(config_manager)

# --- 命令处理 ---

@sv.on_prefix(["/群分析", "群分析"])
async def analyze_group_daily(bot, ev: CQEvent):
    group_id = str(ev.group_id)

    if not priv.check_priv(ev, priv.ADMIN):
        await bot.send(ev, "只有群主或管理员才能使用此命令。", at_sender=True)
        return

    if not config_manager.is_group_enabled(group_id):
        await bot.send(ev, "❌ 本群未启用分析功能。请使用 /启用群分析", at_sender=True)
        return

    # 解析天数
    msg_text = ev.message.extract_plain_text().strip()
    days_to_analyze, offset_days = 1, 1
    # (天数解析逻辑保持不变)
    if msg_text:
        match = re.match(r"(\d+)(?:-(\d+))?$", msg_text)
        if not match:
            await bot.send(ev, "❌ 天数格式错误。用法示例: /群分析 2 或 /群分析 4-5", at_sender=True)
            return
        
        start_day = int(match.group(1))
        end_day = int(match.group(2)) if match.group(2) else start_day

        if start_day == 0:
            offset_days = 0
            days_to_analyze = 1
        elif start_day > end_day:
            offset_days = end_day
            days_to_analyze = start_day - end_day + 1
        else:
            offset_days = start_day
            days_to_analyze = end_day - start_day + 1

        if days_to_analyze <= 0 or offset_days < 0 or (days_to_analyze + offset_days) > 30:
            await bot.send(ev, "❌ 天数范围错误。支持0-30天内的分析。", at_sender=True)
            return

    start_time, end_time = message_analyzer.message_handler.get_analysis_time_range(days_to_analyze, offset_days)
    
    # (后续分析逻辑保持不变，但 send_report 会使用分群配置)
    if days_to_analyze == 1:
        await bot.send(ev, f"🔍 开始分析本群{start_time.strftime('%Y-%m-%d')}消息记录……")
    else:
        await bot.send(ev, f"🔍 开始分析本群{start_time.strftime('%Y-%m-%d')}至{(end_time - datetime.timedelta(days=1)).strftime('%Y-%m-%d')}的消息记录……")

    if await check_dupelicate_report(bot, group_id, start_time, end_time):
        return
        
    try:
        messages = await message_analyzer.message_handler.fetch_group_messages(bot, group_id, start_time=start_time, end_time=end_time)
        min_threshold = config_manager.get_min_messages_threshold()
        if not messages or len(messages) < min_threshold:
            await bot.send(ev, f"❌ 消息数量不足({len(messages)}条)，至少需要 {min_threshold} 条消息才能进行有效分析。", at_sender=True)
            return

        await bot.send(ev, f"📊 已获取 {len(messages)} 条消息，正在进行智能分析...")
        analysis_result = await message_analyzer.analyze_messages(messages, group_id)
        if not analysis_result or not analysis_result.get("statistics"):
            await bot.send(ev, "❌ 分析过程中出现错误，请检查LLM配置或联系Bot管理员。", at_sender=True)
            return
        
        await send_report(bot, analysis_result, group_id, start_time, end_time)

    except Exception as e:
        hoshino.logger.error(f"群分析失败: {e}", exc_info=True)
        await bot.send(ev, f"❌ 分析失败: {str(e)}。请检查网络连接和LLM配置，或联系管理员。")


async def check_dupelicate_report(bot, group_id: str, start_time, end_time) -> bool:
    output_format = config_manager.get_group_output_format(group_id)
    # (逻辑保持不变，但 output_format 是分群的)
    if output_format == "image":
        cached_file_path = os.path.join(PLUGIN_ROOT, config_manager.get_image_output_dir(), f"report_{group_id}_{start_time.strftime('%Y%m%d-%H%M')}_{end_time.strftime('%Y%m%d-%H%M')}.png")
        if os.path.exists(cached_file_path):
            image = report_generator.gen_img_msg(cached_file_path)
            await bot.send_group_msg(group_id=int(group_id), message=image)
            return True
    elif output_format == "pdf":
        cached_file_path = os.path.join(PLUGIN_ROOT, config_manager.get_pdf_output_dir(), f"report_{group_id}_{start_time.strftime('%Y%m%d-%H%M')}_{end_time.strftime('%Y%m%d-%H%M')}.pdf")
        if os.path.exists(cached_file_path):
            try:
                await bot.upload_group_file(group_id=int(group_id), file=cached_file_path, name=os.path.basename(cached_file_path))
                await bot.send_group_msg(group_id=int(group_id), message=f"📄 PDF报告已上传至群文件。")
            except Exception as e:
                await bot.send_group_msg(group_id=int(group_id), message=f"❌ PDF文件上传失败: {e}")
            return True
    return False

async def send_report(bot, analysis_result: dict, group_id: str, start_time, end_time):
    output_format = config_manager.get_group_output_format(group_id)
    # (逻辑基本不变，但 output_format 是分群的)
    if output_format == "image":
        imagepath = await report_generator.generate_image_report(analysis_result, group_id, start_time, end_time)
        if imagepath:
            image = report_generator.gen_img_msg(imagepath)
            await bot.send_group_msg(group_id=int(group_id), message=image)
        else:
            await bot.send_group_msg(group_id=int(group_id), message="⚠️ 图片报告生成失败，转为发送文本报告。")
            text_report = report_generator.generate_text_report(analysis_result)
            await bot.send_group_msg(group_id=int(group_id), message=text_report)

    elif output_format == "pdf":
        if not config_manager.pyppeteer_available:
            await bot.send_group_msg(group_id=int(group_id), message="❌ PDF 功能不可用，请联系管理员安装依赖。")
            return
        pdf_path = await report_generator.generate_pdf_report(analysis_result, group_id, start_time, end_time)
        if pdf_path:
            try:
                await bot.upload_group_file(group_id=int(group_id), file=pdf_path, name=os.path.basename(pdf_path))
                await bot.send_group_msg(group_id=int(group_id), message=f"📄 PDF报告已上传至群文件。")
            except Exception as e:
                await bot.send_group_msg(group_id=int(group_id), message=f"❌ PDF文件上传失败: {e}")
        else:
            await bot.send_group_msg(group_id=int(group_id), message="❌ PDF 报告生成失败，转为发送文本报告。")
            text_report = report_generator.generate_text_report(analysis_result)
            await bot.send_group_msg(group_id=int(group_id), message=text_report)
    else:
        text_report = report_generator.generate_text_report(analysis_result)
        await bot.send_group_msg(group_id=int(group_id), message=text_report)


@sv.on_prefix(["/设置分析格式"])
async def set_output_format(bot, ev: CQEvent):
    if not priv.check_priv(ev, priv.ADMIN):
        await bot.send(ev, "只有群主或管理员才能使用此命令。", at_sender=True)
        return

    group_id = str(ev.group_id)
    format_type = ev.message.extract_plain_text().strip().lower()
    
    if not format_type:
        current_format = config_manager.get_group_output_format(group_id)
        pdf_status = '✅' if config_manager.pyppeteer_available else '❌ (需安装 pyppeteer)'
        await bot.send(ev, f"""📊 当前群输出格式: {current_format}
可用格式: image, text, pdf {pdf_status}
用法: /设置分析格式 [格式名称]""")
        return

    if format_type not in ["image", "text", "pdf"]:
        await bot.send(ev, "❌ 无效的格式，支持: image, text, pdf", at_sender=True)
        return

    if format_type == "pdf" and not config_manager.pyppeteer_available:
        await bot.send(ev, "❌ PDF 格式不可用，请联系管理员安装依赖。", at_sender=True)
        return

    config_manager.set_group_setting(group_id, "output_format", format_type)
    await bot.send(ev, f"✅ 本群报告输出格式已设置为: {format_type}", at_sender=True)

@sv.on_prefix(["/设置自动分析时间"])
async def set_auto_analysis_time(bot, ev: CQEvent):
    if not priv.check_priv(ev, priv.ADMIN):
        await bot.send(ev, "只有群主或管理员才能使用此命令。", at_sender=True)
        return
    
    group_id = str(ev.group_id)
    time_str = ev.message.extract_plain_text().strip()
    
    match = re.match(r"(\d{1,2}):(\d{1,2})", time_str)
    if not match:
        await bot.send(ev, "❌ 时间格式错误，请使用 HH:MM 格式，例如: /设置自动分析时间 09:30", at_sender=True)
        return
        
    config_manager.set_group_setting(group_id, "auto_analysis_time", time_str)
    await update_group_scheduler(group_id) # 动态更新定时任务
    await bot.send(ev, f"✅ 本群自动分析时间已设置为每日 {time_str}", at_sender=True)
    
@sv.on_prefix(["/开启自动分析", "/关闭自动分析"])
async def toggle_auto_analysis(bot, ev: CQEvent):
    if not priv.check_priv(ev, priv.ADMIN):
        await bot.send(ev, "只有群主或管理员才能使用此命令。", at_sender=True)
        return
    
    group_id = str(ev.group_id)
    command = ev.prefix
    
    if "开启" in command:
        config_manager.set_group_setting(group_id, "enable_auto_analysis", True)
        await bot.send(ev, "✅ 已为本群开启每日自动分析。", at_sender=True)
    else:
        config_manager.set_group_setting(group_id, "enable_auto_analysis", False)
        await bot.send(ev, "✅ 已为本群关闭每日自动分析。", at_sender=True)
    await update_group_scheduler(group_id) # 动态更新定时任务
        
@sv.on_prefix(["/启用群分析", "/禁用群分析"])
async def toggle_group_analysis(bot, ev: CQEvent):
    if not priv.check_priv(ev, priv.SU):
        await bot.send(ev, "只有维护组才能使用此命令。", at_sender=True)
        return

    group_id = str(ev.group_id)
    if "启用" in ev.prefix:
        config_manager.add_enabled_group(group_id)
        await bot.send(ev, "✅ 已为本群启用分析功能。")
    else:
        config_manager.remove_enabled_group(group_id)
        config_manager.set_group_setting(group_id, "enable_auto_analysis", False)
        await update_group_scheduler(group_id) # 动态更新定时任务
        await bot.send(ev, "✅ 已为本群禁用分析功能。")
        
@sv.on_prefix(["/分析设置"])
async def analysis_settings(bot, ev: CQEvent):
    group_id = str(ev.group_id)
    
    status = "✅ 已启用" if config_manager.is_group_enabled(group_id) else "❌ 未启用"
    auto_status = "✅ 已启用" if config_manager.is_auto_analysis_enabled_for_group(group_id) else "❌ 未启用"
    auto_time = config_manager.get_group_auto_analysis_time(group_id)
    output_format = config_manager.get_group_output_format(group_id)
    pdf_status = PDFInstaller.get_pdf_status(config_manager)

    await bot.send(ev, f"""📊 本群分析功能设置:
• 功能总开关: {status}
• 每日自动分析: {auto_status} (每日 {auto_time})
• 报告输出格式: {output_format}
• PDF 功能状态: {pdf_status}""")

@sv.on_prefix(["/重载分析配置"])
async def reload_analysis_config(bot, ev: CQEvent):
    if not priv.check_priv(ev, priv.SUPERUSER):
        await bot.send(ev, "此命令仅限超级用户使用。", at_sender=True)
        return
    try:
        config_manager.reload_config()
        await schedule_all_analysis_jobs()
        await bot.send(ev, "✅ 插件配置已重载，定时任务已更新。")
    except Exception as e:
        hoshino.logger.error(f"重载分析配置失败: {e}")
        await bot.send(ev, f"❌ 配置文件重载失败: {e}")

@sv.on_prefix(["/测试自动分析"])
async def test_auto_analysis(bot, ev: CQEvent):
    if not priv.check_priv(ev, priv.ADMIN):
        await bot.send(ev, "此命令仅限群主或管理员使用。", at_sender=True)
        return
    group_id = str(ev.group_id)
    if not config_manager.is_group_enabled(group_id):
        await bot.send(ev, "❌ 本群未启用分析功能，无法测试。", at_sender=True)
        return
    await bot.send(ev, "🧪 开始为本群测试自动分析流程...")
    try:
        analysis_days = config_manager.get_analysis_days()
        start_time, end_time = message_analyzer.message_handler.get_analysis_time_range(analysis_days, 1)

        if await check_dupelicate_report(bot, group_id, start_time, end_time):
            return
            
        messages = await message_analyzer.message_handler.fetch_group_messages(bot, group_id, start_time, end_time)
        min_threshold = config_manager.get_min_messages_threshold()
        if not messages or len(messages) < min_threshold:
            await bot.send(ev, f"❌ 消息数量不足({len(messages)}条)，测试中止。")
            return
        
        analysis_result = await message_analyzer.analyze_messages(messages, group_id)
        if not analysis_result:
            await bot.send(ev, "❌ 分析失败，测试中止。")
            return

        await send_report(bot, analysis_result, group_id, start_time, end_time)
    except Exception as e:
        hoshino.logger.error(f"测试自动分析失败: {e}", exc_info=True)
        await bot.send(ev, f"❌ 测试失败: {e}")


# --- 定时任务 ---
async def run_single_group_auto_analysis(bot, group_id: str):
    """为单个群组执行自动分析的核心逻辑"""
    try:
        hoshino.logger.info(f"为群 {group_id} 执行定时自动分析...")
        analysis_days = config_manager.get_analysis_days()
        start_time, end_time = message_analyzer.message_handler.get_analysis_time_range(analysis_days, 1)

        # 检查是否已有缓存
        if await check_dupelicate_report(bot, group_id, start_time, end_time):
            hoshino.logger.info(f"群 {group_id} 找到缓存报告，跳过重复分析。")
            return

        # 获取消息
        messages = await message_analyzer.message_handler.fetch_group_messages(bot, group_id, start_time, end_time)
        min_threshold = config_manager.get_min_messages_threshold()
        if not messages or len(messages) < min_threshold:
            hoshino.logger.warning(f"群 {group_id} 消息数量不足({len(messages)}条)，跳过自动分析。")
            # 可以在这里向群里发送一个消息提示
            # await bot.send_group_msg(group_id=int(group_id), message=f"今天的消息太少啦，不足{min_threshold}条，无法生成报告。")
            return
            
        # 分析消息
        analysis_result = await message_analyzer.analyze_messages(messages, group_id)
        if not analysis_result:
            hoshino.logger.error(f"群 {group_id} 自动分析失败，分析结果为空。")
            return

        # 发送报告
        await bot.send_group_msg(group_id=int(group_id), message=f"📊 每日群聊分析报告已生成：")
        await send_report(bot, analysis_result, group_id, start_time, end_time)

    except Exception as e:
        hoshino.logger.error(f"群 {group_id} 自动分析时发生严重错误: {e}", exc_info=True)


async def update_group_scheduler(group_id: str):
    """为指定群组更新或移除定时任务"""
    job_id = f"group_daily_analysis_{group_id}"
    
    # 尝试移除旧任务，以防重复
    try:
        nonebot.scheduler.remove_job(job_id)
    except Exception:
        pass # 任务不存在是正常情况

    # 如果该群开启了自动分析，则添加新任务
    if config_manager.is_auto_analysis_enabled_for_group(group_id):
        time_str = config_manager.get_group_auto_analysis_time(group_id)
        h, m = map(int, time_str.split(':'))
        
        nonebot.scheduler.add_job(
            run_single_group_auto_analysis,
            'cron',
            hour=h,
            minute=m,
            id=job_id,
            args=(hoshino.get_bot(), group_id), # 传递bot实例和group_id
            misfire_grace_time=60 # 允许任务错过执行时间60秒
        )
        hoshino.logger.info(f"已为群 {group_id} 设置定时分析任务于每日 {h:02d}:{m:02d}。")


async def schedule_all_analysis_jobs():
    """读取配置，为所有符合条件的群组规划定时任务"""
    hoshino.logger.info("开始规划所有群组的自动分析任务...")
    all_groups_settings = config_manager.config.get("group_settings", {})
    
    # 清理所有旧的本插件相关的定时任务
    for job in nonebot.scheduler.get_jobs():
        if job.id.startswith("group_daily_analysis_"):
            nonebot.scheduler.remove_job(job.id)
            
    # 重新添加
    for group_id in all_groups_settings.keys():
        await update_group_scheduler(group_id)
    hoshino.logger.info("所有群组的自动分析任务规划完毕。")

@nonebot.on_startup
async def on_bot_connect():
    await asyncio.sleep(10) # 等待bot完全连接
    await schedule_all_analysis_jobs()
    hoshino.logger.info("QQ群日常分析插件已加载，并完成定时任务初始化。")