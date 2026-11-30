"""模型服务商注册表与协议适配层。

市场上的大模型接口其实只有四种协议形态，其余都是换域名换模型名：

  openai     POST {base}/chat/completions       Authorization: Bearer
             —— DeepSeek、Kimi、GLM、通义、豆包、混元、星火、MiniMax、
                阶跃、商汤、百川、零一、硅基流动、OpenRouter、Groq、
                xAI、Mistral、Together、Ollama、LM Studio、vLLM …
  anthropic  POST {base}/v1/messages            x-api-key + anthropic-version
             —— Claude
  gemini     POST {base}/v1beta/models/{model}:generateContent?key=
             —— Google Gemini
  azure      POST {base}/chat/completions?api-version=   api-key
             —— Azure OpenAI（base 里已含 deployments/<name>）

所以这里用数据描述厂商、用 `kind` 选传输实现：加一家厂商只是加一条 dict，
不需要动调用逻辑。这一点很重要——否则「支持所有厂商」会变成几十个 if 分支。

每条记录字段：
  id       短标识，写进 llm_config.json
  name     界面上显示的名字
  kind     传输协议，见上
  base     API 根地址（azure 例外：需含 deployments/<部署名>）
  models   常用模型，仅作输入建议，不限制
  env      从哪个环境变量读 key（可留空）
  key_url  去哪申请 key，界面上给链接
  group    界面分组
  note     该厂商的坑，界面上直接提示
"""

