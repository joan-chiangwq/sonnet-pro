### S1-T1 — set up the empty app
status: todo
files: package.json, package-lock.json, tsconfig.json, next.config.ts, eslint.config.mjs, vitest.config.ts, next-env.d.ts, .gitignore, app/*, lib/*, public/*
done when: `npm run dev` shows a blank home page; every check in .claude/kit.json passes; tsconfig.json, eslint and vitest all exclude tests/acceptance/

<!-- Builder: install with `npm install next react react-dom` and
`npm install -D typescript @types/react @types/node eslint eslint-config-next vitest`,
then write the files by hand. Don't run create-next-app — it refuses a folder
that already holds the kit. -->
