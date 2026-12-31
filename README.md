# AkiraNyx Clash Party 覆写

## 桌面：Clash Party

1. 在「覆写」页通过 [桌面版 Raw URL](https://raw.githubusercontent.com/AkiraNyx/clash-party-override/main/dist/AkiraNyx-Clash-Party.js) 导入远程覆写，或下载该文件后导入为本地覆写。在目标订阅的「编辑信息」中选用该覆写，代理模式选「规则」。
2. 本覆写彻底替换订阅的分流规则：`rules` 和 `rule-providers` 全部由脚本生成，订阅的 `sub-rules` 一律删除，同名规则集也不合并。关闭会与它冲突的额外规则编辑或其他覆写，并关闭客户端内置的「DNS 覆写」。在运行时配置确认 `rules` 和 `dns` 生效。
3. 国外 DoH 使用 `节点选择`。首次启用前，确认该组选中可用的代理节点，并验证代理尚未连接时，引导 DoH 能直连。初始候选为 `https://223.5.5.5/dns-query`，可用文件开头的 `bootstrapDoH` 替换为经验证的 IPv4 HTTPS DNS 端点。
4. B 站默认直连。先在 `BiliBili 港澳台` 手选适用节点，再把 `BiliBili` 切到该组。广告默认拦截，QUIC 默认继续分流。没有匹配到支持 UDP 的出口时，由 `UDP 控制` 拒绝剩余 UDP。

## 手机：iOS Clash

在 iOS Clash 中通过 [iOS 专用 Raw URL](https://raw.githubusercontent.com/AkiraNyx/clash-party-override/main/dist/ios/AkiraNyx-Clash-iOS.js) 导入脚本覆写，应用到目标订阅后选「规则」模式。不要导入桌面脚本：其体积超过 iOS 版构建检查采用的 1 MiB URL 导入限制，而且含 Windows 进程规则。

首次应用时，内核需要能从脚本内的 HTTPS 地址下载三个 MRS 规则文件。若规则集加载报错，检查网络是否能访问这些地址，再刷新覆写；仅下载 JS 并不等于离线可用。已经安装旧版脚本的设备需刷新脚本后，才会使用与该脚本版本绑定的规则文件。

桌面和 iOS 的规则替换方式相同：监听器不再指定旧子规则，`rematch` 节点原先指向子规则的目标改回主规则。`proxy-providers` 是节点来源，不是规则集，会保留；脚本重建代理组时，也会保留监听器指定的出口、节点 `dialer-proxy` 等仍依赖的订阅组。仅被旧规则引用的组不会保留。

## 更新与个人设置

- **默认远程版：** Clash Party 在覆写卡片点刷新拉取发布版并热重载。刷新会替换整个 JS，手改的 `bootstrapDoH`、`localDnsPolicy`、`localDirectDomains`、`enableDnsGuard`、`allowedDnsIPv4` 等会丢失，守卫会恢复为关闭。
- **需要个人设置：** 下载对应版本的发布脚本，编辑文件开头的设置，再作为本地覆写导入并应用；若客户端只支持通过 URL 导入，就将定制版存放在自己的 HTTPS 地址并导入。保留这份设置；更新时把设置复制到新下载的脚本，再替换本地覆写。iOS 本地脚本仍需访问它指定的 MRS 服务器。

## 分组顺序

`节点选择` 作为总入口置顶，业务组按实际分流规则的匹配顺序排列。`BiliBili 港澳台` 紧随 `BiliBili`，供主组切换；`UDP 控制` 位于末尾。规则依次处理广告与 QUIC、AI、Telegram、流媒体、游戏、系统服务、软件服务，再进入国内外通用规则和兜底。

`节点选择` 中的节点按配置文件 `proxies` 的原始顺序排列，普通订阅展开后的节点也沿用收到的列表顺序。使用 `proxy-providers` 时，先列出配置内的节点，再按代理集合的声明顺序引入各集合的节点，保留集合内部的顺序和更新机制。`DIRECT` 始终位于最后。业务组内的节点候选也沿用相同的来源顺序。

同时使用多个代理集合，或混用静态节点和代理集合时，集合里的节点会加上 `订阅[来源] · ` 前缀，方便分别选择原本同名的节点。只有一个集合且无静态节点时，才使用 `订阅 · DIRECT` 这类保留名称别名。静态节点与覆写分组重名时使用独立别名，真实直连仍叫 `DIRECT`。

微软、谷歌、Apple 的系统服务相邻排列，随后是 `GitHub`、这三家的软件服务与 `腾讯系软件服务`。Apple 系统规则会排除专用软件规则集，保留 Apple Music、TV 等服务的归类。

`GitHub` 默认跟随 `节点选择`，可手选节点或直连。`GitHub Copilot` 的专用域名优先匹配原有分组。

`腾讯系软件服务` 使用 MetaCubeX 的 `tencent` 规则集，默认直连，可手选代理。腾讯 AI、音乐、视频中已有专用规则的域名优先进入对应分组。腾讯云共享域名也在这份规则集的范围内。

## 游戏 UDP

Windows 开启 TUN 并允许 Mihomo 识别进程时，`游戏 UDP` 处理 Apex Legends、Battlefield 6、Battlefield 2042、Counter-Strike 2、VALORANT 和 PUBG 游戏进程的 UDP 流量。局域网直连、IPv6 拦截和启用的 DNS 守卫先于游戏 UDP 规则匹配。游戏的 TCP 仍按现有规则分流。

默认使用订阅配置 `proxies` 中第一个支持 UDP 的节点，也可以手选 `DIRECT` 或 `REJECT`。`proxy-providers` 的节点由内核运行时载入，无法在生成配置时筛选。配置中没有可识别的 UDP 节点时，默认选择 `REJECT`。

## DNS 与 IPv6 验收

- Tailnet 节点的 `100.64.0.0/10` 与 `fd7a:115c:a1e0::/48` 直连，适用于 SSH 等连接。IPv6 例外排在通用 IPv6 拦截之前，使用 Tailnet 地址需要设备已连接 Tailscale。
- 桌面版默认将 `ts.net` 及其子域排除在 Fake-IP 之外，由本机 Tailscale 的 [MagicDNS 解析器](https://tailscale.com/docs/reference/quad100)（`100.100.100.100`）解析并直连。`localDnsPolicy` 中已有的同名解析器优先。Windows 可用 `Resolve-DnsName` 查询设备全名，核对结果是否为 Tailscale 中的设备地址。
- 未使用 Tailscale 或只需匹配自己的 Tailnet 时，可在本地桌面脚本中把 `enableTailscaleMagicDNS` 设为 `false`，再按需将自己的后缀加入 `localDnsPolicy` 和 `localDirectDomains`。个人后缀只保存在本地。iOS 版保留原有网段直连，不启用这项域名策略，因为 [iOS 通常只能同时运行一个 VPN](https://tailscale.com/docs/reference/faq/other-vpns)。
- 仅当校园网或局域网确实需要解析内部域名时，在文件开头的 `localDnsPolicy` 明确写入域名与授权解析器。如果应用通过主机名连接，且需要让明确授权的内部域名直连，也要加入 `localDirectDomains`：裸域名只匹配该名称，`+.campus.example` 匹配该域及其子域。常见本地后缀有空应答兜底。校园网地址 `172.172.255.20/32` 直接使用 IPv4 规则。
- `enableDnsGuard` 默认关闭。确认 Windows DNS 接管、TUN 设置和浏览器安全 DNS 后再启用。若需直连本地 DNS，将它的 IPv4 CIDR 填进 `allowedDnsIPv4`。这项守卫拦截进入内核的 53、853 端口连接。
- 通过客户端设置关闭 IPv6，并测试 IPv6 拦截。浏览器侧限制 WebRTC 非代理 UDP，再用实际经过代理的浏览器验证 DNS 和 WebRTC。规则文件只控制进入 Mihomo 的连接。

## 构建与发布

仓库的 [GitHub Actions](.github/workflows/build.yml) 在默认分支每日运行，也可手动运行。桌面和 iOS 产物通过校验后一起发布；仓库需允许该工作流提交 `dist`。

修改规则数据构建逻辑时编辑 `build.py`，修改覆写逻辑时编辑 `override.template.js`。本地构建使用 Python 3、Node.js 与支持 `convert-ruleset` 的 Mihomo，建议使用工作流锁定的内核版本：

```sh
python3 -m unittest test_build.py
python3 build.py --source-lock dist/source-lock.json
node verify.mjs /path/to/mihomo
python3 build-ios.py /path/to/mihomo
```

桌面验收包含在隔离的 Mihomo 内核中验证出口、节点顺序与集合更新；测试端点都在本机回环。规则数据来自 [MetaCubeX](https://github.com/MetaCubeX/meta-rules-dat) 和 [Telegram](https://core.telegram.org/resources/cidr.txt)，脚本内记录输入的 SHA-256。要重建已发布的一版，请切到当时的提交，再运行 `python3 build.py --replay-sources dist/source-lock.json`。锁文件指定 Geo 数据的固定上游提交和 Telegram 清单；已有输入文件也可用 `--geosite`、`--geoip`、`--telegram` 指定，重放时仍会校验摘要。未指定锁文件或本地输入时会获取最新数据。

iOS 从同次生成的桌面脚本取数据。若维护自己的 fork 或静态服务器，使用 `--rule-base-url` 指向你的 HTTPS 规则目录（例如 `https://raw.githubusercontent.com/你的账号/你的仓库/main/dist/ios/rules`），然后把生成的 JS 与 `rules/` 一并发布。构建器也支持用 `--desktop` 指定输入脚本、用 `--output` 指定独立的输出目录。

iOS 的导入地址不变；新脚本将三个 MRS 指向同一个内容摘要目录。默认分支保留最近 7 个不同的规则版本，老式无摘要路径仍保留供旧脚本使用。较久未更新的客户端若无法下载旧摘要目录，请刷新到当前脚本。如果确实要回滚到已移除的版本，请从该发布提交恢复当时的 JS 和三份配套 MRS，并让脚本引用该不可变快照的地址。
