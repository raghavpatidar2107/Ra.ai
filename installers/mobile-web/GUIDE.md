# Ra.ai v2.0 Mobile / Cloud Web Setup Guide

When using **Antigravity Web** (from a phone or tablet browser), run the 0-GPU bootstrap:

```bash
bash installers/mobile-web/setup.sh
```

Never paste API keys into the AI chat window. Instead, add them via:
**Antigravity → Settings → Environment → Network Secrets**

| Env Var | Provider | Allowed Host | Signup URL |
| :--- | :--- | :--- | :--- |
| `NVIDIA_API_KEY` | NVIDIA NIM | `integrate.api.nvidia.com` | https://build.nvidia.com/settings/api-keys |
| `GEMINI_API_KEY` | Google AI Studio | `generativelanguage.googleapis.com` | https://aistudio.google.com/apikey |
| `GROQ_API_KEY` | Groq | `api.groq.com` | https://console.groq.com/keys |
| `OPENROUTER_API_KEY` | OpenRouter (`:free` only) | `openrouter.ai` | https://openrouter.ai/keys |
| `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI | `api.cloudflare.com` | https://dash.cloudflare.com/ |
| `ZAI_API_KEY` | Z.ai | `api.z.ai` | https://open.bigmodel.cn/ |
| `VAAYA_API_KEY` | Vaaya | `api.vaaya.ai` | https://vaaya.ai/ |

Optional: set `RA_PROVIDER_ORDER=nvidia,google,groq,openrouter` and `RA_MAX_PROVIDERS=5` in your environment.
