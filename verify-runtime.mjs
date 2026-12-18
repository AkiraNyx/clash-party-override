import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { writeFileSync } from "node:fs";
import http from "node:http";
import net from "node:net";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

async function listen(server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return server.address().port;
}

async function close(server) {
  if (server.listening) await new Promise((resolve) => server.close(resolve));
}

async function unusedPort() {
  const reservation = net.createServer();
  const port = await listen(reservation);
  await close(reservation);
  return port;
}

async function api(port, path, method = "GET", body) {
  const response = await new Promise((resolve, reject) => {
    const request = http.request({
      hostname: "127.0.0.1", port, path, method,
      headers: body ? { "Content-Type": "application/json" } : {},
    }, resolve);
    request.on("error", reject);
    request.setTimeout(1000, () => request.destroy(new Error(`${method} ${path} timed out`)));
    request.end(body ? JSON.stringify(body) : undefined);
  });
  response.setEncoding("utf8");
  let text = "";
  for await (const chunk of response) text += chunk;
  assert.ok(response.statusCode >= 200 && response.statusCode < 300,
    `${method} ${path}: HTTP ${response.statusCode}`);
  return text ? JSON.parse(text) : undefined;
}

async function waitForGroup(child, port, path, assertReady) {
  let lastError;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (child.exitCode !== null || child.signalCode !== null) {
      throw new Error("Mihomo exited during startup");
    }
    try {
      const group = await api(port, path);
      assertReady(group.all);
      return group.all;
    } catch (error) {
      lastError = error;
      await delay(50);
    }
  }
  throw new Error(`Mihomo group did not become ready (${path}): ${lastError.message}`);
}

async function proxyRequest(port, host, targetPort, path = "/", timeout = 3000) {
  const response = await new Promise((resolve, reject) => {
    const request = http.get({
      agent: false, hostname: "127.0.0.1", port, path: `http://${host}:${targetPort}${path}`,
      headers: { Host: `${host}:${targetPort}` },
    }, resolve);
    request.on("error", reject);
    request.setTimeout(timeout, () => request.destroy(new Error(`${host}${path} timed out`)));
  });
  response.setEncoding("utf8");
  let body = "";
  for await (const chunk of response) body += chunk;
  return { statusCode: response.statusCode, body };
}

async function requestThroughProxy(port, targetPort) {
  const { statusCode, body } = await proxyRequest(port, "review.invalid", targetPort);
  assert.equal(statusCode, 200, `Direct request returned HTTP ${statusCode}`);
  return body;
}

async function waitForForwarding(child, port, targetPort) {
  // The controller can answer before Mihomo accepts traffic through the tunnel.
  const deadline = performance.now() + 5000;
  let lastFailure;
  while (performance.now() < deadline) {
    if (child.exitCode !== null || child.signalCode !== null) {
      throw new Error("Mihomo exited before forwarding was ready");
    }
    try {
      const { statusCode, body } = await proxyRequest(port, "ready.invalid", targetPort, "/ready",
        Math.max(1, Math.ceil(deadline - performance.now())));
      if (statusCode === 502) {
        lastFailure = "HTTP 502";
      } else {
        assert.equal(statusCode, 200, `Readiness probe returned HTTP ${statusCode}`);
        assert.equal(body, "forwarding-ready", "Readiness probe did not reach the local fixture");
        return;
      }
    } catch (error) {
      if (error.code !== "ECONNREFUSED") throw error;
      lastFailure = error.code;
    }
    await delay(50);
  }
  throw new Error(`Mihomo forwarding did not become ready: ${lastFailure}`);
}

// A CONNECT fixture that can forward only to the next known loopback port.
async function relayFixture(nextPort) {
  const sockets = new Set();
  let hits = 0;
  const server = http.createServer((request, response) => {
    response.writeHead(405, { Connection: "close" }).end();
  });
  server.on("connect", (request, socket, head) => {
    if (![`127.0.0.1:${nextPort}`, `review.invalid:${nextPort}`].includes(request.url)) {
      socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
      return;
    }
    hits++;
    const next = net.connect(nextPort, "127.0.0.1");
    next.on("error", () => socket.destroy());
    socket.on("error", () => next.destroy());
    socket.on("close", () => next.destroy());
    next.on("connect", () => {
      socket.write("HTTP/1.1 200 Connection Established\r\n\r\n");
      if (head.length) next.write(head);
      socket.pipe(next).pipe(socket);
    });
  });
  server.on("connection", (socket) => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
  });
  const port = await listen(server);
  return {
    port,
    get hits() { return hits; },
    async close() {
      for (const socket of sockets) socket.destroy();
      await close(server);
    },
  };
}

