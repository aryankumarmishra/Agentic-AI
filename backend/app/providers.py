import asyncio

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import settings


class ModelUnavailable(RuntimeError):
    pass


class Provider:
    def __init__(self, model=None):
        cfg = settings()
        self.kind = cfg.llm_provider
        self.model = model or cfg.model
        self.base = (cfg.ollama_base_url if self.kind == "ollama" else cfg.llm_base_url).rstrip("/")
        self.headers = {"Authorization": f"Bearer {cfg.llm_api_key}"} if cfg.llm_api_key else {}

    async def complete(self, system, prompt, *, response_format=None, max_tokens=1000):
        cfg = settings()
        if self.kind == "tools":
            raise ModelUnavailable("Model inference is disabled. Set LLM_PROVIDER=ollama to enable it.")
        # LangChain message types keep the policy and untrusted task payload in separate roles.
        messages = [
            {"role": "system" if isinstance(message, SystemMessage) else "user", "content": message.content}
            for message in [SystemMessage(content=system), HumanMessage(content=prompt)]
        ]
        if self.kind == "ollama":
            path = "/api/chat"
            body = {"model": self.model, "messages": messages, "stream": False, "think": False,
                    "options": {"temperature": 0.1, "num_ctx": cfg.model_context, "num_predict": max_tokens}}
            if response_format:
                body["format"] = response_format
        else:
            path = "/chat/completions"
            body = {"model": self.model, "messages": messages, "temperature": 0.1, "max_tokens": max_tokens}
            if response_format:
                body["response_format"] = {"type": "json_object"}
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(cfg.inference_timeout_seconds, connect=5),
                                             headers=self.headers, follow_redirects=False) as client:
                    response = await client.post(self.base + path, json=body)
                    response.raise_for_status()
                    response = response.json()
                if self.kind == "ollama":
                    return response["message"]["content"], response.get("eval_count", 0)
                return response["choices"][0]["message"]["content"], response.get("usage", {}).get("completion_tokens", 0)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if attempt == 0:
                    await asyncio.sleep(0.25)
                    continue
            except httpx.TimeoutException:
                raise ModelUnavailable(
                    f"The {self.kind} model {self.model} exceeded the {cfg.inference_timeout_seconds:g}s inference timeout."
                ) from None
            except (httpx.HTTPError, KeyError, ValueError, IndexError, TypeError):
                break
        raise ModelUnavailable(f"The {self.kind} model {self.model} is unavailable. Check Settings.")

    async def discover(self):
        if self.kind == "tools":
            return {"provider": "tools", "configured": None, "available": [], "online": False, "reason": "Tools-only mode"}
        try:
            async with httpx.AsyncClient(timeout=5, headers=self.headers, follow_redirects=False) as client:
                response = await client.get(self.base + ("/api/tags" if self.kind == "ollama" else "/models"))
                response.raise_for_status()
                response = response.json()
            if self.kind == "ollama":
                models = [item["name"] for item in response.get("models", [])]
            else:
                models = [item["id"] for item in response.get("data", [])]
            return {"provider": self.kind, "configured": self.model, "available": models,
                    "online": self.model in models, "context": settings().model_context}
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            return {"provider": self.kind, "configured": self.model, "available": [], "online": False,
                    "reason": "The configured inference server did not respond."}
