#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
华住会自动签到脚本
支持: GitHub Actions / 青龙面板 / 本地运行
Cron: 0 8 * * *  (每天早上8点执行)

环境变量:
  HUAZHU_COOKIE: 华住会Cookie，多账号用 & 或换行分隔
  HUAZHU_DEVICE_TOKEN: 设备指纹凭证 (V2.0 新增, 签到必需)，多账号用 & 或换行分隔
                       从抓包中 /game/sign_in?date=xxx&deviceToken=v2%3A... 这一段复制
                       缺少此项时签到必被风控拦截，返回 businessCode=9002
  HUAZHU_RANDOM_DELAY: 启动随机延迟的最大分钟数，默认30 (随机等1~30分钟再签到，防风控; 设0关闭)
  HUAZHU_RETRY_COUNT: 被限制(429)时的自动重试次数，默认2 (设0关闭)
  HUAZHU_RETRY_DELAY_MIN: 每次重试的间隔分钟数，默认15
  PUSH_KEY:      Server酱推送Key (可选)
  TG_BOT_TOKEN:  Telegram Bot Token (可选)
  TG_CHAT_ID:    Telegram Chat ID (可选)
  BARK_KEY:      Bark推送Key (可选)
  PUSHPLUS_TOKEN: PushPlus推送Token (可选)

获取Cookie方法:
  1. 使用抓包工具(Charles/Fiddler/Stream)
  2. 打开微信 -> 华住会小程序 -> 会员 -> 签到
  3. 抓取 appgw.huazhu.com 域名请求中的 Cookie
  4. 关键字段: userToken=xxx (必须包含)

获取 deviceToken 方法 (V2.0 新增, 签到必需):
  1. 同上抓包, 在小程序里点一次「签到」
  2. 找到 GET appgw.huazhu.com/game/sign_in?date=...&deviceToken=v2%3A...
  3. 把 deviceToken= 后面那一整串(从 v2%3A 开始到结尾)复制出来
  4. 粘贴到 HUAZHU_DEVICE_TOKEN 环境变量 / GitHub Secret
  ⚠️ 不加这个参数, 签到会被风控拦截并返回 businessCode=9002
     ("很抱歉，当前账号存在风险，暂时无法参与此活动")
