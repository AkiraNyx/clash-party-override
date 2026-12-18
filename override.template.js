// AkiraNyx Clash Party 覆写。使用订阅提供的节点。
const options = {
  // 需要能在代理启动前直连，保留 TLS 证书校验。
  bootstrapDoH: null,
  // 示例：{ "+.campus.example": "192.168.1.53" }。仅填写明确授权的内部域名与解析器。
  localDnsPolicy: {},
  // 仅写明确允许绕过代理的域名：裸域名精确匹配，+.domain 匹配该域和子域。
  localDirectDomains: [],
  // DNS 接管验证通过后再开启。允许直连的 DNS 地址填 IPv4 CIDR。
  enableDnsGuard: false,
  allowedDnsIPv4: [],
};

const buildData = /* BUILD_DATA */ null;
const primaryGroup = "节点选择";
const gameUdpGroup = "游戏 UDP";
const gameProcesses = [
  "r5apex.exe", "r5apex_dx12.exe", "bf6.exe", "BF2042.exe", "cs2.exe",
  "VALORANT-Win64-Shipping.exe", "TslGame.exe",
];
const nativeUdpTypes = new Set(["hysteria", "hysteria2", "tuic", "shadowquic", "sudoku", "openvpn"]);
const optionalUdpTypes = new Set([
  "ss", "ssr", "socks5", "vmess", "vless", "snell", "trojan", "wireguard",
  "gost-relay", "mieru", "anytls", "masque", "trusttunnel", "tailscale", "zerotier", "easytier",
]);
const directProviderName = "anx-direct-last";
const builtinProxyNames = new Set(["DIRECT", "REJECT", "REJECT-DROP", "COMPATIBLE", "PASS", "PASS-RULE", "GLOBAL"]);
const directNameGuard = '.name |= sub("^DIRECT$"; "订阅 · DIRECT")';
const domesticGroups = new Set([
  "DeepSeek", "其他国内 AI", "BiliBili", "其他国内流媒体",
  "Steam 下载", "米哈游国内", "鹰角网络", "腾讯系软件服务",
]);
const groupEmoji = {
  "节点选择": "🚀",
  [gameUdpGroup]: "🕹️",
  "广告拦截": "🛑",
  "QUIC 控制": "⚡",
  "UDP 控制": "🛡️",
  "OpenAI": "💬",
  "Anthropic": "🤖",
  "DeepSeek": "🐋",
  "微软 Copilot": "💡",
  "GitHub Copilot": "💻",
  "Gemini": "✨",
  "Apple Intelligence": "🪄",
  "其他国内 AI": "🧠",
  "其他国外 AI": "🌐",
  "Telegram": "✈️",
  "Youtube": "▶️",
  "Netflix": "🎬",
  "BiliBili": "📺",
  "BiliBili 港澳台": "🎞️",
  "其他国内流媒体": "🎵",
  "其他国外流媒体": "🍿",
  "Steam 下载": "📥",
  "Steam 商店和社区": "🛒",
  "EA": "🏟️",
  "米哈游国内": "🎮",
  "Hoyoverse 国外": "🌌",
  "鹰角网络": "🦅",
  "GitHub": "🐙",
  "微软软件服务": "🪟",
  "微软系统服务": "⚙️",
  "谷歌软件服务": "🔍",
  "谷歌系统服务": "🧩",
  "Apple 软件服务": "🍎",
  "Apple 系统服务": "🛠️",
  "腾讯系软件服务": "🐧",
};

function selector(name, proxies) {
  return {
    name,
    type: "select",
    proxies,
    "default-selected": proxies[0],
  };
}

function uniqueAlias(base, usedNames) {
  let name = base;
  let suffix = 2;
  while (usedNames.has(name)) name = `${base} · ${suffix++}`;
  usedNames.add(name);
  return name;
}

function providerMemberPrefix(name) {
  // A closing bracket only occurs at the delimiter, so prefixes for distinct sources cannot overlap.
  return `订阅[${name.replaceAll("%", "%25").replaceAll("]", "%5D")}] · `;
}

