# Free-Tier LLM Provider Catalog (Power+Token Ranking)

All 9 cloud tiers offer no-card free quotas subject to vendor rate limits and privacy terms. Free tiers are **never unlimited**.

Composite formula: `score = round(0.55 * power_score + 0.45 * token_score, 1)`

| Rank | Provider | Env Var | Default Model | P | T | Score | Limits / Notes | Signup |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | :--- | :--- |
| 1 | `cerebras` | `CEREBRAS_API_KEY` | `gpt-oss-120b` | 88 | 95 | **91.2** | Up to 1M tok/day; fallback `qwen-3.8-27b` | https://cloud.cerebras.ai/ |
| 2 | `nvidia` | `NVIDIA_API_KEY` | `qwen/qwen4-35b-a3b` | 92 | 88 | **90.2** | 40 RPM developer free tier | https://build.nvidia.com/settings/api-keys |
| 3 | `google` | `GEMINI_API_KEY` | `gemini-helium` | 94 | 84 | **89.5** | Multimodal reasoning; fallback `gemini-3.8-flash` | https://aistudio.google.com/apikey |
| 4 | `groq` | `GROQ_API_KEY` | `openai/gpt-oss-120b` | 89 | 72 | **81.4** | 10 RPM / 100 RPD / 200K TPD | https://console.groq.com/keys |
| 5 | `mistral` | `MISTRAL_API_KEY` | `devstral-small-latest` | 82 | 76 | **79.3** | Strong free coding API on La Plateforme | https://console.mistral.ai/api-keys |
| 6 | `openrouter` | `OPENROUTER_API_KEY` | `meta-llama/llama-3.3-70b-instruct:free` | 84 | 65 | **75.5** | 20 RPM / 50 RPD; `:free` strictly enforced | https://openrouter.ai/keys |
| 7 | `sambanova` | `SAMBANOVA_API_KEY` | `gpt-oss-120b` | 88 | 54 | **72.7** | 20 RPM / 20 RPD / 200K TPD | https://cloud.sambanova.ai/apis |
| 8 | `cloudflare` | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | `@cf/meta/llama-3.1-8b-instruct` | 72 | 70 | **71.1** | 10,000 Neurons/day free quota | https://dash.cloudflare.com/ |
| 9 | `zai` | `ZAI_API_KEY` | `glm-4.5-flash` | 74 | 64 | **69.5** | Optional backup slot | https://open.bigmodel.cn/ |
| 10 | `ollama` | `OLLAMA_HOST` | RAM-tiered (`lfm3:1.7b` / `gpt-oss:20b` / `qwen3-coder:30b`) | 70 | 100 | **offline** | Local offline fallback; auto-skipped if unreachable | https://ollama.com/download |

## Failover & Cooldowns

- Auth failure (`401`/`403`): `1800s` cooldown.
- Quota / rate limit (`402`/`429`): `Retry-After` header or `300s` cooldown.
- Transient (`408`/`5xx`/timeout): brief retry, then `120s` cooldown.
- Reset cooldowns manually anytime: `python3 scripts/ra_router.py --reset-health`.
