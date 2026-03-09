import aiohttp
import re
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime
from aiocqhttp.message import MessageSegment
from hoshino import Service
import tempfile

sv = Service('HistoryToday')

FONT_PATH = r'C:\Windows\Fonts\msyh.ttc'


@sv.on_fullmatch('历史上的今天')
async def today_history(bot, ev):
    url = "https://v2.xxapi.cn/api/history"

    async with aiohttp.ClientSession() as session:
        async with session.get(url) as resp:
            data = await resp.json()

    if data.get("code") != 200:
        await bot.send(ev, "获取历史数据失败")
        return

    history_list = data.get("data", [])

    # ====== 按年份排序（从早到晚） ======
    def extract_year(text):
        match = re.search(r"\d{4}", text)
        if match:
            return int(match.group())
        return 0

    history_list = sorted(history_list, key=extract_year)

    text_lines = [str(item) for item in history_list]

    # ====== 画图参数 ======
    padding = 40
    line_height = 40
    max_width_limit = 1400  # 最大宽度限制

    font_title = ImageFont.truetype(FONT_PATH, 45)
    font_text = ImageFont.truetype(FONT_PATH, 28)

    # ====== 计算最大宽度 ======
    temp_img = Image.new("RGB", (2000, 2000))
    draw = ImageDraw.Draw(temp_img)

    today = datetime.now().strftime("%m月%d日")
    title_text = f"历史上的今天 {today}"
    title_width = draw.textbbox((0, 0), title_text, font=font_title)[2]

    content_width = 0
    for line in text_lines:
        w = draw.textbbox((0, 0), line, font=font_text)[2]
        if w > content_width:
            content_width = w

    width = max(title_width, content_width) + padding * 2

    if width > max_width_limit:
        width = max_width_limit

    height = padding * 2 + 80 + len(text_lines) * line_height

    # ====== 正式画图 ======
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    draw.text((padding, padding), title_text,
              font=font_title, fill=(0, 0, 0))

    y_offset = padding + 80

    for line in text_lines:
        draw.text((padding, y_offset), line,
                  font=font_text, fill=(50, 50, 50))
        y_offset += line_height

    # ====== 保存发送 ======
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        img.save(f.name, format='PNG')
        file_path = f.name

    await bot.send(ev, MessageSegment.image(f'file:///{file_path}'))