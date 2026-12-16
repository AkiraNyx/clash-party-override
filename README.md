# AkiraNyx Clash Party 覆写

## 导入

1. 在 Clash Party 的「覆写」页导入 `dist/AkiraNyx-Clash-Party.js`。在目标订阅的「编辑信息」中选用该覆写，代理模式选「规则」。
2. 本覆写会替换订阅自带的代理组和分流规则。关闭会与它冲突的额外规则编辑或其他覆写，并关闭客户端内置的「DNS 覆写」。在运行时配置确认 `rules` 和 `dns` 生效。
3. 国外 DoH 使用 `节点选择`。首次启用前，确认该组选中可用的代理节点，并验证代理尚未连接时，引导 DoH 能直连。初始候选为 `https://223.5.5.5/dns-query`，可用文件开头的 `bootstrapDoH` 替换为经验证的 IPv4 HTTPS DNS 端点。
4. B 站默认直连。先在 `BiliBili 港澳台` 手选适用节点，再把 `BiliBili` 切到该组。广告默认拦截，QUIC 默认继续分流。没有匹配到支持 UDP 的出口时，由 `UDP 控制` 拒绝剩余 UDP。

## 分组顺序

`节点选择` 作为总入口置顶，业务组按实际分流规则的匹配顺序排列。`BiliBili 港澳台` 紧随 `BiliBili`，供主组切换；`UDP 控制` 位于末尾。规则依次处理广告与 QUIC、AI、Telegram、流媒体、游戏、系统服务、软件服务，再进入国内外通用规则和兜底。

`节点选择` 中的节点按配置文件 `proxies` 的原始顺序排列，普通订阅展开后的节点也沿用收到的列表顺序。使用 `proxy-providers` 时，先列出配置内的节点，再按代理集合的声明顺序引入各集合的节点，保留集合内部的顺序和更新机制。`DIRECT` 始终位于最后。业务组内的节点候选也沿用相同的来源顺序。

代理集合中的节点最终名称为 `DIRECT` 时，会显示为 `订阅 · DIRECT`；末尾的 `DIRECT` 保持真实直连。此名称保护在上游的替换、前后缀和表达式重命名之后执行。与覆写分组重名的代理集合使用内部别名，原有连接参数、筛选和更新设置保持生效。

微软、谷歌、Apple 的系统服务相邻排列，随后是 `GitHub`、这三家的软件服务与 `腾讯系软件服务`。Apple 系统规则会排除专用软件规则集，保留 Apple Music、TV 等服务的归类。

`GitHub` 默认跟随 `节点选择`，可手选节点或直连。`GitHub Copilot` 的专用域名优先匹配原有分组。

`腾讯系软件服务` 使用 MetaCubeX 的 `tencent` 规则集，默认直连，可手选代理。腾讯 AI、音乐、视频中已有专用规则的域名优先进入对应分组。腾讯云共享域名也在这份规则集的范围内。

## 游戏 UDP

Windows 开启 TUN 并允许 Mihomo 识别进程时，`游戏 UDP` 处理 Apex Legends、Battlefield 6、Battlefield 2042、Counter-Strike 2、VALORANT 和 PUBG 游戏进程的 UDP 流量。局域网直连、IPv6 拦截和启用的 DNS 守卫先于游戏 UDP 规则匹配。游戏的 TCP 仍按现有规则分流。

默认使用订阅配置 `proxies` 中第一个支持 UDP 的节点，也可以手选 `DIRECT` 或 `REJECT`。`proxy-providers` 的节点由内核运行时载入，无法在生成配置时筛选。配置中没有可识别的 UDP 节点时，默认选择 `REJECT`。

## DNS 与 IPv6 验收

- Tailnet 节点的 `100.64.0.0/10` 与 `fd7a:115c:a1e0::/48` 直连，适用于 SSH 等连接。IPv6 例外排在通用 IPv6 拦截之前，使用 Tailnet 地址需要设备已连接 Tailscale。
- 仅当校园网或局域网确实需要解析内部域名时，在文件开头的 `localDnsPolicy` 明确写入域名与授权解析器。常见本地后缀有空应答兜底。校园网地址 `172.172.255.20/32` 直接使用 IPv4 规则。
- `enableDnsGuard` 默认关闭。确认 Windows DNS 接管、TUN 设置和浏览器安全 DNS 后再启用。若需直连本地 DNS，将它的 IPv4 CIDR 填进 `allowedDnsIPv4`。这项守卫拦截进入内核的 53、853 端口连接。
- 通过客户端设置关闭 IPv6，并测试 IPv6 拦截。浏览器侧限制 WebRTC 非代理 UDP，再用实际经过代理的浏览器验证 DNS 和 WebRTC。规则文件只控制进入 Mihomo 的连接。

## GitHub Actions

仓库的 `.github/workflows/build.yml` 负责构建和发布。工作流在默认分支每日运行，也可在 Actions 页面手动运行。仓库需允许该工作流提交生成文件。工作流仅在校验通过且文件有变化时提交产物。

在 Clash Party 用 [固定 Raw URL](https://raw.githubusercontent.com/AkiraNyx/clash-party-override/main/dist/AkiraNyx-Clash-Party.js) 导入远程覆写。Actions 发布新版后，在客户端点覆写卡片的刷新按钮拉取并热重载。

修改构建数据时编辑 `build.py`，修改覆写设置时编辑 `override.template.js`。在项目目录本地运行 `python build.py` 生成，再运行 `node verify.mjs /path/to/mihomo` 检查。校验包含隔离内核的真实出口、节点顺序与集合更新测试，所有测试端点均在本机回环地址上。生成的规则数据来自 [MetaCubeX](https://github.com/MetaCubeX/meta-rules-dat) 和 [Telegram](https://core.telegram.org/resources/cidr.txt)，文件内记录源数据 SHA-256。