const proxyPath = (name) => `/proxies/${encodeURIComponent(name)}`;
const providerPath = (name) => `/providers/proxies/${encodeURIComponent(name)}`;

export async function verifyRuntime(core, applyOverride, directory) {
  let child;
  let targetHits = 0;
  let readinessHits = 0;
  let logs = "";
  const relays = [];
  const target = http.createServer((request, response) => {
    response.setHeader("Connection", "close");
    if (request.url === "/ready") {
      // Exercise the retry branch even on a fast runner where Mihomo is already forwarding.
      if (++readinessHits === 1) {
        response.writeHead(502).end();
        return;
      }
      response.end("forwarding-ready");
      return;
    }
    targetHits++;
    response.end("direct-target-reached");
  });
  const newRelay = async (port) => {
    const relay = await relayFixture(port);
    relays.push(relay);
    return relay;
  };

  try {
    const targetPort = await listen(target);
    const fileFirst = await newRelay(targetPort);
    const fileSecond = await newRelay(targetPort);
    const inlineFirst = await newRelay(targetPort);
    const inlineSecond = await newRelay(targetPort);
    const inlineThird = await newRelay(targetPort);
    const outer = await newRelay(targetPort);
    const viaFirst = await newRelay(outer.port);
    const viaSecond = await newRelay(outer.port);
    const apiPort = await unusedPort();
    let mixedPort;
    do { mixedPort = await unusedPort(); } while (mixedPort === apiPort);
    const node = (name, relay) => ({ name, type: "http", server: "127.0.0.1", port: relay.port });
    const nodesFile = join(directory, "runtime-nodes.yaml");
    writeFileSync(nodesFile, JSON.stringify({
      proxies: [node("DIRECT", fileFirst), node("Z-file", fileSecond), node("Drop", fileSecond)],
    }));
    const profile = {
      proxies: [
        node("Z-local", fileSecond), node("A-local", fileSecond),
        node("DIRECT", fileFirst), node("Steam 下载", fileSecond),
        { ...node("Chain", outer), "dialer-proxy": "订阅中继" },
      ],
      "proxy-providers": {
        OpenAI: { type: "file", path: nodesFile, "exclude-filter": "^Drop$" },
        "节点选择": {
          type: "inline", payload: [node("Raw", inlineFirst)],
          override: { "proxy-name": [{ pattern: "^Raw$", target: "DIRECT" }] },
        },
        "anx-direct-last": {
          type: "inline", payload: [node("RE", inlineSecond)],
          override: { "additional-prefix": "DI", "additional-suffix": "CT" },
        },
        "anx-source-1": {
          type: "inline", payload: [node("Raw-expr", inlineThird)], override: { "override-expr": ['.name = "DIRECT"'] },
        },
        "Apple 系统服务": {
          type: "inline", payload: [node("Source A", viaFirst), node("Source B", viaSecond)],
        },
      },
      "proxy-groups": [
        { name: "订阅中继", type: "select", proxies: ["Youtube"] },
        { name: "Youtube", type: "select", use: ["Apple 系统服务"] },
        { name: "不再使用的旧组", type: "select", proxies: ["DIRECT"] },
      ],
    };
    const config = applyOverride(profile);
    Object.assign(config, {
      mode: "rule", "log-level": "info", "mixed-port": mixedPort,
      "bind-address": "127.0.0.1", "external-controller": `127.0.0.1:${apiPort}`,
      dns: { enable: false }, tun: { enable: false }, profile: { "store-selected": false },
      hosts: { "ready.invalid": "127.0.0.1", "review.invalid": "127.0.0.1" },
      // A stale provider target would hit this test-only reject sentinel instead of the main rules.
      "sub-rules": { "stale-provider-sub": ["MATCH,REJECT"] },
      rules: ["REMATCH-NAME,refreshed-main,DIRECT", "DOMAIN,ready.invalid,DIRECT", "DOMAIN,review.invalid,节点选择", "MATCH,REJECT"],
    });
    const configFile = join(directory, "runtime.yaml");
    writeFileSync(configFile, JSON.stringify(config));
    child = spawn(core, ["-d", directory, "-f", configFile], { stdio: ["ignore", "pipe", "pipe"] });
    const collect = (chunk) => { logs = (logs + chunk).slice(-16000); };
    child.stdout.on("data", collect);
    child.stderr.on("data", collect);
    await once(child, "spawn");

    const primary = config["proxy-groups"][0];
    assert.equal(primary.name, "节点选择");
    assert.equal(primary.use.length, 6);
    const groupPath = proxyPath(primary.name);
    const observed = await waitForGroup(child, apiPort, groupPath, (names) => {
      assert.equal(names.length, 13);
      assert.equal(names.at(-1), "DIRECT");
    });
    assert.deepEqual(observed.slice(0, 5), config.proxies.map(({ name }) => name));
    assert.deepEqual(observed.slice(0, 2), ["Z-local", "A-local"]);
    assert.equal(observed[4], "Chain");
    assert.equal(new Set(observed).size, observed.length, "each selector item must have a distinct API name");
    for (const index of [5, 7, 8, 9]) {
      assert.match(observed[index], /DIRECT$/, "the alias must be applied after the source renames");
    }

    const select = async (path, name) => {
      await api(apiPort, path, "PUT", { name });
      assert.equal((await api(apiPort, path)).now, name);
    };
    const verifyRoute = async (name, expectedRoute, changeSelection = true) => {
      if (changeSelection) await select(groupPath, name);
      else assert.equal((await api(apiPort, groupPath)).now, name);
      const beforeRelays = relays.map((relay) => relay.hits);
      const beforeTarget = targetHits;
      assert.equal(await requestThroughProxy(mixedPort, targetPort), "direct-target-reached");
      assert.equal(targetHits, beforeTarget + 1, name);
      assert.deepEqual(relays.map((relay, i) => relay.hits - beforeRelays[i]),
        relays.map((relay) => Number(expectedRoute.includes(relay))), name);
    };

    await waitForForwarding(child, mixedPort, targetPort);
    assert.equal(readinessHits, 2, "forwarding readiness must retry a transient 502");
    await verifyRoute("DIRECT", []); // not any of the formerly DIRECT proxies
    await verifyRoute(observed[2], [fileFirst]);
    await verifyRoute(observed[3], [fileSecond]);
    await verifyRoute(observed[5], [fileFirst]);
    await verifyRoute(observed[6], [fileSecond]);
    await verifyRoute(observed[7], [inlineFirst]);
    await verifyRoute(observed[8], [inlineSecond]);
    await verifyRoute(observed[9], [inlineThird]);

    // The outer node must dial through two preserved subscription groups. The
    // inner group originally shared a name with a managed group; the provider
    // also needed an alias. A visible selection must change the real next hop.
    assert.ok(!config["proxy-groups"].some(({ name }) => name === "不再使用的旧组"));
    const outerGroup = config["proxy-groups"].find(({ name }) => name === config.proxies[4]["dialer-proxy"]);
    const [innerName] = outerGroup.proxies;
    assert.notEqual(innerName, "Youtube");
    const inner = config["proxy-groups"].find(({ name }) => name === innerName);
    assert.deepEqual(inner.use, [primary.use[4]]);
    const innerPath = proxyPath(innerName);
    assert.deepEqual((await api(apiPort, innerPath)).all, observed.slice(10, 12));
    await select(innerPath, observed[10]);
    await verifyRoute("Chain", [outer, viaFirst]);
    await select(innerPath, observed[11]);
    await verifyRoute("Chain", [outer, viaSecond]);

    await select(groupPath, "DIRECT");
    writeFileSync(nodesFile, JSON.stringify({
      proxies: [node("Added", fileSecond), node("DIRECT", fileFirst), node("Z-file", fileSecond)],
    }));
    await api(apiPort, providerPath(primary.use[0]), "PUT");
    const updated = (await api(apiPort, groupPath)).all;
    assert.equal(updated.length, observed.length + 1);
    assert.deepEqual(updated.filter((_, i) => i !== 5), observed, "provider refresh must keep stable aliases and order");
    assert.equal(new Set(updated).size, updated.length);
    await verifyRoute("DIRECT", [], false);
    await verifyRoute(updated[5], [fileSecond]);
    await verifyRoute(updated[6], [fileFirst]);
    // External file providers can refresh after main() returns. Route through a new rematch
    // whose source target would hit the reject sentinel unless the provider guard clears it.
    writeFileSync(nodesFile, JSON.stringify({ proxies: [{
      type: "rematch", name: "Refresh-rematch", "target-rematch-name": "refreshed-main",
      "target-sub-rule": "stale-provider-sub",
    }] }));
    await api(apiPort, providerPath(primary.use[0]), "PUT");
    const members = (await api(apiPort, groupPath)).all;
    const refreshed = members.filter((name) => name.endsWith("Refresh-rematch"));
    assert.equal(refreshed.length, 1);
    await verifyRoute(refreshed[0], []);
    console.log("runtime: provider-refreshed rematch used the main rules");
    console.log("runtime: readiness, ordered unique selectors, nested subscription relay, DIRECT and provider refresh passed");
  } catch (error) {
    throw new Error(`${error.message}\n${logs}`, { cause: error });
  } finally {
    if (child?.pid && child.exitCode === null && child.signalCode === null) {
      const exited = once(child, "exit");
      child.kill("SIGKILL");
      await exited;
    }
    for (const relay of relays) await relay.close();
    await close(target);
  }
}
