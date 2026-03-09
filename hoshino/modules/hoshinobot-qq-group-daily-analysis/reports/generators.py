# assassingyk/group-daily-analysis/assassingyk-group-daily-analysis-9d0202c39e05627cb433149b5693de296c31bc46/reports/generators.py

import base64
import aiohttp
import os
import asyncio
import tempfile

from datetime import datetime
from typing import Dict, Optional
from pathlib import Path
from hoshino import logger, R
from hoshino.typing import MessageSegment
from hoshino.util import pic2b64
from PIL import Image

from jinja2 import Environment
from pyppeteer import launch

from .templates import HTMLTemplates
from ..visualization.activity_charts import ActivityVisualizer


class ReportGenerator:
    """报告生成器 (使用 Pyppeteer 直接渲染)"""
    _browser = None
    _lock = asyncio.Lock()

    def __init__(self, config_manager, plugin_root: str):
        self.config_manager = config_manager
        self.activity_visualizer = ActivityVisualizer()
        self.plugin_root = plugin_root

    async def _get_browser(self):
        """单例模式获取 Pyppeteer 浏览器实例"""
        async with self._lock:
            if not self._browser:
                logger.info("正在启动 Pyppeteer 浏览器实例 (超时设置为60秒)...")
                try:
                    user_data_dir = tempfile.mkdtemp()
                    logger.info(f"为浏览器创建临时用户目录: {user_data_dir}")
                    self._browser = await launch(
                        executablePath='/usr/bin/chromium-browser',
                        headless=True,
                        # --- 关键修改：增加 dumpio 和 timeout ---
                        dumpio=True,  # 这会把浏览器内部日志打印到控制台
                        args=[
                            '--no-sandbox',
                            '--disable-setuid-sandbox',
                            '--disable-dev-shm-usage',
                            '--disable-gpu',
                            '--no-first-run',
                            '--single-process',
                            '--disable-extensions',
                            '--disable-infobars',
                            '--mute-audio', # 进一步精简，减少资源占用
                            f'--user-data-dir={user_data_dir}',
                        ],
                        # 给浏览器启动留出更多时间，防止因服务器慢而超时
                        timeout=60000 
                    )
                    logger.info("Pyppeteer 浏览器实例启动成功。")
                except Exception as e:
                    logger.error(f"启动 Pyppeteer 浏览器失败: {e}", exc_info=True)
                    self._browser = None
            return self._browser

    async def generate_image_report(self, analysis_result: Dict, group_id: str, start_time: datetime, end_time: datetime) -> Optional[MessageSegment]:
        """生成图片格式的分析报告 (Pyppeteer 实现)"""
        browser = await self._get_browser()
        if not browser:
            logger.error("无法获取浏览器实例，图片报告生成失败。")
            return None

        page = None
        try:
            render_data = await self._prepare_render_data(analysis_result)
            template_str = HTMLTemplates.get_image_template()
            jinja_template = Environment().from_string(template_str)
            html_content = jinja_template.render(render_data)

            page = await browser.newPage()
            await page.setViewport({'width': 1400, 'height': 1200, 'deviceScaleFactor': 1.5})
            
            await page.setContent(html_content)

            output_dir = os.path.join(self.plugin_root, self.config_manager.get_image_output_dir())
            os.makedirs(output_dir, exist_ok=True)
            image_path = os.path.join(output_dir, f"report_{group_id}_{start_time.strftime('%Y%m%d-%H%M')}_{end_time.strftime('%Y%m%d-%H%M')}.png")

            await page.screenshot({
                'path': image_path,
                'fullPage': True,
                'quality': 90,
                'type': 'png'
            })
            
            logger.info(f"图片报告生成成功: {image_path}")
            
            return image_path

        except Exception as e:
            logger.error(f"使用 Pyppeteer 生成图片报告失败: {e}", exc_info=True)
            return None
        finally:
            if page:
                await page.close()

    def gen_img_msg(self, img_path: str) -> MessageSegment:
        """将本地图片路径转换为 Hoshino 可发送的图片消息"""
        if not os.path.exists(img_path):
            logger.error(f"图片文件不存在: {img_path}")
            return None
        return MessageSegment.image(pic2b64(Image.open(img_path)))

    def generate_text_report(self, analysis_result: Dict) -> str:
        """生成文本格式的分析报告 (保持不变)"""
        stats = analysis_result["statistics"]
        topics = analysis_result["topics"]
        user_titles = analysis_result["user_titles"]
        report = f"""
🎯 群聊日常分析报告
📅 {datetime.now().strftime('%Y年%m月%d日')}

📊 基础统计
• 消息总数: {stats.message_count}
• 参与人数: {stats.participant_count}
• 总字符数: {stats.total_characters}
• 表情数量: {stats.emoji_count}
• 最活跃时段: {stats.most_active_period}

💬 热门话题
"""
        max_topics = self.config_manager.get_max_topics()
        for i, topic in enumerate(topics[:max_topics], 1):
            contributors_str = "、".join(topic.contributors)
            report += f"{i}. {topic.topic}\n"
            report += f"   参与者: {contributors_str}\n"
            report += f"   {topic.detail}\n\n"
        report += "🏆 群友称号\n"
        max_user_titles = self.config_manager.get_max_user_titles()
        for title in user_titles[:max_user_titles]:
            report += f"• {title.name} - {title.title} ({title.mbti})\n"
            report += f"  {title.reason}\n\n"
        report += "💬 群圣经\n"
        max_golden_quotes = self.config_manager.get_max_golden_quotes()
        for i, quote in enumerate(stats.golden_quotes[:max_golden_quotes], 1):
            report += f"{i}. \"{quote.content}\" —— {quote.sender}\n"
            report += f"   {quote.reason}\n\n"
        return report

    async def _prepare_render_data(self, analysis_result: Dict) -> Dict:
        """准备用于 Jinja2 渲染的数据字典"""
        stats = analysis_result["statistics"]
        topics = analysis_result["topics"]
        user_titles = analysis_result["user_titles"]
        activity_viz = stats.activity_visualization

        enriched_user_titles = []
        for title in user_titles[:self.config_manager.get_max_user_titles()]:
            avatar_data = await self._get_user_avatar(str(title.qq))
            enriched_user_titles.append({
                'name': title.name, 'title': title.title, 'mbti': title.mbti,
                'reason': title.reason, 'avatar': avatar_data or "PLACEHOLDER"
            })

        hourly_chart_html = self.activity_visualizer.generate_hourly_chart_html(
            activity_viz.hourly_activity
        )

        token_usage = stats.token_usage or {}
        
        return {
            "current_date": datetime.now().strftime('%Y年%m月%d日'),
            "current_datetime": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "message_count": stats.message_count,
            "participant_count": stats.participant_count,
            "total_characters": stats.total_characters,
            "emoji_count": stats.emoji_count,
            "most_active_period": stats.most_active_period,
            "topics": topics[:self.config_manager.get_max_topics()],
            "user_titles": enriched_user_titles,
            "golden_quotes": stats.golden_quotes[:self.config_manager.get_max_golden_quotes()],
            "hourly_chart_html": hourly_chart_html,
            "total_tokens": getattr(token_usage, 'total_tokens', 0),
            "prompt_tokens": getattr(token_usage, 'prompt_tokens', 0),
            "completion_tokens": getattr(token_usage, 'completion_tokens', 0)
        }

    async def _get_user_avatar(self, user_id: str) -> Optional[str]:
        """获取用户头像的base64编码 (保持不变)"""
        try:
            avatar_url = f"https://q4.qlogo.cn/headimg_dl?dst_uin={user_id}&spec=640"
            async with aiohttp.ClientSession() as client:
                async with client.get(avatar_url) as response:
                    response.raise_for_status()
                    avatar_data = await response.read()
                    avatar_base64 = base64.b64encode(avatar_data).decode('utf-8')
                    return f"data:image/jpeg;base64,{avatar_base64}"
        except Exception as e:
            logger.error(f"获取用户头像失败 {user_id}: {e}")
            return None
        
    async def generate_pdf_report(self, analysis_result: Dict, group_id: str, start_time: datetime, end_time: datetime) -> Optional[str]:
        """生成PDF格式的分析报告 (Pyppeteer 实现)"""
        browser = await self._get_browser()
        if not browser:
            logger.error("无法获取浏览器实例，PDF 报告生成失败。")
            return None

        page = None
        try:
            # 准备输出目录和文件名
            output_dir = Path(self.plugin_root) / self.config_manager.get_pdf_output_dir()
            output_dir.mkdir(parents=True, exist_ok=True)
            current_date = datetime.now().strftime('%Y%m%d')
            # 兼容原版的文件名格式化逻辑
            filename = f"report_{group_id}_{start_time.strftime('%Y%m%d-%H%M')}_{end_time.strftime('%Y%m%d-%H%M')}.pdf"
            pdf_path = output_dir / filename

            # 准备并渲染Jinja2模板
            render_data = await self._prepare_render_data(analysis_result)
            template_str = HTMLTemplates.get_pdf_template() # 假设存在一个获取PDF模板的方法
            jinja_template = Environment().from_string(template_str)
            html_content = jinja_template.render(render_data)

            page = await browser.newPage()
            await page.setContent(html_content)

            # 导出 PDF，参数参考原版实现
            await page.pdf({
                'path': str(pdf_path),
                'format': 'A4',
                'printBackground': True,
                'margin': {
                    'top': '10mm',
                    'right': '10mm',
                    'bottom': '10mm',
                    'left': '10mm'
                },
                'scale': 0.8
            })

            logger.info(f"PDF 报告生成成功: {pdf_path.absolute()}")
            return str(pdf_path.absolute())

        except Exception as e:
            logger.error(f"使用 Pyppeteer 生成 PDF 报告失败: {e}", exc_info=True)
            return None
        finally:
            if page:
                await page.close()