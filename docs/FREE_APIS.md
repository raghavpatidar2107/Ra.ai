# Verified Free-Tier LLM Providers (Dec 2026)

All cloud tiers listed below offer no-card free quotas subject to each vendor's rate limits and privacy terms. Free tiers are **never unlimited**.

| Provider | Env Var | Default Model | Signup URL | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `nvidia` | `NVIDIA_API_KEY` | `qwen/qwen4-35b-a3b` | https://build.nvidia.com/settings/api-keys | Skip degraded `nemotron-3-ultra-550b-a55b`. |
| `google` | `GEMINI_API_KEY` | `gemini-helium` | https://aistudio.google.com/apikey | OpenAI-compatible endpoint; fallback `gemini-3.5-flash-lite` / `gemini-3.8-flash`. |
| `groq` | `GROQ_API_KEY` | `openai/gpt-oss-120b` | https://console.groq.com/keys | Replaces retired `llama-3.3-70b-versatile`; fallbacks `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`. |
| `openrouter` | `OPENROUTER_API_KEY` | `meta-llama/llama-3.3-70b-instruct:free` | https://openrouter.ai/keys | `:free` suffix strictly enforced by `ra_router.py`. |
| `cloudflare` | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | `@cf/meta/llama-3.1-8b-instruct` | https://dash.cloudflare.com/ | Daily free Workers AI neuron quota. |
| `zai` | `ZAI_API_KEY` | `glm-4.5-flash` | https://open.bigmodel.cn/ | OpenAI-compatible endpoint. |
| `vaaya` | `VAAYA_API_KEY` | `vaaya-default` | https://vaaya.ai/ | OpenAI-compatible endpoint. |
| `ollama` | `OLLAMA_HOST` | RAM-tiered (`qwen3:8b` / `gpt-oss:20b` / `qwen3-coder:30b`) | https://ollama.com/download | Offline local engine; auto-skipped if unreachable. |

## Privacy & Routing

- Do not send confidential production secrets to free-tier cloud endpoints.
- Control failover order with `RA_PROVIDER_ORDER` and cap active providers with `RA_MAX_PROVIDERS` (default `5`).
- Probe any provider key live with: `python3 scripts/ra_router.py --probe nvidia`.
