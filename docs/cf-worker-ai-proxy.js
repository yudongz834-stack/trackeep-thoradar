// ============================================================
// ThorRadar · AI 接口 CORS 透传 Worker（无状态·不存储任何数据）
// ============================================================
// 用途：部分 AI 服务商禁止网页直接调用（浏览器跨域限制）。
//       本 Worker 部署在你自己的 Cloudflare 账号上（免费额度足够），
//       测试连接时向你的 AI 服务商查询模型列表。深读时转发推理请求。
//       请求中携带的 API Key 会经过 Worker，模板不保存它。
//
// 部署三步（约 5 分钟）：
//   1. dash.cloudflare.com → Workers & Pages → Create Worker
//   2. 把本文件全部内容粘贴进去，只改下面一行 TARGET
//   3. Deploy → 复制给你的地址（https://你起的名.你的子域.workers.dev）
//      → 在雷达设置的「接口地址 BaseURL」里填这个地址
//
// 安全说明：
//   - Worker 不存储任何 Key 与请求内容（纯透传，无 KV/存储绑定）
//   - 建议在 AI 服务商后台生成「限额＋可随时吊销」的专用 Key
//   - 公共电脑不要填写任何 Key
// ============================================================

// 改这里：填写 OpenAI 兼容接口的根地址，不含 /chat/completions
const TARGET = "https://your-ai-endpoint.example.com/v1";

export default {
  async fetch(request, env) {
    // 支持环境变量覆盖（可选）：Workers 设置里配 TARGET 变量则优先
    const base = (env && env.TARGET) || TARGET;

    if (request.method === "OPTIONS") {
      return withCors(new Response(null, { status: 204 }));
    }
    const url = new URL(request.url);
    const models = request.method === "GET" && url.pathname === "/models";
    if (!models && request.method !== "POST") {
      return withCors(new Response("Method not allowed", { status: 405 }));
    }

    // 路径原样拼接：客户端 BaseURL 填 Worker 地址，路径部分由雷达自动补
    const upstream = base.replace(/\/+$/, "") + url.pathname + url.search;

    const headers = new Headers(request.headers);
    headers.delete("host");                 // 换目标，主机头必须换掉
    headers.delete("origin");
    headers.delete("referer");
    headers.delete("cookie");               // Cookie 不透传（无需也不该带）

    const resp = await fetch(upstream, {
      method: request.method,
      headers,
      body: models ? null : request.body,
    });
    return withCors(new Response(resp.body, resp));
  },
};

function withCors(resp) {
  resp.headers.set("Access-Control-Allow-Origin", "*");
  resp.headers.set("Access-Control-Allow-Headers", "Authorization, Content-Type, *");
  resp.headers.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  resp.headers.set("Access-Control-Max-Age", "86400");
  return resp;
}
