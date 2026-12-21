# Ra.ai — Antigravity Mobile / Web Network Secrets Guide

When running in a remote cloud IDE or browser (0-GPU), configure one or more free-tier provider keys as **Network Secrets** in Antigravity (`Settings → Environment`):

| Secret Name | Provider | Allowed Host |
| :--- | :--- | :--- |
| `NVIDIA_API_KEY` | NVIDIA NIM | `integrate.api.nvidia.com` |
| `GEMINI_API_KEY` | Google AI Studio | `generativelanguage.googleapis.com` |
| `GROQ_API_KEY` | Groq | `api.groq.com` |
| `OPENROUTER_API_KEY` | OpenRouter (`:free` only) | `openrouter.ai` |
| `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI | `api.cloudflare.com` |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare Workers AI | *(account ID env var)* |
| `ZAI_API_KEY` | Z.ai | `api.z.ai` |
| `VAAYA_API_KEY` | Vaaya | `api.vaaya.ai` |

After setting at least one secret, run:
```bash
bash installers/mobile-web/setup.sh
```
Never paste API keys into chat, scripts, or git commits.
