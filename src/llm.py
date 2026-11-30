"""Optional LLM reviewer for the decipherment workbench.

The reviewer is deliberately downstream of the quantitative model: it receives the
scores and retrieved evidence, and is asked to audit them, not to invent a reading.
If no endpoint is configured, a deterministic local summary is returned instead.

Transport lives in `providers.py` — this module only owns the prompt, the config
file, and the fallback. That split matters: adding a vendor is a dict entry there,
not a new branch here.

Config file: data/llm_config.json (git-ignored, chmod 600)
  {
    "provider": "deepseek",            // id from providers.PROVIDERS
    "model": "deepseek-chat",
    "base_url": "https://api.deepseek.com/v1",   // optional, defaults per provider
    "api_key": "sk-...",               // optional if the env var is set
    "temperature": 0.2,
    "timeout": 90
  }

The API key may instead come from the provider's environment variable
(DEEPSEEK_API_KEY, OPENAI_API_KEY, …) or from JIAGU_LLM_API_KEY. Environment
wins over an empty file field, so a shared machine need not store the key at all.
"""

import json
import os
import re
import tempfile

from paths import ROOT, data as data_path

import providers

CONFIG = data_path("llm_config.json")

SYSTEM = """你是甲骨文考释的证据审查员，不是“自动破译器”。
规则：
1. 只能使用用户提供的候选、分数、辞例、金文构意、文献用例，不得引入未提供的事实。
2. 必须区分“字形相似”“辞例搭配”“金文构意”“文献训诂”四类证据，指出哪一类是弱项。
3. 不得宣称已经破译；只能给出“值得优先复核的假设”“需要补证的环节”。
4. 若证据不足，明确说证据不足，不要为了给出答案而编造。
5. 若程序给出了 conflict（分数与同形套语指向不同答案），必须在 counter_evidence 里点明，不得含糊。
6. 输出严格 JSON，不要 markdown 代码块。字段：
{
  "verdict": "优先复核|证据不足|暂不成立",
  "top_candidate": "字",
  "confidence": 0.0,
  "why": ["..."],
  "counter_evidence": ["..."],
  "next_checks": ["..."],
  "caution": "..."
}"""

DEFAULTS = {"provider": "deepseek", "model": "", "base_url": "",
            "api_key": "", "temperature": 0.2, "timeout": 90}


# ------------------------------------------------------------------ 配置读写

def _clean(cfg):
    """补齐默认值、反推 provider、去掉空串，得到可直接用的 dict。"""
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cfg or {}).items() if v not in (None, "")})
    if not out.get("provider"):
        out["provider"] = providers.guess_id(out.get("base_url"))
    p = providers.get(out["provider"])
    if not out.get("base_url"):
        out["base_url"] = p["base"]
    # 按厂商记的 key / 模型优先于厂商默认值：切回来时不用重填。
    keys = out.get("keys") or {}
    memo = out.get("model_memo") or {}
    if not out.get("api_key"):
        out["api_key"] = keys.get(out["provider"], "")
    if not out.get("model"):
        out["model"] = memo.get(out["provider"]) or (p["models"][0] if p["models"] else "")
    try:
        out["temperature"] = float(out.get("temperature", 0.2))
    except (TypeError, ValueError):
        out["temperature"] = 0.2
    try:
        out["timeout"] = int(out.get("timeout", 90))
    except (TypeError, ValueError):
        out["timeout"] = 90
    return out


def load_config():
    """返回可用配置；缺模型名或缺 key 时返回 None（交给本地回退）。"""
    raw = {}
    if os.path.exists(CONFIG):
        try:
            with open(CONFIG, encoding="utf-8") as f:
                raw = json.load(f)
        except (ValueError, OSError):
            raw = {}
    cfg = _clean(raw)
    if not cfg.get("model"):
        return None
    # 本地模型不需要 key；其余必须有一个（文件里或环境变量里）。
    if providers.get(cfg["provider"])["id"] not in ("ollama", "lmstudio", "vllm"):
        if not providers._key_of(cfg):
            return None
    return cfg


def _merge(raw, patch):
    """合并 patch 到已存配置，处理换厂商时的地址与凭据切换。

    只改 provider 不改 base_url 是最常见的误用：地址还停在上一家，
    却拿新家的模型名去请求，得到的 404/401 完全无法理解。所以换厂商时
    若没同时指定地址，就把地址清空，交给 _clean 填新厂商的默认值。
    """
    out = dict(raw or {})
    patch = patch or {}
    keys = dict(out.get("keys") or {})
    memo = dict(out.get("model_memo") or {})
    newp = patch.get("provider")
    if newp and newp != out.get("provider"):
        if not patch.get("base_url"):
            out["base_url"] = ""
        if not patch.get("api_key"):
            out["api_key"] = keys.get(newp, "")
        if not patch.get("model"):
            out["model"] = memo.get(newp, "")
    out.update({k: v for k, v in patch.items() if v not in (None, "")})
    cur = out.get("provider")
    if patch.get("api_key") and cur:
        keys[cur] = patch["api_key"]
    if patch.get("clear_key") and cur:
        keys.pop(cur, None)
        out["api_key"] = ""
    if out.get("model") and cur:
        memo[cur] = out["model"]
    out["keys"] = keys
    out["model_memo"] = memo
    return out


