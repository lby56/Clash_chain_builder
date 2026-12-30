# Clash Chain Builder

**这是 [lby56 维护的功能分支](https://github.com/lby56/Clash_chain_builder/tree/feature/fixed-exit-failover)**，由 [chuali-zi/Clash_chain_builder](https://github.com/chuali-zi/Clash_chain_builder) Fork 而来，沿用上游 [MIT 许可证](./LICENSE)。[上游基线](https://github.com/chuali-zi/Clash_chain_builder/tree/0c299a4af59dd4a74137a5cab42c83915a262784) 已支持两跳构建、命令行向导、自动第一跳、Google 基础规则、出口验证和 Clash for Windows 兼容输出。

**[下载 Windows x64 轻量版](https://github.com/lby56/Clash_chain_builder/releases/download/v0.1.0-dev.4/ClashChainBuilder-v0.1.0-dev.4-windows-x64.zip)** · [开发版发布记录及 SHA-256](https://github.com/lby56/Clash_chain_builder/releases)

本 Fork 从 `v0.1.0-dev.1` 开始独立记录开发版本。**Windows 轻量包不含 Python 解释器和第三方依赖**，建议使用本机 64 位 Python 3.12（支持 3.9 至 3.14），并准备好 pip 或 uv。

1. 完整解压到可写目录，保留 `chain_builder`、`config` 和 `scripts`。从旧版升级时建议使用新目录，原来的 `_internal` 无需复制。
2. 双击 `ClashChainBuilder.exe`。启动器使用本机 Python，缺少依赖时会通过 uv 或 pip 联网安装到解压目录的 `.packages`，不会自动下载 Python。首次安装可能需要等待。
3. 命令行可执行 `.\chain-builder.exe gui --hop1-count 3` 或 `.\chain-builder.exe build --help`。纯命令行模式无需图形依赖。测速和验证仍需另装 Clash Verge / Mihomo 或 Clash Premium。

**这个分支增加了什么**

- **[固定第二跳，多线路切换](#固定第二跳自动切换多条中转线路)**　自选中转节点和数量，按主备顺序切换，或按完整两跳延迟择优。所有候选共用一个 SOCKS5 落地。
- **[海外平台分流](#海外平台分流)**　支持按类别选择社交、即时通信、AI、影音、开发、办公、[微软服务](#微软服务)、电商、游戏和资讯。默认十类都经过固定落地。
- **[手机配置导出](#手机配置导出)**　单独生成 Android Clash Meta 的 `.yaml` 或 iOS 小火箭（Shadowrocket）的 `.conf`，也可以和电脑配置一起生成。
- **[中文桌面界面](#桌面界面与订阅管理)**　支持双击和带参数启动、节点筛选与测速、本地 YAML 和 CONF 编辑、保存后导入 Clash Verge。保留原有命令行入口。
- **[本地文件管理](#文件管理与防止覆盖)**　搜索、复制、改名、编辑或导入配置。同名文件自动编号，保留原件。
- **两类订阅独立管理**　机场链接和落地 IP 订阅可分别命名、加密保存、切换和删除。支持从多个 SOCKS5 落地中指定一个。
- **[默认全局禁用 IPv6](#全局禁用-ipv6)**　新配置、节点测速和出口验证默认仅使用 IPv4。支持手动恢复双栈。
- **可选出口验证**　可逐条核对公网 IPv4。检测站无响应时可重试或跳过验证，界面会标明未验证。
- **分流扩展**　补充 Google AI 域名，加入 Meta AI 和 Ping0 分流，增加 Ping0 的 IPv4 备用查询接口。

[下载本分支源码 ZIP](https://github.com/lby56/Clash_chain_builder/archive/refs/heads/feature/fixed-exit-failover.zip) · [桌面使用说明](#桌面界面与订阅管理) · [命令行参数](#cli-参数)

用机场订阅节点做**第一跳（中转）**，用购买的 SOCKS5 落地做**第二跳**，一键生成可导入 [Clash Verge](https://github.com/clash-verge-rev/clash-verge-rev) / [mihomo](https://github.com/MetaCubeX/mihomo) 的链式 YAML；加 `--target cfw` 可生成原版 Clash for Windows 的兼容配置。

> 🔰 **第一次接触链式代理 / Clash？** 请先看带配图的 **[链式代理保姆级教程](./链式代理教程.md)**，
> 从「Clash 为什么要读一个 YAML」讲起，本 README 更偏参数速查。

默认策略（无额外参数）：

| 流量 | 出口 |
|------|------|
| Claude / Anthropic、ChatGPT / OpenAI（含侧信道） | **第二跳**（挂了 → 断连，不漏真实 IP / 机场 IP） |
| Google（含 YouTube、Antigravity、Gmail、Gemini、Google Cloud） | **第二跳** |
| Meta AI（含登录和共享资源）、Ping0（`ping0.cc` 及其子域名） | **第二跳** |
| 下表所列海外平台及其已收录的登录、接口、媒体和下载域名 | **第二跳** |
| 内网 + 国内常用站 | **DIRECT** |
| 其余境外 | **第一跳机场** |

License: [MIT](./LICENSE)（可自由使用、修改、分发）。

---

## 目录

- [功能一览](#功能一览)
- [环境要求](#环境要求)
- [桌面界面与订阅管理](#桌面界面与订阅管理)
- [文件管理与防止覆盖](#文件管理与防止覆盖)
- [全局禁用 IPv6](#全局禁用-ipv6)
- [海外平台分流](#海外平台分流)
- [手机配置导出](#手机配置导出)
- [快速开始](#快速开始)
- [固定第二跳，自动切换多条中转线路](#固定第二跳自动切换多条中转线路)
- [Clash for Windows 兼容模式](#clash-for-windows-兼容模式)
- [第二跳凭证格式](#第二跳凭证格式)
- [规则预设与 config/](#规则预设与-config)
- [防漏 IP 说明](#防漏-ip-说明)
- [常用命令](#常用命令)
- [CLI 参数](#cli-参数)
- [输出与导入](#输出与导入)
- [项目结构](#项目结构)
- [扩展规则](#扩展规则)
- [故障排查](#故障排查)
- [免责声明](#免责声明)

---

## 功能一览

- **两跳链式代理**：mihomo 使用 `dialer-proxy`；原版 CFW 使用旧内核支持的 `relay`
- **CFW 兼容输出**：`--target cfw`，筛选兼容节点，转换规则与 DNS，使用 Clash Premium 测速和验证
- **任意顺序解析第二跳凭证**：`host:port:user:pass`、空格分隔、URL、标签形式等
- **TUI 选节点**：拉取订阅后测延迟，表格展示，按序号 / 关键字选择第一跳
- **自动第一跳（可选）**：`full-chain-auto` 把机场节点写入 YAML，由 mihomo 每 300 秒测速并选延迟最低的第一跳
- **出口验证**：临时启动目标内核，访问 IP 检测站确认真实出口；并做第二跳故障闭锁检查
- **可组合分流包**：`config/packs` + `config/presets`，默认 AI 和主流海外平台走落地、国内直连、其余走机场
- **命名输出**：分流、普通全链和自动全链分别输出独立文件；也可用 `--name` 自定义文件名

---

## 环境要求

| 项 | 说明 |
|----|------|
| uv | 包与虚拟环境（[安装](https://docs.astral.sh/uv/getting-started/installation/)） |
| Python | 3.9+（`uv sync` 按 `.python-version` 准备，推荐 3.12） |
| 依赖 | `uv sync`（`pyyaml` / `requests` / `rich`；开发含 pytest） |
| 桌面界面（可选） | `uv sync --extra gui` 安装 PySide6，建议使用项目指定的 Python 3.12。命令行不需要 Qt |
| mihomo | 装了 Clash Verge / mihomo 即可，自动定位（见下），实在找不到再设 `MIHOMO_BIN` |
| CFW（可选） | `--target cfw` 使用 Clash Premium；便携安装可用 `CFW_BIN` / `--cfw-core` 指定内核 |
| 系统 | Windows / macOS / Linux；测速与验证需要能启动内核 |

Windows 下若节点名乱码，可先执行：

```powershell
$env:PYTHONIOENCODING = "utf-8"
```

校验时如需复用已有的 `Country.mmdb`、`geoip.dat`、`geosite.dat`，可设置环境变量 `MIHOMO_GEODATA_DIR` 指向所在目录。校验过程只复制数据库，不改动客户端配置。

### mihomo 内核自动定位

工具会按从快到慢的顺序找内核，并用 `-v` 验证候选确实是 Meta 内核（GUI 主程序、非 Meta 的
clash 不会被误选）：

1. 环境变量 `MIHOMO_BIN` / `CLASH_META_BIN` / `CLASH_CORE_BIN` / `CLASH_BIN`（文件、目录或命令名皆可），
   以及 `MIHOMO_HOME` / `CLASH_HOME` / `CLASH_DIR` / `CLASH_VERGE_DIR` 指定的目录
2. 项目目录与当前工作目录（含 `bin/`、`core/`、`vendor/`）
3. `PATH`
4. Windows 注册表：卸载项的 `InstallLocation`、`App Paths`（Clash Verge / Nyanpasu 等装到非默认盘也能找到）
5. 正在运行的 Clash 进程所在目录（GUI 在跑就能定位到它自带的内核）
6. 常见安装位置：Program Files、`LocalAppData\Programs`、scoop、chocolatey、winget；
   macOS 的 `/Applications`、Homebrew；Linux 的 `/opt`、`/usr/local/bin`、`~/.local/bin`
7. 各本地磁盘根目录下的 `*clash*` / `*mihomo*` / `*verge*` 目录，以及 `Apps`、`Software`、`Tools`
   这类常见便携软件父目录

排查用：

```bash
uv run python -m chain_builder find-core          # 显示选中的内核、来源、版本
uv run python -m chain_builder find-core --all    # 列出所有候选及其可用性
```

---

## 桌面界面与订阅管理

从源码运行时，在 **Windows** 安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 后，解压整个项目，双击根目录的 `启动图形界面.cmd`。第一次启动会安装图形依赖。也可在项目目录用 PowerShell 启动。

```powershell
# 打开图形界面
uv run --frozen --extra gui python -m chain_builder gui

# 预填 5 个中转节点，按两跳延迟择优，每 30 秒检测一次
uv run --frozen --extra gui python -m chain_builder gui --hop1-count 5 --strategy url-test --check-interval 30

# 保留终端向导
uv run python -m chain_builder

# 纯命令行构建。两个环境变量分别存放机场和 IP 订阅链接
uv run python -m chain_builder build --url "$env:AIRPORT_URL" --hop2-url "$env:EXIT_URL" --hop2-index 1 --hop1-count 3
```

`--gui` 也能打开窗口。命令行参数可能出现在终端历史或进程列表中，敏感链接建议直接在窗口中填写。

![使用示例节点的桌面界面](./img/desktop.png)

### 选择、保存和使用订阅

1. **机场**　在「订阅地址」粘贴 Clash 订阅并点「加载」，也可点「导入本地 YAML」读取其中的 `proxies` 节点。
2. **落地**　在「第二跳」粘贴 IP 订阅并点「获取」。如果包含多个 SOCKS5 落地，选择其中一个固定使用。也可直接填写 `地址:端口:账号:密码`。IP 订阅需返回带账号密码的 SOCKS5 数据，支持每行一条的文本、Base64 文本、JSON 和 Clash `proxies` 列表。仅返回公网 IP 的查询链接无法提供 SOCKS5 凭证。
3. **保存**　点「我的订阅」，在机场和 IP 订阅对应的行分别点「保存」并命名。下次启动可分别从下拉框选取，再点「使用当前选择」。同名保存会询问是否更新，删除前也会确认。只保存主动选择的记录。
4. **选线路**　按主备顺序点选节点，或筛选后指定数量并点「选取前 N 个」。测速超时仍可手动选取。在「高级设置」可关闭自动测速、修改保存目录或探测间隔。
5. **生成**　右上角选择主客户端，左下角按需勾选「同时导出」，点右下角的生成按钮。默认写到 `output/`，遇到同名配置时自动保存为带编号的新文件。

Windows 通过当前用户的 DPAPI 加密存储到 `%LOCALAPPDATA%\ClashChainBuilder\subscriptions.bin`。macOS 使用系统钥匙串，Linux 需要 Secret Service。系统安全存储不可用时无法保存订阅。**生成的 YAML 和 CONF 都包含明文节点凭据**，请勿上传或分享。

### 全局禁用 IPv6

主窗口的「全局禁用 IPv6（仅 IPv4）」默认勾选。终端向导和 `build` 也默认开启，可显式加 `--disable-ipv6`。需要双栈时取消勾选，或加 `--allow-ipv6`。新旧配置分别保存，旧 YAML 需要重新生成并导入。保护开启时，导入按钮会检查旧文件中的相应设置。

- 在生成的配置中同时设置 [`ipv6: false`](https://wiki.metacubex.one/config/general/) 和 [`dns.ipv6: false`](https://wiki.metacubex.one/config/dns/)，内置 DNS 对 AAAA 查询返回空结果。Mihomo 节点附加 [`ip-version: ipv4`](https://wiki.metacubex.one/config/proxies/)。IPv6 地址的中转节点会被排除，直接指定 IPv6 落地会提示更换。
- [首条规则](https://wiki.metacubex.one/config/rules/)为 `IP-CIDR6,::/0,REJECT,no-resolve`，优先拦截显式 IPv6 目标，包括局域网 IPv6 地址。即使跳过出口验证，这些限制依然生效。
- **请使用规则模式（Rule）**。全链预设通过 `MATCH,CHAIN` 接管其余流量。全局代理模式（Global）会跳过路由规则。请核对 Clash Verge 的全局覆盖、DNS 与运行时配置，避免客户端重新开启 IPv6。
- 范围限于受该配置管理的流量。工具不会修改 Windows 网卡、防火墙或正在运行的配置。未被 Clash 接管的应用、浏览器自建连接、订阅下载等流量仍可能使用系统 IPv6。服务商在远端如何解析目标域名和选择出口也由服务商决定。

### 如何填写出口 IP

「指定出口 IPv4」填的是目标网站应看到的公网 IPv4。只有网关地址或不确定实际出口时，通常留空即可。启用验证时优先使用指定值，其次使用落地凭证中的出口提示，再以第一条线路的实测结果为准。指定值用于核对，无法让服务商分配该 IP。

- 默认开启「生成前验证出口 IP」。无法读取 IP 时，窗口提供「重试」「跳过验证并生成」「返回修改」。终端向导也可重试、跳过或取消。若已测到 IP 不一致，验证会报错。
- 可预先取消勾选，或在命令行加 `--no-verify`。这会跳过公网 IP 和故障闭锁实测，保留相同的 SOCKS5 设置。自动文件名会带 `_unverified`。指定 `--name` 或 `--out` 时沿用自定义名称。
- `--no-latency` 控制第一跳测速。脚本中希望两项都跳过时，给 `build` 同时加 `--no-latency --no-verify`。显式 `--exit-ip` 需要验证。

### 文件管理与防止覆盖

点主窗口底部的「文件管理」查看输出目录中的 `.yaml`、`.yml` 和 `.conf`。文件按修改时间排序，可搜索文件名、切换目录、刷新（`F5`）或点「打开目录」进入文件夹。

![使用示例文件的管理窗口](./img/file-manager.png)

| 操作 | 已有文件如何处理 |
|------|------------------|
| 生成、创建副本、另存为 | 同名时依次保存为 `美国.yaml`、`美国 (2).yaml`、`美国 (3).yaml`。两个窗口同时生成也会分开保存 |
| 双击编辑，按 `Ctrl+S` | 更新当前文件。如果打开后被其他程序修改，保存前会询问是否覆盖 |
| 重命名（`F2`） | 名称冲突时拒绝覆盖，保留两份文件 |
| 移到回收站 | 需确认，仅处理选中的本地文件。无法使用回收站时保留文件 |
| 导入 Clash Verge | 使用选中的文件，无需重新生成。更改本地文件不会修改已导入的配置 |

终端向导和 `build` 默认也会自动编号，包括指定 `--out` 或 `--name` 的情况。脚本请读取实际输出路径。确实需要固定路径并覆盖旧版本时，使用 `build --overwrite`。

### 编辑和导入

- 随时点「编辑文件」或按 `Ctrl+O` 打开编辑器。生成后默认打开最近保存的文件，也可打开其他 YAML 或小火箭 CONF。支持检查语法（`Ctrl+Enter`）、保存（`Ctrl+S`）和另存为（`Ctrl+Shift+S`）。语法检查无法判断线路是否可用。
- 对于 mihomo 配置，生成后点「导入 Clash Verge」，或在编辑器点「保存并导入 Verge」。工具通过 [Clash Verge 的 URL 协议](https://github.com/clash-verge-rev/clash-verge-rev.github.io/blob/main/docs/guide/url_schemes.md) 发起导入。请在客户端确认并选用配置。
- 文件通过本机 `127.0.0.1` 的一次性随机地址传递，读取后关闭，最长等待 60 秒。导入的配置不会自动同步本地修改，后续更新需重新导入。若客户端未注册协议，可点「文件管理」→「打开目录」手动导入文件。

---

## 海外平台分流

从 `v0.1.0-dev.3` 开始，选择「默认分流」后点「平台分流」，勾选要走固定第二跳的类别。**默认全选**，视频播放、安装包下载和游戏更新命中规则时都会消耗落地流量。选择「恢复原分流」可取消全部新增类别。点击「应用」后重新生成并导入文件，新设置才会生效。

![平台分流选择窗口](./img/platforms.png)

| 分类与规则文件 | 参数 | 平台示例 |
|---|---|---|
| [社交与社区](./config/packs/platform-social.yaml) | `social` | X、Facebook、Instagram、Threads、TikTok、Reddit、LinkedIn、Pinterest、Snapchat、Bluesky、Tumblr、Quora |
| [即时通信](./config/packs/platform-messaging.yaml) | `messaging` | Telegram、WhatsApp、Messenger、Discord、Signal、LINE、KakaoTalk、Viber |
| [AI 与编程助手](./config/packs/platform-ai.yaml) | `ai` | Grok、Perplexity、Microsoft Copilot、Cursor、Windsurf、Mistral、Poe、Hugging Face、Midjourney、OpenRouter |
| [影音与直播](./config/packs/platform-media.yaml) | `media` | Netflix、Disney+、Prime Video、HBO Max、Hulu、Spotify、Twitch、Apple TV、Apple Music、Crunchyroll、Vimeo |
| [开发与云服务](./config/packs/platform-dev.yaml) | `dev` | GitHub、GitLab、Docker、npm、PyPI、Stack Overflow、JetBrains、VS Code、AWS 控制台、Cloudflare、Vercel |
| [办公与协作](./config/packs/platform-work.yaml) | `work` | Microsoft 365、Outlook、Teams、OneDrive、Apple 账户、iCloud、Slack、Zoom、Notion、Figma、Dropbox、Adobe、Canva |
| [微软服务](./config/packs/platform-microsoft.yaml) | `microsoft` | 微软账号、Microsoft 365、Outlook、Teams、OneDrive、Copilot、Bing、Edge、Azure、Visual Studio、Xbox、Microsoft Store、Windows Update |
| [电商与支付](./config/packs/platform-shopping.yaml) | `shopping` | Amazon、eBay、AliExpress、Shopify、Etsy、Walmart、PayPal、Stripe、Wise、Booking、Airbnb |
| [游戏与商店](./config/packs/platform-games.yaml) | `games` | Steam、Epic、Xbox、PlayStation、Nintendo、Battle.net、Riot、EA、Ubisoft、GOG、Roblox、Minecraft |
| [搜索、资讯与知识](./config/packs/platform-info.yaml) | `info` | Bing、DuckDuckGo、Yahoo、Wikipedia、BBC、CNN、Reuters、纽约时报、Bloomberg、Medium、Substack、Coursera |

```powershell
# 打开界面，预选社交、通信、开发
.\chain-builder.exe gui --platforms social,messaging,dev

# 导出默认全部类别，附带 Android 和小火箭配置
.\chain-builder.exe wizard --platforms all --also-android --also-ios

# 仅保留旧版默认分流中的基础规则
.\chain-builder.exe wizard --platforms none

# 预览选择结果
.\chain-builder.exe show-ruleset --platforms work,shopping,games --head 0
```

- `--platforms` 仅适用于 `default`。选择部分分类时，原有 Claude、ChatGPT、Google（含 YouTube）、Meta AI 共享资源、Ping0、内网和国内分流仍然生效。例如取消影音分类后，YouTube 依旧命中 Google 包。自定义 `--packs` 组合可直接引用 `platform-social` 等完整包名。
- 每个域名后缀同时匹配根域名和子域名。Mihomo 还会生成对应的 DNS 策略和嗅探条目。小火箭沿用显式分流规则，DNS 行为由客户端决定。Telegram 另按[官方公布的网段](https://core.telegram.org/resources/cidr.txt)匹配直接连接 IP 的流量，IPv4 模式仍优先拒绝 IPv6。
- 域名参考 [domain-list-community](https://github.com/v2fly/domain-list-community)、[Microsoft 365 终结点](https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges)及 [Copilot 网络清单](https://docs.github.com/en/copilot/reference/allowlist-reference)。本地规则随版本发布。运行时无需下载这些域名清单。
- 没有将整个 Amazon S3、CloudFront 或 Akamai 公共域名交给固定落地。新域名、共享 CDN、纯 IP 游戏服务器和未被客户端接管的流量可能不命中。语音与联机还取决于各跳的 UDP 能力。网站地区限制、订阅权益及登录验证仍由平台决定。

### 微软服务

`v0.1.0-dev.4` 在「默认分流 → 平台分流」中增加「微软服务」。该类别可独立开启，包含个人账号与 Entra ID 登录、Microsoft 365、Teams、OneDrive、SharePoint、Copilot、Bing、MSN、Edge、Azure 门户与管理接口、Visual Studio、Xbox 和商店。**Windows Update、Microsoft Store 和 Office 的匹配下载也会使用第二跳，可能消耗较多流量。**

```powershell
# 保留基础规则，在可选分类中只开启微软服务
.\chain-builder.exe gui --platforms microsoft

# 预览微软和开发类的组合
.\chain-builder.exe show-ruleset --platforms microsoft,dev --head 0
```

- 旧版「办公与协作」「开发与云服务」「AI 与编程助手」「游戏与商店」「搜索、资讯与知识」保留原有范围。多个分类命中同一域名时仍使用第二跳，合并阶段会去重。取消微软分类后，上述分类已覆盖的域名仍可能经第二跳。
- Edge 根据所访问的网站分流。不会将浏览器或系统服务进程的全部请求强制送到第二跳。仅收录部分专用的 Azure 资源域名，避免整段匹配 `windows.net`、`azureedge.net`、`azurefd.net`、`azurewebsites.net` 等共享域名。未给 `msftconnecttest.com` 和 `msftncsi.com` 添加微软专用规则。
- Windows 服务需要由客户端实际接管流量。客户端未接管的连接、点对点传递优化、企业专用终结点和独立运营的中国区服务不保证命中。生成器不会修改 Windows 更新设置或主动下载更新。
- 规则参考微软的 [Microsoft 365 终结点](https://learn.microsoft.com/en-us/microsoft-365/enterprise/urls-and-ip-address-ranges)、[Azure 门户地址](https://learn.microsoft.com/en-us/azure/azure-portal/azure-portal-safelist-urls)、[Edge 终结点](https://learn.microsoft.com/en-us/deployedge/microsoft-edge-security-endpoints)和[传递优化说明](https://learn.microsoft.com/en-us/windows/deployment/do/waas-delivery-optimization-faq)。

## 手机配置导出

**只用手机**时，在窗口右上角选 `Android · Clash Meta` 或 `iOS · Shadowrocket`。**电脑和手机一起用**时，保留电脑客户端，在左下角「同时导出」勾选 Android、iOS 小火箭，或两者都选。各文件共用本次选定的中转顺序、SOCKS5 落地和分流预设。默认不附加手机文件。

例如，主文件叫 `home.yaml` 时，勾选两项会生成下列三份文件。打开「文件管理」即可查看、编辑或创建副本。同名文件自动编号。

| 文件 | 在设备上使用 |
|---|---|
| `home.yaml` | 按右上角选定的电脑客户端导入 |
| `home_android.yaml` | 将文件传到 Android，在 [Clash Meta for Android](https://github.com/MetaCubeX/ClashMetaForAndroid) 的「配置」中从文件导入，选中后使用规则模式并允许 VPN 连接 |
| `home_shadowrocket.conf` | 将文件传到 iPhone 或 iPad，在小火箭的「配置」页导入并启用，将「全局路由」设为「配置」 |

**小火箭首次连接前，请逐条核对代理链。** `HOP1-01` 是第一条中转，`HOP2-01` 是经它连接的落地。`CHAIN` 组只选 `HOP2`。配置中的 `chain=HOP1-01` 可能因客户端版本而未被识别。打开落地节点的 ⓘ，在「代理通过」（Proxy Through）中选择同号的 `HOP1`。如果本地配置节点不可编辑，可按 `[Proxy]` 中的服务器与凭据在首页手动添加节点，核对策略组引用。方向应为 **手机 → HOP1 → HOP2 → 目标**。[小火箭使用手册](https://github.com/LOWERTOP/Shadowrocket#代理通过代理链)

在手机上用 CONNECT 测试连接，再用浏览器访问 `ping0.cc` 核对公网 IPv4，并切换备用线路复测。默认分流和全链预设会把该域名送到 `CHAIN`。电脑验证只反映生成时的本机网络。确认手机的链路和实际出口前，请勿用于敏感业务。

### 命令行示例

```powershell
# 打开图形界面，预先勾选两个手机平台
.\chain-builder.exe gui --also-android --also-ios

# 单独生成手机配置，按向导填写订阅和落地
.\chain-builder.exe wizard --target android --out .\output\mobile.yaml
.\chain-builder.exe wizard --target ios --out .\output\mobile.conf

# 一次生成三份，订阅链接从当前终端的环境变量读取
.\chain-builder.exe build --url $env:AIRPORT_URL --hop2-url $env:EXIT_URL --hop2-index 1 --hop1-count 3 --also-android --also-ios --name home
```

源码运行时，将 `.\chain-builder.exe` 换成 `uv run python -m chain_builder`。`--out` 指定主文件完整路径。`--target ios` 使用 `.conf`，`--target android` 使用 `.yaml` 或 `.yml`。同一个客户端只生成一次。

### 手机端兼容范围

- **Android** 保留 Mihomo 的 `dialer-proxy`、自动切换、DNS 和分流策略，移除电脑进程规则、本地监听、控制接口及 TUN 设置，由手机客户端管理 VPN。请使用支持所选协议且具备所需 Geo 数据的版本。
- **iOS** 转换节点、分组、域名、IP 和最终规则。支持常见的 SOCKS5、HTTP、SS、Trojan、VMess、VLESS、AnyTLS、Hysteria2、TUIC 基本参数。遇到暂不支持的 Reality、gRPC、插件或无法安全表示的凭据时，会在写文件前提示。可以换节点，或取消勾选小火箭后再生成。
- **分流差异** 小火箭保留显式规则，并用内置域名补充常见 GeoSite 分类。没有完整的 GeoSite 库和 `GEOIP,GOOGLE` 网段，也不包含电脑进程规则。需要所有目标都经落地时选择「全链」。CONF 仅做结构和链路映射检查，Mihomo 校验针对转换前的 YAML。CONF 不提供导入 Clash Verge 的按钮。
- **IPv6** 默认关闭 IPv6 并拒绝 IPv6 目标。小火箭仍可能通过 IPv6 连接具有 AAAA 记录的节点。严格要求 IPv4 时，优先用提供商确认的 IPv4 节点地址，或为节点域名指定可靠的 IPv4 映射，并在设备上核实。生成器不会更改手机系统设置。
- **凭据** 手机配置含节点与落地的明文凭据，只通过可信方式传输。不要上传到公开链接、在线转换站或 GitHub。

## 快速开始

先装依赖（只需一次）：

```bash
uv sync
```

没有 uv 时，PowerShell 先执行，然后**新开一个终端**：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

向导首先选择客户端（回车选 mihomo，也可用 `--target` 跳过选择）。默认分流和普通全链模式会询问订阅、落地凭证和第一跳节点。自动第一跳模式只询问订阅与落地凭证，生成时选一个节点验证链路，导入后由目标内核持续测速选择。以下快速开始示例以 mihomo / Clash Verge 为例；CFW 的导入步骤见下一节。

### 分流（日常科学上网）

```bash
uv run python -m chain_builder
```

AI、Google 服务、Ping0 和所选海外平台走第二跳落地，国内直连，其余走机场。

### 固定第二跳，自动切换多条中转线路

在向导的 `hop1>` 输入 `0,2,4-6`，就会依次选中表格中的 0、2、4、5、6 号节点。只填一次第二跳 SOCKS5 凭证。输入期望的公网 IPv4，或回车采用第一条线路实测的出口。先用 `--filter` 缩小范围也可以。

```powershell
# 分流模式，自动取延迟最低的 3 个可用节点
uv run python -m chain_builder --hop1-count 3

# 全链模式，从指定地区选 5 个节点，按两跳总延迟择优
uv run python -m chain_builder --full-chain --filter 日本 --hop1-count 5 --strategy url-test

# 按名称指定主备顺序。请将节点名和示例 IP 改为自己的值
uv run python -m chain_builder --hop1 "日本 A" --hop1 "日本 B" --exit-ip 203.0.113.8
```

| 选项 | 行为 |
|---|---|
| `--hop1-count N` | 自动选择 N 个节点，N 至少为 1。加 `--no-latency` 时按订阅顺序取前 N 个。只有一条线路时没有备用线路 |
| 重复 `--hop1` | 按完整节点名选择。与 `--hop1-count` 互斥 |
| `--strategy fallback` | 默认按顺序使用首条健康线路。首选恢复后会切回，适合固定主备顺序 |
| `--strategy url-test` | 按整条链路的延迟选择，设置 100 毫秒容差，减少小幅波动引起的切换 |
| `--check-interval 30` | 每 30 秒探测所有候选线路，空闲时也检测。节点越多，探测流量越多 |
| `--check-timeout 5000` | mihomo 单次探测超时 5000 毫秒。CFW 使用内核自带超时 |
| `--exit-ip IPv4` | 核对每条线路的公网 IPv4，发现不一致时停止写入。网关地址和公网出口可以不同 |

**如何判断切换成功**

在 Clash Verge 的代理页查看 `CHAIN`。例如 `HOP2 203.0.113.8 - SOCKS5 via 日本 A` 切到 `via 日本 B`，两条线路共用同一落地服务器、端口、账号和密码。mihomo 为每条线路设置独立的 [dialer-proxy](https://wiki.metacubex.one/config/proxies/dialer-proxy/)，CFW 为每条线路生成 relay。两种配置都用完整链路访问 `https://www.gstatic.com/generate_204`，mihomo 还要求返回 204。[探测参数](https://wiki.metacubex.one/config/proxy-groups/)决定多久发现故障，切换作用于新连接，已断开的长连接需要应用重连。

**固定出口的边界**

- 默认逐条选路核对公网 IPv4。无法取得 IP 时可[选择跳过验证](#如何填写出口-ip)，此时只能确定落地配置相同。脚本模式 `build` 验证失败会报告错误，避免在无人值守时放宽出口要求。
- 导入后，[自动回退](https://wiki.metacubex.one/config/proxy-groups/fallback/)或[延迟择优](https://wiki.metacubex.one/config/proxy-groups/url-test/)只会在共用该落地的完整线路之间选择。所有线路都断开时，`CHAIN` 流量会失败。分流模式中原本就走 `HOP1` 的其他流量独立选路，国内直连规则保留。
- 运行时的健康检查只测可达性和延迟，不会持续比对公网 IP。请使用固定出口的 SOCKS5 服务。轮换 IP、按中转来源分配不同出口或粘性会话到期的服务都可能改变公网 IP。需要所有业务走指定出口时，请加 `--full-chain`。
- 生成的 YAML 含节点和落地凭据，请勿上传。多线路默认文件名增加 `_failover`。订阅更新后需重新生成。原有 `full-chain-auto` 单独使用时保留原逻辑，加 `--hop1-count` 或多次指定 `--hop1` 才启用完整链路的自动切换。

### 全链（开 Claude 时用）

```bash
uv run python -m chain_builder --full-chain
```

全部流量走第二跳，不设分流。YAML **不**嵌入 TUN（避免和 Verge 的 TUN 开关打架）。导入后在 Clash Verge 里：**保持规则模式 → 按需开 TUN**。不用这份配置时换回别的即可。

### 全链，第一跳自动选择

```bash
uv run python -m chain_builder --preset full-chain-auto
```

生成 `output/<第二跳出口IP>_<属地>_full-chain-auto.yaml`。这个模式会把订阅中的机场节点作为候选，`HOP1-AUTO` 组在 mihomo 运行时定期测速并选延迟最低的节点；第二跳始终是输入的 SOCKS5 地址。`--filter` 可以限定候选节点，`--hop1` 只指定生成时验证链路使用的节点。订阅节点列表是生成时的快照，订阅更新后需重新生成 YAML。导入后同样保持规则模式，按需开 TUN。

例如只让名称包含“日本”的机场节点参与自动选择：

```bash
uv run python -m chain_builder --preset full-chain-auto --filter 日本
```

按提示输入：

1. **机场订阅 URL**
2. **第二跳凭证**（任意顺序，见下方格式）
3. **第一跳节点**（分流和普通全链模式；空回车 = 生成时延迟最低的可用节点）

完成后写入（同一落地 IP 的分流 / 全链不再互相覆盖）：

```text
output/<第二跳出口IP>_<属地>.yaml                 # 分流
output/<第二跳出口IP>_<属地>_full-chain.yaml      # --full-chain
output/<第二跳出口IP>_<属地>_full-chain-auto.yaml # --preset full-chain-auto
```

示例：`output/167.253.38.151_US-California.yaml`  
全链：`output/167.253.38.151_US-California_full-chain.yaml`  
自定义名：`--name my-full` → `output/my-full.yaml`（`--out` 仍可指定完整路径）

导入：Clash Verge → Profiles → 导入本地文件 → 选用该 YAML。全链配置再在 Verge 里 **保持规则模式，按需开 TUN**（不要依赖配置文件里的 TUN）。

---

## Clash for Windows 兼容模式

原版 CFW 使用 Clash Premium，不能直接导入 mihomo 的所有配置。`--target cfw` 支持默认分流、`full-chain` 和 `full-chain-auto`；已实测 CFW 0.20.39 自带的 `Clash 2023.08.17-13-gdcc8d87` 内核。更老的内核请用自身的可执行文件校验。

```powershell
# 便携版：指定内核文件，不能指向 Clash for Windows.exe 主程序
$env:CFW_BIN = 'D:\Apps\Clash for Windows\resources\static\files\win\x64\clash-win64.exe'

# 默认分流下，AI、Google 和所选海外平台经两跳，国内直连，其余走机场
uv run python -m chain_builder --target cfw

# 全链 / 自动第一跳
uv run python -m chain_builder --target cfw --full-chain
uv run python -m chain_builder --target cfw --preset full-chain-auto --filter 日本

# 查看找到的原版内核；也可用 --cfw-core 指定文件
uv run python -m chain_builder find-core --target cfw
```

内核定位依次检查 `--cfw-core` / `CFW_BIN`、项目目录（含 `bin/`、`core/`）、常见 CFW 安装目录和 PATH。便携安装到其他目录时，直接指定路径最方便。CFW 的节点测速、出口验证和最终 `-t` 校验都使用 Clash Premium，不会用 mihomo 代替。仅生成文件、暂时没有旧内核时，可加 `--no-verify --no-latency`，完成提示会明确显示跳过校验。

默认输出：

```text
output/<IP>_<属地>_cfw.yaml
output/<IP>_<属地>_full-chain_cfw.yaml
output/<IP>_<属地>_full-chain-auto_cfw.yaml
```

导入到 CFW 的 Profiles 后，**保持 Rule / 规则模式**，再开启 System Proxy；需要接管不走系统代理的应用时，在 CFW 中开启 TUN。全链由 `MATCH,CHAIN` 实现，也保持规则模式。旧内核在全局模式下会重建 GLOBAL 组，里面会出现单跳、直连等选择。配置不嵌入 mihomo 的 TUN 参数。若 CFW 配置了自定义 DNS 覆盖，请确保没有覆盖生成的 DNS 策略和 `hosts`；仅开启系统代理也不会自动接管应用或浏览器自己发送的 DNS。

兼容模式的具体差异：

| 项目 | CFW 输出 |
|------|----------|
| 两跳链路 | `CHAIN = relay[第一跳, SOCKS5 落地]`；不使用会被旧内核忽略的 `dialer-proxy` |
| 自动第一跳 | `HOP1-AUTO` 定期测速，作为 relay 的第一项；候选只包含兼容的机场节点 |
| 第一跳协议 | SS / SSR / VMess / Trojan / Snell / HTTP / SOCKS5；有内核时还会校验实际参数 |
| 不兼容节点 | 排除 AnyTLS / VLESS / Hysteria2 / TUIC 等；SS 2022 和 Reality 等参数不能通过删除字段降级 |
| DNS 策略 | 每个域名对应一个字符串，解决 `cannot unmarshal !!seq into string` |
| 链式 DNS | Cloudflare DoH 经本机原生 TCP 隧道 → CHAIN → `1.1.1.1:443`，保留 TLS 证书校验；每条策略使用单个解析器 |
| 引导 DNS | 第一跳服务器域名用独立的直接 DoH 策略，避免全链 DNS 循环；普通分流 DNS 使用 `doh.pub` |
| GEOSITE | 生成时获取 MetaCubeX 的域名列表并展开，缓存到 `.cache/cfw-geosite/`；最终 YAML 不依赖运行时下载这些列表 |
| GEOIP,GOOGLE | 生成时展开 MetaCubeX 的 Google IPv4 / IPv6 列表，缓存到 `.cache/cfw-geoip/` |
| 进程和嗅探 | 保留精确进程名；无法保留进程通配符、进程路径正则和 mihomo sniffer，生成时提示覆盖差异 |
| UDP | 旧 relay 不支持 UDP；链路仅支持 TCP，无法转发 QUIC / UDP 应用 |

DNS 隧道只监听 `127.0.0.1:10554`。有端口冲突时，加 `--cfw-dns-port 10555` 后重新生成；临时测速/验证会自动使用独立端口，不与已导入配置共用。YAML 内的 `hosts` 将 DNS 客户端对 `1.1.1.1` 的连接导向本机隧道，隧道的远端仍是实际的 `1.1.1.1:443`，不修改 Windows hosts 文件。不要把这个映射地址用作直接 DNS 或第一跳服务器地址。

CFW 下显式 `--strict-full-chain` 会把已有规则的出口也统一到 CHAIN（保留 REJECT），不仅修改 MATCH；全链模式中的自定义规则同样遵循这一行为。

GEOSITE 的可读域名列表不能等价表达所有关键词/正则，CFW 的规则覆盖不完全等同于 mihomo。默认国内集合较大：实测展开配置约 4 MB、旧内核 `-t` 约 6 秒；首次生成还需下载列表。导入后订阅、域名列表有变化时需要重新生成。用户自定义规则中的不兼容语法会报出具体规则，不会悄悄删除。

开发验证可执行 `uv run pytest -q`；设置 `CFW_BIN` 后会同时运行原版 Premium 的配置加载测试。

## 第二跳凭证格式

以下写法均可识别（住宅 / 静态 SOCKS 常见粘贴格式）：

```text
proxy.ipdeep.com:7085:user:pass
1.2.3.4:1080:user:pass
1.2.3.4 1080 user pass
pass user 1080 1.2.3.4
user:pass@1.2.3.4:1080
socks5://user:pass@proxy.example.com:7085
socks5://proxy.example.com:7085:user:pass
ip=1.2.3.4 port=1080 user=u pass=p
1.2.3.4 proxy.example.com 7085 user pass   # IP=出口提示，host=网关
```

说明：

- 同时出现 **IPv4 + 域名** 时：域名作 SOCKS 服务器，IP 作出口提示
- `user` / `pass` 顺序若猜错，验证阶段会**自动对调重试一次**
- 密码中含 `:`、首尾空格、引号、`;` / `,` 分隔也尽量兼容

自测解析：

```bash
uv run python -m chain_builder parse-hop2 "proxy.ipdeep.com:7085:user:pass"
```

---

## 规则预设与 config/

规则数据在 `config/`，由 `chain_builder/ruleset.py` 按 **priority 从高到低** 合并。

### 默认预设 `default`（无参数即用此）

| Pack | 作用 |
|------|------|
| `private-direct` | 内网 / LAN → DIRECT |
| `anthropic` + `anthropic-sidechannel` | Claude 一方域名 + 官方侧信道 → CHAIN（第二跳） |
| `openai` + `openai-sidechannel` | OpenAI / ChatGPT 一方域名 + 侧信道 → CHAIN |
| `meta-ai` + `meta-ai-sidechannel` | Meta AI 网页、接口、账号登录及共享资源 → CHAIN |
| `ping0` | Ping0 主站、IPv4 / IPv6 查询等子域名 → CHAIN |
| `google-ai` | Gemini、AI Studio、Gemini API、NotebookLM、Vertex AI、Code Assist、Antigravity 等 → CHAIN |
| `google` | Google 地区域名、YouTube 视频 CDN、Antigravity、Gmail、Gemini、Workspace、Cloud 和 Google IP → CHAIN |
| `platform-*` | 十个可选的[平台分流包](#海外平台分流) → CHAIN，优先于国内规则 |
| `cn-direct` | B 站等国内常用 + `GEOSITE,CN` / `GEOIP,CN` → DIRECT |
| `MATCH` | → **HOP1**（其余境外走机场） |

其它预设：

| 预设 | 说明 |
|------|------|
| `ai-strict` | AI 核心域名、Anthropic / OpenAI 侧信道、Meta AI 登录与共享资源、Ping0 走第二跳 |
| `ai-minimal` | AI 核心域名和 Ping0 走第二跳，不包含整套 Google 规则及 Meta AI 共享资源包 |
| `full-chain` | 支持单个或多个中转节点，全部 `MATCH→CHAIN`，不嵌入 TUN；Verge 里保持规则模式，按需开 TUN |
| `full-chain-auto` | 第一跳从生成时的机场节点中定期测速自动选择，第二跳固定；其余全链设置同上 |

```bash
uv run python -m chain_builder presets
uv run python -m chain_builder show-ruleset --preset default --head 40
uv run python -m chain_builder show-ruleset --packs anthropic,openai,cn-direct
```

字段约定见 [`config/SCHEMA.md`](./config/SCHEMA.md)，目录说明见 [`config/README.md`](./config/README.md)。

### Legacy 插件别名

仍可用：`basic` / `full`（全走链）、`anthropic` / `openai` / `ai`。见：

```bash
uv run python -m chain_builder plugins
```

要全部走链、不设分流，用快速开始里的 `--full-chain`，不要抄带 `...` 的示例。

---

## 防漏 IP 说明

下面的 `dialer-proxy`、`respect-rules`、sniffer 和 GLOBAL 行为针对默认 mihomo 输出；CFW 使用上一节说明的 relay 与 DoH 隧道，进程/嗅探覆盖和 UDP 能力不同。

### 默认分流的链式流量防漏

命中 CHAIN 的流量包括 Claude、OpenAI、Google、Meta AI 和 Ping0。

1. 第二跳节点带 `dialer-proxy: <第一跳>`，必须经机场再连落地  
2. 单线路分流使用 `fallback: [第二跳, REJECT]`。多线路分流的 `CHAIN` 只包含共用相同第二跳的完整线路，禁止退回 DIRECT 或单独的中转节点。
3. 相关域名 DNS 使用 `#CHAIN`，并开启 `dns.respect-rules`  
4. sniffer `force-domain` 覆盖主要服务域名
5. 进程规则覆盖 `claude.exe`、`ChatGPT.exe` 和 `Antigravity.exe` 等客户端
6. 生成前断言 CHAIN 形态；验证阶段会注入不可达第二跳，若仍能拿到公网 IP 则拒绝写出  

**含义**：Claude / ChatGPT 业务在链路异常时宁可断连，也不应露出你家宽带 IP 或机场出口 IP。

普通全链和自动全链的 `CHAIN` 只包含第二跳，链路故障时连接失败，不回落到直连或单独的机场节点。自动全链中第二跳的 `dialer-proxy` 指向 `HOP1-AUTO`，该组只包含机场节点。全链配置的 DoH 解析器显式走 `DIRECT`，与默认分流的 AI 域名 DNS 策略不同。

### 默认分流不会保证的事情

- 走 **HOP1** 或 **DIRECT** 的流量本来就会露出机场 IP 或真实 IP（这是设计如此）  
- Clash / mihomo **进程退出**后，系统可能恢复直连；YAML 管不住已退出的内核  
- 侧信道包会把部分共享 SaaS（如 GCS / Sentry / Datadog）也送进 CHAIN，属于「宁可误伤」的取舍；可用 `ai-minimal` 关掉  

### 可选：Windows 防火墙 Kill Switch

进程退出后也要禁止旁路时，可用管理员 PowerShell：

```powershell
.\scripts\clash-chain-killswitch.ps1 Enable `
  -MihomoPath "C:\Program Files\Clash Verge\verge-mihomo.exe"

.\scripts\clash-chain-killswitch.ps1 Status
.\scripts\clash-chain-killswitch.ps1 Disable
```

会备份防火墙策略后收紧出站；影响其它直连软件。构建器**不会**自动执行此脚本。

### 严格全隧道模式（可选）

请用快速开始里的 `--full-chain`。`--strict-full-chain` 是旧开关，会叠在现有分流预设上强制 `MATCH→CHAIN`，生成的 YAML 更重，一般不用。

---

## 常用命令

```bash
# 分流（日常）
uv run python -m chain_builder

# 固定第一跳的全链
uv run python -m chain_builder --full-chain

# 第一跳按延迟自动选择的全链
uv run python -m chain_builder --preset full-chain-auto

# 只测第二跳解析
uv run python -m chain_builder parse-hop2 "proxy.ipdeep.com:7085:user:pass"
```

---

## CLI 参数

| 参数 | 说明 |
|------|------|
| `--target` | 主输出可选 `mihomo`（默认）、`cfw`、`android`、`shadowrocket`（别名 `ios`） |
| `--also-android` | 同时保存 Android Clash Meta YAML |
| `--also-ios` | 同时保存 iOS 小火箭 CONF，别名 `--also-shadowrocket` |
| `--cfw-core` / `CFW_BIN` | CFW 的 Clash Premium 内核文件路径 |
| `--cfw-dns-port` | CFW 本机 DoH 隧道端口，默认 `10554`；端口冲突时修改并重新生成 |
| `--url` | 机场订阅 URL |
| `--hop2` | 第二跳凭证字符串，与 `--hop2-url` 二选一 |
| `--hop2-url` / `--hop2-index` | IP 订阅链接和落地序号（从 1 开始）。命令行遇到多个落地时需指定序号 |
| `--gui` | 打开桌面界面，可使用相同的构建参数预填 |
| `--hop1` | 按名称精确匹配，重复使用可指定多个中转节点 |
| `--hop1-count`、`--strategy`、`--check-interval`、`--check-timeout`、`--exit-ip` | 见[多线路参数与示例](#固定第二跳自动切换多条中转线路) |
| `--filter` | 节点名过滤关键字（如 `日本` / `jp`） |
| `--full-chain` | 全链模式：全部走第二跳、不设分流；YAML 不嵌入 TUN（向导流程不变） |
| `--preset` | `config/presets` 名，默认 `default`；或 legacy 插件名 |
| `--platforms` | 默认分流的平台选择，支持 `all`、`none` 或逗号分隔的类别，例如 `social,games` |
| `--packs` | 逗号分隔 pack id，临时组合 |
| `--match-default` | 覆盖 `MATCH`：`hop1` / `hop2` / `chain` / `direct` / `reject` |
| `--strict-full-chain` | 强制全隧道 `MATCH→CHAIN` |
| `--rules-file` | 追加自定义规则（每行一条，需已含策略名） |
| `--name` | 输出文件名（写到 `--out-dir`，默认 `./output`；可省略 `.yaml`） |
| `--out` / `--out-dir` | 完整输出路径（优先于 `--name`） / 输出目录 |
| `build --overwrite` | 仅脚本构建可显式允许替换同名文件，默认自动编号 |
| `--disable-ipv6` / `--allow-ipv6` | 默认仅 IPv4，可显式恢复 IPv6 双栈（`--enable-ipv6` 也可用） |
| `--no-latency` | 跳过生成时的机场测速；自动模式导入后仍会由 mihomo 定期测速 |
| `--no-verify` | 跳过公网出口与故障闭锁实测，不能和 `--exit-ip` 同用 |
| `MIHOMO_BIN` | 环境变量，指定 mihomo / verge-mihomo 路径（自动定位失败时才需要） |

子命令：`wizard`（默认）、`gui`、`build`、`parse-hop2`、`presets`、`show-ruleset`、`plugins`、`find-core`。

---

## 输出与导入

1. 在图形界面点「导入 Clash Verge」，或打开 Clash Verge → **Profiles** → 手动导入刚生成的 YAML
2. 选中配置并保持 **规则模式**，按需开启系统代理或 TUN。全链通过 `MATCH,CHAIN` 实现，分流规则会把 AI 送进 CHAIN。
3. 策略组含义：  
   - **CHAIN**：第二跳链式；分流配置故障时回落 REJECT，全链配置故障时连接失败
   - **GLOBAL**（全链）：全局模式列表，默认第一项是 CHAIN  
   - **HOP1**（分流）：默认境外流量走的第一跳  
   - **HOP1-AUTO**（自动全链）：定期测速，在机场候选节点中选择第一跳
4. 在规则模式下打开 [Ping0](https://ping0.cc/) 查看出口，或运行下方命令。请将 `7890` 换成客户端实际的混合端口，结果应与第二跳的公网 IPv4 一致。

```bash
curl --proxy http://127.0.0.1:7890 https://ipv4.ping0.cc
```

[Ping0 的 IPv4 接口](https://ping0.cc/ip/api)也是构建时的最后一个备用出口查询地址。这里只核对 HTTP 请求的公网 IPv4。仅在显式允许双栈且落地支持 IPv6 时测试 IPv6。浏览器 WebRTC、DNS 等检测结果还取决于客户端设置。

[Meta AI](https://www.meta.ai/) 的 [Meta、Facebook 或 Instagram 登录](https://www.meta.com/en-gb/help/artificial-intelligence/943942350800511/)建议使用默认分流或 `ai-strict`。访问规则列出的共享主机（例如 `www.facebook.com`、`www.instagram.com` 和 `*.fbcdn.net`）时，普通网页也会走第二跳。分流规则无法改变账号权限或服务的地区可用性。

生成前会尽量用目标内核跑 `-t`。mihomo 未找到内核时提示跳过；CFW 正常测速/验证要求有原版内核，显式 `--no-verify --no-latency` 才可仅生成。CFW 的导入步骤和限制见 [兼容模式](#clash-for-windows-兼容模式)。

---

## 项目结构

```text
clash/
├── README.md
├── LICENSE                 # MIT
├── pyproject.toml          # 依赖与项目元数据（uv）
├── uv.lock
├── 启动图形界面.cmd        # Windows 双击启动
├── chain_builder/          # 主程序
│   ├── cli.py              # 命令行 / 向导
│   ├── desktop*.py         # 桌面界面、文件管理、编辑器和后台任务
│   ├── output_files.py     # 同名配置自动编号
│   ├── subscriptions.py    # SOCKS5 落地订阅解析
│   ├── local_store.py      # 订阅加密存储
│   ├── verge_import.py     # 本机一次性传递配置
│   ├── failover.py         # 固定落地的多线路切换
│   ├── hop2.py             # 第二跳凭证解析
│   ├── fetch.py            # 订阅拉取
│   ├── tui.py              # 节点选择 + 测速
│   ├── builder.py          # YAML 组装 + 防漏断言
│   ├── ruleset.py          # 读取合并 config/
│   ├── verify.py           # 临时内核验证出口
│   ├── mihomo.py           # 查找 / 拉起 mihomo
│   └── plugins/            # legacy 规则插件
├── config/
│   ├── packs/              # 原子规则包
│   └── presets/            # 组合预设
├── scripts/                # 可选 kill switch 等
├── ref/                    # 手工参考配置
├── tests/                  # 解析 / 规则 / 防漏审计
└── output/                 # 生成结果（默认 gitignore）
```

---

## 扩展规则

1. 在 `config/packs/` 新增 YAML（见 `SCHEMA.md`：`id` / `target` / `priority` / `rules` …）  
2. 在 `config/presets/*.yaml` 的 `compose` 里引用  
3. `uv run python -m chain_builder show-ruleset --preset your-preset` 预览  

也可继续用 legacy `RulePlugin`（`chain_builder/plugins/builtin/` + `registry.py`），但新规则优先放 `config/`。

---

## 故障排查

| 现象 | 可能原因 / 处理 |
|------|----------------|
| 订阅拉不到 | 需 Clash UA；检查 URL、网络；脚本会重试并尝试 `flag=clash` |
| 第二跳解析失败 | 用 `parse-hop2` 自测；推荐 `host:port:user:pass` |
| 验证出口失败 | 第一跳延迟过高 / 落地凭证反了（会自动对调一次）/ 网关不可达 |
| `assert_fail_closed_*` | 生成逻辑自检失败，属程序问题或规则被改坏 |
| mihomo 找不到 | 先跑 `uv run python -m chain_builder find-core --all` 看候选；仍找不到就设 `MIHOMO_BIN` |
| Claude 仍露机场 IP | 确认用了生成的配置且走 CHAIN；检查是否未开系统代理/TUN；进程是否被规则命中 |
| 国内站变慢 | 确认命中 DIRECT / `GEOSITE,CN`；必要时加域名到 `cn-direct.yaml` |

---

## 免责声明

本工具仅供学习与个人网络调试。请遵守当地法律法规及服务商条款；不要将配置用于未授权访问或侵犯他人权益。作者不对使用后果承担责任。软件按 MIT 许可「按现状」提供，无任何担保。

---

## License

[MIT License](./LICENSE) — 可自由使用、复制、修改、合并、发布、再许可与销售，只需保留版权与许可声明。
# Clash_chain_builder
