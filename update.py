#!/usr/bin/env python3
# Descripción: regenera automatizaciones.json con la última ejecución real de cada automatización.
# Uso:
#   En el NAS:  python3 /volume1/docker/agentes-ia/proyectos/proyectos-generales/automatizaciones/update.py
#   En contenedor: python3 /workspace/proyectos-generales/automatizaciones/update.py
#   Cron NAS cada hora: 0 * * * * emlami python3 /volume1/docker/agentes-ia/proyectos/proyectos-generales/automatizaciones/update.py >> /tmp/automatizaciones-update.log 2>&1
# Fecha: 2026-12-16 · Proyecto: proyectos-generales/automatizaciones
# Estados calculados por cadencia y por el resultado real de n8n (nada de "ok" a mano).
import json, os, re, sys, glob, urllib.request
from datetime import datetime, timezone
from pathlib import Path

def detect_base():
    # NAS o contenedor: el script vive dentro de la carpeta destino
    here = Path(__file__).resolve().parent
    # base repo: 3 niveles arriba de automatizaciones/ -> repo root?
    # automatizaciones/ está en proyectos-generales/automatizaciones/
    repo = here.parent.parent
    if (Path("/volume1/docker/agentes-ia/proyectos/nas/.env")).exists():
        repo_nas = Path("/volume1/docker/agentes-ia/proyectos")
        return repo_nas
    if (Path("/workspace/nas/.env")).exists():
        return Path("/workspace")
    return repo

BASE = detect_base()
OUT = Path(__file__).resolve().parent / "automatizaciones.json"
RUNTIME = Path(__file__).resolve().parent / "runtime"
ENV_FILE = BASE / "nas" / ".env"
CONTROL_IDS = {
    "docker-auto-update", "monitor-nas-salud", "errores-diarios-ingles",
    "modelos-opencode", "ofertas-ia", "newsletter-radar-tech",
    "newsletter-radar-ocio", "plex-ingest", "youtube-ingest",
    "vikunja-digest", "vikunja-calendar",
}
MANUAL_IDS = {"anki-push", "suite-saas-anki", "backup-opencode"}

def load_env(p):
    d = {}
    try:
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            d[k.strip()] = v
    except OSError:
        # El cron del panel corre como emlami y nas/.env es root 600.
        # Sin acceso se conserva el último estado n8n leído correctamente.
        pass
    return d

ENV = load_env(ENV_FILE)
N8N_USER = ENV.get("N8N_USER", "")
N8N_PASS = ENV.get("N8N_PASSWORD", "")
N8N_HOSTS = ["http://localhost:5678", "http://192.168.1.41:5678"]
if ENV.get("NAS_HOST"):
    N8N_HOSTS.insert(0, f"http://{ENV['NAS_HOST']}:5678")