def save_config(patch):
    """把 patch 合并进现有配置并落盘。返回保存后的脱敏视图。

    用临时文件 + os.replace，避免中途崩溃留下半个 JSON 把配置搞坏。
    """
    raw = _merge(_read_raw(), patch)
    cfg = _clean(raw)

    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CONFIG), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        try:
            os.chmod(tmp, 0o600)  # POSIX: 同机其他用户读不到 key
        except OSError:
            pass
        # Windows 上 os.chmod 只能切只读位，真正的保护来自 data/ 目录的 ACL；
        # 所以这里不假装 600 生效，只是尽力而为。
        os.replace(tmp, CONFIG)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return public_config(cfg)


def public_config(cfg=None):
    """脱敏视图：绝不把 api_key 原样回给前端。"""
    raw = _read_raw()
    cfg = cfg or _clean(raw)
    p = providers.get(cfg["provider"])
    env = p.get("env") or ""
    from_env = bool(env and os.environ.get(env))
    key = providers._key_of(cfg)
    if key:
        shown = (key[:4] + "…" + key[-4:]) if len(key) > 12 else "已设置"
    else:
        shown = ""
    stored = [pid for pid, k in (raw.get("keys") or {}).items() if k]
    if raw.get("api_key") and raw.get("provider") not in stored:
        stored.append(raw.get("provider"))
    return {
        "provider": cfg["provider"],
        "provider_name": p["name"],
        "kind": p["kind"],
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "temperature": cfg["temperature"],
        "timeout": cfg["timeout"],
        "has_key": bool(key),
        "key_masked": shown,
        "key_from_env": from_env,
        "env": env,
        "stored_providers": stored,
        "model_memo": (raw.get("model_memo") or {}),
    }


def _read_raw():
    if not os.path.exists(CONFIG):
        return {}
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (ValueError, OSError):
        return {}


def status():
    cfg = load_config()
    if not cfg:
        base = public_config()
        whynot = ("未填写模型名" if not base["model"]
                  else "未填写 API Key（可写进配置或用环境变量 "
                       + (base["env"] or "JIAGU_LLM_API_KEY") + "）")
        return {"configured": False, "mode": "local", "reason": whynot,
                "config": base,
                "hint": f"{whynot}。选择服务商并填入 key 即可调用真实模型，"
                        f"留空则使用本地规则摘要。"}
    p = providers.get(cfg["provider"])
    return {"configured": True, "mode": "llm",
            "provider": cfg["provider"], "provider_name": p["name"],
            "model": cfg["model"], "base_url": cfg["base_url"],
            "config": public_config(cfg)}


# ------------------------------------------------------------------ 评审

def compact(analysis):
    cands = []
    for c in (analysis.get("candidates") or [])[:4]:
        cands.append({
            "char": c.get("char"),
            "total": c.get("total"),
            "scores": c.get("scores"),
            "reasons": c.get("reasons"),
            "counter": c.get("counter"),
            "meta": c.get("meta"),
            "context_examples": [x.get("text") for x in
                                 (c.get("evidence", {}).get("context") or [])[:3]],
            "classic_examples": [x.get("text") for x in
                                 (c.get("evidence", {}).get("classic") or [])[:3]],
        })
    ctx = analysis.get("context") or {}
    return {
        "target": {k: v for k, v in (analysis.get("target") or {}).items()
                   if k in ("key", "char", "source", "category", "status")},
        "context": {k: ctx.get(k) for k in
                    ("left", "right", "left2", "right2", "topic",
                     "analog_count", "source_sentence")},
        "conflict": analysis.get("conflict"),
        "trace": [{"n": t.get("n"), "title": t.get("title"),
                   "body": t.get("body")} for t in (analysis.get("trace") or [])],
        "weights": analysis.get("weights"),
        "confidence": analysis.get("confidence"),
        "candidates": cands,
        "caveat": analysis.get("caveat"),
    }


