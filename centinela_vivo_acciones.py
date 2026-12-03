#!/usr/bin/env python3
"""
BOTCDA Fase 2 - Centinela Vivo en Nube (Acciones Wall Street) v2.1
- Cero dependencias externas (100% Python stdlib -> arranque en ~3s para ahorrar minutos en repo privado)
- Cadena multi-fuente sin bloqueos: Yahoo Finance v8 (query1) -> Yahoo v8 (query2) -> NASDAQ API directa
- Ahorro inteligente para repo privado: fuera de horario bursatil (noches/fines de semana ET)
  actualiza el tablero vivo y pausa sin quemar minutos de GitHub Actions
- Envia 1 mensaje nuevo silencioso por cada bloque (~50 min) y lo actualiza cada 1 minuto (sin sonido)
- Alertas push inmediatas en Stop Loss, Proximidad SL (<= 2%), T1 (Breakeven +15%), Trailing Stop y Targets Infinitos
- Se detiene al instante cuando BOTCDA cambia el switch a SEGUIMIENTO LOCAL (activo: false)
"""

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

HANDOFF_FILE = "botcda_cloud_handoff.json"
WORKFLOW_FILE = "centinela_vivo.yml"
MAX_BLOCK_SECONDS = 50 * 60
REMOTE_CHECK_INTERVAL = 15
PEAK_SYNC_INTERVAL = 10 * 60
PRICE_OUTAGE_ALERT_SEC = 180

DIRECTORIO_BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TELEGRAM_BOT_TOKEN = ""
DEFAULT_TELEGRAM_CHAT_ID = ""


def ahora_peru_str():
    tz_peru = timezone(timedelta(hours=-5))
    return datetime.now(tz_peru).strftime("%d/%m/%Y %H:%M:%S")


def ahora_utc_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def wall_street_is_open():
    """Retorna True en horario extendido Wall Street (Lun-Vie 04:00 a 20:00 hora Nueva York)."""
    if ZoneInfo is not None:
        now_ny = datetime.now(ZoneInfo("America/New_York"))
    else:
        now_ny = datetime.now(timezone(timedelta(hours=-5)))
    if now_ny.weekday() >= 5:
        return False
    return 4 <= now_ny.hour < 20


def fmt_precio(p):
    if p is None or p <= 0:
        return "$0.00"
    if p < 1.0:
        return f"${p:.4f}"
    return f"${p:,.2f}"


def get_telegram_creds():
    tok = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    cid = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if tok and cid:
        return tok, cid

    for ruta in (
        os.path.join(DIRECTORIO_BASE, "telegram_credenciales.txt"),
        "telegram_credenciales.txt",
        os.path.join("Negocios Acciones", "telegram_credenciales.txt"),
    ):
        if os.path.exists(ruta):
            try:
                with open(ruta, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not tok and line.startswith("TELEGRAM_BOT_TOKEN="):
                            tok = line.split("=", 1)[1].strip()
                        elif not cid and line.startswith("TELEGRAM_CHAT_ID="):
                            cid = line.split("=", 1)[1].strip()
                if tok and cid:
                    return tok, cid
            except Exception:
                pass

    return tok or DEFAULT_TELEGRAM_BOT_TOKEN, cid or DEFAULT_TELEGRAM_CHAT_ID


def tg_call(method, payload):
    tok, _ = get_telegram_creds()
    if not tok:
        return None
    url = f"https://api.telegram.org/bot{tok}/{method}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except Exception:
            body = {"ok": False, "description": str(e)}
        if "parse_mode" in payload and "parse" in str(body.get("description", "")).lower():
            p2 = dict(payload)
            p2.pop("parse_mode", None)
            try:
                req2 = urllib.request.Request(url, data=json.dumps(p2).encode("utf-8"), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req2, timeout=10) as r2:
                    return json.loads(r2.read().decode("utf-8"))
            except Exception:
                return body
        return body
    except Exception as e:
        print(f"[TG WARN] {method}: {e}")
        return None


def tg_send(text, silent=False):
    _, cid = get_telegram_creds()
    res = tg_call("sendMessage", {
        "chat_id": cid,
        "text": text.strip(),
        "parse_mode": "Markdown",
        "disable_notification": bool(silent),
        "disable_web_page_preview": True
    })
    if res and res.get("ok"):
        return res.get("result", {}).get("message_id")
    return None


def tg_edit_or_send(message_id, text, silent=True):
    _, cid = get_telegram_creds()
    if message_id:
        res = tg_call("editMessageText", {
            "chat_id": cid,
            "message_id": int(message_id),
            "text": text.strip(),
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        })
        if res and res.get("ok"):
            return int(message_id)
        desc = str((res or {}).get("description", "")).lower()
        if "message is not modified" in desc:
            return int(message_id)
    return tg_send(text, silent=silent)


def gh_token():
    return (os.environ.get("GH_PAT_RELAY") or os.environ.get("GITHUB_TOKEN") or "").strip()


def gh_request(method, path, body_dict=None):
    tok = gh_token()
    repo = (os.environ.get("GITHUB_REPOSITORY") or "").strip()
    if not tok or not repo:
        return 0, None
    url = f"https://api.github.com/repos/{repo}/{path.lstrip('/')}"
    headers = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "BOTCDA-Centinela-Acciones/2.1",
        "X-GitHub-Api-Version": "2022-11-28"
    }
    data = None
    if body_dict is not None:
        data = json.dumps(body_dict).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8")
            return e.code, (json.loads(raw) if raw else {})
        except Exception:
            return e.code, None
    except Exception as e:
        print(f"[GH WARN] {method} {path}: {e}")
        return 0, None


