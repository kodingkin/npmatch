# npmatch frontend

Next.js 16, TypeScript, HeroUI and Tailwind CSS frontend for [npmatch](../README.md). The browser uses a POST proxy and reads the streamed response with `fetch` and a `ReadableStream`.

For prerequisites, local stores and full setup, see the [root guide](../README.md#local-setup). From the repository root, create `frontend/.env` with `API_URL=http://localhost:8000` for a host-run backend, or `API_URL=http://backend:8000` when the frontend runs in Compose. Set `ANALYTICS_TOKEN` to the same private value as the backend only when using the analytics dashboard. These are server-side variables.

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000. Other checks: `npm test`, `npm run lint` (only `app/`), and `npm run build`. See the [search API](../README.md#search-api) for stream semantics.
