# Automatizaciones — dashboard de control

> Fecha: 2026-11-29 · Fuente de verdad: `INVENTARIO.md` §2 (14 automatizaciones visibles; los 2 workflows n8n apagados se ocultan por decisión 2026-11-20). `gdrive-refresh` eliminada el 2026-11-29.
> Diseño aplicado: 2026-11-29, sistema `diseño/` `0.3.0`-piloto (revisión *Practical UI*).

Dashboard estilo kanban que muestra **qué automatizaciones hay y cuándo corrieron por última vez**, con **actualización cada hora** y **estado calculado por cadencia** (no hay ningún `ok` escrito a mano).

## Archivos

| Archivo | Qué es |
|---|---|
| `automatizaciones.html` | La app (tabla, filtro, auto-refresh cada hora) |
| `automatizaciones.json` | El estado: 14 items + `generado` |
| `update.py` | Regenera el JSON (n8n API + logs NAS) |
| `README.md` | Este doc |

## Diseño

El dashboard aplica el sistema de `diseño/` `0.3.0`-piloto: paleta cerrada, Montserrat +
Noto Serif, sin sombras, full-bleed, escala de 8 pt y breakpoints 896/600. Los
valores objetivo vienen de `diseño/proyectos/traini/DESIGN.md` §3 (revisión
*Practical UI*); `tokens/` sigue en `0.2.0` hasta migrar TRAINI.

- Ficha: `../../diseño/proyectos/automatizaciones.md`
- Brief: `../../diseño/briefs/2026-11-29-dashboard-automatizaciones.md`
- Estados: `../../diseño/decisiones/0006-estados-dashboard-paleta.md`
- Tokens: `../../diseño/tokens/tokens.css`

Los tokens están inline en el HTML porque `static-tools` solo sirve
`proyectos-generales/`. Cambiar el look no requiere tocar `update.py` ni el JSON.

## Cómo funciona

- Al abrir, `automatizaciones.html` hace `GET automatizaciones.json` y pinta la tabla.
- La propia página **se refresca sola cada hora** (`setInterval` 3600 s + cuenta atrás) sin recargar.
- El JSON lo regenera `update.py` **cada hora en el NAS** vía `/etc/cron.d/automatizaciones-dashboard`:
  - n8n: últimas ejecuciones de `Docker Auto-Update`, `Monitor NAS Salud`. El estado sale del **resultado real** de la última ejecución (`error`/`crashed` → FALLO) y de su cadencia (7 h y 6 h).
  - cron: `errores-diarios-ingles`, `modelos-opencode`, `ofertas-ia`, `newsletter-radar-tech`, `vikunja-digest`, `plex-ingest`, `kanban-sync`. El estado se calcula con `edad_horas()` contra la cadencia + un ciclo de margen: si la última ejecución se sale de ese margen, sale **FALLO** aunque el log exista.
  - manuales (`anki-push`, `backup-opencode`, `opencode-password-file`) y servicios a demanda (`tts`, `correo-saliente`) quedan en `manual`: se lanzan a mano.
- En el contenedor (`/workspace`) el script conserva los valores previos del NAS para los logs que solo existen allí (`/home/emlami/*.log`).

## URL

- NAS: `http://192.168.1.41:8081/automatizaciones/automatizaciones.html`
- Fuera (Tailscale): `http://100.127.141.110:8081/automatizaciones/automatizaciones.html`

No hace falta tocar nginx: `static-tools` ya sirve todo `proyectos-generales/` y el JSON es solo lectura (sin PUT).

## Cron horario (NAS)

Se instala una vez desde el contenedor (ver bloque en el mensaje de entrega). Después:

```bash
cat /etc/cron.d/automatizaciones-dashboard
python3 /volume1/docker/opencode2/proyectos-generales/automatizaciones/update.py
cat /volume1/docker/opencode2/proyectos-generales/automatizaciones/automatizaciones.json | head -20
```
