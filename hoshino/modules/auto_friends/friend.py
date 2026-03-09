from hoshino import Service
from aiocqhttp.exceptions import Error as CQHttpError
import traceback
import asyncio

sv = Service('auto_accept_requests', enable_on_default=True)


@sv.on_request('friend')
async def auto_accept_friend_request(ctx):
    """
    自动同意好友请求（增强日志版）
    """
    try:
        sv.logger.info("====== 收到好友请求 ======")
        sv.logger.info(f"完整事件内容: {ctx.event}")

        flag = ctx.event.get('flag')
        user_id = ctx.event.get('user_id')

        if not flag:
            sv.logger.error("好友请求缺少 flag 字段")
            return

        sv.logger.info(f"准备同意好友申请：user_id={user_id}, flag={flag}")

        res = await sv.bot.set_friend_add_request(
            flag=flag,
            approve=True
        )

        sv.logger.info(f"好友申请处理完成，API返回: {res}")
        sv.logger.info("====== 好友请求处理结束 ======")

    except CQHttpError as e:
        sv.logger.error("自动同意好友申请失败（CQHttpError）")
        sv.logger.error(f"错误信息: {e}")
        sv.logger.error(f"retcode: {getattr(e, 'retcode', '未知')}")
        sv.logger.error(traceback.format_exc())

    except Exception as e:
        sv.logger.error("自动同意好友申请发生未知异常")
        sv.logger.error(str(e))
        sv.logger.error(traceback.format_exc())


@sv.on_request('group')
async def auto_accept_group_invite(ctx):
    """
    自动同意群邀请（增强日志版）
    """
    try:
        sv.logger.info("====== 收到群请求 ======")
        sv.logger.info(f"完整事件内容: {ctx.event}")

        flag = ctx.event.get('flag')
        sub_type = ctx.event.get('sub_type')
        group_id = ctx.event.get('group_id')
        user_id = ctx.event.get('user_id')

        if not flag:
            sv.logger.error("群请求缺少 flag 字段")
            return

        sv.logger.info(
            f"群请求详情: sub_type={sub_type}, group_id={group_id}, user_id={user_id}, flag={flag}"
        )

        if sub_type == 'invite':
            sv.logger.info("检测到群邀请，3秒后自动同意（防风控测试）")
            await asyncio.sleep(3)

            res = await sv.bot.set_group_add_request(
                flag=flag,
                sub_type=sub_type,
                approve=True
            )

            sv.logger.info(f"群邀请处理完成，API返回: {res}")

        else:
            sv.logger.info(f"忽略非邀请类型群请求: {sub_type}")

        sv.logger.info("====== 群请求处理结束 ======")

    except CQHttpError as e:
        sv.logger.error("自动同意群邀请失败（CQHttpError）")
        sv.logger.error(f"错误信息: {e}")
        sv.logger.error(f"retcode: {getattr(e, 'retcode', '未知')}")
        sv.logger.error(traceback.format_exc())

    except Exception as e:
        sv.logger.error("自动同意群邀请发生未知异常")
        sv.logger.error(str(e))
        sv.logger.error(traceback.format_exc())