def n8n_last():
    """Devuelve dict workflowId -> {lastRun, status, id}. Solo lectura."""
    out = {}
    if not N8N_USER or not N8N_PASS:
        return out
    for host in N8N_HOSTS:
        try:
            login = urllib.request.Request(
                host + "/rest/login",
                data=json.dumps({"emailOrLdapLoginId": N8N_USER, "password": N8N_PASS}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(login, timeout=10) as r:
                cookie = r.headers.get("Set-Cookie", "").split(";")[0]
            if not cookie:
                continue
            req = urllib.request.Request(host + "/rest/executions?limit=100", headers={"Cookie": cookie})
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.load(r)
            for e in d.get("data", {}).get("results", []):
                wid = e.get("workflowId")
                if wid not in out:
                    out[wid] = {"lastRun": e.get("startedAt"), "status": e.get("status"), "execId": e.get("id")}
            if out:
                return out
        except Exception:
            continue
    return out

N8N_OK = {"success", "running", "waiting", "new"}

def edad_horas(iso):
    """Horas transcurridas desde un ISO-8601 (acepta la 'Z' que da n8n)."""
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.astimezone()
    return (datetime.now(timezone.utc) - d.astimezone(timezone.utc)).total_seconds() / 3600

def estado_cadencia(last, max_horas):
    """OK si la última ejecución entra en la cadencia (+1 ciclo de margen)."""
    h = edad_horas(last)
    return "ok" if h is not None and h <= max_horas else "fallo"

def estado_n8n(last, status, max_horas):
    """None si no hay dato fresco de la API (p. ej. corriendo en el contenedor)."""
    if not status:
        return None
    if status not in N8N_OK:
        return "fallo"
    return estado_cadencia(last, max_horas)

def mtime_iso(p):
    try:
        ts = Path(p).stat().st_mtime
        return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")
    except FileNotFoundError:
        return None

def tail(path, n=30):
    try:
        with open(path, errors="ignore") as f:
            lines = f.readlines()
        return "".join(lines[-n:])
    except FileNotFoundError:
        return ""

def main():
    n8n = n8n_last()

    def n8n_item(wid):
        e = n8n.get(wid)
        if not e:
            return None, None, None
        # n8n da UTC con Z; lo dejamos tal cual (el HTML lo muestra en local)
        st = (e.get("status") or "desconocido").lower()
        return e["lastRun"], f"ejecución {e['execId']} · {st}", st

    # --- cron / logs (rutas en BASE) ---
    ofertas_log = BASE / "ofertas-ia-langgraph" / "logs" / "cron.log"
    modelos_log = BASE / "modelos-opencode-langgraph" / "logs" / "langgraph.log"
    diario_dir = BASE / "Inglés" / "Errores" / "diario"
    errores_log = Path("/home/emlami/errores-diarios.log")
    vikunja_log = Path("/home/emlami/vikunja-digest.log")
    vikunja_calendar_log = Path("/home/emlami/vikunja-calendar.log")
    pwd_txt = BASE / "opencode-password.txt"
    plex_log = Path("/volume1/docker/plex-ingest/ingest.log")
    kanban_json = BASE / "proyectos-generales" / "kanban" / "kanban.json"

    # ofertas-ia: última línea con fecha del log, si no mtime
    t_ofertas = tail(ofertas_log, 40)
    m = re.findall(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", t_ofertas)
    ofertas_last = None
    if m:
        try:
            ofertas_last = datetime.strptime(m[-1], "%Y-%m-%d %H:%M:%S").astimezone().isoformat(timespec="seconds")
        except ValueError:
            ofertas_last = mtime_iso(ofertas_log)
    else:
        ofertas_last = mtime_iso(ofertas_log)

    # modelos: último "OK YYYY-MM-DD"
    t_modelos = tail(modelos_log, 10)
    mm = re.findall(r"OK (\d{4}-\d{2}-\d{2})", t_modelos)
    modelos_last = None
    if mm:
        modelos_last = mm[-1] + "T07:00:00+01:00"

    # errores inglés: el .md solo se crea si hubo correcciones, así que la
    # última ejecución real se lee del log (escribe una línea cada día, haya
    # o no correcciones). El nombre del .md va aparte, como detalle.
    ingles_last, ingles_det = None, ""
    try:
        files = sorted(f for f in glob.glob(str(diario_dir / "*.md")) if re.search(r"/\d{4}-\d{2}-\d{2}\.md$", f))
        if files:
            last = files[-1]
            ingles_last = mtime_iso(last)
            ingles_det = os.path.basename(last)
    except Exception:
        pass
    t_err = tail(errores_log, 20)
    ingles_last = mtime_iso(errores_log) or ingles_last
    ult_err = t_err.strip().splitlines()[-1].strip() if t_err.strip() else ""
    if not ult_err:
        err_resumen = ""
    elif ult_err.startswith("OK:"):
        err_resumen = "con correcciones"
    elif "Sin correcciones" in ult_err:
        m_err = re.search(r"Sin correcciones el (\d{4}-\d{2}-\d{2})", ult_err)
        err_resumen = f"sin correcciones ({m_err.group(1)})" if m_err else "sin correcciones"
    else:
        err_resumen = ult_err[:80]

    # conserva valores previos cuando el dato no existe en este entorno
    # (ej: /home/emlami/*.log no existe en el contenedor, sí en el NAS)
    prev = {}
    try:
        prev = {it.get("id"): it for it in json.loads(OUT.read_text()).get("items", [])}
    except Exception:
        pass

    def keep(id_, new_val):
        if new_val:
            return new_val
        return (prev.get(id_) or {}).get("lastRun")

    # vikunja: "2026-11-19 18:58:59 enviado"
    t_vik = tail(vikunja_log, 10)
    mv = re.findall(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) enviado", t_vik)
    vik_last = None
    if mv:
        try:
            vik_last = datetime.strptime(mv[-1], "%Y-%m-%d %H:%M:%S").astimezone().isoformat(timespec="seconds")
        except ValueError:
            pass
    if not vik_last:
        vik_last = mtime_iso(vikunja_log)

    # vikunja-calendar: una línea con fecha por pasada (cada 15 min)
    t_vc = tail(vikunja_calendar_log, 20)
    mvc = re.findall(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", t_vc)
    vikcal_last = None
    if mvc:
        try:
            vikcal_last = datetime.strptime(mvc[-1], "%Y-%m-%d %H:%M:%S").astimezone().isoformat(timespec="seconds")
        except ValueError:
            pass
    if not vikcal_last:
        vikcal_last = mtime_iso(vikunja_calendar_log)
    vc_lines = [l.strip() for l in t_vc.splitlines() if l.strip()]
    vc_ult = vc_lines[-1] if vc_lines else ""
    vc_det = re.sub(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ", "", vc_ult)[:120]

    # docker / salud desde n8n (estado real de la última ejecución)
    docker_last, docker_det, docker_status = n8n_item("0E35wJjMa740Cd2A")
    salud_last, salud_det, salud_status = n8n_item("QnPcqWrGlfjM4NCd")

    # plex-ingest: estado real desde su log. El cron manda stdout a /dev/null,
    # pero el propio script escribe /volume1/docker/plex-ingest/ingest.log.
    t_plex = tail(plex_log, 200)
    mplex = re.findall(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", t_plex)
    plex_last = mtime_iso(plex_log)
    plex_edad_min = None
    if mplex:
        try:
            plex_dt = datetime.strptime(mplex[-1], "%Y-%m-%d %H:%M:%S")
            plex_last = plex_dt.astimezone().isoformat(timespec="seconds")
            plex_edad_min = (datetime.now() - plex_dt).total_seconds() / 60
        except ValueError:
            pass
    # Sólo cuentan los errores de la última pasada (no los ya resueltos que
    # siguen dentro de las últimas 200 líneas).
    ultima_pasada = t_plex.rsplit("pasada:", 1)[-1]
    plex_errs = [l for l in ultima_pasada.splitlines() if "[ERROR]" in l]
    if not plex_last:
        plex_estado = "fallo"
        plex_det = "sin log legible en /volume1/docker/plex-ingest (¿cron parado?)"
    elif plex_edad_min is not None and plex_edad_min > 150:
        plex_estado = "fallo"
        plex_det = f"sin pasadas desde hace {int(plex_edad_min)} min (cron horario + eventos) · log ingest.log"
    else:
        plex_estado = "ok"
        plex_det = "cron horario + eventos (plex-watch) · modo link · log /volume1/docker/plex-ingest/ingest.log"
    if plex_errs and plex_estado == "ok":
        plex_estado = "fallo"
        plex_det += " · último error: " + plex_errs[-1].split("[ERROR]", 1)[-1].strip()[:90]

    # youtube-ingest: YouTube → Plex. Cron diario 05:00 (y yt-dlp -U los domingos
    # 04:15). El log escribe "inicio · ..." y "fin · descargados=... errores=...".
    youtube_log = Path("/volume1/docker/youtube-ingest/ingest.log")
    t_yt = tail(youtube_log, 600)
    yt_inicios = re.findall(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \[INFO\] inicio ", t_yt)
    myt = re.findall(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", t_yt)
    youtube_last = mtime_iso(youtube_log)
    youtube_edad_h = None
    yt_ts = yt_inicios[-1] if yt_inicios else (myt[-1] if myt else None)
    if yt_ts:
        try:
            yt_dt = datetime.strptime(yt_ts, "%Y-%m-%d %H:%M:%S")
            youtube_last = yt_dt.astimezone().isoformat(timespec="seconds")
            youtube_edad_h = (datetime.now() - yt_dt).total_seconds() / 3600
        except ValueError:
            pass
    yt_fin = re.findall(r"fin · [^\n]+", t_yt)
    yt_fin_txt = yt_fin[-1].strip() if yt_fin else "sin resumen de última pasada"
    yt_pasada = t_yt.rsplit("inicio ", 1)[-1] if "inicio " in t_yt else t_yt
    yt_errs = [l for l in yt_pasada.splitlines() if "[ERROR]" in l]
    yt_m = re.search(r"errores=(\d+)", yt_fin_txt)
    yt_n_err = int(yt_m.group(1)) if yt_m else 0
    if not youtube_last:
        youtube_estado = "fallo"
        youtube_det = "sin log legible en /volume1/docker/youtube-ingest (¿cron parado?)"
    elif youtube_edad_h is not None and youtube_edad_h > 30:
        youtube_estado = "fallo"
        youtube_det = f"sin pasadas diarias desde hace {int(youtube_edad_h)} h (cron 05:00) · log ingest.log"
    else:
        youtube_estado = "ok" if (yt_n_err == 0 and "Plex con errores" not in yt_fin_txt) else "fallo"
        youtube_det = f"{yt_fin_txt} · 28 canales · retención 30 d · yt-dlp -U dom. 04:15 · log /volume1/docker/youtube-ingest/ingest.log"
    if yt_errs and youtube_estado == "ok":
        youtube_estado = "fallo"
        youtube_det += " · último error: " + yt_errs[-1].split("[ERROR]", 1)[-1].strip()[:90]

    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    kanban_last = keep("kanban-sync", mtime_iso(kanban_json))
    vik_last = keep("vikunja-digest", vik_last)
    ingles_last = keep("errores-diarios-ingles", ingles_last)
    ofertas_last = keep("ofertas-ia", ofertas_last)
    modelos_last = keep("modelos-opencode", modelos_last)
    docker_last = keep("docker-auto-update", docker_last)
    salud_last = keep("monitor-nas-salud", salud_last)
    youtube_last = keep("youtube-ingest", youtube_last)

    # newsletter-radar-tech: el sello solo se toca si el envío sale bien,
    # así que su mtime = último envío correcto.
    news_dir = BASE / "proyectos-generales" / "newsletter-radar-tech"
    news_stamp = news_dir / "logs" / ".ultima-ejecucion"
    try:
        news_nums = sorted(news_dir.glob("numero-*.html"))
        news_ult = news_nums[-1].name if news_nums else "—"
    except Exception:
        news_ult = "—"
    news_last = keep("newsletter-radar-tech", mtime_iso(news_stamp))

    # newsletter-radar-ocio: genera y envía un número cada 7 días (08:15).
    # El sello solo se toca tras un envío correcto.
    ocio_dir = BASE / "proyectos-generales" / "newsletter-radar-ocio"
    ocio_stamp = ocio_dir / "logs" / ".ultima-ejecucion"
    try:
        ocio_nums = sorted(ocio_dir.glob("numero-*.html"))
        ocio_ult = ocio_nums[-1].name if ocio_nums else "—"
    except Exception:
        ocio_ult = "—"
    ocio_last = keep("newsletter-radar-ocio", mtime_iso(ocio_stamp))

    # --- estados reales, calculados por cadencia (con un ciclo de margen) ---
    def prev_estado(id_):
        return (prev.get(id_) or {}).get("estado") or "fallo"

    docker_estado = estado_n8n(docker_last, docker_status, 15) or prev_estado("docker-auto-update")   # cada 7 h
    salud_estado = estado_n8n(salud_last, salud_status, 13) or prev_estado("monitor-nas-salud")        # cada 6 h
    ingles_estado = estado_cadencia(ingles_last, 48)          # 23:55 diario
    modelos_estado = estado_cadencia(modelos_last, 21 * 24)   # real cada 14 d
    ofertas_estado = estado_cadencia(ofertas_last, 5 * 24)    # real cada 4 d
    news_estado = estado_cadencia(news_last, 7 * 24)          # real cada 6 d
    ocio_estado = estado_cadencia(ocio_last, 8 * 24)          # real cada 7 d
    vik_estado = estado_cadencia(vik_last, 4 * 24)            # días alternos, 08:00
    vikcal_estado = estado_cadencia(vikcal_last, 1)           # cada 15 min
    if vikcal_estado == "ok" and "ERROR" in vc_ult:
        vikcal_estado = "fallo"
    kanban_estado = "ok" if kanban_last else "fallo"

    items = [
        {"id":"docker-auto-update","nombre":"Docker Auto-Update","tipo":"n8n","donde":"NAS Docker (n8n-n8n-1)","schedule":"cada 7 h","estado":docker_estado,"lastRun":docker_last,"detalle":docker_det or (prev.get("docker-auto-update") or {}).get("detalle") or "sin ejecuciones vía API"},
        {"id":"monitor-nas-salud","nombre":"Monitor NAS Salud","tipo":"n8n","donde":"NAS Docker (n8n-n8n-1)","schedule":"cada 6 h","estado":salud_estado,"lastRun":salud_last,"detalle":((salud_det + " · doc nas/docs/n8n-monitor-nas-salud.md") if salud_det else ((prev.get("monitor-nas-salud") or {}).get("detalle") or "sin ejecuciones vía API · doc nas/docs/n8n-monitor-nas-salud.md"))},
        {"id":"errores-diarios-ingles","nombre":"Errores diarios de inglés","tipo":"cron","donde":"NAS cron → contenedor smanx_opencode-1","schedule":"23:55 diario","estado":ingles_estado,"lastRun":ingles_last,"detalle":f"último .md {ingles_det or '—'}" + (f" · {err_resumen}" if err_resumen else "") + " · log /home/emlami/errores-diarios.log"},
        {"id":"modelos-opencode","nombre":"Modelos IA OpenCode","tipo":"cron","donde":"NAS cron + LangGraph","schedule":"07:00, cada 14 días","estado":modelos_estado,"lastRun":modelos_last,"detalle":"chequeo diario, real cada 14 d · log modelos-opencode-langgraph/logs/langgraph.log"},
        {"id":"ofertas-ia","nombre":"Ofertas IA","tipo":"cron","donde":"NAS cron + LangGraph","schedule":"07:00 chequeo diario → cada 4 d","estado":ofertas_estado,"lastRun":ofertas_last,"detalle":"cron 0 7 * * * + cada-4-dias.sh · log ofertas-ia-langgraph/logs/cron.log"},
        {"id":"newsletter-radar-tech","nombre":"Newsletter Radar Tech","tipo":"cron","donde":"NAS cron","schedule":"07:05 chequeo diario → cada 6 d","estado":news_estado,"lastRun":news_last,"detalle":f"envía el numero-*.html más reciente (ahora {news_ult}) · cron /etc/cron.d/newsletter-radar + cada-6-dias.sh · log newsletter-radar-tech/logs/cron.log"},
        {"id":"newsletter-radar-ocio","nombre":"Newsletter Radar Ocio","tipo":"cron","donde":"NAS cron → contenedor opencode","schedule":"08:15 chequeo diario → cada 7 d","estado":ocio_estado,"lastRun":ocio_last,"detalle":f"genera y envía el número de la semana (ahora {ocio_ult}) · cron /etc/cron.d/newsletter-ocio + cada-7-dias.sh · log newsletter-radar-ocio/logs/cron.log"},
        {"id":"plex-ingest","nombre":"Ingesta Plex","tipo":"cron","donde":"NAS cron + plex-watch.service","schedule":"cada hora + eventos","estado":plex_estado,"lastRun":keep("plex-ingest", plex_last),"detalle":plex_det},
        {"id":"youtube-ingest","nombre":"Ingesta YouTube → Plex","tipo":"cron","donde":"NAS cron → Plex (biblioteca YouTube)","schedule":"05:00 diario · yt-dlp -U dom. 04:15","estado":youtube_estado,"lastRun":youtube_last,"detalle":youtube_det},
        {"id":"anki-push","nombre":"Push de mazos Anki","tipo":"manual","donde":"NAS manual","schedule":"manual","estado":"manual","lastRun":None,"detalle":"script nas/scripts/anki-push.sh · sin cron"},
        {"id":"suite-saas-anki","nombre":"Mazos SaaS → Anki","tipo":"manual","donde":"NAS manual (Docker + anki-sync)","schedule":"manual","estado":"manual","lastRun":None,"detalle":"publicar-apkg-saas.sh + anki-push-saas.sh → anki-sync :27701 · .apkg en :8082/saas-reglas.apkg · sin cron"},
        {"id":"backup-opencode","nombre":"Backup de opencode","tipo":"manual","donde":"NAS manual","schedule":"manual","estado":"manual","lastRun":None,"detalle":"script nas/scripts/backup-opencode.sh · pendiente decidir horario"},
        {"id":"kanban-sync","nombre":"Kanban auto-sync","tipo":"sync","donde":"contenedor static-tools :8081","schedule":"al guardar","estado":kanban_estado,"lastRun":kanban_last,"detalle":"PUT kanban/kanban.json"},
        {"id":"vikunja-digest","nombre":"Pendientes Vikunja","tipo":"cron","donde":"NAS cron → contenedor opencode","schedule":"08:00 días alternos","estado":vik_estado,"lastRun":vik_last,"detalle":"log /home/emlami/vikunja-digest.log"},
        {"id":"vikunja-calendar","nombre":"Citas Vikunja → calendario","tipo":"cron","donde":"NAS cron → contenedor opencode","schedule":"cada 15 min","estado":vikcal_estado,"lastRun":keep("vikunja-calendar", vikcal_last),"detalle":(vc_det or "sin ejecuciones") + " · log /home/emlami/vikunja-calendar.log · doc nas/docs/vikunja.md"},
        {"id":"opencode-password-file","nombre":"Contraseña opencode en .txt","tipo":"manual","donde":"NAS → contenedor opencode","schedule":"al rotar (manual)","estado":"manual","lastRun":keep("opencode-password-file", mtime_iso(pwd_txt)),"detalle":"sin cron desde 2026-11-20 (era cada minuto) · fecha = última vez que cambió la clave · script nas/scripts/rotar-password-opencode.sh (--sync) · doc nas/docs/opencode-password-txt.md"},
        {"id":"tts","nombre":"Texto a voz (TTS)","tipo":"docker","donde":"NAS Docker (kokoro-tts :8890 + tts-web :8891)","schedule":"a demanda","estado":"manual","lastRun":None,"detalle":"API OpenAI-compatible + web en español · verificado 2026-11-22 · doc nas/docs/tts.md"},
        {"id":"correo-saliente","nombre":"Correo saliente genérico","tipo":"manual","donde":"contenedor / NAS · python3","schedule":"a demanda","estado":"manual","lastRun":None,"detalle":"script nas/scripts/enviar-correo.py · SMTP Gmail (GMAIL_USER + N8N_GMAIL_APP_PASSWORD) · doc nas/docs/enviar-correo.md"},
    ]

    # Control desde el dashboard: estado activado/desactivado y última
    # ejecución manual lanzada desde la API local.
    try:
        control = json.loads((RUNTIME / "control.json").read_text())
    except (OSError, ValueError):
        control = {}
    try:
        runs = json.loads((RUNTIME / "runs.json").read_text())
    except (OSError, ValueError):
        runs = {}
    for item in items:
        if item["id"] in CONTROL_IDS:
            enabled = bool((control.get(item["id"]) or {}).get("enabled", True))
            item["enabled"] = enabled
            if not enabled:
                item["estado"] = "apagado"
        if item["id"] in MANUAL_IDS:
            rec = runs.get(item["id"]) or {}
            if rec.get("finished_at"):
                item["lastRun"] = rec["finished_at"]
                item["detalle"] += f" · última ejecución desde panel: {rec.get('status', '?')}"

    data = {"generado": ahora, "items": items}
    tmp = str(OUT) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(f"OK {OUT} {len(items)} items generado={ahora}")

if __name__ == "__main__":
    sys.exit(main())
