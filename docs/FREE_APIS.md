# Free Cloud APIs & Self-Healing Failover

All 9 cloud options below have no-card free tiers (each with its own rate limits and privacy rules — free tiers are **never unlimited**). `Ra.ai` automatically picks up whatever keys you have set, keeping up to `RA_MAX_PROVIDERS=5` active in the pool by default.

| Provider | Env Var | Default Model | Fallbacks | Grab a Key |
| :--- | :--- | :--- | :--- | :--- |
| `cerebras` | `CEREBRAS_API_KEY` | `gpt-oss-120b` | `qwen-3.8-27b` | https://cloud.cerebras.ai/ |
| `nvidia` | `NVIDIA_API_KEY` | `nvidia/nemotron-3.5-lightning-30b-a3b` | `nvidia/nemotron-3.5-super-vl-120b-a12b`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `qwen/qwen4-35b-a3b` | https://build.nvidia.com/settings/api-keys |
| `google` | `GEMINI_API_KEY` | `gemini-3.8-flash` | `gemini-3.5-flash-lite`, `gemma-4-31b-it` | https://aistudio.google.com/apikey |
| `groq` | `GROQ_API_KEY` | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b`, `openai/gpt-oss-20b` | https://console.groq.com/keys |
| `mistral` | `MISTRAL_API_KEY` | `mistral-small-latest` | `mistral-medium-latest` | https://console.mistral.ai/api-keys |
| `openrouter` | `OPENROUTER_API_KEY` | `openrouter/free` | `google/gemma-4-31b-it:free`, `nvidia/nemotron-3.5-lightning:free`, `nvidia/nemotron-3.5-super-vl:free` | https://openrouter.ai/keys |
| `sambanova` | `SAMBANOVA_API_KEY` | `gpt-oss-120b` | `Meta-Llama-3.3-70B-Instruct`, `gemma-4-31B-it` | https://cloud.sambanova.ai/apis |
| `cloudflare` | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | `@cf/deepseek-ai/deepseek-v4.1-flash-1214` | `@cf/openai/gpt-oss-120b`, `@cf/meta/llama-4-scout-17b-16e-instruct` | https://dash.cloudflare.com/ |
| `zai` | `ZAI_API_KEY` | `glm-4.5-flash` | `glm-4-flash` | https://open.bigmodel.cn/ |
| `ollama` | `OLLAMA_HOST` | Auto-sized by RAM (`lfm3:1.7b` / `gpt-oss:20b` / `qwen3-coder:30b`) | local | https://ollama.com/download |

## How Failover Keeps You Moving

- **Dead or retired model (`HTTP 404` / `410`):** No wasted retries. It marks `provider:model` skipped for **24h (`86400s`)** in `.ra/provider_health.json` and jumps straight to the next fallback model.
- **Live model lookup:** If every pinned model for a provider with a `/models` endpoint (`nvidia`, `openrouter`) is retired, `ra_router.py` checks `/models` once automatically (always `:free` / `openrouter/free` on OpenRouter).
- **Smart cooldowns:** Bad/missing auth (`401`/`403`) pauses for `1800s`; rate/quota limits (`402`/`429`) follow `Retry-After` or `300s`; hiccups (`408`/`5xx`/timeout) retry briefly, then pause `120s`.
- **Fresh start anytime:** `python3 scripts/ra_router.py --reset-health`.
