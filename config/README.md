# 分流规则 Config（可组合）

本目录存放**可组合的分流规则包**。由 `chain_builder/ruleset.py` 读取合并，CLI 默认 `--preset default`。

## 目录

```
config/
  README.md                 # 本说明
  SCHEMA.md                 # 字段约定
  packs/                    # 单个规则包（原子、可组合）
    private-direct.yaml     # 内网 / LAN → DIRECT
    cn-direct.yaml          # 国内常用站 → DIRECT
    anthropic.yaml          # Anthropic/Claude 一方域名 → HOP2
    anthropic-sidechannel.yaml  # Claude 侧信道（GCS/Datadog/…）→ HOP2（防漏）
    openai.yaml             # OpenAI/ChatGPT 一方域名 → HOP2
    openai-sidechannel.yaml # OpenAI 侧信道 → HOP2
    meta-ai.yaml            # Meta AI 和 Meta 账号 → HOP2
    meta-ai-sidechannel.yaml # Facebook、Instagram 登录和共享资源 → HOP2
    platform-*.yaml         # 十类海外主流平台，默认全部走固定落地
    ping0.yaml                # Ping0 主站与子域名 → HOP2
    google-ai.yaml          # Gemini / AI Studio / NotebookLM / Vertex AI 等 → HOP2
    google.yaml             # Google、YouTube、Antigravity、Gmail 等 → HOP2
  presets/                  # 组合预设
    default.yaml            # AI、Google、Ping0 和勾选的海外平台→HOP2，国内→DIRECT，其余→HOP1
    full-chain.yaml         # 全部 MATCH→CHAIN，无分流；Verge 保持规则模式，按需开 TUN
    full-chain-auto.yaml    # 全链；第一跳由 mihomo 对机场节点定期测速自动选取
```

## 策略占位符

规则包里的 `target` 在将来合并时解析为：

| target | 含义 |
|--------|------|
| `hop2` | 第二跳链式代理（fail-closed / REJECT，不漏真实 IP / 机场 IP） |
| `hop1` | 第一跳机场节点 |
| `direct` | 直连 |

规则条目**不写**策略名（如 `,DIRECT`），只写匹配部分，例如：

```yaml
rules:
  - DOMAIN-SUFFIX,bilibili.com
  - PROCESS-NAME,claude.exe
```

合并器会追加 `,$TARGET`。

## 默认组合意图（`presets/default.yaml`）

1. **private-direct** — 内网绝不走代理  
2. **anthropic + anthropic-sidechannel** — Claude 相关（含官方文档要求的侧信道）强制 HOP2  
3. **openai + openai-sidechannel** — ChatGPT/OpenAI 强制 HOP2  
4. **google** 匹配 Google、YouTube、Antigravity、Gmail 等服务的域名和 Google IP，经 HOP2。`google.cn` 也匹配此包。
5. **meta-ai + meta-ai-sidechannel** 覆盖 Meta AI、账号登录和图片等共享资源。
6. **ping0** 将出口检测送往第二跳，优先于国内直连规则。
7. `platform-*` 包含十个可选平台包，优先级 290。使用 `--platforms none` 可移除这些包并保留原有规则，详见[平台清单](../README.md#海外平台分流)。
8. **cn-direct** 将 B 站等国内常用服务及命中 `GEOSITE,CN` / `GEOIP,CN` 的流量直连。
9. **MATCH → hop1** 将其余流量送往第一跳机场。

## 微软服务

`platform-microsoft` 可以单独选择，也可和办公、开发、游戏等类别一起使用。不同包共享同一域名时会自动去重。默认将微软服务及匹配的更新下载送往固定第二跳，具体范围见[微软服务说明](../README.md#微软服务)。

## Meta AI 和 Ping0

`default`、`ai-minimal`、`ai-strict` 均加载 [meta-ai](./packs/meta-ai.yaml) 和 [ping0](./packs/ping0.yaml)。`DOMAIN-SUFFIX,ping0.cc` 同时覆盖主站、`ip.ping0.cc`、`ipv4.ping0.cc` 和 `ipv6.ping0.cc`。两个全链预设已通过 `MATCH,CHAIN` 覆盖这些请求。

默认分流和 `ai-strict` 另外加载 [meta-ai-sidechannel](./packs/meta-ai-sidechannel.yaml)。该包会影响同一主机上的普通 Facebook、Instagram 页面和共享 CDN。自定义组合可按需省略该包。

```bash
uv run python -m chain_builder show-ruleset --packs meta-ai,meta-ai-sidechannel,ping0
```

## Google AI

`default`、`ai-minimal`、`ai-strict` 均加载 [google-ai](./packs/google-ai.yaml)。该包对 Gemini、AI Studio、NotebookLM、Vertex AI 等配置域名规则、DNS 策略和嗅探。区域 Vertex AI 使用带地区前缀的 API 地址，因此 `googleapis.com` 下的 DNS 统一经 CHAIN 解析。其他 Google API 的业务连接仍按所选预设匹配。

`default` 同时加载 `google`，包含 Google 登录、通用静态资源、Gmail 和 YouTube 等。只想在自定义组合中加入 Google AI 时可使用 `--packs private-direct,google-ai,cn-direct`。

## 使用

```bash
# 列出预设 / 规则包
uv run python -m chain_builder presets

# 预览合并结果（不生成完整 profile）
uv run python -m chain_builder show-ruleset --preset default --head 40

# 构建时选用预设（默认就是 default）
uv run python -m chain_builder build --url ... --hop2 "..." --preset default

# 临时组合若干 pack
uv run python -m chain_builder show-ruleset --packs anthropic,openai,cn-direct
```

合并顺序：按各 pack 的 `priority` **从高到低**插入 rules（HOP2 包 priority 高于 DIRECT 包，避免被 CN 兜底误伤）。

## 维护原则

- Anthropic / OpenAI：**宁可误伤，不可漏 IP**  
- 侧信道单独成 pack，可在预设里去掉（若你接受遥测走别的出口）  
- 国内站：手维护高频后缀 + `GEOSITE,CN` / `GEOIP,CN` 兜底  