function getManagedGroupNames(services) {
  const managedGroupNames = new Set(services.map(([, group]) => group));
  managedGroupNames.delete("DIRECT");
  managedGroupNames.add(primaryGroup);
  managedGroupNames.add(gameUdpGroup);
  managedGroupNames.add("QUIC 控制");
  managedGroupNames.add("UDP 控制");
  managedGroupNames.add("BiliBili 港澳台");
  return managedGroupNames;
}

function prepareProxyInputs(config, managedGroupNames) {
  const inputProxies = config.proxies ?? [];
  const inputProviders = config["proxy-providers"] ?? {};
  const reservedNodeNames = new Set([...managedGroupNames, ...builtinProxyNames]);
  const reservedProviderNames = new Set([...reservedNodeNames, directProviderName, "default"]);
  const usedProviderNames = new Set([...reservedProviderNames, ...Object.keys(inputProviders)]);
  const renamedProviders = new Map();
  const directProvider = { type: "inline", payload: [{ name: "DIRECT", type: "direct" }] };
  const hasGeneratedDirect = (config["proxy-groups"] ?? []).some((group) =>
    group.name === primaryGroup && group.type === "select"
    && Array.isArray(group.use) && group.use[group.use.length - 1] === directProviderName);
  const sources = Object.entries(inputProviders).flatMap(([name, provider]) => {
    if (hasGeneratedDirect && name === directProviderName
        && JSON.stringify(provider) === JSON.stringify(directProvider)) return [];
    const alias = reservedProviderNames.has(name)
      ? uniqueAlias(`anx-source-${name}`, usedProviderNames) : name;
    if (alias !== name) renamedProviders.set(name, alias);
    return [[alias, provider]];
  });
  const namespaced = sources.length > 1 || (sources.length === 1 && inputProxies.length > 0);
  const providerPrefixes = namespaced ? sources.map(([name]) => providerMemberPrefix(name)) : [];

  const originalNames = new Set(inputProxies.map(({ name }) => name));
  if (originalNames.size !== inputProxies.length) throw new Error("订阅包含重名的静态代理节点");
  const usedNodeNames = new Set([...reservedNodeNames, ...originalNames]);
  const renamedNodes = new Map();
  const proxies = inputProxies.map((proxy) => {
    const { name } = proxy;
    if (!reservedNodeNames.has(name) && !providerPrefixes.some((prefix) => name.startsWith(prefix))) {
      return proxy;
    }
    const alias = uniqueAlias(`订阅节点 · ${name}`, usedNodeNames);
    // References to Mihomo's built-ins always retain their original meaning.
    if (!builtinProxyNames.has(name)) renamedNodes.set(name, alias);
    return { ...proxy, name: alias };
  });

  const escapedNames = [...reservedNodeNames].map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const reservedPattern = `^(?:${escapedNames.join("|")})$`;
  const reservedNameGuard = `.name |= sub(${JSON.stringify(reservedPattern)}; "订阅 · $0")`;
  const providers = new Map();
  for (const [index, [name, provider]] of sources.entries()) {
    const override = provider.override ?? {};
    const expressions = override["override-expr"] ?? [];
    if (!Array.isArray(expressions)) throw new Error(`代理集合 ${name} 的 override-expr 必须是数组`);
    const guard = namespaced
      ? `.name = ${JSON.stringify(providerPrefixes[index])} + .name` : reservedNameGuard;
    const last = expressions[expressions.length - 1];
    // Run after the source's fixed fields and expressions; do not append again when reapplied.
    const guarded = last === guard ? expressions
      : [...(last === directNameGuard || last === reservedNameGuard ? expressions.slice(0, -1) : expressions), guard];
    providers.set(name, { ...provider, override: { ...override, "override-expr": guarded } });
  }
  const sourceProviderNames = [...providers.keys()];
  if (sourceProviderNames.length) providers.set(directProviderName, directProvider);
  return { proxies, proxyProviders: Object.fromEntries(providers), sourceProviderNames, renamedNodes, renamedProviders };
}

function validateGroupReferences(groups) {
  const visiting = new Set();
  const visited = new Set();
  function visit(name) {
    if (visited.has(name) || !groups.has(name)) return;
    if (visiting.has(name)) throw new Error(`代理组循环引用：${name}`);
    visiting.add(name);
    for (const child of groups.get(name).proxies ?? []) visit(child);
    visiting.delete(name);
    visited.add(name);
  }
  for (const name of groups.keys()) visit(name);
}

