"""OpenAI-compatible and Anthropic model transport."""

import json
import os
import re
import time
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from engine.transport import TokenBucket, retry_delay, retryable, time_left as translation_time_left


class LLMCallError(RuntimeError):
    def __init__(self, category: str):
        self.category = category
        super().__init__(f"LLM 调用失败（{category}）")

def llm_error_category(exc: Exception) -> str:
    if isinstance(exc, LLMCallError):
        return exc.category
    if isinstance(exc, urllib.error.HTTPError) and isinstance(exc.code, int):
        return f"HTTP {int(exc.code)}"
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, Exception):
        exc = exc.reason
    return type(exc).__name__

class LLMClient:
    def __init__(self) -> None:
        self.key = os.environ.get("LLM_API_KEY", "").strip()
        self.base = (os.environ.get("LLM_BASE_URL", "").strip() or "https://api.deepseek.com/anthropic").rstrip("/")
        self.model = os.environ.get("LLM_MODEL", "").strip() or "deepseek-flash"
        if (urllib.parse.urlsplit(self.base).hostname == "api.deepseek.com"
                or self.model.casefold().rsplit("/", 1)[-1].startswith("deepseek-")):
            self.model = "deepseek-flash"
        # 协议自动识别：base 含 /anthropic 走 Anthropic Messages（DeepSeek Flash /anthropic 口零多余思考 token，
        # 速度最快；OpenAI /v1 口同样兼容）。可用 LLM_PROTOCOL 显式指定。
        self.protocol = os.environ.get("LLM_PROTOCOL", "").strip().lower() or (
            "anthropic" if "/anthropic" in self.base else "openai")
        if "token-plan" in self.base and not (
                os.environ.get("LLM_PRICE_IN") or os.environ.get("LLM_PRICE_OUT")):
            self.price_in = self.price_out = 0.0   # 订阅包月＝边际 0；要按量改 env 覆盖
        else:
            self.price_in = float(os.environ.get("LLM_PRICE_IN", "0.27"))
            self.price_out = float(os.environ.get("LLM_PRICE_OUT", "1.10"))
        self.cap_usd = float(os.environ.get("MAX_DAILY_COST_USD", "0"))  # ≤0＝不封顶（PI 2026-10-26 令拆默认熔断；失控兜底＝工作流 60 分钟超时；要再设环境变量给正数即可）
        self.cost_usd = 0.0
        self.calls = 0
        self.http_requests = 0
        self.bucket = TokenBucket(float(os.environ.get("LLM_REQUESTS_PER_SECOND", "8")))
        self._lock = threading.Lock()   # 并行精评时的成本计数保护

    def summary(self) -> str:
        """Non-secret diagnostic label (model + protocol + hostname only)."""
        host = urllib.parse.urlsplit(self.base).hostname or "unknown"
        return f"model={self.model} protocol={self.protocol} host={host} key_set={self.available}"

    @property
    def available(self) -> bool:
        return bool(self.key)

    def chat(self, system: str, user: str, max_tokens: int = 2000, *,
             require_complete: bool = False, deadline: Optional[float] = None,
             attempts: int = 3, timeout_seconds: float | None = None) -> str:
        if not self.available:
            raise RuntimeError("LLM_API_KEY 未配置")
        if self.cap_usd > 0 and self.cost_usd > self.cap_usd:
            raise BudgetExceeded(f"LLM 成本 ${self.cost_usd:.3f} 超熔断上限 ${self.cap_usd:.2f}")
        if self.protocol == "anthropic":
            # 思考型模型（Mimo）thinking 块先吃 max_tokens——下限 3000 防正文被吃空
            # 返回空串→整批误判「锚点不合格」的假错杀（2026-11-01 换装验尸发现）。
            max_tokens = max(max_tokens, 3000)
            payload = json.dumps({
                "model": self.model, "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": user}],
            }).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base}/v1/messages", data=payload,
                headers={"Content-Type": "application/json", "x-api-key": self.key,
                         "anthropic-version": "2023-06-01"})
        else:
            if "deepseek-flash" in self.model.lower():
                max_tokens = max(max_tokens, 4096)
            payload = json.dumps({
                "model": self.model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "temperature": 0.2,
                "max_tokens": max_tokens,
            }).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base}/chat/completions", data=payload,
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {self.key}"})
        request_timeout = timeout_seconds or (300 if require_complete else 120)
        for attempt in range(attempts):
            self.bucket.acquire(deadline)
            timeout = min(request_timeout, translation_time_left(deadline)) if deadline is not None else request_timeout
            try:
                with self._lock:
                    self.http_requests += 1
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                usage = data.get("usage", {})
                pt = usage.get("input_tokens", usage.get("prompt_tokens", 0))     # anthropic/openai 字段名兼容
                ct = usage.get("output_tokens", usage.get("completion_tokens", 0))
                with self._lock:
                    self.cost_usd += (pt * self.price_in + ct * self.price_out) / 1e6
                    self.calls += 1
                if self.protocol == "anthropic":
                    if require_complete and data.get("stop_reason") not in ("end_turn", "stop_sequence"):
                        raise IncompleteLLMResponse
                    return "".join(b.get("text", "") for b in data.get("content", [])
                                   if b.get("type") == "text")
                choice = data["choices"][0]
                if require_complete and choice.get("finish_reason") != "stop":
                    raise IncompleteLLMResponse
                return choice["message"]["content"]
            except (BudgetExceeded, IncompleteLLMResponse):
                raise
            except Exception as exc:  # noqa: BLE001 网络抖动重试，不转抄请求地址或响应正文
                if attempt + 1 == attempts or not retryable(exc):
                    raise LLMCallError(llm_error_category(exc)) from None
                delay = retry_delay(exc, attempt)
                if deadline is not None:
                    delay = min(delay, translation_time_left(deadline))
                time.sleep(delay)

class BudgetExceeded(RuntimeError):
    pass

class IncompleteLLMResponse(RuntimeError):
    pass

def parse_json_loose(text: str) -> Any:
    """剥掉 ```json 围栏后解析；失败抛 ValueError。"""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.+?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    return json.loads(t)
