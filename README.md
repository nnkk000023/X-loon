# X去广告 — Loon 3.5.1+ 插件套件

基于 **Loon 3.5.1 (Build 983)+** 新版插件（Plugin）、重写（Rewrite v2）与脚本（Script v2）语法编写的 X（原 Twitter）广告净化插件，支持在 Loon 界面可视化开关各项过滤功能，已配置 GitHub 远程订阅与图标。

## 一键远程订阅（推荐）

在 Loon 中选择 **插件 → 右上角 `+` → 从 URL 添加**，粘贴以下链接之一即可直接使用：

- **网页版安全配置（默认推荐，名称：`X去广告`）**
  ```text
  https://raw.githubusercontent.com/nnkk000023/X-loon/main/X-AdBlock-Web.lpx
  ```
- **全量客户端版（仅限已解除 SSL Pinning 的越狱/自签客户端，名称：`X去广告 (全量版)`）**
  ```text
  https://raw.githubusercontent.com/nnkk000023/X-loon/main/X-AdBlock-App.lpx
  ```

---

## 目录结构

```text
X-loon/
├── X-AdBlock-Web.lpx      # 网页版安全配置（远程订阅默认推荐）
├── X-AdBlock-App.lpx      # 全量客户端配置（含 api.x.com / api.twitter.com MitM）
├── assets/
│   └── x-icon.png         # 256×256 X 插件图标
├── scripts/
│   └── x-adblock.js       # 通用 JSON 响应净化脚本（JavaScriptCore 兼容）
├── tests/
│   └── verify.py          # 插件语法与脚本逻辑自动化测试
└── README.md
```

---

## 重要说明：我该选哪个 `.lpx` 插件？

由于苹果生态的 **SSL Pinning（证书锁定）** 机制，不同使用场景需要选择对应的插件版本：

| 使用场景 | 推荐插件 | 原理与效果 |
| --- | --- | --- |
| **普通未越狱 iPhone/iPad + App Store 原版 X App** | `X-AdBlock-Web.lpx`（`X去广告`） | 仅通过 `[Rule]` 屏蔽 `ads.x.com`、`analytics.x.com`、`scribe.x.com` 等独立广告与埋点域名，**绝不对 `api.x.com` 开启 MitM**，避免原版 App 因证书锁定而断网或无限转圈。 |
| **iOS Safari / 主屏幕 PWA 网页版 X（`x.com`）** | `X-AdBlock-Web.lpx`（`X去广告`） | Safari / PWA 不受 App SSL Pinning 限制，可完整解密 `/i/api/graphql/...` 与 `/i/api/1.1/...`，彻底移除信息流广告、回复区广告、推广趋势、视频前贴片与订阅弹窗。 |
| **已越狱（如 SSL Kill Switch）或已移除 SSL Pinning 的自签客户端** | `X-AdBlock-App.lpx`（`X去广告 (全量版)`） | 在网页版规则基础上额外解密 `api.x.com` 与 `api.twitter.com`，对原生客户端内部信息流也执行完整 JSON 广告净化。 |

> **提示**：如果你在未越狱设备上使用原版 X App，切勿手动将 `api.x.com` 或 `api.twitter.com` 加入 Loon 的 `[Mitm]`，否则会导致 X 客户端无法加载内容。若希望在未越狱设备上获得完整的无广告体验，建议在 Safari 中打开 `https://x.com` 并“添加到主屏幕”作为 PWA 使用。

---

## 插件功能与可调参数（`[Argument]`）

导入插件后，可在 Loon 插件详情页直接通过开关控制以下 8 个参数：

| 参数名 | 界面名称 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `enable_ad_block` | 启用去广告 | `true` | 脚本总开关，关闭后停止执行响应体过滤脚本 |
| `remove_promoted_tweets` | 移除推广推文 | `true` | 移除首页时间线、搜索结果、用户主页、推文详情回复及垂直视频流中的推广推文 |
| `remove_promoted_trends` | 移除推广趋势 | `true` | 移除探索页、热搜趋势及横幅中的推广内容 |
| `remove_video_ads` | 移除视频前贴片广告 | `true` | 清理视频播放配置中的 `vmapUrl`、`dynamic_ads`、`preroll` 等前贴片广告字段 |
| `remove_upsell` | 移除会员订阅弹窗 | `true` | 移除时间线插入的 Premium / Grok / 认证订阅推广提示卡片 |
| `remove_recommendations` | 移除推荐关注卡片 | `false` | 可选移除“推荐关注”“推荐订阅”“推荐话题”等模块（默认关闭） |
| `block_tracking` | 屏蔽广告埋点上报 | `true` | 拦截 `promoted_content/log.json` 与 `jot/client_event.json` 等遥测上报请求 |
| `debug_log` | 调试日志 | `false` | 在 Loon 控制台日志中输出每次拦截移除的条目统计 |

---

## Loon 必要设置检查清单

请确保你的 Loon 版本为 **3.5.1 (983) 或更高版本**，并确认以下设置均已开启：

1. **安装并完全信任 Loon MitM CA 证书**：
   - Loon → 配置 → MitM → 证书管理 → 生成并安装描述文件。
   - iOS **设置 → 通用 → 关于本机 → 证书信任设置** → 打开 Loon 根证书的完全信任开关。
2. **开启 Loon 核心开关**：
   - 运行代理总开关
   - **MitM** 开关
   - **Rewrite（复写）** 开关
   - **Script（脚本）** 开关
3. **节点分流要求**：
   - X 相关域名必须走代理策略，若被直连规则放行或无法连通，MitM 与脚本将无法生效。

---

## 本地离线导入（可选）

如果你更倾向于纯本地运行而不依赖远程脚本，可将 `scripts/x-adblock.js` 复制到 `iCloud Drive / Loon / Script / x-adblock.js`，并将 `.lpx` 中 `[Script]` 的远程链接改回 `"x-adblock.js"` 后导入。

---

## 调试与故障排查

- **查看拦截统计**：在插件参数中开启 **调试日志（`debug_log`）**，刷新 X 页面后前往 Loon 日志查看 `[X-AdBlock]` 开头的过滤输出。
- **翻页卡住 / 加载异常**：脚本已严格保护 `cursor-*`（`TimelineTimelineCursor`）游标及私信长连接接口。如遇异常，请尝试先关闭 `remove_recommendations` 或更新插件。
- **原版 App 无法联网**：请确认使用的是 `X-AdBlock-Web.lpx`（`X去广告`），且 Loon 全局 `[Mitm]` 中没有额外手动添加 `api.x.com` 或 `api.twitter.com`。

---

## 本地测试验证

仓库附带了自动化验证脚本（需要 Python 3 与 Windows 版 Microsoft Edge 无头环境）：

```powershell
py tests/verify.py
```

脚本会校验两个 `.lpx` 文件的 Loon 3.5.1+ 语法合规性、`#!source` 校验和、图标完整性、正则表达式匹配情况，并在真实 V8 JS 引擎中运行所有响应体去广告测试用例。