function withGroupIcon(group) {
  if (!Object.hasOwn(groupEmoji, group.name)) return group;
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    + '<text x="12" y="12" text-anchor="middle" dominant-baseline="central" font-size="18" '
    + `font-family="Segoe UI Emoji, Apple Color Emoji, Noto Color Emoji, sans-serif">${groupEmoji[group.name]}</text></svg>`;
  return { ...group, icon: `data:image/svg+xml,${encodeURIComponent(svg)}` };
}

function buildGroups(config, services, rules, proxyInputs = prepareProxyInputs(config, getManagedGroupNames(services))) {
  const { proxies, proxyProviders, sourceProviderNames } = proxyInputs;
  const nodeNames = new Set(proxies.map((proxy) => proxy.name));
  const managedGroupNames = getManagedGroupNames(services);

  const groups = new Map();
  const primary = { name: primaryGroup, type: "select", proxies: [...nodeNames] };
  if (sourceProviderNames.length) {
    // Provider members follow explicit proxies; a final inline provider keeps DIRECT last.
    primary.use = [...sourceProviderNames, directProviderName];
  } else {
    primary.proxies.push("DIRECT");
  }
  groups.set(primaryGroup, primary);
  for (const name of managedGroupNames) {
    if (name === primaryGroup) continue;
    const candidates = domesticGroups.has(name) ? ["DIRECT", primaryGroup] : [primaryGroup, "DIRECT"];
    groups.set(name, { ...selector(name, [...candidates, ...nodeNames]), use: sourceProviderNames });
  }
  const gameUdpNodes = proxies
    .filter(({ type, udp, smux }) => (smux?.enabled === true && smux["only-tcp"] !== true)
      || nativeUdpTypes.has(type) || (udp === true && optionalUdpTypes.has(type)))
    .map(({ name }) => name);
  groups.set(gameUdpGroup, selector(gameUdpGroup, [...gameUdpNodes, "REJECT", "DIRECT"]));
  groups.set("广告拦截", selector("广告拦截", ["REJECT", "PASS"]));
  groups.set("QUIC 控制", selector("QUIC 控制", ["PASS", "REJECT"]));
  groups.set("UDP 控制", selector("UDP 控制", ["REJECT"]));
  groups.set("Steam 下载", selector("Steam 下载", ["DIRECT"]));
  groups.set("BiliBili", selector("BiliBili", ["DIRECT", "BiliBili 港澳台"]));
  groups.set("BiliBili 港澳台", {
    ...selector("BiliBili 港澳台", [primaryGroup, ...nodeNames]), use: sourceProviderNames,
  });

  validateGroupReferences(groups);
  const order = new Set([primaryGroup]);
  for (const rule of rules) {
    const name = rule.replace(/,no-resolve$/, "").split(",").pop();
    if (groups.has(name)) order.add(name);
    if (name === "BiliBili") order.add("BiliBili 港澳台");
  }
  return { groups: [...order].map((name) => withGroupIcon(groups.get(name))), proxyProviders };
}

function domainMatch(names) {
  if (names.length === 1) return `RULE-SET,${names[0]}`;
  return `OR,(${names.map((name) => `(RULE-SET,${name})`).join(",")})`;
}

