# Frontend

The React and TypeScript UI is built with Vite. Its source is under `src/`; the app is served by Docker Compose on port 3000 and calls the backend API on the same origin through the configured web server.

The **Search** view displays the answer and source passages. In **Library**,
readers can drop or select PDFs, select a folder, and follow upload and scan
progress. Folder selection depends on browser support; individual PDF
selection remains available.

From this directory:

- `npm run dev` starts the Vite development server.
- `npm run build` runs the TypeScript project build and creates the production bundle.
- `npm run lint` runs ESLint.

After changing the frontend, rebuild only its Compose service from the
repository root with `docker compose up -d --no-deps --build frontend`.

See the [root README](../README.md), [agent instructions](../AGENTS.md), and [product specification](../specs/product.md) for whole-project setup and behavior.
