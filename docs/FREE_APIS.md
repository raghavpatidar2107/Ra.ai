# Free-Tier LLM Provider Catalog (Power+Token Ranking)

All 9 cloud tiers offer no-card free quotas subject to vendor rate limits and privacy terms. Free tiers are **never unlimited**.

Composite formula: `score = round(0.55 * power_score + 0.45 * token_score, 1)`

| Rank | Provider | Env Var | Default Model | Fallbacks | P | T | Score | Signup |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | :--- |
| 1 | `cerebras` | `CEREBRAS_API_KEY` | `gpt-oss-120b` | `qwen-3.8-27b` | 88 | 95 | **91.2** | https://cloud.cerebras.ai/ |
| 2 | `nvidia` | `NVIDIA_API_KEY` | `nvidia/nemotron-3.5-lightning-30b-a3b` | `nvidia/nemotron-3.5-super-vl-120b-a12b`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `qwen/qwen4-35b-a3b` | 92 | 88 | **90.2** | https://build.nvidia.com/settings/api-keys |
| 3 | `google` | `GEMINI_API_KEY` | `gemini-3.8-flash` | `gemini-3.5-flash-lite`, `gemma-4-31b-it` | 94 | 84 | **89.5** | https://aistudio.google.com/apikey |
| 4 | `groq` | `GROQ_API_KEY` | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b`, `openai/gpt-oss-20b` | 89 | 72 | **81.3** | https://console.groq.com/keys |
| 5 | `mistral` | `MISTRAL_API_KEY` | `mistral-small-latest` | `mistral-medium-latest` | 82 | 76 | **79.3** | https://console.mistral.ai/api-keys |
| 6 | `openrouter` | `OPENROUTER_API_KEY` | `openrouter/free` | `google/gemma-4-31b-it:free`, `nvidia/nemotron-3.5-lightning:free`, `nvidia/nemotron-3.5-super-vl:free` | 84 | 65 | **75.5** | https://openrouter.ai/keys |
| 7 | `sambanova` | `SAMBANOVA_API_KEY` | `gpt-oss-120b` | `Meta-Llama-3.3-70B-Instruct`, `gemma-4-31B-it` | 88 | 54 | **72.7** | https://cloud.sambanova.ai/apis |
| 8 | `cloudflare` | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | `@cf/deepseek-ai/deepseek-v4.1-flash-1214` | `@cf/openai/gpt-oss-120b`, `@cf/meta/llama-4-scout-17b-16e-instruct` | 72 | 70 | **71.1** | https://dash.cloudflare.com/ |
| 9 | `zai` | `ZAI_API_KEY` | `glm-4.5-flash` | `glm-4-flash` | 74 | 64 | **69.5** | https://open.bigmodel.cn/ |
| 10 | `ollama` | `OLLAMA_HOST` | RAM-tiered (`lfm3:1.7b` / `gpt-oss:20b` / `qwen3-coder:30b`) | local | 70 | 100 | **offline** | https://ollama.com/download |

## Self-Healing Failover & Cooldowns

- **Retired/missing models (`HTTP 404` / `HTTP 410`):** Zero retries; records `provider:model` in `.ra/provider_health.json` with a **24h (`86400s`) skip TTL** and immediately tries the next healthy fallback model.
- **Live `/models` discovery:** If all pinned models for a provider with a `models_endpoint` (`nvidia`, `openrouter`) are retired, `ra_router.py` performs one automatic live `/models` lookup (`openrouter/free` / `:free`-filtered on OpenRouter).
- **Provider-level cooldowns:** Auth failure (`401`/`403`) -> `1800s`; quota/rate limit (`402`/`429`) -> `Retry-After` or `300s`; transient (`408`/`5xx`/timeout) -> brief retry, then `120s`.
- Reset all cooldowns manually: `python3 scripts/ra_router.py --reset-health`.