function buildRules(services) {
  const rules = [];
  if (options.enableDnsGuard) {
    for (const cidr of options.allowedDnsIPv4) {
      if (!/^\d{1,3}(?:\.\d{1,3}){3}\/\d{1,2}$/.test(cidr)) {
        throw new Error(`DNS 白名单必须填写 IPv4 CIDR：${cidr}`);
      }
      rules.push(`AND,((DST-PORT,53/853),(IP-CIDR,${cidr},no-resolve)),DIRECT`);
    }
    rules.push("DST-PORT,53/853,REJECT");
  }
  rules.push(
    "IP-CIDR6,fd7a:115c:a1e0::/48,DIRECT,no-resolve",
    "IP-CIDR6,::/0,REJECT,no-resolve",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",
    "IP-CIDR,172.172.255.20/32,DIRECT,no-resolve",
    "DOMAIN,localhost,DIRECT",
    "DOMAIN-SUFFIX,lan,DIRECT",
    "DOMAIN-SUFFIX,local,DIRECT",
    "DOMAIN-SUFFIX,home.arpa,DIRECT",
    ...["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
      "169.254.0.0/16", "224.0.0.0/4"].map((cidr) => `IP-CIDR,${cidr},DIRECT,no-resolve`),
  );
  if (!Array.isArray(options.localDirectDomains)) {
    throw new Error("内网直连域名必须填写数组");
  }
  for (const value of options.localDirectDomains) {
    const suffix = typeof value === "string" && value.startsWith("+.");
    const domain = typeof value === "string" ? value.slice(suffix ? 2 : 0).toLowerCase() : "";
    const labels = domain.split(".");
    if (domain.length > 253 || (suffix && labels.length < 2) || /^[0-9.]+$/.test(domain)
        || !labels.every((label) => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))) {
      throw new Error(`无效的内网直连域名：${value}`);
    }
    rules.push(`${suffix ? "DOMAIN-SUFFIX" : "DOMAIN"},${domain},DIRECT`);
  }
  const gameProcessMatch = gameProcesses.map((name) => `(PROCESS-NAME,${name})`).join(",");
  const gameUdpMatch = `AND,((NETWORK,UDP),(OR,(${gameProcessMatch})))`;
  // 选中的出口如果被内核判定不支持 UDP，就在进入后续规则前拒绝。
  rules.push(`${gameUdpMatch},${gameUdpGroup}`, `${gameUdpMatch},REJECT`);
  for (const [names, policy] of services) {
    let match = domainMatch(names);
    if (policy === "Youtube" && Object.hasOwn(buildData.providers, "anx-google-play-download-patterns")) {
      // Google Play downloads can use googlevideo.com without being YouTube traffic.
      match = `AND,((${match}),(NOT,((RULE-SET,anx-google-play-download-patterns))))`;
    }
    if (policy === "Apple 系统服务") {
      // Apple Music/TV hosts also fall under the broader iTunes system domains.
      const [software] = services.find(([providers]) => providers.includes("anx-apple-software"));
      match = `AND,((${match}),(NOT,((${domainMatch(software)}))))`;
    }
    rules.push(`${match},${policy}`);
    if (policy === "广告拦截") rules.push("AND,((NETWORK,UDP),(DST-PORT,443)),QUIC 控制");
    if (policy === "Telegram") rules.push("RULE-SET,anx-telegram-ip,Telegram,no-resolve");
  }
  rules.push(
    "RULE-SET,anx-ip-foreign,节点选择,no-resolve",
    "RULE-SET,anx-ip-cn,DIRECT,no-resolve",
    "MATCH,节点选择",
    // 选中的节点不支持 UDP 时，内核会跳过上面的 MATCH。
    "NETWORK,UDP,UDP 控制",
  );
  return rules;
}

