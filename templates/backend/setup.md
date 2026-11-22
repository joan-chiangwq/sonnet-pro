### S1-T1 — set up the empty server
status: todo
files: package.json, package-lock.json, tsconfig.json, vitest.config.ts, .gitignore, src/*
done when: `npm run dev` starts a server answering GET /health with 200; every check in .claude/kit.json passes; tsconfig.json and vitest exclude tests/acceptance/

<!-- Builder: `npm install fastify better-sqlite3` and
`npm install -D typescript tsx @types/node @types/better-sqlite3 vitest`; write files by hand. -->
