# Free-Tier API Providers (Verified December 2026)

> **Honest Limit Notice:** No provider offers unlimited free inference. All free tiers enforce rate limits, daily/monthly quotas, context caps, and terms of service. Check each provider's current pricing and privacy policy before sending sensitive code or data.

| Priority | Provider | Env Var(s) | Default Model in `ra_router.py` | Signup / Docs | Notes & Privacy |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | NVIDIA NIM | `NVIDIA_API_KEY` | `qwen/qwen4-35b-a3b` | https://build.nvidia.com | Free developer credits; fast OpenAI-compatible API; verify live model availability periodically. |
| 2 | Google AI Studio | `GEMINI_API_KEY` | `gemini-2.5-flash` | https://aistudio.google.com | No-card free tier with RPM/RPD caps; free-tier prompts may be used to improve services depending on region/policy. |
| 3 | Groq | `GROQ_API_KEY` | `llama-3.3-70b-versatile` | https://console.groq.com | Very fast inference; strict per-minute/day token limits on free tier. |
| 4 | OpenRouter (`:free`) | `OPENROUTER_API_KEY` | `qwen/qwen3-coder:free` | https://openrouter.ai | `ra_router.py` appends `:free` automatically to prevent accidental paid model calls. |
| 5 | Cloudflare Workers AI | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | https://developers.cloudflare.com/workers-ai/ | Free daily neuron allowance; requires both token and account ID. |
| 6 | Z.ai | `ZAI_API_KEY` | `glm-4.5-flash` | https://z.ai | Free flash tier with rate limits. |
| 7 | Vaaya | `VAAYA_API_KEY` | `default` | https://vaaya.ai | Optional fallback endpoint. |
| 8 | Ollama (Local) | `OLLAMA_HOST` | `llama3.2:3b` | https://ollama.com | Local-only; automatically skipped if unreachable or on 0-GPU hosts unless `--force-ollama` is passed. |