PROVIDERS = [
    # ---------------- 国内 ----------------
    {
        "id": "deepseek", "name": "DeepSeek 深度求索", "kind": "openai",
        "base": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "env": "DEEPSEEK_API_KEY", "group": "国内",
        "key_url": "https://platform.deepseek.com/api_keys",
        "note": "deepseek-reasoner 会先输出思维链，且不接受 response_format，程序自动降级。",
    },
    {
        "id": "dashscope", "name": "阿里百炼 · 通义千问", "kind": "openai",
        "base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-max", "qwen-plus", "qwen-turbo", "qwen-long"],
        "env": "DASHSCOPE_API_KEY", "group": "国内",
        "key_url": "https://bailian.console.aliyun.com/?apiKey=1",
        "note": "必须用 compatible-mode 这个地址，原生 DashScope 协议不通用。",
    },
    {
        "id": "moonshot", "name": "月之暗面 Kimi", "kind": "openai",
        "base": "https://api.moonshot.cn/v1",
        "models": ["kimi-k2-0905-preview", "moonshot-v1-128k",
                   "moonshot-v1-32k", "moonshot-v1-8k"],
        "env": "MOONSHOT_API_KEY", "group": "国内",
        "key_url": "https://platform.moonshot.cn/console/api-keys",
        "note": "长上下文按 token 计费差异大，128k 比 8k 贵一个量级。",
    },
    {
        "id": "zhipu", "name": "智谱 GLM", "kind": "openai",
        "base": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-4.6", "glm-4-plus", "glm-4-air", "glm-4-flash"],
        "env": "ZHIPU_API_KEY", "group": "国内",
        "key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "note": "glm-4-flash 免费额度较大，适合先跑通链路。",
    },
    {
        "id": "ark", "name": "火山方舟 · 豆包", "kind": "openai",
        "base": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-1-5-pro-32k-250115", "doubao-1-5-lite-32k-250115",
                   "doubao-pro-32k"],
        "env": "ARK_API_KEY", "group": "国内",
        "key_url": "https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey",
        "note": "火山既可填模型名，也可填推理接入点 ID（ep-xxxx），后者更稳。",
    },
    {
        "id": "qianfan", "name": "百度千帆 · 文心", "kind": "openai",
        "base": "https://qianfan.baidubce.com/v2",
        "models": ["ernie-4.5-turbo-128k", "ernie-4.5-8k-preview",
                   "ernie-speed-128k"],
        "env": "QIANFAN_API_KEY", "group": "国内",
        "key_url": "https://console.bce.baidu.com/qianfan/ais/console/applicationConsole/application",
        "note": "用千帆 v2 的 API Key（Bearer），不是老的 AK/SK 签名方式。",
    },
    {
        "id": "hunyuan", "name": "腾讯混元", "kind": "openai",
        "base": "https://api.hunyuan.cloud.tencent.com/v1",
        "models": ["hunyuan-turbos-latest", "hunyuan-large", "hunyuan-lite"],
        "env": "HUNYUAN_API_KEY", "group": "国内",
        "key_url": "https://console.cloud.tencent.com/hunyuan/api-key",
        "note": "hunyuan-lite 免费；开启 OpenAI 兼容接口需在控制台单独勾选。",
    },
    {
        "id": "spark", "name": "讯飞星火", "kind": "openai",
        "base": "https://spark-api-open.xf-yun.com/v1",
        "models": ["4.0Ultra", "generalv3.5", "generalv3", "lite"],
        "env": "SPARK_API_KEY", "group": "国内",
        "key_url": "https://console.xfyun.cn/services/cbm",
        "note": "这里填的是 APIPassword（不是 APISecret），lite 免费。",
    },
    {
        "id": "minimax", "name": "MiniMax", "kind": "openai",
        "base": "https://api.minimax.chat/v1",
        "models": ["MiniMax-Text-01", "abab6.5s-chat"],
        "env": "MINIMAX_API_KEY", "group": "国内",
        "key_url": "https://platform.minimaxi.com/user-center/basic-information/interface-key",
        "note": "部分账号需在 URL 上带 GroupId，若报鉴权错可试 {base}?GroupId=xxx。",
    },
    {
        "id": "stepfun", "name": "阶跃星辰 StepFun", "kind": "openai",
        "base": "https://api.stepfun.com/v1",
        "models": ["step-2-16k", "step-1-8k", "step-1-flash"],
        "env": "STEPFUN_API_KEY", "group": "国内",
        "key_url": "https://platform.stepfun.com/interface-key",
        "note": "",
    },
    {
        "id": "sensenova", "name": "商汤日日新 SenseNova", "kind": "openai",
        "base": "https://api.sensenova.cn/compatible-mode/v1",
        "models": ["SenseChat-5", "SenseChat-5-1202"],
        "env": "SENSENOVA_API_KEY", "group": "国内",
        "key_url": "https://console.sensecore.cn/",
        "note": "需走 compatible-mode 路径。",
    },
    {
        "id": "baichuan", "name": "百川智能", "kind": "openai",
        "base": "https://api.baichuan-ai.com/v1",
        "models": ["Baichuan4", "Baichuan3-Turbo"],
        "env": "BAICHUAN_API_KEY", "group": "国内",
        "key_url": "https://platform.baichuan-ai.com/console/apikey",
        "note": "",
    },
    {
        "id": "lingyiwanwu", "name": "零一万物 Yi", "kind": "openai",
        "base": "https://api.lingyiwanwu.com/v1",
        "models": ["yi-lightning", "yi-large", "yi-medium"],
        "env": "YI_API_KEY", "group": "国内",
        "key_url": "https://platform.lingyiwanwu.com/apikeys",
        "note": "yi-lightning 便宜且快，适合这种短评审任务。",
    },
    {
        "id": "siliconflow", "name": "硅基流动 SiliconFlow", "kind": "openai",
        "base": "https://api.siliconflow.cn/v1",
        "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-72B-Instruct",
                   "THUDM/glm-4-9b-chat"],
        "env": "SILICONFLOW_API_KEY", "group": "国内",
        "key_url": "https://cloud.siliconflow.cn/account/ak",
        "note": "一个 key 聚合几十个开源模型，模型名要带命名空间，如 deepseek-ai/…。",
    },

    # ---------------- 国际 ----------------
    {
        "id": "openai", "name": "OpenAI", "kind": "openai",
        "base": "https://api.openai.com/v1",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"],
        "env": "OPENAI_API_KEY", "group": "国际",
        "key_url": "https://platform.openai.com/api-keys",
        "note": "o1/o3 系列不接受 temperature，程序会自动省略该字段。",
    },
    {
        "id": "anthropic", "name": "Anthropic Claude", "kind": "anthropic",
        "base": "https://api.anthropic.com",
        "models": ["claude-sonnet-4-5-20250929", "claude-opus-4-1-20250805",
                   "claude-3-5-haiku-latest"],
        "env": "ANTHROPIC_API_KEY", "group": "国际",
        "key_url": "https://console.anthropic.com/settings/keys",
        "note": "走 Messages 协议：system 是独立字段，且 max_tokens 必填。",
    },
    {
        "id": "gemini", "name": "Google Gemini", "kind": "gemini",
        "base": "https://generativelanguage.googleapis.com",
        "models": ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.0-flash"],
        "env": "GEMINI_API_KEY", "group": "国际",
        "key_url": "https://aistudio.google.com/apikey",
        "note": "key 走 URL 查询参数；JSON 模式用 responseMimeType 控制。",
    },
    {
        "id": "azure", "name": "Azure OpenAI", "kind": "azure",
        "base": "https://<你的资源名>.openai.azure.com/openai/deployments/<部署名>",
        "models": ["gpt-4o", "gpt-4o-mini"],
        "env": "AZURE_OPENAI_API_KEY", "group": "国际",
        "key_url": "https://portal.azure.com/",
        "note": "base 必须写到 deployments/<部署名>；鉴权头是 api-key 不是 Bearer。",
        "api_version": "2024-10-21",
    },
    {
        "id": "xai", "name": "xAI Grok", "kind": "openai",
        "base": "https://api.x.ai/v1",
        "models": ["grok-4", "grok-3", "grok-3-mini"],
        "env": "XAI_API_KEY", "group": "国际",
        "key_url": "https://console.x.ai/",
        "note": "",
    },
    {
        "id": "mistral", "name": "Mistral AI", "kind": "openai",
        "base": "https://api.mistral.ai/v1",
        "models": ["mistral-large-latest", "mistral-small-latest",
                   "open-mistral-nemo"],
        "env": "MISTRAL_API_KEY", "group": "国际",
        "key_url": "https://console.mistral.ai/api-keys/",
        "note": "",
    },
    {
        "id": "groq", "name": "Groq", "kind": "openai",
        "base": "https://api.groq.com/openai/v1",
        "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant",
                   "qwen/qwen3-32b"],
        "env": "GROQ_API_KEY", "group": "国际",
        "key_url": "https://console.groq.com/keys",
        "note": "速度极快，适合反复调提示词；模型名注意有的带厂商前缀。",
    },
    {
        "id": "openrouter", "name": "OpenRouter 聚合", "kind": "openai",
        "base": "https://openrouter.ai/api/v1",
        "models": ["openai/gpt-4o", "anthropic/claude-sonnet-4.5",
                   "deepseek/deepseek-chat", "google/gemini-2.5-pro"],
        "env": "OPENROUTER_API_KEY", "group": "国际",
        "key_url": "https://openrouter.ai/keys",
        "note": "一个 key 通吃各家的中转，模型名一律带厂商前缀。",
    },
    {
        "id": "together", "name": "Together AI", "kind": "openai",
        "base": "https://api.together.xyz/v1",
        "models": ["meta-llama/Llama-3.3-70B-Instruct-Turbo",
                   "Qwen/Qwen2.5-72B-Instruct-Turbo"],
        "env": "TOGETHER_API_KEY", "group": "国际",
        "key_url": "https://api.together.ai/settings/api-keys",
        "note": "",
    },
    {
        "id": "cohere", "name": "Cohere", "kind": "cohere",
        "base": "https://api.cohere.com",
        "models": ["command-a-03-2025", "command-r-plus-08-2024",
                   "command-r-08-2024"],
        "env": "COHERE_API_KEY", "group": "国际",
        "key_url": "https://dashboard.cohere.com/api-keys",
        "note": "走 v2/chat，返回结构与其他家不同，已单独适配。",
    },

    # ---------------- 本地 / 私有 ----------------
    {
        "id": "ollama", "name": "本地 Ollama", "kind": "openai",
        "base": "http://127.0.0.1:11434/v1",
        "models": ["qwen2.5:7b", "qwen2.5:14b", "llama3.1:8b",
                   "deepseek-r1:7b"],
        "env": "", "group": "本地",
        "key_url": "https://ollama.com/download",
        "note": "不需要 API key，只要 ollama serve 已启动；模型名与 ollama list 一致。",
    },
    {
        "id": "lmstudio", "name": "本地 LM Studio", "kind": "openai",
        "base": "http://127.0.0.1:1234/v1",
        "models": ["qwen2.5-7b-instruct", "llama-3.1-8b-instruct"],
        "env": "", "group": "本地",
        "key_url": "https://lmstudio.ai/",
        "note": "在 LM Studio 里开启 Local Server（默认 1234 端口）。",
    },
    {
        "id": "vllm", "name": "自建 vLLM / 其他兼容端点", "kind": "openai",
        "base": "http://127.0.0.1:8000/v1",
        "models": [],
        "env": "", "group": "本地",
        "key_url": "",
        "note": "任何 OpenAI 兼容服务都能填这里，包括公司内网网关。",
    },
]