def fetch_remote_handoff():
    code, data = gh_request("GET", f"contents/{HANDOFF_FILE}")
    if code == 200 and isinstance(data, dict) and data.get("content"):
        raw = base64.b64decode(data["content"].replace("\n", "")).decode("utf-8")
        return json.loads(raw), data.get("sha")
    return None, None


def save_remote_handoff(handoff, sha, message):
    b64 = base64.b64encode(json.dumps(handoff, indent=2, ensure_ascii=False).encode("utf-8")).decode("ascii")
    branch = (os.environ.get("GITHUB_REF_NAME") or "main").strip()
    payload = {"message": message, "content": b64, "branch": branch}
    if sha:
        payload["sha"] = sha
    code, resp = gh_request("PUT", f"contents/{HANDOFF_FILE}", payload)
    if code in (200, 201):
        return True, (resp or {}).get("content", {}).get("sha") or sha
    if code == 409:
        remote, fresh_sha = fetch_remote_handoff()
        if remote and not remote.get("activo", True):
            return False, fresh_sha
        if fresh_sha:
            payload["sha"] = fresh_sha
            code2, resp2 = gh_request("PUT", f"contents/{HANDOFF_FILE}", payload)
            if code2 in (200, 201):
                return True, (resp2 or {}).get("content", {}).get("sha") or fresh_sha
    return False, sha


def dispatch_next_relay():
    code, _ = gh_request("POST", "dispatches", {"event_type": "centinela-auto-relevo"})
    if code in (200, 201, 204):
        return True
    branch = (os.environ.get("GITHUB_REF_NAME") or "main").strip()
    code2, _ = gh_request("POST", f"actions/workflows/{WORKFLOW_FILE}/dispatches", {"ref": branch})
    return code2 in (200, 201, 204)


def fetch_stock_price(ticker):
    """Retorna (precio, fuente) consultando Yahoo query1 -> Yahoo query2 -> NASDAQ API."""
    tk = urllib.parse.quote(str(ticker).upper().strip())
    # 1. Yahoo Finance v8 query1
    for label, host in (("Yahoo Q1", "query1.finance.yahoo.com"), ("Yahoo Q2", "query2.finance.yahoo.com")):
        url = f"https://{host}/v8/finance/chart/{tk}?interval=1m&range=1d"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        try:
            with urllib.request.urlopen(req, timeout=7) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                meta = data["chart"]["result"][0]["meta"]
                pr = meta.get("regularMarketPrice") or meta.get("chartPreviousClose")
                if pr and float(pr) > 0:
                    return float(pr), label
        except Exception:
            pass

    # 2. Respaldo NASDAQ API directa
    for asset_class in ("stocks", "etf"):
        url3 = f"https://api.nasdaq.com/api/quote/{tk}/info?assetclass={asset_class}"
        req3 = urllib.request.Request(url3, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req3, timeout=7) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                p_str = (((data or {}).get("data") or {}).get("primaryData") or {}).get("lastSalePrice") or ""
                p_clean = p_str.replace("$", "").replace(",", "").strip()
                if p_clean and float(p_clean) > 0:
                    return float(p_clean), "NASDAQ"
        except Exception:
            pass
    return None, None