def local_review(analysis):
    cands = analysis.get("candidates") or []
    if not cands:
        return {"mode": "local", "verdict": "证据不足", "top_candidate": "",
                "confidence": 0.0, "why": ["没有生成候选。"],
                "counter_evidence": [], "next_checks": ["先提供字形或辞例上下文。"],
                "caution": "本地规则摘要，不是模型评审。"}
    top = cands[0]
    dims = [("shape", "字形"), ("context", "辞例"), ("bronze", "金文"),
            ("literature", "文献")]
    strong = [name for k, name in dims if top["scores"].get(k, 0) >= 0.6]
    weak = [name for k, name in dims if top["scores"].get(k, 0) < 0.4]
    why = [f"综合分 {top['total']:.1f}，领先第二名 "
           f"{analysis['confidence']['margin']:.1f} 分。"]
    if strong:
        why.append("较强证据层：" + "、".join(strong) + "。")
    if weak:
        why.append("偏弱证据层：" + "、".join(weak) + "。")
    counter = list(top.get("counter", []))
    conflict = analysis.get("conflict") or {}
    if conflict:
        counter.insert(0, f"同形套语指向「{conflict.get('char')}」"
                          f"（{conflict.get('evidence')}），与榜首不一致。")
    return {
        "mode": "local",
        "verdict": "优先复核" if analysis["confidence"]["score"] >= 0.6 else "证据不足",
        "top_candidate": top["char"],
        "confidence": analysis["confidence"]["score"],
        "why": why,
        "counter_evidence": counter,
        "next_checks": ["补查该字在《甲骨文合集》中的完整辞例与同版异体。",
                        "核对金文、篆文字形链是否连续。",
                        "检查传世文献中是否有可对应的训诂或异文。"],
        "caution": "这是本地规则摘要，不是大模型评审，也不是释读结论。",
    }


def review(analysis):
    cfg = load_config()
    if not cfg:
        out = local_review(analysis)
        st = status()
        out["hint"] = st["hint"]
        out["reason"] = st.get("reason", "")
        return out
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(compact(analysis),
                                               ensure_ascii=False)},
    ]
    try:
        text, _raw = providers.chat(cfg, messages, json_mode=True,
                                    timeout=cfg["timeout"])
        parsed = _parse_json(text)
        parsed["mode"] = "llm"
        parsed["model"] = cfg["model"]
        parsed["provider"] = cfg["provider"]
        parsed["provider_name"] = providers.get(cfg["provider"])["name"]
        return parsed
    except providers.LLMError as exc:
        out = local_review(analysis)
        out["mode"] = "local"
        out["error"] = f"模型调用失败，已回退本地摘要：{exc}"
        if exc.status in (401, 403):
            out["hint"] = "鉴权失败：检查 API Key 是否正确、是否已过期、是否开通了该模型。"
        elif exc.status == 404:
            out["hint"] = "接口地址或模型名不存在：核对 base_url 与 model。"
        elif exc.status == 429:
            out["hint"] = "限流或余额不足：稍后重试或更换模型。"
        return out
    except Exception as exc:  # noqa: BLE001
        out = local_review(analysis)
        out["mode"] = "local"
        out["error"] = f"模型调用失败，已回退本地摘要：{type(exc).__name__}: {exc}"
        return out


def _parse_json(text):
    """模型常把 JSON 包在 ``` 里，或前后带解释，逐级剥。"""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t).strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except ValueError:
            pass
    return {"verdict": "证据不足", "top_candidate": "", "confidence": 0.0,
            "why": ["模型返回的不是合法 JSON。"], "counter_evidence": [],
            "next_checks": ["降低温度或换用更强的模型重试。"],
            "caution": (t[:300] or "模型返回为空")}


# ------------------------------------------------------------------ 自检

def test(patch=None):
    """用最小请求验证配置是否可用。返回耗时与实际回复的首句。

    patch 里的值优先于已存配置，这样用户可以先测再存，不必把坏 key 写进文件。
    """
    cfg = _clean(_merge(_read_raw(), patch))
    if not cfg.get("model"):
        return {"ok": False, "error": "未填写模型名（该厂商没有默认模型，请手动填）"}

    probe = [{"role": "user", "content": "只回复两个字：可用"}]
    import time
    t0 = time.time()
    try:
        text, raw = providers.chat(cfg, probe, json_mode=False, timeout=30,
                                   max_tokens=32)
    except providers.LLMError as exc:
        return {"ok": False, "error": str(exc), "status": exc.status,
                "provider": cfg["provider"], "model": cfg["model"],
                "base_url": cfg["base_url"], "latency_ms": int((time.time() - t0) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "provider": cfg["provider"], "model": cfg["model"]}
    usage = {}
    if isinstance(raw, dict):
        usage = raw.get("usage") or (raw.get("usageMetadata") or {})
    return {"ok": True, "provider": cfg["provider"],
            "provider_name": providers.get(cfg["provider"])["name"],
            "model": cfg["model"], "base_url": cfg["base_url"],
            "latency_ms": int((time.time() - t0) * 1000),
            "reply": (text or "")[:60], "usage": usage}


def models(patch=None):
    cfg = _clean(_merge(_read_raw(), patch))
    return providers.list_models(cfg)
