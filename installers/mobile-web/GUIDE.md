# Running Ra.ai from Your Phone or Browser

On **Antigravity Web** (phone, tablet, or any browser), run the zero-GPU setup first:

```bash
bash installers/mobile-web/setup.sh
```

Never paste API keys into chat. Drop them safely into:
**Antigravity → Settings → Environment → Network Secrets**

| Env Var | Provider | Allowed Host | Grab a Key |
| :--- | :--- | :--- | :--- |
| `CEREBRAS_API_KEY` | Cerebras | `api.cerebras.ai` | https://cloud.cerebras.ai/ |
| `NVIDIA_API_KEY` | NVIDIA NIM | `integrate.api.nvidia.com` | https://build.nvidia.com/settings/api-keys |
| `GEMINI_API_KEY` | Google AI Studio | `generativelanguage.googleapis.com` | https://aistudio.google.com/apikey |
| `GROQ_API_KEY` | Groq | `api.groq.com` | https://console.groq.com/keys |
| `MISTRAL_API_KEY` | Mistral Free | `api.mistral.ai` | https://console.mistral.ai/api-keys |
| `OPENROUTER_API_KEY` | OpenRouter (`:free` only) | `openrouter.ai` | https://openrouter.ai/keys |
| `SAMBANOVA_API_KEY` | SambaNova Cloud | `api.sambanova.ai` | https://cloud.sambanova.ai/apis |
| `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI | `api.cloudflare.com` | https://dash.cloudflare.com/ |
| `ZAI_API_KEY` | Z.ai | `api.z.ai` | https://open.bigmodel.cn/ |

Set `RA_MAX_PROVIDERS=5` (default) to keep up to 5 cloud keys ready in your automatic failover pool.