function buildDns(services, bootstrap) {
  const bootstrapDoH = options.bootstrapDoH ?? bootstrap;
  if (!/^https:\/\/\d{1,3}(?:\.\d{1,3}){3}\/[^#]+$/.test(bootstrapDoH)) {
    throw new Error("引导 DoH 必须使用以 IPv4 地址接入的 HTTPS URL");
  }
  const overseas = [
    "https://cloudflare-dns.com/dns-query#节点选择",
    "https://dns.google/dns-query#节点选择",
  ];
  const domestic = [bootstrapDoH, "https://doh.pub/dns-query"];
  const localNames = ["localhost", "+.lan", "+.local", "+.home.arpa"];
  const nameserverPolicy = { ...options.localDnsPolicy };
  for (const name of localNames) nameserverPolicy[name] ??= "rcode://success";
  for (const [names, , dnsClass] of services) {
    if (dnsClass) {
      for (const name of names) {
        nameserverPolicy[`rule-set:${name}`] = dnsClass === "cn" ? domestic : overseas;
      }
    }
  }
  return {
    enable: true,
    ipv6: false,
    "prefer-h3": false,
    "respect-rules": false,
    "enhanced-mode": "fake-ip",
    "fake-ip-range": "198.18.0.1/16",
    "fake-ip-filter": [
      ...localNames, ...Object.keys(options.localDnsPolicy),
      "+.msftconnecttest.com", "+.msftncsi.com",
    ],
    "default-nameserver": [bootstrapDoH],
    "proxy-server-nameserver": [bootstrapDoH],
    "nameserver-policy": nameserverPolicy,
    nameserver: overseas,
  };
}

// Keep only original groups that are still referenced by fields the override does not replace.
function preserveSubscriptionReferences(config, groups, proxyInputs) {
  const { proxies, proxyProviders, renamedNodes, renamedProviders } = proxyInputs;
  const managed = new Map(groups.map((group) => [group.name, group]));
  const original = new Map((config["proxy-groups"] ?? []).map((group) => [group.name, group]));
  const used = new Set([...managed.keys(), ...original.keys(), ...proxies.map(({ name }) => name)]);
  const retained = new Map();
  const groupAliases = new Map();
  const originalSubRules = config["sub-rules"] ?? {};
  const subRules = new Map();
  let nextAlias = 1;

  function retainSubRule(name) {
    if (!Object.hasOwn(originalSubRules, name) || subRules.has(name)) return;
    // Mark before traversing nested sub-rules; Mihomo validates the rule graph.
    subRules.set(name, []);
    const rules = originalSubRules[name].map((rule) => {
      // Follow Mihomo's ParseRulePayload: logic and regex take the final
      // component; MATCH has no payload; ordinary rules allow trailing parameters.
      const parts = rule.split(",");
      const type = parts[0].trim().toUpperCase();
      const logicOrRegex = ["NOT", "OR", "AND", "SUB-RULE", "DOMAIN-REGEX",
        "PROCESS-NAME-REGEX", "PROCESS-PATH-REGEX"].includes(type);
      const targetIndex = type === "MATCH" ? 1 : logicOrRegex ? parts.length - 1 : 2;
      if (targetIndex < 1 || targetIndex >= parts.length) return rule;
      const target = parts[targetIndex].trim();
      if (type === "SUB-RULE") {
        retainSubRule(target);
        return rule;
      }
      const rewritten = retainOutbound(target);
      if (rewritten === target) return rule;
      parts[targetIndex] = rewritten;
      return parts.join(",");
    });
    subRules.set(name, rules);
  }

  function retainOutbound(name) {
    if (!name) return name;
    if (renamedNodes.has(name)) return renamedNodes.get(name);
    const group = original.get(name);
    if (!group) return name;
    const generated = managed.get(name);
    // Already-generated groups are not subscription dependencies on reapplication.
    if (generated && JSON.stringify(generated) === JSON.stringify(group)) return name;
    if (groupAliases.has(name)) return groupAliases.get(name);
    let alias = name;
    if (generated || name === "GLOBAL") {
      do {
        alias = `anx-subscription-group-${nextAlias++}`;
      } while (used.has(alias));
      used.add(alias);
    }
    groupAliases.set(name, alias);
    const kept = { ...group, name: alias };
    retained.set(alias, kept);
    if (Array.isArray(kept.proxies)) kept.proxies = kept.proxies.map(retainOutbound);
    if (Array.isArray(kept.use)) kept.use = kept.use.map((provider) => renamedProviders.get(provider) ?? provider);
    if (kept["empty-fallback"]) kept["empty-fallback"] = retainOutbound(kept["empty-fallback"]);
    if (kept["default-selected"]) kept["default-selected"] = retainOutbound(kept["default-selected"]);
    if (kept["include-all"] || kept["include-all-providers"]) {
      // Do not inject the override's synthetic DIRECT provider into a relay group.
      if (kept["include-all"]) kept["include-all-proxies"] = true;
      delete kept["include-all"];
      delete kept["include-all-providers"];
      kept.use = Object.keys(proxyProviders).filter((key) => key !== directProviderName).sort();
    }
    return alias;
  }

  function rewriteReference(object, key) {
    if (typeof object?.[key] !== "string" || !object[key]) return object;
    const value = retainOutbound(object[key]);
    return value === object[key] ? object : { ...object, [key]: value };
  }

  function rewriteNode(node) {
    if (node.type === "rematch") retainSubRule(node["target-sub-rule"]);
    return rewriteReference(node, "dialer-proxy");
  }

  const rewrittenProxies = proxies.map(rewriteNode);
  const rewrittenProviders = Object.fromEntries(Object.entries(proxyProviders).map(([name, provider]) => {
    let result = rewriteReference(rewriteReference(provider, "proxy"), "dialer-proxy");
    const override = rewriteReference(result.override, "dialer-proxy");
    if (override !== result.override) result = { ...result, override };
    if (result.type === "inline" && Array.isArray(result.payload)) {
      result = { ...result, payload: result.payload.map(rewriteNode) };
    }
    return [name, result];
  }));
  const listeners = config.listeners?.map((listener) => {
    retainSubRule(listener.rule);
    return rewriteReference(listener, "proxy");
  });
  const tunnels = config.tunnels?.map((tunnel) => {
    if (typeof tunnel !== "string") return rewriteReference(tunnel, "proxy");
    const parts = tunnel.split(",");
    if (parts.length !== 4) return tunnel;
    const oldProxy = parts[3].trim();
    const proxy = retainOutbound(oldProxy);
    if (proxy === oldProxy) return tunnel;
    return [...parts.slice(0, 3), proxy].join(",");
  });
  const ntp = rewriteReference(config.ntp, "dialer-proxy");
  const allGroups = [...groups, ...retained.values()];
  // Check explicit outgoing edges: a group can select another group/node, and
  // that node can itself dial through an earlier group. Never resolve cycles via DIRECT.
  const graph = new Map(allGroups.map((group) => [group.name, group.proxies ?? []]));
  for (const node of rewrittenProxies) {
    if (node["dialer-proxy"]) graph.set(node.name, [node["dialer-proxy"]]);
  }
  const visiting = new Set();
  const visited = new Set();
  function visit(name) {
    if (visiting.has(name)) throw new Error(`代理拨号链循环引用：${name}`);
    if (visited.has(name) || !graph.has(name)) return;
    visiting.add(name);
    for (const target of graph.get(name)) visit(target);
    visiting.delete(name);
    visited.add(name);
  }
  for (const name of graph.keys()) visit(name);

  return {
    groups: allGroups, proxies: rewrittenProxies, proxyProviders: rewrittenProviders,
    listeners, tunnels, ntp, subRules: Object.fromEntries(subRules),
  };
}

function main(config) {
  if (!config || typeof config !== "object" || !buildData) {
    throw new Error("缺少订阅配置或内联数据，请使用构建后的覆写文件");
  }
  const { providers: ruleProviders, services, bootstrap } = buildData;
  const existingRuleProviders = config["rule-providers"] ?? {};
  for (const [name, provider] of Object.entries(ruleProviders)) {
    if (Object.hasOwn(existingRuleProviders, name)
        && JSON.stringify(existingRuleProviders[name]) !== JSON.stringify(provider)) {
      throw new Error(`订阅规则集名称与覆写冲突：${name}`);
    }
  }
  const rules = buildRules(services);
  const proxyInputs = prepareProxyInputs(config, getManagedGroupNames(services));
  const { groups } = buildGroups(config, services, rules, proxyInputs);
  const references = preserveSubscriptionReferences(config, groups, proxyInputs);
  const dns = buildDns(services, bootstrap);
  config["proxy-groups"] = references.groups;
  if (config.proxies || references.proxies.length) config.proxies = references.proxies;
  if (config["proxy-providers"] || Object.keys(references.proxyProviders).length) {
    config["proxy-providers"] = references.proxyProviders;
  }
  if (references.listeners) config.listeners = references.listeners;
  if (references.tunnels) config.tunnels = references.tunnels;
  if (references.ntp) config.ntp = references.ntp;
  if (config["sub-rules"]) config["sub-rules"] = references.subRules;
  config["rule-providers"] = { ...existingRuleProviders, ...ruleProviders };
  config.rules = rules;
  config.dns = dns;
  return config;
}
