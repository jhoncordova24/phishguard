# PhishGuard — Sistema open source basado en Machine Learning para la reducción de la tasa de incidentes por phishing

**Manual de despliegue en campo.** Siga las secciones en orden. Antes del primer día lea completa la
sección 3: una medición contaminada no se puede corregir después.

- [1. Arquitectura y estructura](#1-arquitectura-y-estructura-del-repositorio)
- [2. Paso 1: servidor](#2-paso-1-levantar-el-servidor-proxmox--ubuntu)
- [3. Paso 2: rendimiento (OE2)](#3-paso-2-protocolo-de-medición-de-rendimiento-oe2--prioridad-día-1)
- [4. Paso 3: postest, auditoría y estadística](#4-paso-3-postest-o2-auditoría-retrospectiva-y-estadística)
- [5. Solución de problemas](#5-solución-de-problemas-frecuentes)
- [6. Anexo técnico](#6-anexo-técnico)

## 1. Arquitectura y estructura del repositorio

```
Estaciones (Chrome/Edge + extension/)           Servidor (Ubuntu en Proxmox)
   │  POST /predict, tiempos, CPU/RAM   ──────►  API FastAPI        puerto 8000
   │                                             ├─ modelo XGBoost (ml/ + features.py)
Navegador del administrador   ───────────────►   └─ SQLite en data/
                                             Dashboard (Nginx)      puerto 5173
```

| Ruta | Qué hace |
|---|---|
| `ml/` | Entrenamiento (OE1) y modelo validado `ml/models/best_model.joblib`. **No modificar ni reentrenar.** |
| `features.py` | Extrae los 20 atributos de cada URL. **No modificar.** |
| `api/` | API REST: veredictos, telemetría, estaciones, lista blanca, reportes. Puerto **8000**. |
| `dashboard/` | Panel web en React. Puerto **5173**. |
| `extension/` | Extensión de Chrome/Edge (versión 111 o superior) que intercepta cada página. |
| `analysis/` | Monitor de CPU/RAM, auditoría retrospectiva y contraste estadístico. |
| `data/` | Base de datos, secreto de sesión y respaldos. Se crea sola y **no se versiona**. |
| `tests/` | Pruebas automáticas. |

**Estaciones registradas (21), creadas automáticamente:**

| Sede | Códigos |
|---|---|
| Oficinas LYB | `PC-LYB-01` a `PC-LYB-13` |
| Tienda Piura | `PC-PIU-01` a `PC-PIU-05` |
| Tienda Grau | `PC-GRA-01` a `PC-GRA-03` |

**Antes de empezar, anote:**

- [ ] IP fija del servidor (en este manual: `192.168.1.50`; **reemplácela siempre**).
- [ ] Que las estaciones de las tres sedes llegan a esa IP. Si las tiendas están en otra red, se
      necesita VPN o enlace entre sedes. Sin ruta hasta el servidor no hay protección.
- [ ] Autorización del centro de trabajo: el sistema registra las URL visitadas por cada estación.

> Todo viaja por HTTP sin cifrar, incluidas las contraseñas del panel. Úselo solo dentro de la red
> local o VPN y **nunca** publique los puertos 8000 o 5173 en Internet.

## 2. Paso 1: levantar el servidor (Proxmox / Ubuntu)

### 2.1 Preparar la máquina

En Proxmox use preferentemente una **máquina virtual** Ubuntu Server 24.04 (2 vCPU, 4 GB de RAM y
20 GB de disco son suficientes), con la red en modo puente (`vmbr0`). Si usa un contenedor LXC,
active las opciones `nesting` y `keyctl` para que Docker funcione.

Asigne la **IP fija** (reserva DHCP en el router o netplan) y compruébela:

```bash
ip -4 addr show        # debe aparecer 192.168.1.50 (su IP)
timedatectl            # el reloj debe estar sincronizado
```

Instale Git y Docker:

```bash
sudo apt update
sudo apt install -y git curl
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
```

**Cierre la sesión y vuelva a entrar**, y compruebe con `docker compose version`.

### 2.2 Clonar y configurar

```bash
git clone https://github.com/jhoncordova24/phishguard.git
cd phishguard
mkdir -p data
cp .env.example .env
nano .env
```

Complete como mínimo estas tres líneas (guardar: `Ctrl+O`, `Enter`; salir: `Ctrl+X`):

```ini
API_URL=http://192.168.1.50:8000
PHISHGUARD_ADMIN_PASSWORD=una-clave-larga-1
PHISHGUARD_AUDITOR_PASSWORD=otra-clave-larga-2
```

- `API_URL` lleva la **IP del servidor**, nunca `localhost`, sin `/` al final.
- Contraseñas de 8 a 72 caracteres, sin espacios, comillas, `$` ni `#`.
- Las contraseñas se aplican **solo en el primer arranque** (ver 5.5).

### 2.3 Construir y arrancar

```bash
docker compose up -d --build      # la primera vez tarda varios minutos y necesita Internet
docker compose ps                 # "api" debe quedar (healthy) y "dashboard" Up
docker compose logs api --tail 50
```

La API verifica el SHA-256 del modelo al arrancar. Si no coincide con
`ml/models/model_card.json`, **no arranca**.

### 2.4 Firewall

```bash
sudo ufw allow OpenSSH            # primero, para no perder el acceso remoto
sudo ufw allow 8000/tcp
sudo ufw allow 5173/tcp
sudo ufw enable
sudo ufw status
```

Docker publica sus puertos sin pasar por las reglas de `ufw`, así que `ufw` no restringe el acceso a
estos contenedores. Para limitarlo use el firewall de Proxmox o del router. Si el firewall de
Proxmox está activo, permita ahí también los puertos 8000 y 5173.

### 2.5 Verificar

1. En el servidor: `curl http://localhost:8000/health`
2. **Desde otra PC de la red**, abra `http://192.168.1.50:8000/health`. Debe mostrar:
   ```json
   {"status":"ok","model_loaded":true,"model_version":"XGBoost-f13e25036c3f","sha256_verified":true}
   ```
3. Abra `http://192.168.1.50:5173` e ingrese con usuario `admin` y su contraseña. En **Estaciones**
   deben aparecer las 21.

Entre al panel **por IP**, no por nombre de equipo: la API solo admite `localhost` e IP privadas.

### 2.6 Operación diaria

```bash
docker compose logs -f api        # ver actividad (Ctrl+C para salir)
docker compose restart            # reiniciar
docker compose down               # detener (los datos quedan en data/)
docker compose up -d              # volver a iniciar
git pull && docker compose up -d --build     # actualizar
sudo tar czf ~/respaldo_phishguard_$(date +%F).tar.gz data    # respaldo (hágalo cada día)
```

Para un respaldo consistente, detenga antes con `docker compose down`.

### 2.7 Alternativa sin Docker

Requiere **Python 3.12** (incluido en Ubuntu 24.04) y **Node 22.12 o superior**.

```bash
sudo apt install -y python3-venv libgomp1
cd phishguard
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export PHISHGUARD_ADMIN_PASSWORD='una-clave-larga-1'
export PHISHGUARD_AUDITOR_PASSWORD='otra-clave-larga-2'
uvicorn api.main:app --host 0.0.0.0 --port 8000      # terminal 1, desde la raíz
```

Sin Docker la API **no lee el archivo `.env`**: use `export` antes del primer arranque o se crearán
las contraseñas por defecto. En otra terminal:

```bash
cd phishguard/dashboard
echo "VITE_API_URL=http://192.168.1.50:8000" > .env
npm ci
npm run build
npm run preview -- --host 0.0.0.0 --port 5173
```

Ambos procesos se detienen al cerrar la terminal (use `tmux` para mantenerlos). Aquí las reglas de
`ufw` de 2.4 sí son obligatorias. En Windows: `.venv\Scripts\Activate.ps1` y
`$env:PHISHGUARD_ADMIN_PASSWORD="..."`.

## 3. Paso 2: protocolo de medición de rendimiento (OE2) — prioridad Día 1

Se mide **ΔCPU = promedio en operación − promedio basal**, y lo mismo para la RAM. El monitor toma
una muestra por segundo: **30 min de fase basal** y luego **60 min de operación**, en una sola
ejecución. Cambia de fase solo y lo anuncia con un pitido.

### 3.0 Medición programada desde el panel (recomendada)

En lugar de ir PC por PC a apagar y encender la extensión, el administrador programa la medición
en el panel y todas las estaciones siguen **las mismas horas**:

- **Basal:** cada extensión (versión **1.3.0** o superior) se pausa sola 2 minutos antes del inicio;
  su ícono muestra **II** en gris. Equivale a la extensión desactivada. El navegador debe quedar
  **abierto y sin navegar** (sin pestañas en carga), como pide el protocolo de la tesis.
- **Operación:** la extensión vuelve sola al terminar la basal y el trabajador usa la PC con normalidad.
- **Agente de monitoreo:** queda instalado en segundo plano y mide solo en esas horas. Se mide también
  el servidor.

Instalación (una sola vez):

1. **Servidor** (agente del servidor como servicio):

   ```bash
   cd /opt/phishguard
   .venv/bin/pip install psutil==7.2.2 httpx==0.28.1
   sudo tee /etc/systemd/system/phishguard-medicion.service >/dev/null <<'UNIT'
   [Unit]
   Description=PhishGuard - agente de medicion programada (servidor)
   After=phishguard-api.service

   [Service]
   WorkingDirectory=/opt/phishguard
   ExecStart=/opt/phishguard/.venv/bin/python analysis/monitor_agent.py --programada --mode server --api-url http://localhost:8000
   Restart=always
   RestartSec=30

   [Install]
   WantedBy=multi-user.target
   UNIT
   sudo systemctl daemon-reload && sudo systemctl enable --now phishguard-medicion
   sudo journalctl -u phishguard-medicion -n 5 --no-pager
   ```

2. **Cada estación:** actualice la extensión a 1.3.0 (copie la carpeta nueva encima de la anterior
   y pulse **Recargar** en `chrome://extensions`; **no la quite**, perdería su vínculo). Luego ejecute
   una vez `analysis\instalar_medicion_programada.bat` con el código de esa PC. Queda en el Inicio
   de Windows; su registro está en `data\monitor\programada_<código>.log`. Para quitarlo:
   `analysis\quitar_medicion_programada.bat`.

Cada medición:

1. En el panel, **Medición → Programar**: inicio de la basal (mínimo 10 minutos después; la
   extensión consulta el servidor cada 2 minutos), 30 min de basal y la duración de la operación.
2. Antes del inicio, revise la tabla de avance: cada estación debe tener extensión 1.3.0,
   **Programación: Recibida** y **Agente: Listo**. Avise a los usuarios que durante la basal dejen
   Chrome abierto sin navegar.
3. Durante la medición la tabla cuenta las muestras por fase. **Páginas en basal** debe quedar en 0:
   si no, esa extensión no se pausó y la basal de esa PC no sirve.
4. Analice en **Recursos** filtrando por la fecha de la medición. Si hay que repetir, cancele y
   programe otra; las muestras quedan con su hora y se separan por fecha.

**Prueba con una sola PC:** en *PCs* elija **Solo algunas (prueba)** y marque las PCs. Solo esas se
pausan; las demás siguen protegidas y las muestras de sus agentes no se guardan durante la prueba.
Al terminar (o tras cancelarla), **Eliminar medición y sus muestras** borra la prueba y todas las
muestras de CPU y RAM de ese horario, para que no se mezclen con la medición real.

**Resultados:** al elegir una medición del historial, debajo de su avance aparece la tabla de
resultados (CPU y RAM promedio en basal y en operación, Δ y si cumple los umbrales) calculada en el
horario exacto de la medición. **Exportar resumen (CSV)** descarga esa tabla y **Exportar muestras
(CSV)** todas las muestras de esa medición, para el análisis estadístico.

El procedimiento manual de 3.1 a 3.4 sigue disponible.

### 3.0.1 Página Equipos: estado en vivo y pausa por PC

En el panel, **Equipos** lista cada PC con su código y muestra:

- **PC:** *Encendida* si el agente de medición programada avisó en los últimos 3 minutos o si la
  extensión consultó al servidor. Sin agente instalado no se puede saber si una PC apagada lo está.
- **Extensión:** *Activa*, *Pausada desde el panel*, *En pausa (medición)*, *Sin señal* (más de
  5 minutos sin noticias: Chrome cerrado, PC apagada, sin red o extensión desactivada en
  `chrome://extensions`) o *No instalada*.
- **Pausar / Reanudar** (solo administrador): la extensión de esa PC deja de proteger hasta que se
  reanude. La orden llega en máximo 2 minutos y queda guardado quién la dio y cuándo. Úselo solo
  cuando haga falta: mientras dure, esa PC **no está protegida contra phishing**.

La extensión 1.3.0 consulta al servidor cada 2 minutos (una petición pequeña), salvo durante la
basal de una medición, en la que no hace nada a propósito.

### Reglas para no contaminar los datos

- **Un solo navegador.** En modo `endpoint` se miden **todos** los procesos `chrome.exe` y
  `msedge.exe`, sumados. Use solo uno y cierre el otro por completo (verifique en el Administrador de
  tareas; en Edge desactive *Configuración → Sistema y rendimiento → Impulso de inicio* y las
  aplicaciones en segundo plano).
- **Mismas pestañas y misma actividad** en ambas fases (mismos sitios, mismo ritmo). Sin videos,
  actualizaciones, análisis de antivirus ni videollamadas en una fase y no en la otra.
- **No cierre el navegador, no suspenda la PC y no detenga el monitor** durante los 90 minutos.
- **Una sola corrida válida por estación.** El panel promedia todas las muestras de la estación
  dentro del rango de fechas; repetir una corrida las mezcla. Anote la fecha de cada una.
- **Los ensayos también se guardan.** Haga las pruebas antes del Día 1 y luego reinicie la base
  (5.5), o los datos de prueba entrarán en los indicadores.

### 3.1 Preparar cada estación (una vez)

En cada PC Windows se necesita Python 3.12 (al instalar marque **Add python.exe to PATH**) y una
copia del repositorio (`git clone ...` o *Code → Download ZIP* en GitHub y descomprimir). En
PowerShell, dentro de la carpeta `phishguard`:

```powershell
python -m pip install psutil==7.2.2 httpx==0.28.1
python -c "import psutil, httpx; print('OK', psutil.__version__, httpx.__version__)"
```

Debe imprimir `OK ...`. Compruebe también que `http://192.168.1.50:8000/health` abre en esa PC.

### 3.2 Instalar la extensión (y dejarla desactivada)

Instálela **antes** de medir, para que la instalación no caiga dentro de ninguna fase.

1. Abra `chrome://extensions/` (en Edge: `edge://extensions/`).
2. Active **Modo de desarrollador** (arriba a la derecha; en Edge, panel izquierdo).
3. Pulse **Cargar descomprimida** y elija la carpeta `extension/` (la que contiene `manifest.json`).
   No borre ni mueva esa carpeta después.
4. En la tarjeta de PhishGuard pulse **Detalles** y active **Permitir en modo incógnito**
   (en Edge: **Permitir en InPrivate**).
5. Se abre la página de configuración (o: **Detalles → Opciones de la extensión**).
6. **URL del microservicio:** `http://192.168.1.50:8000`
7. **Código de estación:** al escribir la URL, la lista se carga desde el panel (solo estaciones
   activas, por sede). Elija el de **esta** PC. Las que ya usa otro equipo salen como *(en uso)* y no
   se pueden elegir; la de este equipo sale como *(este equipo)*.
8. Pulse **Guardar y probar**. Debe decir *“Configuración guardada: este equipo es PC-…”*. Desde ese
   momento el código queda **vinculado** a esta PC (candado) y el servidor anota su IP real; aparece
   en **Estaciones** con *Extensión: Vinculada*. Sin conexión con el servidor no se guarda.
9. Prueba de bloqueo (opcional, solo en ensayos, porque cuenta como intento en los indicadores):
   abra `http://paypal.com.account-verify-security.xyz/login/confirm?user=1&token=abc`. Debe salir
   **Página bloqueada por seguridad**.
10. **Desactive** la extensión con su interruptor en `chrome://extensions/`.

En el panel, pestaña **Estaciones → Editar** (usuario `admin`), asigne a cada código el **Nombre del
trabajador** y el **Área**. Hágalo antes de medir y guarde la correspondencia PC ↔ código.

### 3.3 Fase basal (extensión desactivada)

1. Confirme que la extensión está **desactivada** y el navegador abierto con las pestañas de trabajo.
2. Doble clic en `analysis\iniciar_monitor.bat`. Escriba la URL del servidor
   (`http://192.168.1.50:8000`) y el código de la estación. Debe decir *“Equipo … registrado como
   PC-…”*. Si dice *“No se inició la medición”*, el código no corresponde a esta PC: revise la etiqueta.

   O desde PowerShell, en la raíz del repositorio:
   ```powershell
   python analysis/monitor_agent.py --mode endpoint --api-url http://192.168.1.50:8000 --pc-code PC-LYB-01
   ```
3. Debe aparecer `FASE BASAL` y una línea `[basal] ... CPU ... RAM ...` que se actualiza.
4. El usuario trabaja con normalidad 30 minutos.

Ensayo corto (antes del Día 1):
`analysis\iniciar_monitor.bat --basal-minutes 1 --operacion-minutes 1`

**Servidor (modo `server`).** Ejecútelo **en la misma máquina donde corre la API** (la VM de
Ubuntu, no el host Proxmox). Funciona con o sin Docker:

```bash
cd phishguard
sudo apt install -y python3-venv
python3 -m venv ~/monitor-venv
~/monitor-venv/bin/pip install psutil==7.2.2 httpx==0.28.1
~/monitor-venv/bin/python -c "import psutil, httpx; print('OK')"
~/monitor-venv/bin/python analysis/monitor_agent.py --mode server --api-url http://localhost:8000
```

La fase basal del servidor es **sin ninguna estación consultando**: todas las extensiones deben
estar desactivadas, incluidas las de estaciones ya medidas. Orden recomendado:

1. Desactive las extensiones en todas las estaciones.
2. Inicie el monitor del servidor.
3. Entre 2 y 5 minutos después, inicie los monitores de las estaciones. Así ninguna activa la
   extensión antes de que el servidor termine su fase basal.

Mantenga el panel igual en ambas fases (cerrado, o abierto todo el tiempo), porque sus consultas
también consumen recursos del servidor. Use `tmux` para que un corte de SSH no detenga la medición.

### 3.4 Fase operativa

1. A los 30 minutos suena el aviso `*** FASE DE OPERACIÓN. ACTIVE ahora la extensión ***`.
2. **Active** la extensión en `chrome://extensions/` de inmediato. No cierre el navegador.
3. Abra el icono de PhishGuard: debe mostrar **Conectado** y el código correcto.
4. El usuario **navega** con la misma actividad durante 60 minutos. Sin navegación nueva no hay
   mediciones de latencia.
5. Espere `Monitoreo finalizado.` Si dice que *quedan muestras pendientes*, recupere la red y
   envíelas **sin volver a medir**:
   ```powershell
   python analysis/monitor_agent.py --api-url http://192.168.1.50:8000 --pc-code PC-LYB-01 --reenviar-pendientes
   ```
   (en el servidor: `--mode server --reenviar-pendientes`). Ejecutar el agente sin esa opción
   iniciaría otra fase basal y contaminaría los datos.

Hay un respaldo CSV de cada corrida en `data/monitor/` de la máquina medida. Cópielo.

### 3.5 Verificar los umbrales en el panel

Secciones **Tiempos** (latencias) y **Recursos** (CPU y RAM), indicadores del OE2. Filtre por las
fechas de la medición.

| Indicador | Umbral (estrictamente menor) | Dónde verlo |
|---|---|---|
| T_inf (inferencia) | < 50 ms | Tarjeta *Inferencia*: promedio y p95 |
| T_total (extremo a extremo) | < 250 ms | Tarjeta *Extremo a extremo*: promedio y p95 |
| ΔCPU | < 5 % | Tarjeta ΔCPU (media de estaciones y servidor) |
| ΔRAM | < 150 MB | Tarjeta ΔRAM (media de estaciones y servidor) |

Revise además la tabla **Detalle por estación**: cada estación medida debe tener `n` > 0 y valores de
ΔCPU y ΔRAM (si falta una fase, no hay delta). Tome capturas de pantalla.

Notas para interpretar: el CPU es porcentaje del total de la máquina; T_total se mide desde que carga
la pantalla intermedia de la extensión, no desde el clic; las URL resueltas por la lista blanca no
tienen T_inf.

## 4. Paso 3: postest (O2), auditoría retrospectiva y estadística

### 4.1 Durante el postest

- Extensión **activa** en las 21 estaciones durante todo el periodo.
- Cada día revise en **Estaciones** el estado: *En línea* significa que envió una URL en los últimos
  5 minutos. En el icono de la extensión, un `!` significa que alguna página pasó sin análisis.
- Anote la fecha de inicio y de fin.
- Falsos positivos (página legítima bloqueada): en **Auditoría → Registro de eventos** marque **FP**
  y, tras verificar el dominio, agréguelo a la **Lista blanca**.

### 4.2 Auditoría retrospectiva

Busca falsos negativos (páginas fraudulentas que **sí** se cargaron) contra PhishTank y, si hay
clave, Google Safe Browsing. Ejecútela **a diario**: PhishTank solo publica sitios aún en línea.
Necesita Internet. Con Google Safe Browsing, las URL consultadas se envían a Google.

En el servidor (el `.env` de la raíz ya tiene la contraseña del auditor; añada
`GOOGLE_SAFE_BROWSING_API_KEY` si dispone de ella):

```bash
cd ~/phishguard
~/monitor-venv/bin/pip install httpx==0.28.1 python-dotenv==1.2.4
~/monitor-venv/bin/python analysis/retrospective_audit.py --dry-run   # simula, no guarda
~/monitor-venv/bin/python analysis/retrospective_audit.py             # guarda el resultado
```

- Por defecto revisa solo eventos con **más de 24 h** (`--min-age-hours`). Termine la auditoría al
  menos un día después de cerrar el postest.
- Si falla la descarga de PhishTank, descargue `online-valid.csv` a mano y use
  `--phishtank-file ruta/online-valid.csv`.
- `verified_ok` significa “no figura en las fuentes consultadas”, no una garantía.
- Complete a mano en el panel los casos reportados por usuarios (botones **OK / FN / FP**).

Definiciones: **IP** = falsos negativos confirmados; **TIW** = bloqueos + IP;
**TIP** = IP / TIW × 100 (0 si TIW = 0).

### 4.3 Exportar el CSV (O2)

Panel → **Auditoría → Registro de eventos** → filtre **Desde / Hasta** con el periodo del postest
(sin otros filtros) → **Exportar CSV**. Se descarga `phishguard_eventos.csv`.
**Excluya del rango** los días de ensayo y de medición con pruebas de bloqueo. No lo abra y vuelva a
guardar en Excel antes del análisis. Contiene URL visitadas: trátelo como información confidencial.

### 4.4 Preparar el pretest (O1) y correr el contraste

Copie `analysis/oe3_pretest_postest/plantilla_pretest_O1.csv` como `o1.csv` y complete una fila por
estación con los datos del pretest (las filas de la plantilla son solo ejemplo):

```csv
unidad,ip,tiw
PC-LYB-01,3,10
PC-LYB-02,1,7
```

`ip` no puede superar a `tiw`, y no se admiten celdas vacías. En una PC o servidor con
**Python 3.12**, desde la raíz del repositorio:

```bash
python -m pip install -r requirements.txt
python analysis/statistical_tests.py --pretest o1.csv --postest phishguard_eventos.csv
```

- Opciones: `--alternative greater` (hipótesis unilateral de reducción, O1 > O2) y
  `--unit branch` o `--unit assigned_user` (entonces `unidad` en `o1.csv` debe contener esos valores).
- Se necesitan **al menos 3 unidades** presentes en ambos archivos.
- Shapiro-Wilk decide entre t de Student pareada y Wilcoxon (α = 0,05).
- Si avisa que hay URL **sin auditar**, vuelva a 4.2 antes de usar los resultados.

Resultados en `analysis/oe3_pretest_postest/resultados/`:

| Archivo | Contenido para el Capítulo 5 |
|---|---|
| `resumen_capitulo5.md` | Tablas de descriptivos, normalidad y prueba de hipótesis |
| `pares_o1_o2.csv` | Datos pareados por unidad |
| `contraste.csv` | Resultados numéricos de cada contraste |

## 5. Solución de problemas frecuentes

### 5.1 La extensión o el monitor no conectan

En la PC afectada, en PowerShell:

```powershell
ping 192.168.1.50
Test-NetConnection 192.168.1.50 -Port 8000      # TcpTestSucceeded debe ser True
```

| Resultado | Causa probable y solución |
|---|---|
| `ping` y puerto fallan | IP equivocada, otra red o sede sin VPN |
| `ping` responde, puerto no | Firewall (2.4, Proxmox o router) o contenedor detenido: `docker compose ps` |
| `/health` abre pero la extensión no | URL mal escrita (debe ser `http://IP:8000`, no `https`): revise **Configuración** |
| *La estación … no está registrada* | Elija otro código o créela en el servidor |
| *La estación … ya está vinculada a otro equipo* | Ese código lo tiene otra PC (se muestra su IP). Elija otro, o en el panel **Estaciones → Liberar** (admin) si la PC anterior se formateó o cambió |
| Icono con `!` y *sin respuesta en 450 ms* | Red lenta o servidor saturado. La página se abre **sin análisis** |

La extensión es *fail-open*: sin respuesta del servidor deja pasar la página.

**Candado código ↔ equipo (extensión 1.2.0).** Evita que los datos de dos PC se mezclen:

- Cada extensión guarda un identificador aleatorio (no contiene datos de la PC ni del usuario) y cada
  evento queda registrado con él. El primer equipo que usa un código libre se lo queda.
- **Un equipo no cambia de código por su cuenta.** Una vez vinculado, la lista de la extensión queda
  bloqueada; para cambiarlo, el administrador pulsa **Liberar** en **Estaciones**.
- Si se elige un código que **ya tiene datos**, la extensión pide confirmar que esta PC es esa estación.
- El agente de monitoreo envía el **nombre de Windows** y la **IP local** de la PC. Si ese código ya es
  de otro equipo, o este equipo ya está registrado con otro código, el agente **no empieza a medir**.
- La IP del router (la puerta de enlace del servidor, detectada sola) no se guarda como IP de una PC.
  Para ignorar otras, defina `PHISHGUARD_ROUTER_IPS=ip1,ip2`.

**Actualizar una PC que ya tenía la extensión:** no la quite. Copie los archivos nuevos **encima de la
misma carpeta** que usa Chrome y pulse **Recargar (↻)** en `chrome://extensions/`. Así conserva su
código y lo vincula sola en la primera página que abra. Si la quita o la carga desde otra carpeta,
pierde su configuración y habrá que elegir el código a mano (con riesgo de error). Si otra PC ya
tenía ese código, el icono muestra `!` con el motivo: revise cuál es la PC correcta y use **Liberar**.

### 5.2 `ERR_BLOCKED_BY_CLIENT` en incógnito

1. Actualice la carpeta (`git pull` o descargue de nuevo) y pulse **Recargar** (↻) en
   `chrome://extensions/`.
2. Verifique **Detalles → Permitir en modo incógnito / InPrivate**.
3. Cierre todas las ventanas privadas y abra una nueva.
4. Si persiste, revise si otro bloqueador de anuncios o antivirus está bloqueando la navegación.

Los contadores del icono se comparten entre ventanas normales y privadas.

### 5.3 El panel dice “No se pudo conectar con la API”

- El mensaje muestra la URL que usa el panel. Si es `localhost` o una IP antigua, corrija `API_URL`
  en `.env` y **reconstruya**: `docker compose up -d --build`.
- Entre al panel por IP (`http://192.168.1.50:5173`). Con otro tipo de dirección ajuste
  `PHISHGUARD_CORS_ORIGIN_REGEX` en `.env`.
- Compruebe `docker compose logs api --tail 50`.

### 5.4 Una página legítima aparece bloqueada

Es una **limitación conocida del modelo**: URL legítimas con `https://` y rutas profundas pueden
clasificarse como phishing (ver 6.2). Verifique el sitio y agregue su dominio en **Auditoría →
Lista blanca**. Antes del Día 1, cargue ahí los sitios que el centro de trabajo usa a diario. No
agregue dominios donde cualquiera puede publicar.

### 5.5 Reiniciar la base de datos (borra todo)

Úselo tras los ensayos o para cambiar contraseñas. Borra eventos, métricas, nombres asignados, lista
blanca agregada y sesiones. **No lo haga con datos reales sin respaldo** (2.6).

```bash
cd ~/phishguard
docker compose down
sudo rm -rf data
mkdir -p data
docker compose up -d
```

Sin Docker: detenga la API, borre la carpeta `data/` y vuelva a iniciarla. Después vuelva a asignar
los trabajadores. En las estaciones, borre `data/monitor/` para no reenviar muestras de ensayo.

### 5.6 Otros

| Síntoma | Solución |
|---|---|
| `defina ... en .env` al ejecutar `docker compose` | Falta el archivo `.env` o una variable |
| La API reinicia en bucle | `docker compose logs api`. Si es SHA-256, restaure `ml/` con `git checkout -- ml` |
| *No hay procesos que medir* | Abra el navegador (endpoint) o encienda la API (server) |
| `python` no se reconoce (Windows) | Reinstale Python marcando **Add python.exe to PATH** |
| Puerto 8000 o 5173 ocupado | `sudo ss -ltnp` para identificar el proceso y detenerlo |
| La contraseña nueva del `.env` no funciona | Solo se aplica al crear la base (5.5) |

## 6. Anexo técnico

### 6.1 Modelo (OE1)

Conjunto de prueba de 10 000 URL (50/50). Se eligió XGBoost por menor T_inf ante paridad estadística
con Random Forest.

| Modelo | F1 (CV 5 folds) | F1 prueba | Precisión | Sensibilidad | T_inf medio |
|---|---|---|---|---|---|
| Random Forest | 0,9724 ± 0,0010 | 0,9723 | 0,9842 | 0,9606 | 12,42 ms |
| **XGBoost (elegido)** | 0,9735 ± 0,0014 | **0,9728** | 0,9872 | 0,9588 | **0,48 ms** |

Detalle en [`ml/reports/README.md`](ml/reports/README.md). Semilla 42; versiones y SHA-256 en
`ml/models/model_card.json`.

### 6.2 Limitación de generalización

El modelo puede dar P ≈ 0,99 de phishing a URL legítimas profundas
(p. ej. `https://es.wikipedia.org/wiki/Phishing`), porque en los datos de entrenamiento casi no había
URL legítimas con https y ruta. El diagnóstico cruzado entre fuentes da F1 ≈ 0,66. El F1 de 0,973 vale
dentro de la distribución de esos datos, no garantiza el mismo resultado con tráfico real. La lista
blanca, aplicada antes del modelo, mitiga el problema solo para los dominios incluidos.

### 6.3 Alcance de la extensión

Solo intercepta navegaciones principales GET (no envíos de formulario ni iframes). No analiza
`localhost` ni IP privadas. El usuario puede desactivarla si no se instala por directiva.

### 6.4 Desarrollo y pruebas

```bash
pip install -r requirements.txt     # Python 3.12
python -m pytest
cd dashboard && npm ci && npm run build
```

Documentación interactiva de la API: `http://IP:8000/docs`. La imagen Docker usa Python 3.12 porque
las versiones fijadas del modelo (numpy 2.5.5) no existen para 3.11.
