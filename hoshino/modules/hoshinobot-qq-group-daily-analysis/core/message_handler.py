# HoshinoBot/hoshino/modules/group_daily_analysis/core/message_handler.py
import asyncio
from datetime import datetime, timedelta, timezone, time
from typing import List, Dict, Tuple
from collections import defaultdict
import hoshino
from ..models import GroupStatistics, TokenUsage
from ..visualization.activity_charts import ActivityVisualizer

class MessageHandler:
    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.qq_id = config_manager.get_bot_qq_id()
        self.activity_visualizer = ActivityVisualizer()

    def get_analysis_time_range(self, days: int, offdays: int=0) -> Tuple[datetime, datetime]:
        """
        计算分析的时间范围.
        以北京时间(UTC+8)的指定小时作为一天的分界点.
        默认分析"昨天"的数据.

        Args:
            days (int): 分析的持续天数.

        Returns:
            Tuple[datetime, datetime]: (start_time, end_time)
        """
        # 使用北京时间 (UTC+8)
        cst = timezone(timedelta(hours=8))
        now_cst = datetime.now(cst)
        
        cutoff_hour = self.config_manager.get_daily_cutoff_hour()

        # 确定今天的结束时间点
        # 如果当前时间还没到今天的切割点，那么今天的“终点”实际上是今天凌晨的切割点
        if now_cst.hour < cutoff_hour:
            end_date = now_cst.date()
        # 如果已经过了今天的切割点，那么今天的“终点”是明天凌晨的切割点
        else:
            end_date = now_cst.date() + timedelta(days=1)
        
        # 最终的结束时间
        end_time = datetime.combine(end_date, time(hour=cutoff_hour), tzinfo=cst)

        if offdays > 0:
            end_time -= timedelta(days=offdays)
        
        # 根据天数计算开始时间
        start_time = end_time - timedelta(days=days)

        if end_time > now_cst:
            end_time = now_cst
        
        return start_time, end_time


    async def fetch_group_messages(self, bot, group_id: str, start_time, end_time) -> List[Dict]:
        """
        使用 bot.call_action 分段获取群聊消息记录 (适配 Napcat/go-cqhttp)
        
        Args:
            bot: HoshinoBot 的 bot 实例
            group_id (str): 群号
            days (int): 获取的天数 (例如1代表昨天, 2代表过去两天)
        
        Returns:
            List[Dict]: 消息列表 (按时间从旧到新排序)
        """
        try:
            group_id = int(group_id)
            if not group_id or not bot:
                hoshino.logger.error(f"群 {group_id} 参数无效 (bot or group_id is missing)")
                return []

            # 1. 计算时间范围 (已优化)
            # start_time, end_time = self._get_analysis_time_range(days)
            # bot_qq_id = self.qq_id

            # 2. 获取配置
            messages = []
            message_seq = 0
            query_rounds = 0
            max_rounds = self.config_manager.get_max_query_rounds()
            max_messages = self.config_manager.get_max_messages()
            consecutive_failures = 0
            max_failures = 3

            hoshino.logger.info(f"开始分段获取群 {group_id} 的消息记录")
            # hoshino.logger.info(f"分析范围: ")
            hoshino.logger.info(f"时间范围: {start_time.strftime('%Y-%m-%d %H:%M:%S %Z')} 到 {end_time.strftime('%Y-%m-%d %H:%M:%S %Z')}")

            # ... (后续的消息拉取循环逻辑保持不变) ...
            while len(messages) < max_messages and query_rounds < max_rounds:
                query_rounds += 1
                try:
                    payloads = {
                        "group_id": group_id,
                        "message_seq": message_seq,
                        "count": 100,
                        "reverseOrder": True,
                    }
                    result = await bot.call_action('get_group_msg_history', **payloads)
                    
                    if not result or not isinstance(result, dict) or "messages" not in result:
                        hoshino.logger.warning(f"群 {group_id} API返回无效结果 (第{query_rounds}轮): {result}")
                        consecutive_failures += 1
                        if consecutive_failures >= max_failures:
                            break
                        continue

                    round_messages = result.get("messages", [])
                    if not round_messages:
                        hoshino.logger.info(f"群 {group_id} 没有更多消息 (message_seq={message_seq})，结束获取")
                        break

                    oldest_msg_in_batch = None
                    round_messages.reverse()
                    if query_rounds > 1:
                        round_messages = [msg for msg in round_messages if msg.get("message_id") != message_seq]

                    for msg in round_messages:
                        try:
                            # 确保消息时间有时区信息以便与start_time/end_time比较
                            msg_time = datetime.fromtimestamp(msg.get("time", 0), tz=timezone(timedelta(hours=8)))
                            oldest_msg_in_batch = msg
                            
                            if msg_time < start_time:
                                oldest_msg_in_batch = 'time_exceeded'
                                break 
                            if msg_time > end_time:
                                continue

                            sender_id = str(msg.get("user_id", ""))

                            if int(sender_id) == int(self.qq_id) and self.config_manager.get_filter_bots():
                                continue

                            messages.append(msg)
                        
                        except Exception as msg_error:
                            hoshino.logger.warning(f"群 {group_id} 处理单条消息失败: {msg_error}")
                            continue
                    
                    if oldest_msg_in_batch == 'time_exceeded':
                         hoshino.logger.info(f"群 {group_id} 已获取到时间范围外的消息，停止获取。")
                         break

                    if not oldest_msg_in_batch:
                        hoshino.logger.warning(f"群 {group_id} 本轮未找到有效消息以更新 message_seq，提前终止。")
                        break

                    message_seq = oldest_msg_in_batch['message_id']
                    consecutive_failures = 0

                    if len(messages) >= max_messages:
                        hoshino.logger.info(f"群 {group_id} 已达到最大消息数 {max_messages}，停止获取。")
                        break
                    
                    if query_rounds % 5 == 0:
                        await asyncio.sleep(0.5)

                except Exception as e:
                    error_str = str(e)
                    if "Timeout" in error_str:
                        hoshino.logger.warning(f"群 {group_id} 获取消息超时 (第{query_rounds}轮): {e}")
                    elif "100" in error_str and "history" in error_str:
                         hoshino.logger.error(f"群 {group_id} 获取消息失败 (第{query_rounds}轮): {e}")
                         hoshino.logger.error("!!! 权限错误：请确保机器人已被设置为群管理员，或拥有查看群聊消息历史的权限。")
                         return []
                    else:
                        hoshino.logger.error(f"群 {group_id} 获取消息失败 (第{query_rounds}轮): {e}", exc_info=True)

                    consecutive_failures += 1
                    if consecutive_failures >= max_failures:
                        hoshino.logger.error(f"群 {group_id} 连续失败 {max_failures} 次，停止获取")
                        break
                    await asyncio.sleep(1)
            
            final_messages = messages[:max_messages]
            hoshino.logger.info(f"群 {group_id} 消息获取完成，共获取 {len(final_messages)} 条消息，查询轮数: {query_rounds}")
            
            final_messages.reverse()
            return final_messages

        except Exception as e:
            hoshino.logger.error(f"群 {group_id} 获取群聊消息记录时发生致命错误: {e}", exc_info=True)
            return []

    # ... calculate_statistics 方法保持不变 ...
    def calculate_statistics(self, messages: List[Dict]) -> GroupStatistics:
        total_chars = 0
        participants = set()
        hour_counts = defaultdict(int)
        emoji_count = 0

        for msg in messages:
            participants.add(str(msg.get("user_id")))
            msg_time = datetime.fromtimestamp(msg.get("time", 0))
            hour_counts[msg_time.hour] += 1

            message_chain = msg.get("message", [])
            if isinstance(message_chain, str):
                total_chars += len(message_chain)
                emoji_count += message_chain.count("[CQ:face")
                continue

            for segment in message_chain:
                if segment.get("type") == "text":
                    text = segment.get("data", {}).get("text", "")
                    total_chars += len(text)
                elif segment.get("type") == "face":
                    emoji_count += 1
                elif segment.get("type") == "image":
                    data = segment.get("data", {})
                    summary = data.get("summary", "")
                    if "动画表情" in summary or "表情" in summary:
                        emoji_count += 1
                    else:
                        pass
                elif segment.get("type") in ["image", "record", "video"]:
                    pass

        most_active_hour = max(hour_counts.items(), key=lambda x: x[1])[0] if hour_counts else 0
        most_active_period = f"{most_active_hour:02d}:00-{(most_active_hour+1)%24:02d}:00"
        
        return GroupStatistics(
            message_count=len(messages),
            total_characters=total_chars,
            participant_count=len(participants),
            most_active_period=most_active_period,
            golden_quotes=[],
            emoji_count=emoji_count,
            activity_visualization=self.activity_visualizer.generate_activity_visualization(messages),
            token_usage=TokenUsage()
        )