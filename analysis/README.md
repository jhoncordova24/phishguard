# Despliegue y análisis (OE2 / OE3)

## Extensión (Chrome y Edge, 111 o superior)
1. `chrome://extensions` o `edge://extensions` → "Modo de desarrollador" → "Cargar descomprimida" → carpeta `extension/`.
2. En la página de opciones: URL del servidor (`http://IP:8000`) y código de estación registrado.
3. El servidor debe escuchar en la red: `uvicorn api.main:app --host 0.0.0.0 --port 8000`.

Límites: solo intercepta navegaciones principales GET (no envíos de formulario ni iframes);
si no hay veredicto en 450 ms deja pasar (fail-open) y marca "!" en el icono; no actúa en modo
incógnito salvo que se habilite ("Permitir en modo incógnito"); el usuario puede desactivarla si no se instala por directiva.
`t_total_ms` se mide desde que carga la pantalla intermedia, no desde el clic.

## Monitor de hardware (OE2)
`iniciar_monitor.bat` (doble clic) o `python analysis/monitor_agent.py --help`.
Requiere Python con `psutil` y `httpx`. Prueba rápida: `--basal-minutes 1 --operacion-minutes 1`.
**La extensión debe estar desactivada en la fase basal** y activarse cuando el agente lo anuncie.
Respaldo en `data/monitor/`.

## Auditoría retrospectiva (OE3)
`python analysis/retrospective_audit.py --dry-run`, con `.env` según `.env.example`.
Por defecto solo revisa eventos con más de 24 h (`--min-age-hours`). PhishTank publica únicamente
sitios aún en línea: conviene ejecutarla a diario durante el postest.

## Contraste estadístico
`python analysis/statistical_tests.py --pretest o1.csv --postest phishguard_eventos.csv`
(plantilla de O1 en `oe3_pretest_postest/`). Use `--alternative greater` si la hipótesis es unilateral.