BY_ID = {p["id"]: p for p in PROVIDERS}

# 老配置只有 base_url 没有 provider，按地址反推一次，避免用户重填。
_BASE_HINTS = [
    ("api.deepseek.com", "deepseek"),
    ("dashscope.aliyuncs.com", "dashscope"),
    ("api.moonshot.cn", "moonshot"),
    ("bigmodel.cn", "zhipu"),
    ("volces.com", "ark"),
    ("baidubce.com", "qianfan"),
    ("hunyuan.cloud.tencent.com", "hunyuan"),
    ("xf-yun.com", "spark"),
    ("minimax.chat", "minimax"),
    ("minimaxi.com", "minimax"),
    ("stepfun.com", "stepfun"),
    ("sensenova.cn", "sensenova"),
    ("baichuan-ai.com", "baichuan"),
    ("lingyiwanwu.com", "lingyiwanwu"),
    ("siliconflow.cn", "siliconflow"),
    ("api.openai.com", "openai"),
    ("anthropic.com", "anthropic"),
    ("generativelanguage.googleapis.com", "gemini"),
    ("openai.azure.com", "azure"),
    ("api.x.ai", "xai"),
    ("mistral.ai", "mistral"),
    ("groq.com", "groq"),
    ("openrouter.ai", "openrouter"),
    ("together.xyz", "together"),
    ("cohere.com", "cohere"),
    ("127.0.0.1:11434", "ollama"),
    ("localhost:11434", "ollama"),
    ("127.0.0.1:1234", "lmstudio"),
]