def next_target_label(entry, live, be):
    if entry <= 0:
        return "T1 (BE +15%)"
    t1 = be if be > 0 else (entry * 1.15)
    ladder = [
        ("T1 (BE +15%)", t1),
        ("T2 (+35%)", entry * 1.35),
        ("T3 (+50%)", entry * 1.50),
        ("T4 (+75%)", entry * 1.75),
        ("T5 (+100%)", entry * 2.00),
    ]
    for name, price in ladder:
        if live < price:
            return f"{name}: {fmt_precio(price)}"
    next_pct = ((int(((live / entry - 1.0) * 100.0) // 50) + 1) * 50)
    next_num = 5 + max(1, (next_pct - 100) // 50)
    return f"T{next_num} (+{next_pct}%): {fmt_precio(entry * (1.0 + next_pct / 100.0))}"


def build_live_board_text(positions, interval_sec, heartbeat_sec, source_name=None, market_note=None):
    fuente_str = f"{source_name} ✓" if source_name else "Conectando..."
    lines = [
        "🛡️ *BOTCDA CENTINELA VIVO — WALL STREET ACCIONES*",
        f"⏱️ *Pulso:* {ahora_peru_str()} (GMT-5) | Escaneo: {interval_sec}s",
        f"📡 *Fuente en vivo:* {fuente_str}",
        "━━━━━━━━━━━━━━━━━━━━━"
    ]
    for p in positions:
        sym = p.get("symbol", "?")
        mkt = p.get("market", "Wall Street")
        entry = float(p.get("entry_price", 0) or 0)
        sl = float(p.get("stop_loss_price", 0) or 0)
        live = float(p.get("current_price", entry) or entry)
        be = float(p.get("breakeven_price", 0) or 0)
        high = float(p.get("highest_price_seen", live) or live)
        pnl_pct = ((live - entry) / entry * 100.0) if entry > 0 else 0.0
        dist_sl = ((live - sl) / live * 100.0) if live > 0 and sl > 0 else 0.0
        icon = "🚨" if p.get("stop_loss_triggered") else ("🟢" if pnl_pct >= 0 else "🟡")
        trail_tag = " | Trailing ✓" if p.get("trailing_stop_active") else ""
        nxt = next_target_label(entry, live, be)
        lines.append(f"{icon} *{sym}* ({mkt})")
        lines.append(f"• Precio: *{fmt_precio(live)}* ({pnl_pct:+.2f}%) | Máx: {fmt_precio(high)}")
        lines.append(f"• SL: *{fmt_precio(sl)}* (Dist: {dist_sl:+.2f}%){trail_tag}")
        lines.append(f"• Próx. Objetivo: {nxt}")
    lines.append("━━━━━━━━━━━━━━━━━━━━━")
    if market_note:
        lines.append(market_note)
    else:
        lines.append("🔇 _Reporte silencioso (1 mensaje nuevo por bloque ~50m, actualizado cada 1m). Alertas SL/Targets llegan al instante._")
    return "\n".join(lines)


def evaluate_positions(positions):
    milestone = False
    fixed_targets = [(2, 35.0), (3, 50.0), (4, 75.0), (5, 100.0)]

    for p in positions:
        if p.get("stop_loss_triggered"):
            continue
        sym = p.get("symbol", "")
        mkt = p.get("market", "Wall Street")
        entry = float(p.get("entry_price", 0) or 0)
        sl = float(p.get("stop_loss_price", 0) or 0)
        live = float(p.get("current_price", 0) or 0)
        be = float(p.get("breakeven_price", 0) or (entry * 1.15))
        high = float(p.get("highest_price_seen", entry) or entry)
        targets_done = list(p.get("targets_notified") or [])

        if entry <= 0 or live <= 0:
            continue
        if live > high:
            p["highest_price_seen"] = live
            high = live

        pnl_pct = ((live - entry) / entry) * 100.0
        dist_sl_pct = ((live - sl) / live) * 100.0 if sl > 0 else 99.0

        if sl > 0 and live <= sl:
            p["stop_loss_triggered"] = True
            p["status"] = "🚨 STOP LOSS ALCANZADO"
            tg_send(
                f"🚨 *BOTCDA ALERTA CRÍTICA WALL STREET — STOP LOSS ALCANZADO*\n"
                f"📅 {ahora_peru_str()} (GMT-5)\n"
                f"• *Acción:* {sym} ({mkt})\n"
                f"• *Precio Actual:* {fmt_precio(live)} ({pnl_pct:+.2f}%)\n"
                f"• *Stop Loss:* {fmt_precio(sl)}\n"
                f"• Verifica ejecución inmediata de protección en {mkt}."
            )
            milestone = True
            continue

        if sl > 0 and dist_sl_pct <= 2.0 and not p.get("proximity_warn_notified"):
            p["proximity_warn_notified"] = True
            p["status"] = "⚠️ CERCA DEL STOP LOSS"
            tg_send(
                f"⚠️ *ADVERTENCIA WALL STREET — CERCA DEL STOP LOSS*\n"
                f"📅 {ahora_peru_str()} (GMT-5)\n"
                f"• *Acción:* {sym} ({mkt})\n"
                f"• *Precio:* {fmt_precio(live)} (a solo *{dist_sl_pct:.2f}%* del SL {fmt_precio(sl)})\n"
                f"• *PnL:* {pnl_pct:+.2f}%"
            )
            milestone = True

        if be > 0 and live >= be and not p.get("breakeven_notified"):
            p["breakeven_notified"] = True
            p["trailing_stop_active"] = True
            p["stop_loss_price"] = entry
            p["status"] = "✓ T1 (BREAKEVEN) + TRAILING ACTIVO"
            tg_send(
                f"✅ *BOTCDA WALL STREET — TARGET 1 (BREAKEVEN +15%) ALCANZADO*\n"
                f"📅 {ahora_peru_str()} (GMT-5)\n"
                f"• *Acción:* {sym} ({mkt})\n"
                f"• *Precio:* {fmt_precio(live)} ({pnl_pct:+.2f}%)\n"
                f"• *Acción en {mkt}:* Sube tu Stop Loss a *{fmt_precio(entry)}* (precio de entrada) para blindar 100% el capital."
            )
            milestone = True
        elif p.get("trailing_stop_active"):
            new_trail = round(high * 0.94, 2)
            if new_trail > float(p.get("stop_loss_price", 0)) * 1.02:
                p["stop_loss_price"] = new_trail
                tg_send(
                    f"📈 *TRAILING STOP SUBIDO — WALL STREET*\n"
                    f"📅 {ahora_peru_str()} (GMT-5)\n"
                    f"• *Acción:* {sym} ({mkt})\n"
                    f"• *Precio:* {fmt_precio(live)} ({pnl_pct:+.2f}%) | *Máximo:* {fmt_precio(high)}\n"
                    f"• *Nuevo SL blindado sugerido en {mkt}:* *{fmt_precio(new_trail)}*"
                )
                milestone = True

        for t_num, t_pct in fixed_targets:
            t_key = f"T{t_num}_{int(t_pct)}"
            if pnl_pct >= t_pct and t_key not in targets_done:
                targets_done.append(t_key)
                p["targets_notified"] = targets_done
                sl_sug = max(float(p.get("stop_loss_price", 0)), round(live * 0.94, 2))
                tg_send(
                    f"🎯 *TARGET {t_num} WALL STREET ALCANZADO (+{t_pct:.0f}%)* 🚀\n"
                    f"📅 {ahora_peru_str()} (GMT-5)\n"
                    f"• *Acción:* {sym} ({mkt})\n"
                    f"• *Entrada:* {fmt_precio(entry)} | *Actual:* *{fmt_precio(live)}* ({pnl_pct:+.2f}%)\n"
                    f"• *SL blindado sugerido:* *{fmt_precio(sl_sug)}*"
                )
                milestone = True

        if pnl_pct >= 150.0:
            n_extra = int((pnl_pct - 100.0) // 50.0)
            for idx in range(1, n_extra + 1):
                t_num = 5 + idx
                t_pct = 100.0 + (idx * 50.0)
                t_key = f"T{t_num}_{int(t_pct)}"
                if t_key not in targets_done:
                    targets_done.append(t_key)
                    p["targets_notified"] = targets_done
                    mult = 1.0 + (t_pct / 100.0)
                    tg_send(
                        f"👑 *MEGATENDENCIA INFINITA WALL STREET — TARGET {t_num} (+{t_pct:.0f}% / {mult:.1f}X)* 💎\n"
                        f"📅 {ahora_peru_str()} (GMT-5)\n"
                        f"• *Acción:* {sym} ({mkt})\n"
                        f"• *Entrada:* {fmt_precio(entry)} | *Actual:* *{fmt_precio(live)}* ({pnl_pct:+.2f}%)\n"
                        f"• *SL Trailing actual:* *{fmt_precio(p['stop_loss_price'])}*"
                    )
                    milestone = True

    return milestone


def main():
    handoff, sha = fetch_remote_handoff()
    if not handoff:
        if os.path.exists(HANDOFF_FILE):
            with open(HANDOFF_FILE, "r", encoding="utf-8") as f:
                handoff = json.load(f)
        else:
            print("[CENTINELA ACCIONES] No existe botcda_cloud_handoff.json. Saliendo.")
            return

    if not handoff.get("activo", False):
        print("[CENTINELA ACCIONES] activo=false. Saliendo.")
        return

    positions = handoff.get("posiciones") or []
    active_pos = [p for p in positions if not p.get("stop_loss_triggered")]
    if not active_pos:
        handoff["activo"] = False
        handoff["desactivado_utc"] = ahora_utc_iso()
        save_remote_handoff(handoff, sha, "centinela acciones: sin posiciones activas [skip ci]")
        return

    interval_sec = max(5, int(handoff.get("intervalo_segundos", 10) or 10))
    heartbeat_sec = max(30, int(handoff.get("pulso_vida_segundos", 60) or 60))
    last_source = None
    last_price_ok_ts = 0.0
    outage_alerted = False

    for p in positions:
        pr, src = fetch_stock_price(p.get("symbol", ""))
        if pr and pr > 0:
            p["current_price"] = pr
            if pr > float(p.get("highest_price_seen", 0) or 0):
                p["highest_price_seen"] = pr
            last_source = src
            last_price_ok_ts = time.time()

    # Ahorro de minutos en repo privado si Wall Street esta cerrado (noches / fines de semana)
    if not wall_street_is_open():
        note = "🌙 _Wall Street cerrado ahora (fuera de 04:00–20:00 ET). El Centinela entra en reposo para proteger tus minutos privados._"
        board = build_live_board_text(positions, interval_sec, heartbeat_sec, source_name=last_source, market_note=note)
        live_msg_id = tg_send(board, silent=True)
        if live_msg_id:
            handoff["live_message_id"] = live_msg_id
        handoff["posiciones"] = positions
        handoff["fuente_precio"] = last_source or "SIN_DATOS"
        handoff["ultimo_latido_utc"] = ahora_utc_iso()
        save_remote_handoff(handoff, sha, "centinela acciones: reposo mercado cerrado [skip ci]")
        print("[CENTINELA ACCIONES] Mercado cerrado; saliendo limpiamente para ahorrar minutos privados.")
        return

    initial_milestone = evaluate_positions(positions)
    board_txt = build_live_board_text(positions, interval_sec, heartbeat_sec, source_name=last_source)
    live_msg_id = tg_send(board_txt, silent=True)
    if live_msg_id:
        handoff["live_message_id"] = live_msg_id
    handoff["posiciones"] = positions
    handoff["fuente_precio"] = last_source or "SIN_DATOS"
    handoff["ultimo_latido_utc"] = ahora_utc_iso()
    _, sha = save_remote_handoff(handoff, sha, "centinela acciones: iniciar bloque tablero vivo [skip ci]")

    if initial_milestone:
        still_open_init = [p for p in positions if not p.get("stop_loss_triggered")]
        if not still_open_init:
            handoff["activo"] = False
            handoff["desactivado_utc"] = ahora_utc_iso()
            save_remote_handoff(handoff, sha, "centinela acciones: posiciones cerradas al iniciar [skip ci]")
            tg_send("ℹ️ *BOTCDA CENTINELA ACCIONES FINALIZADO*\nTodas las posiciones en vigilancia fueron atendidas. El Centinela se apaga automáticamente.")
            return

    start_ts = time.time()
    last_heartbeat_ts = start_ts
    last_remote_check_ts = start_ts
    last_peak_sync_ts = start_ts
    last_saved_peaks = {p.get("symbol", ""): float(p.get("highest_price_seen", 0) or 0) for p in positions}

    while (time.time() - start_ts) < MAX_BLOCK_SECONDS:
        loop_t0 = time.time()

        if (loop_t0 - last_remote_check_ts) >= REMOTE_CHECK_INTERVAL:
            last_remote_check_ts = loop_t0
            remote, r_sha = fetch_remote_handoff()
            if remote is not None:
                sha = r_sha or sha
                if not remote.get("activo", False):
                    print("[CENTINELA ACCIONES] BOTCDA retomo seguimiento local. Deteniendo.")
                    return

        if not wall_street_is_open():
            note = "🌙 _Wall Street cerró sesión. Centinela en reposo para ahorrar minutos privados._"
            tg_edit_or_send(live_msg_id, build_live_board_text(positions, interval_sec, heartbeat_sec, source_name=last_source, market_note=note), silent=True)
            handoff["posiciones"] = positions
            handoff["ultimo_latido_utc"] = ahora_utc_iso()
            save_remote_handoff(handoff, sha, "centinela acciones: cierre de mercado [skip ci]")
            return

        any_ok = False
        for p in positions:
            pr, src = fetch_stock_price(p.get("symbol", ""))
            if pr and pr > 0:
                p["current_price"] = pr
                last_source = src
                last_price_ok_ts = time.time()
                any_ok = True

        if any_ok and outage_alerted:
            outage_alerted = False
            tg_send(f"✅ *BOTCDA ACCIONES RECONECTADO*\nCotizaciones restablecidas vía *{last_source}*.", silent=True)
        elif not any_ok:
            outage_elapsed = time.time() - (last_price_ok_ts if last_price_ok_ts > 0 else start_ts)
            if outage_elapsed >= PRICE_OUTAGE_ALERT_SEC and not outage_alerted:
                outage_alerted = True
                tg_send(f"⚠️ *AVISO CENTINELA ACCIONES — SIN COTIZACIONES*\nNingún proveedor bursátil respondió en los últimos {int(outage_elapsed)}s.")

        milestone = evaluate_positions(positions)
        if milestone:
            live_msg_id = tg_edit_or_send(live_msg_id, build_live_board_text(positions, interval_sec, heartbeat_sec, source_name=last_source), silent=True)
            handoff["live_message_id"] = live_msg_id
            handoff["posiciones"] = positions
            handoff["fuente_precio"] = last_source or "SIN_DATOS"
            handoff["ultimo_latido_utc"] = ahora_utc_iso()
            _, sha = save_remote_handoff(handoff, sha, "centinela acciones: hito alcanzado [skip ci]")
            last_heartbeat_ts = time.time()
            last_peak_sync_ts = last_heartbeat_ts
            last_saved_peaks = {p.get("symbol", ""): float(p.get("highest_price_seen", 0) or 0) for p in positions}

            still_open = [p for p in positions if not p.get("stop_loss_triggered")]
            if not still_open:
                handoff["activo"] = False
                handoff["desactivado_utc"] = ahora_utc_iso()
                save_remote_handoff(handoff, sha, "centinela acciones: posiciones cerradas [skip ci]")
                tg_send("ℹ️ *BOTCDA CENTINELA ACCIONES FINALIZADO*\nTodas las posiciones en vigilancia fueron atendidas.")
                return

        if (time.time() - last_peak_sync_ts) >= PEAK_SYNC_INTERVAL:
            if any(float(p.get("highest_price_seen", 0) or 0) > last_saved_peaks.get(p.get("symbol", ""), 0.0) * 1.003 for p in positions):
                handoff["posiciones"] = positions
                handoff["ultimo_latido_utc"] = ahora_utc_iso()
                ok_p, sha = save_remote_handoff(handoff, sha, "centinela acciones: sincronizar maximo [skip ci]")
                if ok_p:
                    last_saved_peaks = {p.get("symbol", ""): float(p.get("highest_price_seen", 0) or 0) for p in positions}
            last_peak_sync_ts = time.time()

        if (time.time() - last_heartbeat_ts) >= heartbeat_sec:
            live_msg_id = tg_edit_or_send(live_msg_id, build_live_board_text(positions, interval_sec, heartbeat_sec, source_name=last_source), silent=True)
            handoff["live_message_id"] = live_msg_id
            last_heartbeat_ts = time.time()

        elapsed = time.time() - loop_t0
        time.sleep(max(1.0, interval_sec - elapsed))

    remote, r_sha = fetch_remote_handoff()
    if remote is not None and not remote.get("activo", False):
        return
    sha = r_sha or sha
    handoff["posiciones"] = positions
    handoff["live_message_id"] = live_msg_id
    handoff["fuente_precio"] = last_source or "SIN_DATOS"
    handoff["ultimo_latido_utc"] = ahora_utc_iso()
    save_remote_handoff(handoff, sha, "centinela acciones: guardar estado antes de relevo [skip ci]")

    if dispatch_next_relay():
        print("[CENTINELA ACCIONES] Auto-relevo disparado con exito.")
    else:
        tg_send("⚠️ *AVISO CENTINELA ACCIONES*\nAgrega el secret `BOTCDA_GITHUB_TOKEN` en tu repo privado para permitir auto-relevos continuos cada 50 min.")


if __name__ == "__main__":
    main()
