// Local Node adapter for the real module export. No account, remote KV or IP lookup.
import {createServer} from "node:http";
import worker from "../src/index.js";

const kv = new Map();
const env = {
  REGIONS_JSON: process.env.REGIONS_JSON,
  ADMIN_API_TOKEN: process.env.ADMIN_API_TOKEN,
  DEV_ORIGIN: process.env.DEV_ORIGIN,
  CDN_ROUTING_KV: {
    async get(key) { return JSON.parse(kv.get(key) ?? "null"); },
    async put(key, value) { kv.set(key, value); },
  },
};

const server = createServer(async (req, res) => {
  try {
    const url = "http://127.0.0.1:" + server.address().port + req.url;
    const init = {method: req.method, headers: req.headers};
    if (!["GET", "HEAD"].includes(req.method)) Object.assign(init, {body: req, duplex: "half"});
    const request = new Request(url, init);
    // Synthetic Mumbai client. Never interpret incoming headers as Cloudflare metadata.
    request.cf = {country: "IN", city: "Mumbai", region: "Maharashtra", colo: "BOM",
                  latitude: "19.08", longitude: "72.88", timezone: "Asia/Kolkata"};
    const response = await worker.fetch(request, env);
    res.writeHead(response.status, {...Object.fromEntries(response.headers), "X-Local-Demo": "synthetic-geo"});
    res.end(Buffer.from(await response.arrayBuffer()));
  } catch {
    res.writeHead(500).end();
  }
});
server.listen(0, "127.0.0.1", () => console.log(server.address().port));
process.stdin.resume();
process.stdin.on("end", () => server.close());
