# Panel web (Dashboard DTI)

React + Vite + TypeScript + Tailwind CSS + Recharts. Requiere Node 20.19+ o 22.12+.

```bash
# 1. API (desde la raíz del repositorio)
uvicorn api.main:app --host 0.0.0.0 --port 8000

# 2. Panel (desde dashboard/)
cp .env.example .env
npm install
npm run dev        # http://localhost:5173
npm run build      # verificación de tipos + compilación en dist/
```

- **Roles:** `admin_dti` edita estaciones y lista blanca; `auditor` consulta, audita y exporta.
  La API crea ambos usuarios al arrancar por primera vez.
- **Acceso desde otro equipo:** ponga en `VITE_API_URL` la IP del servidor. La API admite por
  defecto `localhost` y las IP privadas de la red local (`PHISHGUARD_CORS_ORIGIN_REGEX`).
- **ΔCPU / ΔRAM:** la tarjeta muestra la media de los deltas de las estaciones que ya tienen
  muestras basales y de operación (la API no entrega un valor global); el servidor va aparte.
- **En línea:** la estación envió una URL en los últimos 5 minutos.
