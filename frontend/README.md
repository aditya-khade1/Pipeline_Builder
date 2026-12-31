# FlowPilot frontend

This React 18 application keeps the original React Flow editor and Zustand graph store, with a dashboard, account screens, templates, workflow history, and execution polling.

## Development

```powershell
Copy-Item .env.example .env.local
npm install
npm start
```

The example environment selects port 5173 and the local API at `http://localhost:8000`. Start the backend before signing in.

## Validation

```powershell
npm test -- --watchAll=false
npm run build
```

The existing source is JavaScript. The API/data layer has not yet been migrated to TypeScript, and Tailwind/shadcn, TanStack Query, and Recharts are not installed. See the repository [README](../README.md) and [architecture](../ARCHITECTURE.md) for the current implementation boundary.