def guess_id(base_url):
    """从 base_url 反推厂商；认不出就当自定义兼容端点。"""
    b = (base_url or "").lower()
    for frag, pid in _BASE_HINTS:
        if frag in b:
            return pid
    return "vllm"


def get(pid):
    return BY_ID.get(pid) or BY_ID["vllm"]


def catalog():
    """给前端的目录：去掉内部字段，附加环境变量是否已设置。"""
    import os
    out = []
    for p in PROVIDERS:
        env = p.get("env") or ""
        out.append({
            "id": p["id"], "name": p["name"], "kind": p["kind"],
            "base": p["base"], "models": p["models"],
            "group": p["group"], "key_url": p["key_url"],
            "note": p["note"], "env": env,
            "env_ready": bool(env and os.environ.get(env)),
            "needs_key": p["id"] not in ("ollama", "lmstudio", "vllm"),
            "api_version": p.get("api_version", ""),
        })
    return out


# ---------------------------------------------------------------- 传输实现

import json
import time
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    """带上去厂商返回的原文，否则用户只能看到一句 'HTTPError 401'。"""

    def __init__(self, msg, status=None, body=""):
        super().__init__(msg)
        self.status = status
        self.body = body


def _key_of(cfg):
    """取 key：显式配置 → 厂商专属环境变量 → 通用环境变量。

    环境变量兜底的意义在于共享机器上不必把 key 落盘：设一次
    OPENAI_API_KEY 就能用，data/llm_config.json 里可以什么都不写。
    """
    import os
    key = (cfg.get("api_key") or "").strip()
    if key:
        return key
    p = get(cfg.get("provider", ""))
    for name in (p.get("env") or "", "JIAGU_LLM_API_KEY", "LLM_API_KEY"):
        if name:
            v = (os.environ.get(name) or "").strip()
            if v:
                return v
    return ""