"""

import os
import sys
import json
import time
import random
import logging
from datetime import datetime
from urllib.parse import quote

__version__ = "2.0"

try:
    import requests
except ImportError:
    print("正在安装 requests 库...")
    os.system(f"{sys.executable} -m pip install requests -q")
    import requests

# ============================================================
# 日志配置
# ============================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("huazhu")

# ============================================================
# 真实API地址 (从抓包分析得到)
# ============================================================
BASE_URL = "https://appgw.huazhu.com"
SIGN_IN_URL = f"{BASE_URL}/game/sign_in"           # GET, 签到
SIGN_HEADER_URL = f"{BASE_URL}/game/sign_header"    # GET, 签到状态/头部信息
SIGN_NOTICE_CLOSE_URL = f"{BASE_URL}/game/sign_notice_close"  # GET, 关闭签到提醒
PLAY_ENTRY_URL = f"{BASE_URL}/game/play_entry"      # GET, 活动入口

# 认证跳转 (用于刷新 userToken)
BRIDGE_URL = "https://hweb-minilogin.huazhu.com/bridge/jump"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) "
                  "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 "
                  "MicroMessenger/8.0.69(0x18004532) NetType/WIFI Language/zh_CN "
                  "miniProgram/wx286efc12868f2559",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh-Hans;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Origin": "https://cdn.huazhu.com",
    "Referer": "https://cdn.huazhu.com/",
    "Client-Platform": "WX-MP",
    "Connection": "keep-alive",
    "Sec-Fetch-Site": "same-site",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
}

# 消息收集
notify_messages = []


def log_and_notify(msg):
    """记录日志并收集通知消息"""
    logger.info(msg)
    notify_messages.append(msg)


# ============================================================
# 启动随机延迟 (V1.1.0 防风控)
# ============================================================
def random_startup_delay():
    """
    启动时随机延迟，避免每天固定时刻签到被风控识别。

    环境变量 HUAZHU_RANDOM_DELAY:
      - 最大延迟分钟数, 默认 30 (即随机等待 1~30 分钟)
      - 设为 0 可关闭随机延迟
    """
    try:
        max_minutes = int(os.environ.get("HUAZHU_RANDOM_DELAY", "30"))
    except ValueError:
        max_minutes = 30

    if max_minutes <= 0:
        logger.info("⏭️ 随机延迟已关闭 (HUAZHU_RANDOM_DELAY=0)")
        return

    delay_seconds = random.randint(60, max_minutes * 60)
    logger.info(f"⏳ 随机延迟 {delay_seconds // 60} 分 {delay_seconds % 60} 秒后开始签到 "
                f"(避开固定时间签到, 防风控)")
    time.sleep(delay_seconds)


# ============================================================
# 推送通知
# ============================================================
def send_notify(title, content):
    """发送推送通知"""
    # Server酱推送
    push_key = os.environ.get("PUSH_KEY", "")
    if push_key:
        try:
            url = f"https://sctapi.ftqq.com/{push_key}.send"
            data = {"title": title, "desp": content.replace("\n", "\n\n")}
            resp = requests.post(url, data=data, timeout=10)
            if resp.status_code == 200:
                logger.info("Server酱推送成功")
        except Exception as e:
            logger.warning(f"Server酱推送异常: {e}")

    # Telegram Bot推送
    tg_token = os.environ.get("TG_BOT_TOKEN", "")
    tg_chat_id = os.environ.get("TG_CHAT_ID", "")
    if tg_token and tg_chat_id:
        try:
            url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            data = {"chat_id": tg_chat_id, "text": f"{title}\n\n{content}"}
            resp = requests.post(url, json=data, timeout=10)
            if resp.status_code == 200:
                logger.info("Telegram推送成功")
        except Exception as e:
            logger.warning(f"Telegram推送异常: {e}")

    # Bark推送
    bark_key = os.environ.get("BARK_KEY", "")
    if bark_key:
        try:
            url = f"https://api.day.app/{bark_key}/{quote(title)}/{quote(content)}"
            requests.get(url, timeout=10)
        except Exception as e:
            logger.warning(f"Bark推送异常: {e}")

    # PushPlus推送
    pushplus_token = os.environ.get("PUSHPLUS_TOKEN", "")
    if pushplus_token:
        try:
            url = "https://www.pushplus.plus/send"
            data = {"token": pushplus_token, "title": title, "content": content}
            requests.post(url, json=data, timeout=10)
        except Exception as e:
            logger.warning(f"PushPlus推送异常: {e}")


# ============================================================
# 华住会签到类
# ============================================================
class HuazhuCheckin:
    """华住会自动签到"""

    def __init__(self, cookie, device_token=""):
        self.cookie = cookie.strip()
        # V2.0: 设备指纹凭证, 缺失时签到必被风控拦截 (9002)
        self.device_token = (device_token or "").strip()
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self.session.headers["Cookie"] = self.cookie

    def _request(self, method, url, **kwargs):
        """封装请求，增加重试"""
        kwargs.setdefault("timeout", 30)
        for attempt in range(3):
            try:
                resp = self.session.request(method, url, **kwargs)
                # 不直接 raise_for_status, 让调用者处理
                return resp
            except requests.exceptions.RequestException as e:
                logger.warning(f"请求失败 (尝试 {attempt + 1}/3): {e}")
                if attempt < 2:
                    time.sleep(random.uniform(2, 5))
                else:
                    raise
        return None

    @staticmethod
    def _extract_field(data, field_names, default="?"):
        """从字典中尝试多个可能的字段名提取值，支持递归搜索嵌套字典"""
        if not isinstance(data, dict):
            return default
        # 先直接查找顶层字段
        for name in field_names:
            if name in data and data[name] is not None:
                return data[name]
        # 递归搜索嵌套字典（只搜索一层嵌套）
        for key, val in data.items():
            if isinstance(val, dict):
                for name in field_names:
                    if name in val and val[name] is not None:
                        return val[name]
        return default

    def get_sign_header(self):
        """获取签到头部信息 (签到状态)"""
        try:
            resp = self._request("GET", SIGN_HEADER_URL)
            data = resp.json()
            biz_code = str(data.get("businessCode", ""))
            response_des = data.get("responseDes", "")

            # businessCode 1003 = 未登录 (token过期)
            if biz_code == "1003" or "未登录" in str(response_des):
                log_and_notify(f"❌ Token已过期! (businessCode={biz_code}, responseDes={response_des})")
                log_and_notify(f"   请重新抓包获取新的Cookie/userToken")
                return {"is_signed": False, "token_expired": True}

            if biz_code == "1000":
                content = data.get("content", {})
                if isinstance(content, dict):
                    # 使用华住API实际字段名 (V2.0: 实测字段为 againSignInDays)
                    signed_days = content.get(
                        "againSignInDays",
                        content.get("continueDays", content.get("signedDays", content.get("totalSignDays", "?")))
                    )
                    is_signed = content.get("signToday", False)
                    today_point = content.get("point", "?")
                    member_point = content.get("memberPoint", "?")
                    log_and_notify(f"📋 签到状态: {'已签到' if is_signed else '未签到'} | 已签到{signed_days}天 | 今日积分: {today_point} | 总积分: {member_point}")
                    return {"is_signed": is_signed, "sign_days": signed_days}
                else:
                    log_and_notify(f"📋 签到头信息(非dict): {data}")
                    return {"is_signed": False}
            else:
                log_and_notify(f"⚠️ 获取签到状态失败: businessCode={biz_code}, msg={data.get('message', '')}, des={response_des}")
                log_and_notify(f"   完整响应: {json.dumps(data, ensure_ascii=False)[:300]}")
                return None
        except Exception as e:
            log_and_notify(f"⚠️ 获取签到状态异常: {e}")
            return None

    def do_checkin(self):
        """执行签到 - GET /game/sign_in?date={timestamp}
        V1.1.0: 遇到 429/99999 被限制时自动延迟重试
        """
        # 重试配置: HUAZHU_RETRY_COUNT (默认2次), HUAZHU_RETRY_DELAY_MIN (每次重试间隔分钟数, 默认15)
        try:
            max_retries = int(os.environ.get("HUAZHU_RETRY_COUNT", "2"))
        except ValueError:
            max_retries = 2
        try:
            retry_delay_min = int(os.environ.get("HUAZHU_RETRY_DELAY_MIN", "15"))
        except ValueError:
            retry_delay_min = 15

        # V2.0: 没有 deviceToken 时先给出明确预警, 否则只会得到无信息的 9002
        if not self.device_token:
            log_and_notify(
                "⚠️ 未配置 HUAZHU_DEVICE_TOKEN —— 签到请求缺少设备指纹, "
                "服务端会以 businessCode=9002「账号存在风险」拒绝"
            )
            log_and_notify(
                "   获取方式: 抓包 -> 华住会小程序点一次签到 -> "
                "找 GET /game/sign_in?date=...&deviceToken=v2%3A..."
            )

        for attempt in range(max_retries + 1):
            try:
                timestamp = int(time.time())

                # V2.0: 真实签到请求必须带 deviceToken, 否则被风控拦截(9002)
                # 兼容两种填法:
                #   - 填 URL 编码形式 (以 v2%3A 开头)  -> 直接拼进 query, 避免二次编码
                #   - 填解码形式     (以 v2: 开头)     -> 交给 requests 自动编码
                if self.device_token:
                    if "%" in self.device_token:
                        query = "date={}&deviceToken={}".format(
                            timestamp, self.device_token
                        )
                        resp = self._request("GET", SIGN_IN_URL + "?" + query)
                    else:
                        params = {"date": str(timestamp), "deviceToken": self.device_token}
                        resp = self._request("GET", SIGN_IN_URL, params=params)
                else:
                    params = {"date": str(timestamp)}
                    resp = self._request("GET", SIGN_IN_URL, params=params)
                data = resp.json()

                biz_code = str(data.get("businessCode", ""))
                response_des = data.get("responseDes", "")
                msg = data.get("message", "")
                content = data.get("content", {})

                # businessCode 1003 = 未登录 (token过期)
                if biz_code == "1003" or "未登录" in str(response_des):
                    log_and_notify(f"❌ 签到失败: Token已过期! (businessCode={biz_code})")
                    log_and_notify(f"   请重新抓包获取新的Cookie/userToken")
                    return False

                # V1.1.0: 429/99999 = 账号被限制, 延迟重试
                if (resp.status_code == 429 or biz_code == "99999"
                        or "restricted" in str(msg).lower() or "restricted" in str(response_des).lower()):
                    if attempt < max_retries:
                        wait_min = retry_delay_min
                        log_and_notify(f"🚫 账号被限制 (429/99999), {wait_min} 分钟后自动重试 "
                                       f"({attempt + 1}/{max_retries})...")
                        time.sleep(wait_min * 60)
                        continue
                    else:
                        log_and_notify(f"❌ 签到失败: 账号被限制, 已重试 {max_retries} 次仍失败")
                        log_and_notify(f"   完整响应: {json.dumps(data, ensure_ascii=False)[:300]}")
                        return False

                if biz_code == "1000":
                    if isinstance(content, dict) and content:
                        # 使用华住API实际字段名
                        points_earned = content.get("point", content.get("addPoints", "?"))
                        signed_days = content.get(
                            "againSignInDays",
                            content.get("continueDays", content.get("signedDays", content.get("totalSignDays", "?")))
                        )
                        member_point = content.get("memberPoint", "")
                        msg_parts = [f"✅ 签到成功! 获得 {points_earned} 积分 | 已签到{signed_days}天"]
                        if member_point:
                            msg_parts.append(f" | 总积分: {member_point}")
                        log_and_notify("".join(msg_parts))
                    else:
                        log_and_notify(f"✅ 签到成功! 返回: {content}")
                    return True
                elif "已签" in str(msg) or "already" in str(msg).lower() or "signed" in str(msg).lower():
                    log_and_notify(f"📌 今日已签到，无需重复签到")
                    return True
                elif biz_code == "9002" or "风险" in str(msg):
                    # V2.0: 9002 是风控拦截, 不是普通业务失败, 必须给出可执行的下一步
                    log_and_notify(f"🚫 签到被风控拦截: businessCode={biz_code}, msg={msg}")
                    if not self.device_token:
                        log_and_notify("   → 根因: 缺少 HUAZHU_DEVICE_TOKEN 设备指纹参数")
                        log_and_notify("   → 抓包取 deviceToken 后填入环境变量 / GitHub Secret")
                    else:
                        log_and_notify("   → 已带 deviceToken 仍被拦, 说明该 deviceToken 已过期")
                        log_and_notify("   → 或与本次请求的设备指纹不匹配, 需重新抓包更新")
                    log_and_notify(f"   完整响应: {json.dumps(data, ensure_ascii=False)[:300]}")
                    return False
                else:
                    log_and_notify(f"❌ 签到失败: businessCode={biz_code}, msg={msg}, des={response_des}")
                    log_and_notify(f"   完整响应: {json.dumps(data, ensure_ascii=False)[:300]}")
                    return False

            except Exception as e:
                log_and_notify(f"❌ 签到异常: {e}")
                return False
        return False

    def run(self):
        """运行签到流程"""
        log_and_notify(f"{'='*40}")
        log_and_notify(f"🏨 华住会自动签到")
        log_and_notify(f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        # 提取 userToken 用于日志展示
        token_part = ""
        if "userToken=" in self.cookie:
            token_val = self.cookie.split("userToken=")[1].split(";")[0]
            token_part = token_val[:8] + "***" + token_val[-4:]
        log_and_notify(f"🔑 Token: {token_part}")
        log_and_notify(f"{'='*40}")

        # 1. 获取签到状态
        sign_info = self.get_sign_header()

        # Token过期则直接返回失败
        if sign_info and sign_info.get("token_expired"):
            return False

        # 如果已签到则跳过
        if sign_info and sign_info.get("is_signed"):
            log_and_notify("✅ 今日已完成签到，跳过")
            return True

        # 随机延迟
        delay = random.uniform(1, 3)
        time.sleep(delay)

        # 2. 执行签到
        result = self.do_checkin()

        # 3. 签到后再查一次状态确认
        if result:
            time.sleep(random.uniform(1, 2))
            self.get_sign_header()

        log_and_notify("")
        return result


# ============================================================
# 主入口
# ============================================================
def main():
    """主函数"""
    global notify_messages
    notify_messages = []

    log_and_notify(f"🏨 华住会自动签到程序启动 (v{__version__})")
    log_and_notify(f"⏰ 当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    # V1.1.0: 启动随机延迟, 避开固定时间签到 (防风控)
    random_startup_delay()

    # 从环境变量获取Cookie
    cookie_str = os.environ.get("HUAZHU_COOKIE", "填写__tea_cache_tokens_10000004={XXXXX}")

    if not cookie_str:
        log_and_notify("❌ 未配置 HUAZHU_COOKIE 环境变量!")
        log_and_notify("请设置环境变量 HUAZHU_COOKIE 为华住会的Cookie")
        log_and_notify("Cookie 必须包含 userToken 字段")
        log_and_notify("多账号请用 & 或换行符分隔")
        send_notify("华住会签到失败", "\n".join(notify_messages))
        sys.exit(1)

    # 支持多账号，用 & 或换行分隔
    # V2.0 修复: 完整 Cookie 本身含 & (如 _gc_s_cs0_d0_sec0_part0=logs=1&id=...),
    # 旧逻辑无条件按 & 拆分, 会把单个账号的完整 Cookie 误拆成多个"账号"。
    # 现在改为: 有换行按换行; 单行则仅在出现多个 userToken= 时才按 & 拆。
    raw_cookie = cookie_str.strip()
    if "\n" in raw_cookie:
        cookies = [c.strip() for c in raw_cookie.split("\n") if c.strip()]
    elif raw_cookie.count("userToken=") > 1:
        cookies = [c.strip() for c in raw_cookie.split("&") if c.strip()]
    else:
        cookies = [raw_cookie] if raw_cookie else []

    # V2.0: deviceToken 与账号按顺序一一对应, 同样支持 & 或换行分隔
    # deviceToken 字符集为 base64 / URL 编码, 不含 &, 因此按 & 拆分是安全的
    device_token_str = os.environ.get("HUAZHU_DEVICE_TOKEN", "").strip()
    device_tokens = [
        t.strip()
        for t in device_token_str.replace("&", "\n").split("\n")
        if t.strip()
    ]

    log_and_notify(f"📊 共检测到 {len(cookies)} 个账号")
    if not device_tokens:
        log_and_notify("⚠️ 未配置 HUAZHU_DEVICE_TOKEN: 签到请求缺少设备指纹, "
                       "必将被风控拦截 (businessCode=9002)")
    elif len(device_tokens) < len(cookies):
        log_and_notify(f"⚠️ deviceToken 只有 {len(device_tokens)} 个, 少于账号数 {len(cookies)}; "
                       f"多出的账号会被风控拦截")
    log_and_notify("")

    success_count = 0
    fail_count = 0

    for idx, cookie in enumerate(cookies, 1):
        log_and_notify(f"🔄 开始处理第 {idx}/{len(cookies)} 个账号")

        # 检查 cookie 中是否包含 userToken
        if "userToken=" not in cookie:
            log_and_notify(f"⚠️ 第 {idx} 个账号的Cookie中未找到 userToken，请检查")
            fail_count += 1
            continue

        try:
            # V2.0: 按账号序号取对应的 deviceToken
            device_token = device_tokens[idx - 1] if idx - 1 < len(device_tokens) else ""
            checkin = HuazhuCheckin(cookie, device_token)
            result = checkin.run()
            if result:
                success_count += 1
            else:
                fail_count += 1
        except Exception as e:
            log_and_notify(f"❌ 第 {idx} 个账号处理异常: {e}")
            fail_count += 1

        # 多账号间随机延迟
        if idx < len(cookies):
            delay = random.uniform(3, 8)
            logger.info(f"账号间等待 {delay:.1f} 秒...")
            time.sleep(delay)

    # 汇总
    log_and_notify(f"\n{'='*40}")
    log_and_notify(f"📊 签到汇总: 成功 {success_count} | 失败 {fail_count} | 总计 {len(cookies)}")
    log_and_notify(f"{'='*40}")

    # 发送通知
    title = f"华住会签到 - 成功{success_count}/{len(cookies)}"
    send_notify(title, "\n".join(notify_messages))

    if fail_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
