# 华住会自动签到 🏨

每日自动签到华住会，支持 **GitHub Actions** 和 **青龙面板** 运行。

## ✨ 功能特性

- ✅ 每日自动签到，获取积分
- ✅ 多账号支持
- ✅ 签到前检测，避免重复签到
- ✅ **携带 deviceToken 设备指纹，绕过 businessCode=9002 风控拦截**
- ✅ 启动随机延迟 (默认随机等 1~30 分钟，防风控)
- ✅ 被限制 (HTTP 429) 时自动延迟重试
- ✅ 多种推送通知 (Server酱 / Telegram / Bark / PushPlus)
- ✅ 支持 GitHub Actions 定时运行
- ✅ 支持 青龙面板 运行

---

## 📱 获取 Cookie

### 方法：微信小程序抓包

1. 安装抓包工具 (推荐 [Charles](https://www.charlesproxy.com/)、[Fiddler](https://www.telerik.com/fiddler) 或手机端的 Stream)
2. 配置手机代理，**安装并信任 HTTPS 证书**，开启 HTTPS 解密
3. 打开微信 → 搜索「**华住会**」小程序
4. 进入 **会员** → **签到** 页面，点击签到
5. 在抓包工具中找到 `appgw.huazhu.com` 域名的请求
6. 复制请求头中的 **Cookie** 字段值，取其中的 `userToken=xxx`

> ⚠️ Cookie 有时效性（实测约 1~1.5 个月），失效后需要重新获取

> 💡 **判断抓包是否成功**：抓到的 HAR 里应该能看到带具体路径的请求（如 `appgw.huazhu.com/game/sign_header`）。如果列表里清一色只有域名 + `CONNECT` 方法、响应状态为 0，说明 HTTPS 没解密，必须回去打开解密开关重新抓。

---

## 🔑 获取 deviceToken（v1.2.0 起必需）

**不加这个参数，签到一定会被风控拦截**，返回：

```json
{"code": 9002, "message": "很抱歉，当前账号存在风险，暂时无法参与此活动"}
```

### 为什么需要它

真实的签到请求长这样：

```
GET https://appgw.huazhu.com/game/sign_in?date=1797209600&deviceToken=v2%3A6p0B8%2BRF7qj...
```

`deviceToken`（`v2:` 开头的一长串）是服务端下发的设备指纹凭证，用于判断请求是否来自可信设备。老版本脚本只传了 `date`，缺这一项 → 直接判定为异常请求。

### 怎么获取

1. 用上面的方法抓包，**在小程序里手动点一次「签到」**
2. 找到这条请求：`GET appgw.huazhu.com/game/sign_in?date=...&deviceToken=v2%3A...`
3. 把 `deviceToken=` 后面**整串**复制出来（从 `v2%3A` 开始一直到结尾，中间不要断开）
4. 填进 `HUAZHU_DEVICE_TOKEN` 环境变量 / GitHub Secret

> ✅ **两种格式都支持**：
> - URL 编码形式（以 `v2%3A` 开头）—— 原样粘贴即可，脚本不会二次编码
> - 解码形式（以 `v2:` 开头）—— 脚本会自动编码
>
> 📌 实测该值有效期较长（12-11 抓的 deviceToken 到 12-14 仍可用），但并非永久。若某天又开始报 9002，重新抓一次更新即可。

---

## 🚀 部署方式

### 方式一：GitHub Actions (推荐)

1. **Fork 本仓库**

2. **设置 Secrets**
   
   进入仓库 → `Settings` → `Secrets and variables` → `Actions` → `New repository secret`

| Secret 名称 | 说明 | 必填 |
|---|---|---|
| `HUAZHU_COOKIE` | 华住会Cookie，多账号用 `&` 或换行分隔 | ✅ |
| `HUAZHU_DEVICE_TOKEN` | 设备指纹凭证，从 `/game/sign_in?...&deviceToken=v2%3A...` 获取；**不配必报 9002** | ✅ |
| `HUAZHU_RANDOM_DELAY` | 启动随机延迟最大分钟数，默认 30；设 0 关闭 | ❌ |
| `HUAZHU_RETRY_COUNT` | 被限制 (429) 时自动重试次数，默认 2；设 0 关闭 | ❌ |
| `HUAZHU_RETRY_DELAY_MIN` | 每次重试间隔分钟数，默认 15 | ❌ |
| `PUSH_KEY` | Server酱推送Key | ❌ |
| `TG_BOT_TOKEN` | Telegram Bot Token | ❌ |
| `TG_CHAT_ID` | Telegram Chat ID | ❌ |
| `BARK_KEY` | Bark推送Key | ❌ |
| `PUSHPLUS_TOKEN` | PushPlus推送Token | ❌ |

3. **启用 Actions**
   
   进入仓库 → `Actions` → 点击 `I understand my workflows, go ahead and enable them`

4. **手动测试**
   
   进入 `Actions` → `华住会自动签到` → `Run workflow` → 点击运行

> 📅 默认每天北京时间 **08:05** 自动执行

---

### 方式二：青龙面板

1. **添加脚本**

   在青龙面板中，选择「脚本管理」，上传 `huazhu_checkin.py` 文件。

   或者通过「订阅管理」拉取仓库：
   ```
   名称: 华住会签到
   类型: 公开仓库
   链接: <你的仓库地址>
   定时类型: crontab
   定时规则: 0 8 * * *
   文件后缀: py
   ```

2. **配置环境变量**

   进入「环境变量」，添加：

   | 名称 | 值 | 必填 |
   |---|---|---|
   | `HUAZHU_COOKIE` | 你的华住会Cookie | ✅ |
   | `HUAZHU_DEVICE_TOKEN` | 设备指纹凭证（从 sign_in 请求的 query 取），不配必报 9002 | ✅ |
   | `HUAZHU_RANDOM_DELAY` | 随机延迟最大分钟数，默认 30 | ❌ |
   | `HUAZHU_RETRY_COUNT` | 被限制时重试次数，默认 2 | ❌ |
   | `HUAZHU_RETRY_DELAY_MIN` | 每次重试间隔分钟数，默认 15 | ❌ |
   | `PUSH_KEY` | Server酱Key | ❌ |

   > 多账号在同一个变量中用 `&` 或换行分隔；`HUAZHU_COOKIE` 与 `HUAZHU_DEVICE_TOKEN` **按顺序一一对应**

3. **创建定时任务**

   进入「定时任务」，新建任务：
   ```
   名称: 华住会签到
   命令: task huazhu_checkin.py
   定时规则: 5 8 * * *
   ```

   > ⏱️ **注意超时设置**：开启随机延迟 + 重试后，最坏情况耗时约 65 分钟（随机延迟 30 分钟 + 重试 2×15 分钟）。请将青龙任务的「超时」设置为 **70 分钟以上**，否则任务会被中途杀掉。也可通过环境变量调小延迟/重试参数。

---

### 方式三：本地运行

```bash
# 安装依赖
pip install -r requirements.txt

# 设置环境变量
# Windows PowerShell
$env:HUAZHU_COOKIE="你的Cookie"
$env:HUAZHU_DEVICE_TOKEN="v2%3A..."

# Linux/Mac
export HUAZHU_COOKIE="你的Cookie"
export HUAZHU_DEVICE_TOKEN="v2%3A..."

# 运行
python huazhu_checkin.py
```

> 💡 调试时建议先设 `HUAZHU_RANDOM_DELAY=0`，否则会先随机等最多 30 分钟。
>
> Windows PowerShell 单次临时设置：
> ```powershell
> $env:HUAZHU_RANDOM_DELAY=0; python huazhu_checkin.py
> ```

---

## 📋 多账号配置

多个账号的 Cookie 用 `&` 或换行符分隔，deviceToken **按相同顺序**配对：

```
# HUAZHU_COOKIE
userToken=aaaa...&userToken=bbbb...

# HUAZHU_DEVICE_TOKEN
v2%3Axxx...&v2%3Ayyy...
```

第 N 个 deviceToken 会绑定给第 N 个账号。

> 📌 v1.2.0 修复了一个隐蔽问题：完整 Cookie 里本身含 `&`（例如 `_gc_s_cs0_d0_sec0_part0=logs=1&id=...`），旧版本会把它误拆成多个「账号」导致全部失败。现在只在**检测到多个 `userToken=`** 时才按 `&` 拆分，单个完整 Cookie 不会被拆坏。

---

## 🔔 推送通知配置

| 渠道 | 环境变量 | 获取方式 |
|---|---|---|
| Server酱 | `PUSH_KEY` | [sct.ftqq.com](https://sct.ftqq.com/) |
| Telegram | `TG_BOT_TOKEN` + `TG_CHAT_ID` | [@BotFather](https://t.me/BotFather) |
| Bark | `BARK_KEY` | iOS Bark App |
| PushPlus | `PUSHPLUS_TOKEN` | [pushplus.plus](https://www.pushplus.plus/) |

---

## 📁 项目结构

```
dailyhuazhu/
├── huazhu_checkin.py          # 主签到脚本
├── requirements.txt           # Python依赖
├── README.md                  # 说明文档
├── .gitignore                 # Git忽略文件
└── .github/
    └── workflows/
        └── checkin.yml        # GitHub Actions 工作流
```

---

## ⚠️ 免责声明

- 本项目仅供学习交流使用
- 使用本脚本产生的一切后果由使用者自行承担
- 请勿用于商业用途或恶意用途
- 如有侵权，请联系删除

---

## 📝 更新日志

### v1.2.0 (2026-12-14)
- 🛡️ **修复 9002 风控拦截**：签到请求补上 `deviceToken` 设备指纹参数。此前只传 `date`，服务端判定请求异常，返回 `businessCode=9002`「当前账号存在风险，暂时无法参与此活动」
- ✨ 新增 `HUAZHU_DEVICE_TOKEN` 环境变量 / GitHub Secret，支持多账号按序配对
- 🔍 9002 失败时不再只打一行「签到失败」，而是直接指出缺 deviceToken 还是 deviceToken 已过期，并给出重新抓包的指引
- 🐛 修复完整 Cookie 含 `&` 被误拆成多账号的问题
- 🐛 修复签到状态里「已签到?天」的显示 —— 实际字段是 `againSignInDays`，此前 fallback 到 `?`

### v1.1.0 (2026-09-05)
- 🛡️ 新增启动随机延迟：定时任务触发后随机等待 1~30 分钟再签到，避免每天固定时刻签到被风控识别（可通过 `HUAZHU_RANDOM_DELAY` 配置，设 0 关闭）
- 🔁 新增被限制自动重试：签到遇到 HTTP 429 / businessCode 99999（账号被限制）时，自动延迟 15 分钟重试，最多 2 次（可通过 `HUAZHU_RETRY_COUNT`、`HUAZHU_RETRY_DELAY_MIN` 配置）

### v1.0.2 (2026-03-20)
- 🐛 修复签到信息返回"?"的BUG：根据API实际返回字段，修正展示信息为准确的“再签X天得奖励”及积分信息。

### v1.0.1 (2026-03-18)
- 🐛 修复API返回 `businessCode: 1003` (未登录/Token过期) 时被错误判断为签到成功的问题
- ✨ 增加对Token过期的明确提示，方便用户重新抓包

### v1.0.0 (2026-03-17)
- 🎉 初始版本
- ✅ 支持每日自动签到
- ✅ 支持多账号
- ✅ 支持 GitHub Actions + 青龙面板
- ✅ 支持多种推送通知