def _join(base, tail):
    b = (base or "").rstrip("/")
    if not b:
        raise LLMError("未填写接口地址（base_url）")
    if b.endswith(tail):
        return b
    return b + tail


def _no_temperature(model):
    """o 系列推理模型拒绝 temperature 参数，带上去直接 400。"""
    m = (model or "").lower()
    return m.startswith(("o1", "o3", "o4")) or "gpt-5" in m


def _extract_error(raw):
    """各家的错误体都长得差不多：{"error":{"message":...}}，但有的直接给 str。"""
    try:
        d = json.loads(raw)
    except (ValueError, TypeError):
        return (raw or "").strip()[:400]
    if isinstance(d, dict):
        err = d.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or err)[:400]
        if isinstance(err, str):
            return err[:400]
        for k in ("message", "detail", "msg"):
            if d.get(k):
                return str(d[k])[:400]
    return (raw or "").strip()[:400]


def build_request(cfg, messages, json_mode=True, max_tokens=1600):
    """把统一的消息列表翻译成目标厂商的 URL / 头 / 体。

    返回 (url, headers, body)。任何协议差异都收敛在这里。
    """
    pid = cfg.get("provider") or guess_id(cfg.get("base_url"))
    p = get(pid)
    kind = p["kind"]
    base = (cfg.get("base_url") or p["base"]).strip()
    model = (cfg.get("model") or "").strip()
    key = _key_of(cfg)
    temp = cfg.get("temperature", 0.2)

    if not model:
        raise LLMError("未填写模型名（model）")

    sys_msgs = [m["content"] for m in messages if m["role"] == "system"]
    convo = [m for m in messages if m["role"] != "system"]

    if kind == "anthropic":
        url = _join(base, "/v1/messages")
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": m["role"], "content": m["content"]}
                         for m in convo],
        }
        if sys_msgs:
            body["system"] = "\n\n".join(sys_msgs)
        if temp is not None:
            body["temperature"] = temp
        headers = {"Content-Type": "application/json",
                   "x-api-key": key, "anthropic-version": "2023-06-01"}
        return url, headers, body

    if kind == "gemini":
        url = (f"{base.rstrip('/')}/v1beta/models/{model}:generateContent"
               f"?key={key}")
        contents = [{"role": "model" if m["role"] == "assistant" else "user",
                     "parts": [{"text": m["content"]}]} for m in convo]
        gen = {"temperature": temp if temp is not None else 0.2,
               "maxOutputTokens": max_tokens}
        if json_mode:
            gen["responseMimeType"] = "application/json"
        body = {"contents": contents, "generationConfig": gen}
        if sys_msgs:
            body["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(sys_msgs)}]}
        return url, {"Content-Type": "application/json"}, body

    if kind == "cohere":
        url = _join(base, "/v2/chat")
        body = {"model": model,
                "messages": [{"role": m["role"], "content": m["content"]}
                             for m in messages],
                "temperature": temp if temp is not None else 0.2}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        return url, {"Content-Type": "application/json",
                     "Authorization": "Bearer " + key}, body

    if kind == "azure":
        ver = cfg.get("api_version") or p.get("api_version") or "2024-10-21"
        sep = "&" if "?" in base else "?"
        url = f"{base.rstrip('/')}/chat/completions{sep}api-version={ver}"
        body = {"messages": messages,
                "temperature": temp if temp is not None else 0.2,
                "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        return url, {"Content-Type": "application/json", "api-key": key}, body

    # 默认：OpenAI 兼容，占绝大多数
    url = _join(base, "/chat/completions")
    body = {"model": model, "messages": messages, "max_tokens": max_tokens}
    if not _no_temperature(model):
        body["temperature"] = temp if temp is not None else 0.2
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    # OpenRouter 要求标明来源，否则限流更严；这两条对别家无害。
    if pid == "openrouter":
        headers["HTTP-Referer"] = "http://127.0.0.1"
        headers["X-Title"] = "Jiagu Lab"
    return url, headers, body


def _post(url, headers, body, timeout, retries=2):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            msg = _extract_error(raw)
            # 429 / 5xx 值得重试，401/400 重试没意义。
            if exc.code in (408, 409, 429, 500, 502, 503, 529) and attempt < retries:
                time.sleep(1.2 * (attempt + 1))
                last = LLMError(f"HTTP {exc.code}: {msg}", exc.code, raw)
                continue
            raise LLMError(f"HTTP {exc.code}: {msg}", exc.code, raw)
        except urllib.error.URLError as exc:
            raise LLMError(f"连接失败：{exc.reason}")
        except TimeoutError:
            raise LLMError(f"请求超时（{timeout}s）")
    raise last or LLMError("请求失败")


def extract_text(cfg, data):
    """从各家返回体里挖出正文，统一成字符串。"""
    p = get(cfg.get("provider") or "")
    kind = p["kind"]

    if kind == "anthropic":
        blocks = data.get("content") or []
        return "".join(b.get("text", "") for b in blocks
                       if b.get("type") == "text").strip()
    if kind == "gemini":
        cands = data.get("candidates") or []
        if not cands:
            fb = (data.get("promptFeedback") or {}).get("blockReason")
            raise LLMError(f"模型未返回内容（{fb or '原因未知'}）")
        parts = (cands[0].get("content") or {}).get("parts") or []
        return "".join(x.get("text", "") for x in parts).strip()
    if kind == "cohere":
        msg = data.get("message") or {}
        blocks = msg.get("content") or []
        return "".join(b.get("text", "") for b in blocks
                       if b.get("type") == "text").strip()

    choices = data.get("choices") or []
    if not choices:
        raise LLMError(f"返回体里没有 choices：{str(data)[:200]}")
    msg = choices[0].get("message") or {}
    text = msg.get("content")
    if isinstance(text, list):  # 少数网关把 content 拆成块
        text = "".join(b.get("text", "") for b in text
                       if isinstance(b, dict))
    return (text or "").strip()


def chat(cfg, messages, json_mode=True, timeout=90, max_tokens=1600):
    """统一入口：给一段对话，回一段文本。json_mode 不支持时自动重试一次。"""
    url, headers, body = build_request(cfg, messages, json_mode, max_tokens)
    try:
        data = _post(url, headers, body, timeout)
    except LLMError as exc:
        # 有的厂商直接拒收 response_format / max_tokens 这类字段。
        if exc.status == 400 and json_mode:
            url, headers, body = build_request(cfg, messages, False, max_tokens)
            data = _post(url, headers, body, timeout)
        else:
            raise
    return extract_text(cfg, data), data


def list_models(cfg, timeout=20):
    """尽力拉取该 key 可用的模型列表。拉不到就抛错，由界面兜底。"""
    pid = cfg.get("provider") or guess_id(cfg.get("base_url"))
    p = get(pid)
    kind = p["kind"]
    base = (cfg.get("base_url") or p["base"]).strip().rstrip("/")
    key = _key_of(cfg)

    if kind == "anthropic":
        url = base + "/v1/models?limit=100"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    elif kind == "gemini":
        url = f"{base}/v1beta/models?key={key}&pageSize=200"
        headers = {}
    elif kind == "azure":
        raise LLMError("Azure 按部署名调用，不提供模型列表")
    elif kind == "cohere":
        url = base + "/v1/models?page_size=100"
        headers = {"Authorization": "Bearer " + key}
    else:
        url = base + "/models"
        headers = {"Authorization": "Bearer " + key} if key else {}

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise LLMError(f"HTTP {exc.code}: "
                       f"{_extract_error(exc.read().decode('utf-8', 'replace'))}",
                       exc.code)
    except urllib.error.URLError as exc:
        raise LLMError(f"连接失败：{exc.reason}")

    out = []
    if kind == "gemini":
        for m in data.get("models") or []:
            name = (m.get("name") or "").split("/")[-1]
            if name:
                out.append(name)
    elif kind == "cohere":
        for m in data.get("models") or []:
            if m.get("name"):
                out.append(m["name"])
    else:
        for m in data.get("data") or []:
            mid = m.get("id") if isinstance(m, dict) else None
            if mid:
                out.append(mid)
    return sorted(set(out))
