## Defaults chosen for the owner (backend)
- Node.js with TypeScript; a small HTTP server (Fastify) unless the idea says otherwise.
- Vitest for tests.
- SQLite file database to start — zero setup, easy to move later.
- Folder rule: `src/routes/` handles requests, `src/core/` decides things, `src/db/` stores them.
