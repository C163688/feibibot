import html
import requests
import ujson
import asyncio
from pathlib import Path
from aiocqhttp.event import Event
from hoshino import Service

sv = Service("biliminiapp", enable_on_default=True, help_="Bilibili小程序转链接")

# ================== 下载目录 ==================

BASE_DIR = Path(__file__).parent
DOWNLOAD_PATH = BASE_DIR / "bili_video"
DOWNLOAD_PATH.mkdir(exist_ok=True)

# ================== 主监听 ==================

@sv.on_message("group")
async def biliminiapp_to_link(bot, event: Event):
    msg = str(event.message)

    if "data=" not in msg:
        return

    data = msg[msg.find("data=") + len("data="): -1]
    data = html.unescape(data)

    try:
        data_j = ujson.loads(data)
    except ujson.JSONDecodeError:
        return

    if not (
        isinstance(data_j, dict)
        and data_j.get("app") == "com.tencent.miniapp_01"
        and data_j.get("meta", {}).get("detail_1", {}).get("appid") == "1109937557"
    ):
        return

    title = data_j["meta"]["detail_1"]["desc"]
    url_raw = data_j["meta"]["detail_1"]["qqdocurl"]

    try:
        response = requests.get(url_raw, timeout=10)
        final_url = response.url.split("?")[0]

        if "video/BV" not in final_url:
            await bot.send(event, f"【{title}】\n{final_url}")
            return

        bv_id = "BV" + final_url.split("video/BV")[1].split("/")[0]

        video_info = await get_video_info(bv_id)

        if video_info:
            message = format_video_message(video_info, final_url)
            await bot.send(event, message)

            # 静默下载上传
            await parse_and_send_video(bot, event, final_url, bv_id)
        else:
            await bot.send(event, f"【{title}】\n{final_url}")

    except Exception as e:
        print("获取视频信息失败:", e)
        await bot.send(event, f"【{title}】\n{url_raw}")

# ================== 获取视频信息 ==================

async def get_video_info(bv_id: str):
    try:
        api_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bv_id}"

        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.bilibili.com"
        }

        response = requests.get(api_url, headers=headers, timeout=10)

        if response.status_code != 200:
            return None

        data = response.json()
        if data.get("code") != 0:
            return None

        info = data["data"]

        return {
            "title": info["title"],
            "cover": info["pic"],
            "owner": info["owner"]["name"],
            "tname": info["tname"],
            "like": info["stat"]["like"],
            "coin": info["stat"]["coin"],
            "favorite": info["stat"]["favorite"],
            "view": info["stat"]["view"],
            "danmaku": info["stat"]["danmaku"],
            "share": info["stat"]["share"],
        }

    except Exception as e:
        print("获取视频详情失败:", e)
        return None

# ================== 格式化消息 ==================

def format_video_message(video_info: dict, url: str):
    return (
        f"[CQ:image,file={video_info['cover']}]\n"
        f"标题：{video_info['title']}\n"
        f"UP主：{video_info['owner']}\n"
        f"分区：{video_info['tname']}\n"
        "━━━━━━━━━━━━━━\n"
        f"点赞：{format_number(video_info['like'])}    "
        f"投币：{format_number(video_info['coin'])}    "
        f"收藏：{format_number(video_info['favorite'])}\n"
        f"播放：{format_number(video_info['view'])}    "
        f"弹幕：{format_number(video_info['danmaku'])}    "
        f"分享：{format_number(video_info['share'])}\n"
        "━━━━━━━━━━━━━━\n"
        f"链接：{url}"
    )

def format_number(num: int) -> str:
    if num >= 100000000:
        return f"{num/100000000:.1f}亿"
    if num >= 10000:
        return f"{num/10000:.1f}万"
    return str(num)

# ================== mir6 json解析并下载发送（静默版） ==================

async def parse_and_send_video(bot, event, video_page_url, bv_id):
    try:
        api = f"https://api.mir6.com/api/bzjiexi?url={video_page_url}&type=json"
        response = requests.get(api, timeout=15)
        result = response.json()

        if result.get("code") != 200:
            return

        video_url = result["data"][0]["video_url"]
        file_path = DOWNLOAD_PATH / f"{bv_id}.mp4"

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            download_sync,
            video_url,
            str(file_path)
        )

        await bot.send(
            event,
            f"[CQ:video,file=file:///{file_path.resolve()}]"
        )

        file_path.unlink(missing_ok=True)

    except Exception as e:
        print("下载视频失败:", e)

# ================== 高速下载 ==================

def download_sync(url, path):
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://www.bilibili.com",
    }

    with requests.get(url, headers=headers, stream=True, timeout=180) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)