# Target Company Prospecting (`target_company/`)

Standalone B2B company discovery, website email/people extraction, and **strict Ollama-only** fit & pitch analysis module for BitVivid Solutions.

## Isolated Local Ollama Setup (100% Free)

You can run Ollama completely separately from the main Tender Tracker stack using the dedicated compose file inside this folder:

```powershell
cd target_company
docker compose -f docker-compose.ollama.yml up -d
docker exec -it bitvivid-target-company-ollama ollama pull qwen2.5:7b
```

Or if you run Ollama directly on Windows/macOS/Linux:

```powershell
ollama serve
ollama pull qwen2.5:7b
```

### Environment Variables
- `OLLAMA_BASE_URL` (default `http://localhost:11434`, or `http://host.docker.internal:11434` when backend runs inside Docker)
- `OLLAMA_MODEL` (default `qwen2.5:7b`)
- `TARGET_COMPANY_REQUEST_TIMEOUT` (default `12.0`)

> **No Fallback Policy:** Fit scoring and pitch generation run strictly through Ollama. If Ollama is offline during discovery, discovered companies and extracted emails are still saved with `analysis_status = "Pending AI Analysis"`, and can be analyzed once Ollama is started.
