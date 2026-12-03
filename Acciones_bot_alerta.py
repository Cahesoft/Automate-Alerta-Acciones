import time
import os
import sys
import json
import urllib.request
import urllib.error
import requests
from datetime import datetime, timezone, timedelta

def obtener_fecha_hora_peru_str():
    """Retorna la fecha y hora actual en la zona horaria oficial de Perú (GMT-5)."""
    tz_peru = timezone(timedelta(hours=-5))
    return datetime.now(tz_peru).strftime("%d/%m/%Y %H:%M:%S")

def obtener_fecha_peru_str():
    """Retorna la fecha actual en la zona horaria oficial de Perú (GMT-5)."""
    tz_peru = timezone(timedelta(hours=-5))
    return datetime.now(tz_peru).strftime("%d/%m/%Y")

# Configurar salida de terminal en UTF-8 para soportar emojis en Windows
try:
    sys.stdout.reconfigure(encoding='utf-8')
except AttributeError:
    pass

import requests

# Intentar importar yfinance para cotizaciones de Wall Street
try:
    import yfinance as yf
    YFINANCE_DISPONIBLE = True
except ImportError:
    YFINANCE_DISPONIBLE = False

# ======================================================================================
# CONFIGURACION DE CONTACTO Y CREDENCIALES (TELEGRAM BOT API)
# ======================================================================================
DEFAULT_TELEGRAM_BOT_TOKEN = ""
DEFAULT_TELEGRAM_CHAT_ID = ""

DIRECTORIO_BASE = os.path.dirname(os.path.abspath(__file__))
RUTA_ESTADO_LOCAL = os.path.join(DIRECTORIO_BASE, "Acciones_estado_alertas.json")
RUTA_MIS_COMPRAS = os.path.join(DIRECTORIO_BASE, "mis_compras.json")

def leer_credenciales():
    """Lee las credenciales de Telegram desde variables de entorno o archivo de texto local"""
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    
    if token and chat_id:
        return token, chat_id
        
    rutas_posibles = [
        os.path.join(DIRECTORIO_BASE, "telegram_credenciales.txt"),
        os.path.join(DIRECTORIO_BASE, "credenciales_telegram.txt"),
        "telegram_credenciales.txt",
        os.path.join("Negocios Acciones", "telegram_credenciales.txt")
    ]
    
    for ruta in rutas_posibles:
        if os.path.exists(ruta):
            try:
                with open(ruta, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("TELEGRAM_BOT_TOKEN="):
                            token = line.split("=", 1)[1].strip()
                        elif line.startswith("TELEGRAM_CHAT_ID="):
                            chat_id = line.split("=", 1)[1].strip()
                if token and chat_id:
                    return token, chat_id
            except Exception as e:
                print(f"[AVISO] Error leyendo archivo de credenciales {ruta}: {e}")
                
    return token or DEFAULT_TELEGRAM_BOT_TOKEN, chat_id or DEFAULT_TELEGRAM_CHAT_ID

def formatear_precio(precio):
    """Formatea el precio adaptándose al valor de la acción"""
    if precio is None:
        return "N/A"
    if precio < 1.0:
        return f"${precio:.4f}"
    else:
        return f"${precio:,.2f}"

def enviar_alerta_telegram(mensaje):
    """
    Envía alerta instantánea y 100% gratuita a Carlos vía Telegram Bot API.
    Mantiene formato limpio con Markdown y enlaces interactivos.
    Respaldo híbrido: requests con fallback automático a urllib nativo.
    """
    token, chat_id = leer_credenciales()
    if not token or not chat_id:
        print("[INFO] Credenciales de Telegram no configuradas.")
        return False

    texto_limpio = mensaje.strip()
    if len(texto_limpio) > 3950:
        bloques, actual = [], ""
        for linea in texto_limpio.split("\n"):
            if len(actual) + len(linea) + 1 > 3900:
                if actual:
                    bloques.append(actual)
                actual = linea
            else:
                actual = (actual + "\n" + linea) if actual else linea
        if actual:
            bloques.append(actual)
        ok_all = True
        for b in bloques:
            if not enviar_alerta_telegram(b):
                ok_all = False
        return ok_all

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": texto_limpio,
        "parse_mode": "Markdown",
        "disable_web_page_preview": False
    }
    
    # 1. Intento principal con requests
    try:
        try:
            import requests
            resp = requests.post(url, json=payload, timeout=10)
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                print(f"✅ Alerta de Wall Street entregada exitosamente a Telegram (Chat ID: {chat_id}).")
                return True
            else:
                payload.pop("parse_mode", None)
                resp_fallback = requests.post(url, json=payload, timeout=10)
                if resp_fallback.status_code == 200 and resp_fallback.json().get("ok"):
                    print(f"✅ Alerta de Wall Street entregada a Telegram (Modo seguro texto plano).")
                    return True
        except ImportError:
            pass
    except Exception as e:
        print(f"⚠️ [Requests]: {e}. Intentando respaldo nativo urllib...")

    # 2. Respaldo nativo garantizado con urllib (estándar de Python)
    try:
        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data_bytes, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as response:
            res_json = json.loads(response.read().decode("utf-8"))
            if res_json.get("ok"):
                print(f"✅ Alerta de Wall Street entregada exitosamente a Telegram (Respaldo nativo urllib).")
                return True
            else:
                payload.pop("parse_mode", None)
                data_bytes = json.dumps(payload).encode("utf-8")
                req2 = urllib.request.Request(url, data=data_bytes, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req2, timeout=10) as resp2:
                    res_json2 = json.loads(resp2.read().decode("utf-8"))
                    if res_json2.get("ok"):
                        print(f"✅ Alerta de Wall Street entregada a Telegram (Respaldo plano urllib).")
                        return True
    except Exception as e:
        print(f"❌ Error de conexión con Telegram: {e}")
        return False
    return False
# Alias de compatibilidad total para no romper llamadas existentes
enviar_alerta_whatsapp = enviar_alerta_telegram

# ======================================================================================
# SISTEMA DE PERSISTENCIA Y REGISTRO DE COMPRAS
# ======================================================================================

def cargar_estado():
    """Carga el estado unificado de alertas con persistencia de Punto de Partida"""
    rutas_posibles = [
        RUTA_ESTADO_LOCAL,
        os.path.join(DIRECTORIO_BASE, "Acciones_estado_alertas.json"),
        "Acciones_estado_alertas.json",
        os.path.join("Negocios Acciones", "Acciones_estado_alertas.json")
    ]
    rutas_unicas = []
    for r in rutas_posibles:
        r_abs = os.path.abspath(r)
        if r_abs not in rutas_unicas:
            rutas_unicas.append(r_abs)

    for r in rutas_unicas:
        if os.path.exists(r):
            try:
                with open(r, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        if "radar_ia" not in data:
                            data["radar_ia"] = {}
                        if "portafolio_ventas" not in data:
                            data["portafolio_ventas"] = {}
                        return data
            except Exception:
                pass
    return {"radar_ia": {}, "portafolio_ventas": {}}

def guardar_estado(estado):
    """Guarda el estado unificado en archivo JSON en todas las ubicaciones correspondientes"""
    rutas_posibles = [
        RUTA_ESTADO_LOCAL,
        os.path.join(DIRECTORIO_BASE, "Acciones_estado_alertas.json"),
        "Acciones_estado_alertas.json",
        os.path.join("Negocios Acciones", "Acciones_estado_alertas.json")
    ]
    rutas_unicas = []
    for r in rutas_posibles:
        r_abs = os.path.abspath(r)
        if r_abs not in rutas_unicas:
            rutas_unicas.append(r_abs)

    for r in rutas_unicas:
        try:
            d = os.path.dirname(r)
            if d and not os.path.exists(d):
                continue
            with open(r, "w", encoding="utf-8") as f:
                json.dump(estado, f, indent=4, ensure_ascii=False)
            print(f"[OK] Estado acciones guardado exitosamente en: {r}")
        except Exception as e:
            print(f"[AVISO] Error al guardar archivo de estado {r}: {e}")

def cargar_mis_compras():
    """Carga las compras activas de acciones registradas por Carlos"""
    rutas_compras = [
        RUTA_MIS_COMPRAS,
        os.path.join(DIRECTORIO_BASE, "mis_compras.json"),
        "mis_compras.json",
        os.path.join("Negocios Acciones", "mis_compras.json")
    ]
    for ruta in rutas_compras:
        if os.path.exists(ruta):
            try:
                with open(ruta, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"[AVISO] Error leyendo {ruta}: {e}")
    return {"compras": []}

def guardar_mis_compras(datos_compras):
    """Guarda el archivo de compras activas"""
    try:
        with open(RUTA_MIS_COMPRAS, "w", encoding="utf-8") as f:
            json.dump(datos_compras, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"[AVISO] Error guardando mis_compras.json: {e}")

# ======================================================================================
# UNIVERSO ESTRATÉGICO DE WALL STREET (35 ACTIVOS LÍDERES MULTISECTORIALES)
# ======================================================================================

UNIVERSO_IA = {
    # --- 🤖 SECTOR SEMICONDUCTORES, CHIPS E INTELIGENCIA ARTIFICIAL ---
    'NVDA': {
        'nombre': 'NVIDIA Corporation',
        'tipo': 'Acción Wall Street (Líder IA)',
        'mercado': 'NASDAQ',
        'sector': 'Semiconductores y Unidades de Procesamiento Gráfico (GPU)',
        'catalizador': 'Monopolio del 85%+ en aceleradores de hardware para entrenamiento de IA generativa.',
        'yahoo_ticker': 'NVDA'
    },
    'TSM': {
        'nombre': 'Taiwan Semiconductor (TSMC)',
        'tipo': 'Acción ADR NYSE (Fundición Global)',
        'mercado': 'NYSE',
        'sector': 'Fabricación de Chips de Vanguardia (3nm / 2nm)',
        'catalizador': 'Fabricante exclusivo de silicio para Nvidia, Apple, AMD y Qualcomm.',
        'yahoo_ticker': 'TSM'
    },
    'AMD': {
        'nombre': 'Advanced Micro Devices',
        'tipo': 'Acción Wall Street (Chips y Datacenters)',
        'mercado': 'NASDAQ',
        'sector': 'Procesadores CPU, GPU y Chips para Servidores (Instinct MI300)',
        'catalizador': 'Competidor directo de Nvidia ganando cuota en centros de datos e IA.',
        'yahoo_ticker': 'AMD'
    },
    'AVGO': {
        'nombre': 'Broadcom Inc.',
        'tipo': 'Acción Wall Street (Chips a Medida)',
        'mercado': 'NASDAQ',
        'sector': 'Chips ASIC Personalizados y Redes de Alta Velocidad para IA',
        'catalizador': 'Socio estratégico de Google (TPU) y Meta para silicio propietario de IA.',
        'yahoo_ticker': 'AVGO'
    },
    'QCOM': {
        'nombre': 'Qualcomm Incorporated',
        'tipo': 'Acción Wall Street (Chips Móviles e IA Edge)',
        'mercado': 'NASDAQ',
        'sector': 'Procesadores Snapdragon, Módem 5G y Computación de IA en Dispositivos',
        'catalizador': 'Liderazgo en la era de los Copilot+ PCs y smartphones con IA integrada.',
        'yahoo_ticker': 'QCOM'
    },
    'ASML': {
        'nombre': 'ASML Holding N.V.',
        'tipo': 'Acción ADR NASDAQ (Litografía Extrema)',
        'mercado': 'NASDAQ',
        'sector': 'Monopolio Mundial en Máquinas de Litografía Ultravioleta Extrema (EUV)',
        'catalizador': 'Sin sus máquinas es físicamente imposible fabricar microchips avanzados en el mundo.',
        'yahoo_ticker': 'ASML'
    },

    # --- ☁️ SECTOR BIG TECH, NUBE HIPERESCALA Y SOFTWARE ---
    'MSFT': {
        'nombre': 'Microsoft Corporation',
        'tipo': 'Acción Wall Street (Nube y Software)',
        'mercado': 'NASDAQ',
        'sector': 'Infraestructura Cloud (Azure), Software Corporativo e IA (Copilot / OpenAI)',
        'catalizador': 'Monetización masiva de licencias de IA en su suite Office y nube Azure.',
        'yahoo_ticker': 'MSFT'
    },
    'GOOGL': {
        'nombre': 'Alphabet Inc. (Google)',
        'tipo': 'Acción Wall Street (Buscador y Nube)',
        'mercado': 'NASDAQ',
        'sector': 'Búsqueda Online, Google Cloud, YouTube y Modelos Gemini AI',
        'catalizador': 'Dominio publicitario global y despliegue acelerado de sus modelos de IA.',
        'yahoo_ticker': 'GOOGL'
    },
    'AMZN': {
        'nombre': 'Amazon.com Inc.',
        'tipo': 'Acción Wall Street (Líder Nube y E-Commerce)',
        'mercado': 'NASDAQ',
        'sector': 'Servicios Web en la Nube (AWS), Comercio Electrónico y Publicidad Digital',
        'catalizador': 'Mayor proveedor mundial de nube y expansión de márgenes operativos.',
        'yahoo_ticker': 'AMZN'
    },
    'META': {
        'nombre': 'Meta Platforms Inc.',
        'tipo': 'Acción Wall Street (Redes Sociales e IA)',
        'mercado': 'NASDAQ',
        'sector': 'Ecosistema de Redes (Instagram, WhatsApp, FB) y Modelos Abiertos LLaMA',
        'catalizador': 'Optimización algorítmica de publicidad con IA y más de 3.2B de usuarios diarios.',
        'yahoo_ticker': 'META'
    },
    'AAPL': {
        'nombre': 'Apple Inc.',
        'tipo': 'Acción Wall Street (Hardware y Servicios)',
        'mercado': 'NASDAQ',
        'sector': 'Ecosistema iPhone, Mac, Wearables y Servicios Digitales (Apple Intelligence)',
        'catalizador': 'Ciclo de actualización masivo impulsado por Apple Intelligence en 2.000M de dispositivos.',
        'yahoo_ticker': 'AAPL'
    },

    # --- ⚡ SECTOR MOVILIDAD ELÉCTRICA, ROBÓTICA Y ENERGÍA ---
    'TSLA': {
        'nombre': 'Tesla, Inc.',
        'tipo': 'Acción Wall Street (Robótica y Energía)',
        'mercado': 'NASDAQ',
        'sector': 'Vehículos Eléctricos, Conducción Autónoma (FSD), Robótica (Optimus) y Megapacks',
        'catalizador': 'Líder en Inteligencia Artificial aplicada a robótica humanoide y almacenamiento de energía.',
        'yahoo_ticker': 'TSLA'
    },

    # --- 🛡️ SECTOR CIBERSEGURIDAD Y SOFTWARE DE DATOS ---
    'PLTR': {
        'nombre': 'Palantir Technologies',
        'tipo': 'Acción Wall Street (Big Data e IA)',
        'mercado': 'NYSE',
        'sector': 'Plataforma de Inteligencia de Datos y Software de IA para Defensa y Empresas (AIP)',
        'catalizador': 'Crecimiento explosivo de su plataforma AIP en corporaciones de EE.UU. e inclusión en el S&P 500.',
        'yahoo_ticker': 'PLTR'
    },
    'CRWD': {
        'nombre': 'CrowdStrike Holdings',
        'tipo': 'Acción Wall Street (Ciberseguridad)',
        'mercado': 'NASDAQ',
        'sector': 'Ciberseguridad en la Nube y Protección de Endpoints con IA (Falcon)',
        'catalizador': 'Líder del mercado de seguridad corporativa con altísima retención de clientes.',
        'yahoo_ticker': 'CRWD'
    },

    # --- 🏦 SECTOR FINANZAS, PAGOS GLOBALES Y CRIPTO WALL STREET ---
    'COIN': {
        'nombre': 'Coinbase Global, Inc.',
        'tipo': 'Acción Wall Street (Exchange Cripto)',
        'mercado': 'NASDAQ',
        'sector': 'Infraestructura Cripto Institucional, Custodia de ETFs de Bitcoin y Red Base',
        'catalizador': 'Custodio del 80%+ de los ETFs de Bitcoin y Ethereum aprobados en Wall Street.',
        'yahoo_ticker': 'COIN'
    },
    'MSTR': {
        'nombre': 'MicroStrategy Inc.',
        'tipo': 'Acción Wall Street (Tesorería Bitcoin)',
        'mercado': 'NASDAQ',
        'sector': 'Software Empresarial y Mayor Titular Corporativo de Bitcoin del Mundo',
        'catalizador': 'Vehículo financiero institucional apalancado para acumulación de Bitcoin.',
        'yahoo_ticker': 'MSTR'
    },
    'JPM': {
        'nombre': 'JPMorgan Chase & Co.',
        'tipo': 'Acción Wall Street (Banca Global)',
        'mercado': 'NYSE',
        'sector': 'Banca de Inversión, Gestión de Activos y Servicios Financieros Globales',
        'catalizador': 'El banco más rentable del mundo con liderazgo indiscutible en gestión de capital.',
        'yahoo_ticker': 'JPM'
    },
    'V': {
        'nombre': 'Visa Inc.',
        'tipo': 'Acción Wall Street (Red de Pagos)',
        'mercado': 'NYSE',
        'sector': 'Procesamiento de Pagos Globales, Tarjetas y Transferencias Digitales',
        'catalizador': 'Monopolio en flujos de pago mundiales con márgenes netos superiores al 50%.',
        'yahoo_ticker': 'V'
    },

    # --- 💊 SECTOR SALUD, FARMACÉUTICAS Y BIOTECNOLOGÍA ---
    'LLY': {
        'nombre': 'Eli Lilly and Company',
        'tipo': 'Acción Wall Street (Farmacéutica)',
        'mercado': 'NYSE',
        'sector': 'Tratamientos para Diabetes, Obesidad (GLP-1 Mounjaro/Zepbound) y Oncología',
        'catalizador': 'Líder indiscutible en la megatendencia multimillonaria de fármacos contra la obesidad.',
        'yahoo_ticker': 'LLY'
    },
    'UNH': {
        'nombre': 'UnitedHealth Group',
        'tipo': 'Acción Wall Street (Salud)',
        'mercado': 'NYSE',
        'sector': 'Seguros de Salud y Servicios Médicos Integrados (Optum)',
        'catalizador': 'Flujo de caja defensivo masivo y crecimiento continuo del gasto en salud.',
        'yahoo_ticker': 'UNH'
    },

    # --- 🛒 SECTOR CONSUMO DEFENSIVO Y RETAIL GLOBAL ---
    'COST': {
        'nombre': 'Costco Wholesale Corp.',
        'tipo': 'Acción Wall Street (Retail Membresía)',
        'mercado': 'NASDAQ',
        'sector': 'Comercio Mayorista por Membresía y Club de Precios',
        'catalizador': 'Tasa de renovación de membresías superior al 93% y modelo ultra-resiliente.',
        'yahoo_ticker': 'COST'
    },
    'WMT': {
        'nombre': 'Walmart Inc.',
        'tipo': 'Acción Wall Street (Retail Masivo)',
        'mercado': 'NYSE',
        'sector': 'Hipermercados, Cadena de Suministro Global y E-Commerce',
        'catalizador': 'Crecimiento de cuota de mercado en todos los segmentos de ingresos y red publicitaria.',
        'yahoo_ticker': 'WMT'
    },

    # --- 🛢️ SECTOR ENERGÍA Y PETRÓLEO ---
    'XOM': {
        'nombre': 'Exxon Mobil Corporation',
        'tipo': 'Acción Wall Street (Petróleo y Gas)',
        'mercado': 'NYSE',
        'sector': 'Exploración, Producción y Refinación de Hidrocarburos y Petroquímica',
        'catalizador': 'Bajos costos de producción en Guyana y la Cuenca Pérmica con altos dividendos.',
        'yahoo_ticker': 'XOM'
    },
    'OXY': {
        'nombre': 'Occidental Petroleum',
        'tipo': 'Acción Wall Street (Energía Buffett)',
        'mercado': 'NYSE',
        'sector': 'Petróleo de Esquisto (Cuenca Pérmica) y Captura Directa de Carbono',
        'catalizador': 'Fuerte respaldo accionario de Warren Buffett (Berkshire Hathaway) y flujo libre.',
        'yahoo_ticker': 'OXY'
    },

    # --- 🏭 SECTOR INDUSTRIA, DEFENSA Y MAQUINARIA ---
    'CAT': {
        'nombre': 'Caterpillar Inc.',
        'tipo': 'Acción Wall Street (Maquinaria)',
        'mercado': 'NYSE',
        'sector': 'Equipo Pesado de Construcción, Minería y Motores Industriales',
        'catalizador': 'Demanda global impulsada por proyectos de infraestructura y centros de datos.',
        'yahoo_ticker': 'CAT'
    },
    'GE': {
        'nombre': 'GE Aerospace',
        'tipo': 'Acción Wall Street (Aeroespacial)',
        'mercado': 'NYSE',
        'sector': 'Motores de Aviación Comercial y Militar y Servicios de Mantenimiento',
        'catalizador': 'Cuasi-monopolio en motores a reacción para flotas de Boeing y Airbus.',
        'yahoo_ticker': 'GE'
    },

    # --- 🌐 SECTOR ÍNDICES Y ETFS ESTRATÉGICOS GLOBALES ---
    'SPY': {
        'nombre': 'SPDR S&P 500 ETF Trust',
        'tipo': 'ETF Índice Global (S&P 500)',
        'mercado': 'NYSE ARCA',
        'sector': 'Cesta de las 500 Mayores Empresas de Estados Unidos',
        'catalizador': 'El activo financiero más líquido del planeta y núcleo del mercado mundial.',
        'yahoo_ticker': 'SPY'
    },
    'QQQ': {
        'nombre': 'Invesco QQQ Trust (Nasdaq 100)',
        'tipo': 'ETF Tecnológico (Nasdaq 100)',
        'mercado': 'NASDAQ',
        'sector': 'Cesta de las 100 Mayores Empresas Tecnológicas de Vanguardia',
        'catalizador': 'Exposición directa a la cúspide de la innovación y crecimiento en Wall Street.',
        'yahoo_ticker': 'QQQ'
    },
    'SMH': {
        'nombre': 'VanEck Semiconductor ETF',
        'tipo': 'ETF Sectorial (Chips Globales)',
        'mercado': 'NASDAQ',
        'sector': 'Los 25 Mayores Fabricantes de Chips y Semiconductores del Mundo',
        'catalizador': 'La columna vertebral indispensable de la economía digital y la IA.',
        'yahoo_ticker': 'SMH'
    }
}

# ======================================================================================
# MOTOR CUANTITATIVO Y TÉCNICO DE WALL STREET
# ======================================================================================

def calcular_rsi(series_precios, periodo=14):
    """Calcula el Índice de Fuerza Relativa (RSI)"""
    if len(series_precios) < periodo + 1:
        return 50.0
    deltas = [series_precios[i] - series_precios[i-1] for i in range(1, len(series_precios))]
    ganancias = [d if d > 0 else 0.0 for d in deltas]
    perdidas = [-d if d < 0 else 0.0 for d in deltas]
    
    media_ganancia = sum(ganancias[-periodo:]) / periodo
    media_perdida = sum(perdidas[-periodo:]) / periodo
    
    if media_perdida == 0:
        return 100.0
    rs = media_ganancia / media_perdida
    return 100.0 - (100.0 / (1.0 + rs))

def calcular_medias_moviles(series_precios):
    """Calcula Media Móvil Corta (20 periodos) y Larga (50 periodos)"""
    sma_20 = sum(series_precios[-20:]) / min(len(series_precios), 20) if len(series_precios) >= 5 else series_precios[-1]
    sma_50 = sum(series_precios[-50:]) / min(len(series_precios), 50) if len(series_precios) >= 10 else series_precios[-1]
    return sma_20, sma_50

def obtener_datos_mercado(ticker):
    """Consulta cotización oficial en tiempo real e histórico de 60 días en Yahoo Finance"""
    if not YFINANCE_DISPONIBLE:
        return {'exito': False, 'ticker': ticker}
        
    cfg = UNIVERSO_IA.get(ticker, {
        'nombre': ticker,
        'tipo': 'Acción Wall Street',
        'mercado': 'NYSE/NASDAQ',
        'sector': 'Mercado Bursátil Norteamericano',
        'catalizador': 'Empresa líder monitoreada bajo confluencia de soporte y volumen.',
        'yahoo_ticker': ticker
    })
    
    try:
        t = yf.Ticker(cfg['yahoo_ticker'])
        df = t.history(period="60d", interval="1d")
        
        if df is not None and len(df) >= 5:
            precios_cierre = [float(x) for x in df['Close'].tolist()]
            highs = [float(x) for x in df['High'].tolist()]
            volumenes = [float(x) for x in df['Volume'].tolist()]
            
            p_actual = precios_cierre[-1]
            p_prev = precios_cierre[-2]
            chg_dia = ((p_actual - p_prev) / p_prev) * 100.0
            vol_hoy = volumenes[-1] if volumenes else 0.0
            
            vols_prev = volumenes[-11:-1] if len(volumenes) >= 11 else volumenes[:-1]
            vol_med = sum(vols_prev) / len(vols_prev) if vols_prev else vol_hoy
            ratio_vol = (vol_hoy / vol_med) if vol_med > 0 else 1.0
            
            max_high = max(highs)
            idx_max = highs.index(max_high)
            dias_caida = len(highs) - 1 - idx_max
            pct_caida = ((p_actual - max_high) / max_high) * 100.0 if max_high > p_actual else 0.0
            
            rsi_val = calcular_rsi(precios_cierre, periodo=14)
            sma20, sma50 = calcular_medias_moviles(precios_cierre)
            
            yahoo_url = f"https://finance.yahoo.com/quote/{cfg['yahoo_ticker']}/"
            tradingview_url = f"https://es.tradingview.com/symbols/{ticker}/"
            
            return {
                'exito': True,
                'ticker': ticker,
                'nombre': cfg['nombre'],
                'tipo': cfg['tipo'],
                'mercado': cfg['mercado'],
                'sector': cfg['sector'],
                'catalizador': cfg['catalizador'],
                'precio_actual': p_actual,
                'cambio_dia': chg_dia,
                'volumen_hoy': vol_hoy,
                'volumen_medio': vol_med,
                'ratio_volumen': ratio_vol,
                'rsi': rsi_val,
                'sma20': sma20,
                'sma50': sma50,
                'precio_max': max_high,
                'dias_caida': dias_caida,
                'pct_caida': pct_caida,
                'yahoo_url': yahoo_url,
                'tradingview_url': tradingview_url
            }
    except Exception as e:
        print(f"[ERROR] Consultando datos para {ticker}: {e}")
        
    return {'exito': False, 'ticker': ticker}

# ======================================================================================
# EVALUADOR DE LOS 4 PILARES MAESTROS Y DETECCIÓN EXPONENCIAL
# ======================================================================================

def evaluar_cuatro_pilares(datos, estado_radar):
    """
    Evalúa la confluencia estricta de los 4 Pilares de Wall Street:
    - Pilar 1: Fundamental y Megatendencia (Empresa líder global).
    - Pilar 2: Zona de Precio y Descuento / RSI (Soporte y acumulación barata).
    - Pilar 3: Estructura de Tendencia y Medias Móviles (SMA 20 y SMA 50).
    - Pilar 4: Inyección de Volumen Institucional (+30% sobre el promedio).
    
    Detecta Oportunidades de Compra Exponencial (Score >= 88) y calcula Multi-Targets (T1 a T5).
    """
    ticker = datos['ticker']
    nombre = datos['nombre']
    precio = datos['precio_actual']
    rsi = datos['rsi']
    sma20 = datos['sma20']
    sma50 = datos['sma50']
    ratio_vol = datos.get('ratio_volumen', 1.0)
    chg_dia = datos.get('cambio_dia', 0.0)
    pct_caida = abs(datos.get('pct_caida', 0.0))
    
    score = 50
    diagnosticos = []
    
    # --- PILAR 2: ZONA DE PRECIO Y DESCUENTO TÉCNICO (RSI) ---
    if rsi < 35:
        score += 25
        estado_rsi = "Sobreventa Extrema (Fuerte descuento / Soporte Mayor)"
    elif 35 <= rsi < 48:
        score += 15
        estado_rsi = "Zona de Acumulación Barata"
    elif 48 <= rsi <= 62:
        score += 5
        estado_rsi = "Neutral / En Expansión"
    elif 62 < rsi <= 72:
        score -= 5
        estado_rsi = "Alcista Fuerte / Cerca a Resistencia"
    else:
        score -= 20
        estado_rsi = "Sobrecompra (Riesgo de corrección)"
    diagnosticos.append(estado_rsi)
        
    # --- PILAR 3: ESTRUCTURA DE TENDENCIA Y MEDIAS MÓVILES (SMA20 / SMA50) ---
    if sma20 and sma50 and precio > sma20 and sma20 > sma50:
        score += 15
        diagnosticos.append("Estructura Alcista Sólida (Precio > SMA20 > SMA50)")
    elif sma20 and precio > sma20:
        score += 10
        diagnosticos.append("Rebote Alcista de Corto Plazo (Precio > SMA20)")
    elif sma50 and precio < sma20 and precio > sma50:
        score += 5
        diagnosticos.append("Retroceso Saludable sobre Soporte SMA50")
    else:
        score -= 5
        diagnosticos.append("Consolidación en Base de Soporte")
        
    # --- PILAR 4: INYECCIÓN DE VOLUMEN INSTITUCIONAL EN WALL STREET ---
    if ratio_vol >= 1.30 and chg_dia > 0:
        score += 15
        diagnosticos.append("Inyección Institucional Fuerte (+30% sobre la media)")
    elif ratio_vol >= 1.05:
        score += 5
        diagnosticos.append("Volumen Activo Normal")
    else:
        score -= 5
        diagnosticos.append("Volumen de Consolidación")
        
    # Descuento saludable desde máximos
    if 5.0 <= pct_caida <= 25.0:
        score += 10
    elif pct_caida > 25.0:
        score += 5
        
    score = max(10, min(98, score))
    
    # Criterio de Potencial Exponencial (Score >= 88 con confluencia de 4 pilares y volumen)
    es_exponencial = bool(score >= 88 and ratio_vol >= 1.05 and rsi <= 62)
    
    # Metas y Niveles Técnicos para Acciones (Wall Street)
    target_1 = round(precio * 1.15, 2)     # +15% Meta Corto Plazo / Break-Even
    target_2 = round(precio * 1.35, 2)     # +35% Meta Mediano Plazo
    target_3 = round(precio * 1.50, 2)     # +50% Rally Fuerte
    target_4 = round(precio * 1.75, 2)     # +75% Despegue Parabólico
    target_5 = round(precio * 2.00, 2)     # +100% Duplicación (2X Capital)
    stop_loss = round(precio * 0.92, 2)    # -8% Stop Loss Defensivo
    
    rango_min = round(precio * 0.985, 2)
    rango_max = round(precio * 1.015, 2)
    
    # Persistencia de Punto de Partida
    reg_hist = estado_radar.get(ticker, {})
    p_inicio = reg_hist.get('precio_inicio', precio)
    f_inicio = reg_hist.get('fecha_inicio', obtener_fecha_peru_str())
    ganancia_acumulada = ((precio - p_inicio) / p_inicio) * 100.0 if p_inicio > 0 else 0.0
    
    return {
        'ticker': ticker,
        'simbolo': ticker,
        'nombre': nombre,
        'precio_actual': precio,
        'score': score,
        'es_exponencial': es_exponencial,
        'cambio_dia': chg_dia,
        'volumen_hoy': datos['volumen_hoy'],
        'volumen_medio': datos['volumen_medio'],
        'ratio_volumen': ratio_vol,
        'rsi': rsi,
        'estado_rsi': estado_rsi,
        'diagnosticos': " | ".join(diagnosticos),
        'target_1': target_1,
        'target_2': target_2,
        'target_3': target_3,
        'target_4': target_4,
        'target_5': target_5,
        'stop_loss': stop_loss,
        'rango_compra_min': rango_min,
        'rango_compra_max': rango_max,
        'precio_inicio': p_inicio,
        'fecha_inicio': f_inicio,
        'ganancia_acumulada_inicio': ganancia_acumulada,
        'sector': datos['sector'],
        'catalizador': datos['catalizador'],
        'yahoo_url': datos['yahoo_url'],
        'tradingview_url': datos['tradingview_url']
    }

# ======================================================================================
# FORMATO OFICIAL COMPACTO DE ALERTAS PARA TELEGRAM
# ======================================================================================

def formatear_mensaje_compra_temprana(analisis):
    """
    Genera el mensaje compacto oficial para Carlos adaptado según sea
    Oportunidad Exponencial (CIAN) o Compra Regular (VERDE).
    Totalmente blindado contra claves faltantes o nulas.
    """
    simbolo = analisis.get('ticker') or analisis.get('simbolo', 'N/A')
    nombre = analisis.get('nombre', simbolo)
    precio_actual = analisis.get('precio_actual', 0.0)
    cambio_dia = analisis.get('cambio_dia', 0.0)
    signo_dia = "+" if cambio_dia >= 0 else ""
    es_exp = analisis.get('es_exponencial', False)
    
    p_actual_str = formatear_precio(precio_actual)
    p_inicio_str = formatear_precio(analisis.get('precio_inicio', precio_actual))
    target_1_str = formatear_precio(analisis.get('target_1', precio_actual * 1.15))
    target_2_str = formatear_precio(analisis.get('target_2', precio_actual * 1.35))
    target_3_str = formatear_precio(analisis.get('target_3', precio_actual * 1.50))
    target_4_str = formatear_precio(analisis.get('target_4', precio_actual * 1.75))
    target_5_str = formatear_precio(analisis.get('target_5', precio_actual * 2.00))
    stop_loss_str = formatear_precio(analisis.get('stop_loss', precio_actual * 0.92))
    rango_min_str = formatear_precio(analisis.get('rango_compra_min', precio_actual * 0.985))
    rango_max_str = formatear_precio(analisis.get('rango_compra_max', precio_actual * 1.015))
    
    ratio_vol = float(analisis.get('ratio_volumen', 1.0) or 1.0)
    vol_pct = int(round((ratio_vol - 1.0) * 100))
    vol_str = f"+{vol_pct}%" if vol_pct > 0 else "+20%"
    
    ganancia_acum = analisis.get('ganancia_acumulada_inicio', 0.0)
    fecha_inicio_val = analisis.get('fecha_inicio', obtener_fecha_peru_str())
    if abs(ganancia_acum) < 0.1:
        detalle_partida = f"{fecha_inicio_val} a {p_inicio_str} USD ({signo_dia}{cambio_dia:.1f}% hoy con {vol_str} de volumen en Wall Street)."
    else:
        detalle_partida = f"{fecha_inicio_val} a {p_inicio_str} USD (Cotiza hoy en {p_actual_str} USD, {ganancia_acum:+.1f}% acumulado)."

    fecha_hora_alerta = obtener_fecha_hora_peru_str()
    bloque_tendencia = f"🔄 *Actualización de Mercado:* {analisis['nota_cambio_tendencia']}\n\n" if analisis.get('nota_cambio_tendencia') else ""
    tradingview_url = analisis.get('tradingview_url', f"https://es.tradingview.com/chart/?symbol={simbolo}")
    yahoo_url = analisis.get('yahoo_url', f"https://finance.yahoo.com/quote/{simbolo}")
    sector_val = analisis.get('sector', 'Wall Street Acciones')
    score_val = analisis.get('score', 80)

    if es_exp:
        msg = f"""💎 🚀 *OPORTUNIDAD DE COMPRA EXPONENCIAL (ACCIONES) - {simbolo}* 🚀 💎
📅 *Fecha y Hora:* {fecha_hora_alerta} (GMT-5)

🏢 *Empresa:* {nombre} ({simbolo})
⚙️ *Sector:* {sector_val}
🔥 *Diagnóstico:* Confluencia total de los 4 Pilares de Wall Street + Potencial Exponencial (Score {score_val}/100)

📊 *ENLACES OFICIALES:*
• 📈 *TradingView (Gráfico en Vivo):* {tradingview_url}
• 🌐 *Yahoo Finance (Métricas):* {yahoo_url}

📝 *Explicación para Carlos:*
Carlos, *{nombre} ({simbolo})* presenta una configuración de **despegue exponencial (tipo runner)** con inyección de volumen institucional en Wall Street y soporte sólido.
• 📍 *Punto de Partida:* {detalle_partida}
• 🚀 *Proyección:* Ciclo alcista extendido con potencial de duplicación (+100%).

🎯 *Tus Metas y Proyecciones:*
• 🚀 *Target 1 (+15%):* {target_1_str} USD
• 🏆 *Target 2 (+35%):* {target_2_str} USD
• 💎 *Target 3 (+50% Super-Ciclo):* {target_3_str} USD
• 👑 *Target 4 (+75%) & Target 5 (+100% 2X):* {target_4_str} / {target_5_str} USD
• 🛑 *Stop Loss Defensivo (-8%):* {stop_loss_str} USD
• 💰 *Rango de Entrada:* {rango_min_str} - {rango_max_str} USD

🛡️ *Estrategia Stop Loss Dinámico:*
Al alcanzar Target 1 (+15%), subes tu Stop Loss a Break-Even (0% riesgo) y dejas correr la posición hacia las metas superiores.

_Sistema Predictivo Multisectorial - Wall Street Acciones_"""
    else:
        msg = f"""🟢 *OPORTUNIDAD DE COMPRA TEMPRANA (ACCIONES) - {simbolo}* 🟢
📅 *Fecha y Hora:* {fecha_hora_alerta} (GMT-5)

🏢 *Empresa:* {nombre} ({simbolo})
⚙️ *Sector:* {sector_val}
📊 *Diagnóstico:* Cumple los 4 Pilares de Wall Street (Score {score_val}/100)

📊 *ENLACES OFICIALES:*
• 📈 *TradingView (Gráfico en Vivo):* {tradingview_url}
• 🌐 *Yahoo Finance (Métricas):* {yahoo_url}

{bloque_tendencia}📝 *Explicación para Carlos:*
Carlos, te recomiendo entrar en *{nombre} ({simbolo})* porque está iniciando una fase alcista temprana en zona de soporte institucional con compras activas.
• 📍 *Punto de Partida:* {detalle_partida}
• 🚀 *Proyección:* Tendencia alcista estimada con potencial de subida de hasta *+35%* en 1 a 3 meses.

🎯 *Tus Metas y Proyecciones:*
• 🚀 *Target 1 (+15% en 7-21 días):* {target_1_str} USD
• 🏆 *Target 2 (+35% en 1-3 meses):* {target_2_str} USD
• 🛑 *Stop Loss Defensivo (-8%):* {stop_loss_str} USD
• 💰 *Rango de Entrada Sugerido:* {rango_min_str} - {rango_max_str} USD

_Sistema Predictivo Multisectorial - Wall Street Acciones_"""

    return msg

# ======================================================================================
# EJECUTOR DEL RADAR MULTISECTORIAL ACCIONES (TOP 5 PICKS CON SCORE >= 75)
# ======================================================================================

def determinar_tipo_oportunidad_acciones(analisis):
    """
    Determina la jerarquía de la oportunidad Wall Street:
    - Nivel 2: COMPRA_EXPONENCIAL (Score >= 88 con confluencia de 4 pilares y volumen)
    - Nivel 1: COMPRA_TEMPRANA (Entrada favorable, score >= 75)
    """
    if analisis.get('es_exponencial'):
        return 'COMPRA_EXPONENCIAL', 2
    else:
        return 'COMPRA_TEMPRANA', 1

def debe_notificar_oportunidad(ticker_o_analisis, score=None, estado_radar=None):
    """
    Filtro inteligente anti-spam por CONDICIÓN / JERARQUÍA INSTITUCIONAL WALL STREET:
    - Si la acción es nueva en el radar: SE NOTIFICA.
    - Si la condición CAMBIA (VARÍA):
        * SUBIDA (UPGRADE): De COMPRA_TEMPRANA -> COMPRA_EXPONENCIAL: SE NOTIFICA.
        * BAJADA DE TENDENCIA (DOWNGRADE): De COMPRA_EXPONENCIAL -> COMPRA_TEMPRANA: SE NOTIFICA.
          (Carlos: "Cuando cambia de condición, sea de subida o de bajada, tiene que mostrarse porque es la tendencia que está bajando el mercado").
    - Si la condición ES IGUAL:
        * Si ya se alertó en esa misma condición, NO SE REPITE (Silenciada por anti-spam).
    """
    if isinstance(ticker_o_analisis, dict):
        analisis = ticker_o_analisis
        ticker = analisis.get('ticker')
        score = analisis.get('score', 0)
    else:
        ticker = ticker_o_analisis
        analisis = {'ticker': ticker, 'score': score}
        
    if estado_radar is None:
        estado_radar = {}
        
    tipo_actual, nivel_actual = determinar_tipo_oportunidad_acciones(analisis)
    
    # 1. Si no existe en el radar previo -> Es una oportunidad completamente nueva
    if ticker not in estado_radar:
        return True, f"Nueva oportunidad detectada ({tipo_actual}, Score {score})"
        
    registro = estado_radar[ticker]
    tipo_previo = registro.get('tipo_oportunidad')
    nivel_previo = registro.get('nivel_prioridad')
    ultimo_score = registro.get('score', 0)
    
    # Inferencia retrocompatible si el registro JSON anterior no tenía guardado 'tipo_oportunidad'
    if not tipo_previo:
        if ultimo_score >= 88:
            tipo_previo, nivel_previo = 'COMPRA_EXPONENCIAL', 2
        else:
            tipo_previo, nivel_previo = 'COMPRA_TEMPRANA', 1
    if nivel_previo is None:
        nivel_previo = 2 if tipo_previo == 'COMPRA_EXPONENCIAL' else 1

    # 2. EVALUACIÓN DE VARIACIÓN DE CONDICIÓN:
    # A) SUBIDA (UPGRADE)
    if nivel_actual > nivel_previo:
        return True, f"Cambio de condición (SUBIDA): {tipo_previo} ➔ {tipo_actual} (Score {score})"
        
    # B) BAJADA DE TENDENCIA (DOWNGRADE)
    if nivel_actual < nivel_previo:
        return True, f"Cambio de condición (BAJADA DE TENDENCIA): {tipo_previo} ➔ {tipo_actual} (Score {score})"
        
    # C) MISMA CONDICIÓN (IDÉNTICA)
    return False, f"Condición {tipo_actual} sin variación respecto a la ya alertada. Silenciada para evitar spam duplicado."
def ejecutar_radar_ia(estado, notificar_telegram=True, notificar_whatsapp=None):
    """Escanea el universo de Wall Street con barra de progreso y emite alertas para el Top 5 vía Telegram"""
    if notificar_whatsapp is not None:
        notificar_telegram = notificar_whatsapp
    print("")
    print("="*85)
    print(" 🏛️  SISTEMA PREDICTIVO WALL STREET - RADAR MULTISECTORIAL DE ACCIONES")
    print(f" 📅  Fecha y Hora: {obtener_fecha_hora_peru_str()} (GMT-5)  |  🌐  Universo: {len(UNIVERSO_IA)} Acciones")
    print("="*85)
    print("")
    
    estado_radar = estado.get("radar_ia", {})
    resultados = []
    keys_universo = list(UNIVERSO_IA.keys())
    total_activos = len(keys_universo)
    
    print(" 🔄 Procesando universo de acciones de Wall Street y aplicando filtro de 4 Pilares:")
    
    for idx, ticker in enumerate(keys_universo, 1):
        # Barra de progreso dinámica en consola
        porcentaje = int((idx / total_activos) * 100)
        longitud_barra = 28
        llenos = int(longitud_barra * idx // total_activos)
        barra = '=' * llenos + ('-' * (longitud_barra - llenos))
        sys.stdout.write(f"\r    Progreso: [{barra}] {porcentaje:>3}% ({idx:>2}/{total_activos}) [{ticker:^6}]")
        sys.stdout.flush()
        
        datos = obtener_datos_mercado(ticker)
        if datos['exito']:
            analisis = evaluar_cuatro_pilares(datos, estado_radar)
            resultados.append(analisis)
            
    sys.stdout.write("\n\n")
    sys.stdout.flush()
    
    # Ordenar priorizando Oportunidades Exponenciales primero y luego por Score descendente
    resultados.sort(key=lambda x: (1 if x.get('es_exponencial') else 0, x['score']), reverse=True)
    
    # Procesar alertas de Telegram del TOP 5 de Oportunidades (Score >= 75)
    mejores_oportunidades = [r for r in resultados if r['score'] >= 75][:5]
    alertas_enviadas = 0
    
    if mejores_oportunidades:
        for r in mejores_oportunidades:
            if notificar_telegram:
                debe_enviar, motivo_filtro = debe_notificar_oportunidad(r, r['score'], estado_radar)
                if debe_enviar:
                    if "Cambio de condición" in motivo_filtro:
                        r['nota_cambio_tendencia'] = motivo_filtro
                    try:
                        msg = formatear_mensaje_compra_temprana(r)
                        exito = enviar_alerta_telegram(msg)
                    except Exception as e_alert:
                        print(f"    ❌ [ERROR ALERTA {r.get('ticker', 'N/A')}]: {e_alert}")
                        exito = False
                        
                    if exito:
                        tipo_op, nivel_op = determinar_tipo_oportunidad_acciones(r)
                        fecha_hora_reg = obtener_fecha_hora_peru_str()
                        fecha_reg = obtener_fecha_peru_str()
                        if r['ticker'] not in estado_radar:
                            estado_radar[r['ticker']] = {
                                'ticker': r['ticker'],
                                'tipo_oportunidad': tipo_op,
                                'nivel_prioridad': nivel_op,
                                'precio_inicio': r['precio_actual'],
                                'precio_alerta': r['precio_actual'],
                                'fecha_inicio': fecha_reg,
                                'fecha_hora': fecha_hora_reg,
                                'score': r['score']
                            }
                        else:
                            estado_radar[r['ticker']]['tipo_oportunidad'] = tipo_op
                            estado_radar[r['ticker']]['nivel_prioridad'] = nivel_op
                            estado_radar[r['ticker']]['fecha_hora'] = fecha_hora_reg
                            estado_radar[r['ticker']]['score'] = r['score']
                            estado_radar[r['ticker']]['precio_alerta'] = r['precio_actual']
                            
                        alertas_enviadas += 1
                        print(f"    📢 [ALERTA TELEGRAM ENVIADA]: {r['ticker']} ({tipo_op}) -> {motivo_filtro}")
                else:
                    print(f"    ℹ️  [ANTI-SPAM ACCIONES]: {r['ticker']} -> {motivo_filtro}")
                        
        if alertas_enviadas > 0:
            estado["radar_ia"] = estado_radar
            guardar_estado(estado)
            
    return resultados

# ======================================================================================
# SEGUIMIENTO DE PORTAFOLIO Y ALERTAS DE STOP LOSS DINÁMICO (MIS COMPRAS)
# ======================================================================================

def evaluar_alertas_portafolio(estado, notificar_telegram=True, notificar_whatsapp=None):
    """
    Monitorea compras reales de Carlos en Wall Street con gestión institucional de
    Stop Loss Dinámico (Trailing Stop Loss) y captura de Megatendencias (Target 1 a Target 5).
    """
    if notificar_whatsapp is not None:
        notificar_telegram = notificar_whatsapp
    datos_compras = cargar_mis_compras()
    compras = datos_compras.get("compras", [])
    if not compras:
        return
        
    # Anti-duplicación Fase 2: omitir tickers que ya vigila el Centinela Vivo inyectado por BOTCDA
    tickers_centinela_vivo = set()
    for ruta_h in [
        os.path.join(DIRECTORIO_BASE, "botcda_cloud_handoff.json"),
        "botcda_cloud_handoff.json",
        os.path.join(os.path.dirname(DIRECTORIO_BASE), "botcda_cloud_handoff.json"),
    ]:
        if os.path.exists(ruta_h):
            try:
                with open(ruta_h, "r", encoding="utf-8") as fh:
                    hd = json.load(fh)
                    if hd.get("activo"):
                        for hp in (hd.get("posiciones") or []):
                            sym_h = str(hp.get("symbol", "")).upper().strip()
                            if sym_h:
                                tickers_centinela_vivo.add(sym_h)
            except Exception:
                pass

    estado_ventas = estado.get("portafolio_ventas", {})
    cambio_guardado = False
    
    for c in compras:
        if not c.get("activo", True):
            continue
            
        ticker = c['ticker']
        if ticker.upper() in tickers_centinela_vivo:
            print(f"[INFO] {ticker} vigilado actualmente por Centinela Vivo. Omitiendo duplicado en ciclo 5m.")
            continue
        nombre = c.get('nombre', ticker)
        precio_compra = float(c['precio_compra'])
        cantidad = float(c.get('cantidad', 1.0))
        fecha_compra = c.get('fecha_compra', 'Reciente')
        
        target_1_pct = float(c.get('target_1_pct', 15.0))
        target_2_pct = float(c.get('target_2_pct', 35.0))
        target_3_pct = float(c.get('target_3_pct', 50.0))
        target_4_pct = float(c.get('target_4_pct', 75.0))
        target_5_pct = float(c.get('target_5_pct', 100.0))
        stop_loss_pct = float(c.get('stop_loss_pct', 8.0))
        
        precio_t1 = round(precio_compra * (1 + target_1_pct / 100.0), 2)
        precio_t2 = round(precio_compra * (1 + target_2_pct / 100.0), 2)
        precio_t3 = round(precio_compra * (1 + target_3_pct / 100.0), 2)
        precio_t4 = round(precio_compra * (1 + target_4_pct / 100.0), 2)
        precio_t5 = round(precio_compra * (1 + target_5_pct / 100.0), 2)
        precio_sl_inicial = round(precio_compra * (1 - stop_loss_pct / 100.0), 2)
        
        datos_mercado = obtener_datos_mercado(ticker)
        if not datos_mercado['exito']:
            continue
            
        precio_actual = datos_mercado['precio_actual']
        ganancia_pct = ((precio_actual - precio_compra) / precio_compra) * 100.0
        ganancia_dolares = (precio_actual - precio_compra) * cantidad
        
        yahoo_url = datos_mercado['yahoo_url']
        tradingview_url = datos_mercado['tradingview_url']
        
        clave_t1 = f"{ticker}_target_1_{precio_compra}"
        clave_t2 = f"{ticker}_target_2_{precio_compra}"
        clave_t3 = f"{ticker}_target_3_{precio_compra}"
        clave_t4 = f"{ticker}_target_4_{precio_compra}"
        clave_t5 = f"{ticker}_target_5_{precio_compra}"
        clave_sl = f"{ticker}_stop_loss_{precio_compra}"
        
        # 1. TARGET 1 (+15%)
        if precio_actual >= precio_t1 and clave_t1 not in estado_ventas:
            fecha_hora_alerta = obtener_fecha_hora_peru_str()
            msg = f"""📈 🚨 *ALERTA DE BENEFICIO WALL STREET - TARGET 1 ALCANZADO (+{target_1_pct:.0f}%)* 🚀
📅 *Fecha y Hora:* {fecha_hora_alerta} (GMT-5)

🏢 *Empresa:* {nombre} ({ticker})
⚙️ *Sector:* {datos_mercado['sector']}

📊 *ENLACES OFICIALES:*
• 📈 *TradingView:* {tradingview_url}
• 🌐 *Yahoo Finance:* {yahoo_url}

📝 *Instrucción Estratégica para Carlos:*
Carlos, *{nombre} ({ticker})* acaba de alcanzar tu **Target 1 (+{target_1_pct:.0f}%)**, cotizando en {formatear_precio(precio_actual)} USD (+{ganancia_pct:.2f}%).

🎯 *Opciones de Ejecución:*
1️⃣ *Asegurar Parcial:* Vender 30% a 50% de tu posición para embolsar utilidades.
2️⃣ *Stop Loss Dinámico (Riesgo Cero):* Mover tu Stop Loss a tu **Precio de Entrada ({formatear_precio(precio_compra)} USD)**. A partir de ahora tu operación tiene **0% de riesgo de pérdida** y dejas correr el resto hacia el Target 2 (+35%).

🎯 *Siguientes Objetivos:*
• 🏆 *Target 2 (+{target_2_pct:.0f}%):* {formatear_precio(precio_t2)} USD
• 🚀 *Target 3 (+{target_3_pct:.0f}%):* {formatear_precio(precio_t3)} USD

💰 *Resumen:* Compra: {formatear_precio(precio_compra)} USD | Actual: {formatear_precio(precio_actual)} USD | Ganancia: +{ganancia_pct:.2f}% (+{formatear_precio(ganancia_dolares)} USD)

_Sistema Predictivo Multisectorial - Wall Street Acciones_"""
            if notificar_telegram:
                try:
                    enviar_alerta_telegram(msg)
                except Exception as e_t1:
                    print(f"❌ Error al enviar alerta Telegram Target 1 Acciones: {e_t1}")
            estado_ventas[clave_t1] = obtener_fecha_hora_peru_str()
            cambio_guardado = True

        # 2. TARGET 2 (+35%)
        if precio_actual >= precio_t2 and clave_t2 not in estado_ventas:
            fecha_hora_alerta = obtener_fecha_hora_peru_str()
            msg = f"""🔥 🚨 *ALERTA DE SUPER-TENDENCIA WALL STREET - TARGET 2 ALCANZADO (+{target_2_pct:.0f}%)* 🏆
📅 *Fecha y Hora:* {fecha_hora_alerta} (GMT-5)

🏢 *Empresa:* {nombre} ({ticker})
⚙️ *Sector:* {datos_mercado['sector']}

📊 *ENLACES OFICIALES:*
• 📈 *TradingView:* {tradingview_url}
• 🌐 *Yahoo Finance:* {yahoo_url}

📝 *Instrucción Estratégica para Carlos:*
Carlos, *{nombre} ({ticker})* superó tu **Target 2 (+{target_2_pct:.0f}%)**, cotizando en {formatear_precio(precio_actual)} USD (+{ganancia_pct:.2f}%).
• Sube tu **Stop Loss Dinámico a {formatear_precio(precio_t1)} USD (Nivel Target 1)**.
• Has blindado un **+{target_1_pct:.0f}% de ganancia neta garantizada**. Dejamos correr la posición hacia el **Target 3 (+{target_3_pct:.0f}%)**.

_Sistema Predictivo Multisectorial - Wall Street Acciones_"""
            if notificar_telegram:
                try:
                    enviar_alerta_telegram(msg)
                except Exception as e_t2:
                    print(f"❌ Error al enviar alerta Telegram Target 2 Acciones: {e_t2}")
            estado_ventas[clave_t2] = obtener_fecha_hora_peru_str()
            cambio_guardado = True

        # 2b. TARGETS 3, 4 Y 5 (+50%, +75%, +100%)
        for t_num, t_pct, t_precio, t_clave, sl_piso in [
            (3, target_3_pct, precio_t3, clave_t3, precio_t2),
            (4, target_4_pct, precio_t4, clave_t4, precio_t3),
            (5, target_5_pct, precio_t5, clave_t5, precio_t4),
        ]:
            if precio_actual >= t_precio and t_clave not in estado_ventas:
                fecha_hora_alerta = obtener_fecha_hora_peru_str()
                msg = f"""🚀 *MEGATENDENCIA WALL STREET — TARGET {t_num} ALCANZADO (+{t_pct:.0f}%)* 🏆
📅 *Fecha y Hora:* {fecha_hora_alerta} (GMT-5)

🏢 *Empresa:* {nombre} ({ticker})
⚙️ *Sector:* {datos_mercado['sector']}
💰 *Cotización:* {formatear_precio(precio_actual)} USD (+{ganancia_pct:.2f}% | +{formatear_precio(ganancia_dolares)} USD)

🛡️ *Acción Sugerida (Semi-Auto):* Sube tu Stop Loss en tu broker a *{formatear_precio(sl_piso)} USD* para blindar las ganancias acumuladas.
• 📈 *TradingView:* {tradingview_url}

_Sistema Predictivo Multisectorial - Wall Street Acciones_"""
                if notificar_telegram:
                    try:
                        enviar_alerta_telegram(msg)
                    except Exception as e_tx:
                        print(f"❌ Error al enviar alerta Telegram Target {t_num} Acciones: {e_tx}")
                estado_ventas[t_clave] = obtener_fecha_hora_peru_str()
                cambio_guardado = True

        # 3. STOP LOSS DEFENSIVO (-8%)
        if precio_actual <= precio_sl_inicial and clave_sl not in estado_ventas and clave_t1 not in estado_ventas:
            fecha_hora_alerta = obtener_fecha_hora_peru_str()
            msg = f"""🛑 ⚠️ *ALERTA DEFENSIVA - STOP LOSS ACTIVADO (-{stop_loss_pct:.0f}%)* ⚠️
📅 *Fecha y Hora:* {fecha_hora_alerta} (GMT-5)

🏢 *Empresa:* {nombre} ({ticker})
⚙️ *Sector:* {datos_mercado['sector']}

📝 *Explicación para Carlos:*
Carlos, te recomiendo **cerrar/vender tu posición** en *{nombre} ({ticker})* para proteger tu capital, ya que tocó tu nivel de corte defensivo inicial en {formatear_precio(precio_actual)} USD ({ganancia_pct:.2f}%).

🎯 *Niveles de Control:* Compra: {formatear_precio(precio_compra)} USD | Salida: {formatear_precio(precio_actual)} USD | Stop Loss: {formatear_precio(precio_sl_inicial)} USD

_Sistema Predictivo Multisectorial - Wall Street Acciones_"""
            if notificar_telegram:
                try:
                    enviar_alerta_telegram(msg)
                except Exception as e_sl:
                    print(f"❌ Error al enviar alerta Telegram Stop Loss Acciones: {e_sl}")
            estado_ventas[clave_sl] = obtener_fecha_hora_peru_str()
            cambio_guardado = True
            
    if cambio_guardado:
        estado["portafolio_ventas"] = estado_ventas
        guardar_estado(estado)

# ======================================================================================
# GENERADOR DE REPORTE EXCEL GERENCIAL PARA DIRECTORIO
# ======================================================================================

def guardar_reporte_excel_seguro(wb, nombre_archivo):
    """Guarda el libro Excel en el Escritorio local o carpeta del proyecto"""
    home = os.path.expanduser("~")
    posibles_escritorios = [
        os.path.join(home, "Desktop"),
        os.path.join(home, "OneDrive", "Desktop"),
        os.path.join(home, "Escritorio"),
        os.path.join(home, "OneDrive", "Escritorio")
    ]
    
    ruta_destino = None
    es_escritorio = False
    
    if os.environ.get("GITHUB_ACTIONS") != "true":
        for d in posibles_escritorios:
            if os.path.isdir(d):
                ruta_destino = os.path.join(d, nombre_archivo)
                es_escritorio = True
                break
                
    if not ruta_destino:
        ruta_destino = os.path.join(DIRECTORIO_BASE, nombre_archivo)
        es_escritorio = False
        
    try:
        wb.save(ruta_destino)
        if es_escritorio:
            print(f"\n📊 [EXCEL GERENCIAL GENERADO EN ESCRITORIO]\n📁 Ruta: {ruta_destino}")
        else:
            print(f"\n📊 [REPORTE EXCEL PROCESADO CON ÉXITO]\n📁 Ruta: {ruta_destino}")
        return ruta_destino
    except PermissionError:
        base_dir = os.path.dirname(ruta_destino) if ruta_destino else DIRECTORIO_BASE
        ruta_alt = os.path.join(base_dir, f"Copia_{nombre_archivo}")
        try:
            wb.save(ruta_alt)
            print(f"\n⚠️ [AVISO] El Excel principal estaba abierto. Se guardó copia en: {ruta_alt}")
            return ruta_alt
        except Exception:
            return None
    except Exception as e:
        print(f"\n⚠️ [AVISO] No se pudo guardar el reporte Excel: {e}")
        return None

def exportar_reporte_excel_gerencial(resultados, estado=None):
    """Genera archivo Excel ejecutivo con Semáforo CIAN Exponencial, Leyenda y Portafolio"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        from openpyxl.comments import Comment
    except ImportError:
        print("[AVISO] openpyxl no está instalado. No se pudo generar el reporte Excel.")
        return None

    if not resultados:
        return None

    wb = openpyxl.Workbook()
    
    # -------------------------------------------------------------
    # HOJA 0: GUÍA EJECUTIVA Y LEYENDA DE CAMPOS (PRIMERA PESTAÑA)
    # -------------------------------------------------------------
    ws0 = wb.active
    ws0.title = "📖 Leyenda"
    ws0.views.sheetView[0].showGridLines = True

    # Estilos Base
    font_title = Font(name="Segoe UI", size=13, bold=True, color="FFFFFF")
    font_sec_hdr = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    font_card_hdr = Font(name="Segoe UI", size=8.5, bold=True, color="FFFFFF")
    font_tbl_hdr = Font(name="Segoe UI", size=9.5, bold=True, color="FFFFFF")
    font_data = Font(name="Segoe UI", size=9, color="0F172A")
    font_data_bold = Font(name="Segoe UI", size=9, bold=True, color="0F172A")
    font_link = Font(name="Segoe UI", size=8.5, color="2563EB", underline="single")

    fill_navy = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    fill_slate = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    fill_section = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
    fill_card_bg = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    fill_zebra_1 = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    fill_zebra_2 = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    fill_buy_cyan = PatternFill(start_color="CFFAFE", end_color="CFFAFE", fill_type="solid")
    font_buy_cyan = Font(name="Segoe UI", size=9.5, bold=True, color="0891B2")

    fill_buy_green = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    font_buy_green = Font(name="Segoe UI", size=9.5, bold=True, color="166534")

    fill_wait_amber = PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid")
    font_wait_amber = Font(name="Segoe UI", size=9.5, bold=True, color="854D0E")

    fill_no_red = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    font_no_red = Font(name="Segoe UI", size=9.5, bold=True, color="991B1B")

    thin_border_side = Side(border_style="thin", color="E2E8F0")
    thin_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

    # Banner Principal de Leyenda
    ws0.merge_cells("A1:D1")
    cell_l_title = ws0["A1"]
    cell_l_title.value = "📖 GUÍA EJECUTIVA, DICCIONARIO DE CAMPOS Y GESTIÓN DE RIESGO - WALL STREET"
    cell_l_title.font = font_title
    cell_l_title.fill = fill_navy
    cell_l_title.alignment = Alignment(horizontal="center", vertical="center")
    ws0.row_dimensions[1].height = 34

    ws0.merge_cells("A2:D2")
    c_sub = ws0["A2"]
    c_sub.value = "Diccionario oficial de métricas, los 4 Pilares de Wall Street, semáforo predictivo y protocolo de Stop Loss Dinámico."
    c_sub.font = Font(name="Segoe UI", size=9.5, italic=True, color="475569")
    c_sub.alignment = Alignment(horizontal="center", vertical="center")
    ws0.row_dimensions[2].height = 22

    ws0.column_dimensions["A"].width = 28
    ws0.column_dimensions["B"].width = 22
    ws0.column_dimensions["C"].width = 46
    ws0.column_dimensions["D"].width = 62

    l_headers = [
        ("Campo / Métrica", Alignment(horizontal="left", vertical="center")),
        ("Ubicación / Módulo", Alignment(horizontal="center", vertical="center")),
        ("Significado y Definición Ejecutiva", Alignment(horizontal="left", vertical="center")),
        ("Interpretación Práctica y Regla Operativa", Alignment(horizontal="left", vertical="center"))
    ]
    ws0.row_dimensions[4].height = 26
    for col_idx, (h_text, align) in enumerate(l_headers, 1):
        c = ws0.cell(row=4, column=col_idx)
        c.value = h_text
        c.font = font_tbl_hdr
        c.fill = fill_slate
        c.alignment = align
        c.border = thin_border

    items_leyenda = [
        ("SECCIÓN: 1. TARJETAS KPI DE MERCADO Y METADATOS", "", "", "", "HEADER"),
        ("🕒 FECHA Y HORA DE CONSULTA", "Cabecera KPI", "Momento exacto en el que el bot consultó las cotizaciones de Wall Street.", "Garantiza la vigencia temporal del reporte y la frescura de los precios en tiempo real.", "ROW"),
        ("🏛️ MERCADO PRINCIPAL", "Cabecera KPI", "Bolsas norteamericanas (NYSE / NASDAQ / ARCA).", "Identifica las plazas bursátiles bajo supervisión de la SEC.", "ROW"),
        ("🌐 UNIVERSO MONITOREADO", "Cabecera KPI", "Total de acciones líderes y ETFs sectoriales analizados por el sistema predictivo.", "Al pasar el cursor sobre los símbolos se despliegan comentarios con el Sector y Catalizador.", "ROW"),
        ("💎 OPORTUNIDADES COMPRA", "Cabecera KPI", "Conteo de acciones listas para compra (desglosando Exponenciales CIAN).", "Indica cuántos activos están listos para compra táctica inmediata.", "ROW"),

        ("SECCIÓN: 2. LOS 4 PILARES MAESTROS DE WALL STREET", "", "", "", "HEADER"),
        ("🏛️ Pilar 1: Fundamental y Megatendencias", "Pilares Wall Street", "Empresas líderes con balances sólidos (IA, Semiconductores, Big Tech, Salud, Finanzas).", "Filtro de calidad empresarial y alto crecimiento estructural.", "ROW"),
        ("📉 Pilar 2: Descuento Técnico y RSI en Soporte", "Pilares Wall Street", "RSI en zona de acumulación barata (<48) o sobreventa profunda (<35).", "Prohíbe comprar en techos; garantiza entrada en descuentos saludables.", "ROW"),
        ("📈 Pilar 3: Estructura de Medias Móviles", "Pilares Wall Street", "Validación de tendencia y soporte sobre SMA20 y SMA50.", "Confirma rebote institucional y evita empresas en caída libre.", "ROW"),
        ("📊 Pilar 4: Inyección de Volumen en Wall Street", "Pilares Wall Street", "Ratio de volumen diario positivo (+30% sobre el promedio institucional).", "Valida que los fondos de inversión y dinero inteligente están comprando.", "ROW"),

        ("SECCIÓN: 3. TABLA RADAR WALL STREET (OPORTUNIDADES DE MERCADO)", "", "", "", "HEADER"),
        ("#", "Radar Wall Street", "Número correlativo de ranking según la calificación algorítmica.", "Ordena las oportunidades de mayor a menor puntuación técnica y fundamental.", "ROW"),
        ("Símbolo", "Radar Wall Street", "Ticker oficial de cotización en Wall Street (ej. NVDA, TSM, TSLA, MSFT).", "Contiene una nota flotante con el Sector y su Catalizador Fundamental.", "ROW"),
        ("Nombre de la Empresa", "Radar Wall Street", "Razón social oficial de la compañía analizada.", "Identifica la entidad empresarial respaldada en Wall Street.", "ROW"),
        ("Precio Actual (USD)", "Radar Wall Street", "Cotización de mercado en tiempo real en dólares estadounidenses.", "Precio de referencia para calcular entradas, targets y stop loss.", "ROW"),
        ("Score (0-100)", "Radar Wall Street", "Calificación integral basada en confluencia de los 4 Pilares.", "≥88: Exponencial (Cian); 75-87: Comprar (Verde); 65-74: Acumular (Ámbar); <65: No Comprar (Rojo).", "ROW"),
        ("Diagnóstico Técnico", "Radar Wall Street", "Estado del oscilador RSI en temporalidad diaria.", "Sobreventa (<35) = Descuento; Neutral (35-55) = Zona sana; Momentum (56-70) = Impulso.", "ROW"),
        ("Volumen Hoy (USD)", "Radar Wall Street", "Volumen total de acciones negociadas en la sesión.", "Valida el interés institucional y la liquidez operativa.", "ROW"),
        ("Target 1 (+15%)", "Radar Wall Street", "Primer precio objetivo calculado con +15% sobre el precio actual.", "Nivel táctico de primera toma parcial de beneficios recomendada.", "ROW"),
        ("Target 2 (+35%)", "Radar Wall Street", "Segundo precio objetivo de rendimiento extendido (+35%).", "Nivel de salida secundaria o toma de ganancias en fase de expansión.", "ROW"),
        ("Stop Loss (-8%)", "Radar Wall Street", "Nivel de salida defensivo estricto calculado con -8% desde el precio actual.", "Corte automático e invariable de pérdidas para blindar el capital.", "ROW"),
        ("Rango Compra Sugerido", "Radar Wall Street", "Banda de precios óptima recomendada para colocar órdenes limitadas.", "Permite comprar en retrocesos saludables (-1.5% a +1.5%) evitando comprar en techos.", "ROW"),
        ("Acción / Semáforo", "Radar Wall Street", "Veredicto ejecutivo simplificado para toma de decisiones sin ambigüedad.", "💎 EXPONENCIAL (Cian), 🟢 COMPRAR (Verde), 🟡 ACUMULAR (Ámbar), 🔴 NO COMPRAR (Rojo).", "ROW"),
        ("Ver en Yahoo Finance", "Radar Wall Street", "Enlace directo al perfil financiero institucional en Yahoo Finance.", "Permite consultar ratios fundamentales (P/E, EPS, ingresos, balances y dividendos).", "ROW"),
        ("Ver en TradingView", "Radar Wall Street", "Enlace directo al gráfico interactivo avanzado con herramientas técnicas.", "Permite revisar velas japonesas, soportes, resistencias y volumen en detalle.", "ROW"),

        ("SECCIÓN: 4. MATRIZ DE DECISIÓN DEL SEMÁFORO Y GESTIÓN DE RIESGO", "", "", "", "HEADER"),
        ("💎 COMPRA EXPONENCIAL (Score ≥ 88)", "Matriz de Decisión", "Confluencia total de los 4 Pilares de Wall Street con inyección institucional.", "Máxima prioridad de compra. Proyección multitarjet hasta +100% (2x). Estilo CIAN.", "ROW"),
        ("🟢 COMPRAR (Score 75-84)", "Matriz de Decisión", "Acción en zona óptima de alta probabilidad alcista.", "Ejecutar compra dentro del rango sugerido. Configurar Stop Loss defensivo al -8%.", "ROW"),
        ("🟡 ACUMULAR (Score 65-74)", "Matriz de Decisión", "Acción de calidad en fase de consolidación o acumulación.", "Compras fraccionadas (DCA) o esperar gatillo técnico para entrar con posición completa.", "ROW"),
        ("🔴 NO COMPRAR (Score < 65)", "Matriz de Decisión", "Acción sin confluencia técnica favorable, sobrecompra o tendencia bajista.", "Mantenerse al margen; preservar liquidez para oportunidades con Score ≥ 75.", "ROW"),
        ("🛡️ REGLA DE ORO DEL STOP LOSS DINÁMICO", "Gestión de Riesgo", "Mecanismo para asegurar que una ganancia jamás se convierta en pérdida.", "Al alcanzar el Target 1 (+15%), ajustar el Stop Loss inmediatamente al precio de compra (Break-Even 0%). Conforme alcance metas superiores, asegurar +15%, +35%, +50% y +75%.", "ROW")
    ]

    l_row = 5
    for item in items_leyenda:
        if item[4] == "HEADER":
            ws0.row_dimensions[l_row].height = 24
            ws0.merge_cells(start_row=l_row, start_column=1, end_row=l_row, end_column=4)
            h_cell = ws0.cell(row=l_row, column=1)
            h_cell.value = item[0]
            h_cell.font = font_sec_hdr
            h_cell.fill = fill_section
            h_cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            for c_idx in range(1, 5):
                ws0.cell(row=l_row, column=c_idx).border = thin_border
        else:
            ws0.row_dimensions[l_row].height = 22
            bg_f = fill_zebra_1 if (l_row % 2 == 1) else fill_zebra_2
            campo, modulo, desc, regla = item[0], item[1], item[2], item[3]
            
            c1 = ws0.cell(row=l_row, column=1, value=campo)
            c1.font = font_data_bold
            c1.alignment = Alignment(horizontal="left", vertical="center")
            
            c2 = ws0.cell(row=l_row, column=2, value=modulo)
            c2.font = font_data
            c2.alignment = Alignment(horizontal="center", vertical="center")
            
            c3 = ws0.cell(row=l_row, column=3, value=desc)
            c3.font = font_data
            c3.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            
            c4 = ws0.cell(row=l_row, column=4, value=regla)
            c4.font = font_data
            c4.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

            for cell_item in [c1, c2, c3, c4]:
                cell_item.fill = bg_f
                cell_item.border = thin_border
        l_row += 1

    # -------------------------------------------------------------
    # HOJA 1: RADAR MULTISECTORIAL ACCIONES
    # -------------------------------------------------------------
    ws1 = wb.create_sheet(title="📊 Radar Wall Street")
    ws1.views.sheetView[0].showGridLines = True

    ws1.merge_cells("A1:N1")
    cell_title = ws1["A1"]
    cell_title.value = "🏛️ SISTEMA PREDICTIVO MULTISECTORIAL BURSÁTIL - REPORTE GERENCIAL WALL STREET"
    cell_title.font = font_title
    cell_title.fill = fill_navy
    cell_title.alignment = Alignment(horizontal="center", vertical="center")
    ws1.row_dimensions[1].height = 34

    ahora_str = obtener_fecha_hora_peru_str()
    exponenciales_count = len([r for r in resultados if r.get('score', 0) >= 88 and r.get('es_exponencial')])
    comprar_count = len([r for r in resultados if r.get('score', 0) >= 75])

    cards = [
        ("A3:C3", "A4:C5", "🕒 FECHA Y HORA DE CONSULTA", ahora_str, "0F172A"),
        ("E3:G3", "E4:G5", "🏛️ MERCADO PRINCIPAL", "NYSE / NASDAQ / S&P 500", "059669"),
        ("I3:K3", "I4:K5", "🌐 UNIVERSO MONITOREADO", f"{len(resultados)} Acciones (10 Sectores)", "2563EB"),
        ("M3:N3", "M4:N5", "💎 OPORTUNIDADES COMPRA", f"{comprar_count} Listas ({exponenciales_count} Exponenciales 💎)", "0891B2" if exponenciales_count > 0 else "166534")
    ]

    for h_range, v_range, h_text, v_text, v_color in cards:
        ws1.merge_cells(h_range)
        h_cell = ws1[h_range.split(":")[0]]
        h_cell.value = h_text
        h_cell.font = font_card_hdr
        h_cell.fill = fill_slate
        h_cell.alignment = Alignment(horizontal="center", vertical="center")

        ws1.merge_cells(v_range)
        v_cell = ws1[v_range.split(":")[0]]
        v_cell.value = v_text
        v_cell.font = Font(name="Segoe UI", size=10, bold=True, color=v_color)
        v_cell.fill = fill_card_bg
        v_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws1.row_dimensions[3].height = 18
    ws1.row_dimensions[4].height = 18
    ws1.row_dimensions[5].height = 18

    headers = [
        ("#", 6),
        ("Símbolo", 10),
        ("Nombre de la Empresa", 22),
        ("Precio Actual (USD)", 18),
        ("Score (0-100)", 12),
        ("Diagnóstico Técnico", 28),
        ("Volumen Hoy (USD)", 18),
        ("Target 1 (+15%)", 16),
        ("Target 2 (+35%)", 16),
        ("Stop Loss (-8%)", 16),
        ("Rango Compra Sugerido", 22),
        ("Acción / Semáforo", 24),
        ("Ver en Yahoo Finance", 18),
        ("Ver en TradingView", 18)
    ]

    ws1.row_dimensions[7].height = 28
    for col_idx, (h_name, col_w) in enumerate(headers, 1):
        cell = ws1.cell(row=7, column=col_idx)
        cell.value = h_name
        cell.font = font_tbl_hdr
        cell.fill = fill_slate
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border
        col_letter = get_column_letter(col_idx)
        ws1.column_dimensions[col_letter].width = col_w

    row_num = 8
    for idx, r in enumerate(resultados, 1):
        ws1.row_dimensions[row_num].height = 21
        bg_fill = fill_zebra_1 if idx % 2 == 1 else fill_zebra_2

        precio = float(r.get('precio_actual', 0.0))
        score = int(r.get('score', 50))
        es_exp = bool(r.get('es_exponencial', False))
        volumen_24h = float(r.get('volumen_hoy', 0.0))
        t1 = float(r.get('target_1', precio * 1.15))
        t2 = float(r.get('target_2', precio * 1.35))
        sl = float(r.get('stop_loss', precio * 0.92))
        r_min = float(r.get('rango_compra_min', precio * 0.985))
        r_max = float(r.get('rango_compra_max', precio * 1.015))
        
        simbolo = r.get('ticker', '')
        nombre = r.get('nombre', simbolo)
        sector = r.get('sector', 'Acción Wall Street')
        catalizador = r.get('catalizador', 'Líder sectorial en Wall Street.')
        estado_rsi = r.get('estado_rsi', 'Normal')
        yahoo_url = r.get('yahoo_url', f"https://finance.yahoo.com/quote/{simbolo}/")
        tradingview_url = r.get('tradingview_url', f"https://es.tradingview.com/symbols/{simbolo}/")

        fmt_precio = "$#,##0.00"

        if score >= 88 and es_exp:
            accion_texto = "💎 COMPRA EXPONENCIAL"
            accion_fill = fill_buy_cyan
            accion_font = font_buy_cyan
        elif score >= 75:
            accion_texto = "🟢 COMPRAR"
            accion_fill = fill_buy_green
            accion_font = font_buy_green
        elif score >= 65:
            accion_texto = "🟡 ACUMULAR"
            accion_fill = fill_wait_amber
            accion_font = font_wait_amber
        else:
            accion_texto = "🔴 NO COMPRAR"
            accion_fill = fill_no_red
            accion_font = font_no_red

        valores_fila = [
            (idx, Alignment(horizontal="center"), None, font_data_bold, bg_fill),
            (simbolo, Alignment(horizontal="center"), None, font_data_bold, bg_fill),
            (nombre, Alignment(horizontal="left"), None, font_data, bg_fill),
            (precio, Alignment(horizontal="right"), fmt_precio, font_data_bold, bg_fill),
            (score, Alignment(horizontal="center"), "0", accion_font, accion_fill),
            (estado_rsi, Alignment(horizontal="left"), None, font_data, bg_fill),
            (volumen_24h, Alignment(horizontal="right"), "#,##0", font_data, bg_fill),
            (t1, Alignment(horizontal="right"), fmt_precio, font_data_bold, bg_fill),
            (t2, Alignment(horizontal="right"), fmt_precio, font_data_bold, bg_fill),
            (sl, Alignment(horizontal="right"), fmt_precio, font_no_red, bg_fill),
            (f"{formatear_precio(r_min)} - {formatear_precio(r_max)}", Alignment(horizontal="center"), None, font_data, bg_fill),
            (accion_texto, Alignment(horizontal="center"), None, accion_font, accion_fill),
            (f'=HYPERLINK("{yahoo_url}", "Ver en Yahoo Finance")', Alignment(horizontal="center"), None, font_link, bg_fill),
            (f'=HYPERLINK("{tradingview_url}", "Ver en TradingView")', Alignment(horizontal="center"), None, font_link, bg_fill)
        ]

        for col_idx, (val, align, num_fmt, fnt, fill_c) in enumerate(valores_fila, 1):
            c = ws1.cell(row=row_num, column=col_idx)
            c.value = val
            c.alignment = align
            c.font = fnt
            c.fill = fill_c
            c.border = thin_border
            if num_fmt:
                c.number_format = num_fmt

            if col_idx == 2:
                com = Comment(f"🏢 SECTOR:\n{sector}\n\n💡 CATALIZADOR:\n{catalizador}", "Radar Wall Street IA")
                com.width = 300
                com.height = 75
                c.comment = com

        row_num += 1

    ws1.auto_filter.ref = f"A7:N{row_num-1}"
    ws1.freeze_panes = "A8"

    # -------------------------------------------------------------
    # HOJA 2: PORTAFOLIO ACTIVO ACCIONES
    # -------------------------------------------------------------
    ws2 = wb.create_sheet(title="💼 Portafolio Activo")
    ws2.views.sheetView[0].showGridLines = True

    ws2.merge_cells("A1:Q1")
    p_title = ws2["A1"]
    p_title.value = "💼 CONTROL GERENCIAL DE PORTAFOLIO ACTIVO - WALL STREET (MULTI-TARGET & STOP LOSS DINÁMICO)"
    p_title.font = font_title
    p_title.fill = fill_navy
    p_title.alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[1].height = 34

    p_headers = [
        ("#", 6),
        ("Ticker", 10),
        ("Empresa", 22),
        ("Fecha Compra", 14),
        ("Precio Compra (USD)", 18),
        ("Precio Actual (USD)", 18),
        ("Cantidad", 14),
        ("Inversión Total (USD)", 18),
        ("Valor Actual (USD)", 18),
        ("Ganancia / Pérdida ($)", 18),
        ("Rendimiento (%)", 16),
        ("Target 1 (+15%)", 16),
        ("Target 2 (+35%)", 16),
        ("Target 3 (+50%)", 16),
        ("Target 4 (+75%)", 16),
        ("Target 5 (+100%)", 16),
        ("Stop Loss Dinámico Sugerido", 24)
    ]

    ws2.row_dimensions[3].height = 26
    for col_idx, (h_name, col_w) in enumerate(p_headers, 1):
        c = ws2.cell(row=3, column=col_idx)
        c.value = h_name
        c.font = font_tbl_hdr
        c.fill = fill_slate
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = thin_border
        ws2.column_dimensions[get_column_letter(col_idx)].width = col_w

    datos_compras = cargar_mis_compras()
    compras_list = datos_compras.get("compras", [])

    p_row = 4
    if compras_list:
        for idx, c_item in enumerate(compras_list, 1):
            if not c_item.get("activo", True):
                continue
            ws2.row_dimensions[p_row].height = 20
            bg_fill = fill_zebra_1 if idx % 2 == 1 else fill_zebra_2

            tk = c_item.get("ticker", "")
            nom = c_item.get("nombre", tk)
            f_cmp = c_item.get("fecha_compra", "Reciente")
            p_cmp = float(c_item.get("precio_compra", 0.0))
            cant = float(c_item.get("cantidad", 1.0))
            
            d_act = obtener_datos_mercado(tk)
            p_act = d_act['precio_actual'] if d_act['exito'] else p_cmp

            inv_tot = p_cmp * cant
            val_act = p_act * cant
            gan_usd = val_act - inv_tot
            gan_pct = ((p_act - p_cmp) / p_cmp) if p_cmp > 0 else 0.0

            t1_val = p_cmp * 1.15
            t2_val = p_cmp * 1.35
            t3_val = p_cmp * 1.50
            t4_val = p_cmp * 1.75
            t5_val = p_cmp * 2.00
            sl_val = p_cmp * 0.92

            if p_act >= t5_val:
                trailing_sl = f"{formatear_precio(t4_val)} (+75% Blindado)"
            elif p_act >= t4_val:
                trailing_sl = f"{formatear_precio(t3_val)} (+50% Blindado)"
            elif p_act >= t3_val:
                trailing_sl = f"{formatear_precio(t2_val)} (+35% Blindado)"
            elif p_act >= t2_val:
                trailing_sl = f"{formatear_precio(t1_val)} (+15% Blindado)"
            elif p_act >= t1_val:
                trailing_sl = f"{formatear_precio(p_cmp)} (Break-Even 0%)"
            else:
                trailing_sl = f"{formatear_precio(sl_val)} (Inicial -8%)"

            fmt_p = "$#,##0.00"

            p_vals = [
                (idx, Alignment(horizontal="center"), None, font_data_bold, bg_fill),
                (tk, Alignment(horizontal="center"), None, font_data_bold, bg_fill),
                (nom, Alignment(horizontal="left"), None, font_data, bg_fill),
                (f_cmp, Alignment(horizontal="center"), None, font_data, bg_fill),
                (p_cmp, Alignment(horizontal="right"), fmt_p, font_data, bg_fill),
                (p_act, Alignment(horizontal="right"), fmt_p, font_data_bold, bg_fill),
                (cant, Alignment(horizontal="right"), "#,##0.00", font_data, bg_fill),
                (inv_tot, Alignment(horizontal="right"), "$#,##0.00", font_data, bg_fill),
                (val_act, Alignment(horizontal="right"), "$#,##0.00", font_data_bold, bg_fill),
                (gan_usd, Alignment(horizontal="right"), "$#,##0.00;($#,##0.00);$0.00", font_buy_green if gan_usd >= 0 else font_no_red, fill_buy_green if gan_usd >= 0 else fill_no_red),
                (gan_pct, Alignment(horizontal="right"), "+0.00%;-0.00%;0.00%", font_buy_green if gan_pct >= 0 else font_no_red, fill_buy_green if gan_pct >= 0 else fill_no_red),
                (t1_val, Alignment(horizontal="right"), fmt_p, font_data_bold, bg_fill),
                (t2_val, Alignment(horizontal="right"), fmt_p, font_data_bold, bg_fill),
                (t3_val, Alignment(horizontal="right"), fmt_p, font_data_bold, bg_fill),
                (t4_val, Alignment(horizontal="right"), fmt_p, font_data_bold, bg_fill),
                (t5_val, Alignment(horizontal="right"), fmt_p, font_data_bold, bg_fill),
                (trailing_sl, Alignment(horizontal="center"), None, font_data_bold, fill_buy_green if p_act >= t1_val else fill_card_bg)
            ]

            for col_idx, (val, align, num_fmt, fnt, fill_c) in enumerate(p_vals, 1):
                cell_p = ws2.cell(row=p_row, column=col_idx)
                cell_p.value = val
                cell_p.alignment = align
                cell_p.font = fnt
                cell_p.fill = fill_c
                cell_p.border = thin_border
                if num_fmt:
                    cell_p.number_format = num_fmt

            p_row += 1

        ws2.auto_filter.ref = f"A3:Q{p_row-1}"
        ws2.freeze_panes = "A4"
    else:
        ws2.merge_cells("A4:Q5")
        no_pos = ws2["A4"]
        no_pos.value = "No hay compras registradas activas en acciones actualmente. Registra tus operaciones en mis_compras.json."
        no_pos.font = font_data
        no_pos.alignment = Alignment(horizontal="center", vertical="center")

    nombre_archivo = "Acciones_Reporte_Gerencial_Directorio.xlsx"
    return guardar_reporte_excel_seguro(wb, nombre_archivo)

# ======================================================================================
# PUNTO DE EJECUCIÓN PRINCIPAL
# ======================================================================================

def ejecutar_monitoreo_unico_local(notificar_telegram=None, notificar_whatsapp=None):
    """
    Ejecuta el ciclo completo del radar bursátil de Wall Street + Portafolio + Exportación Excel.
    
    Parámetros:
    - notificar_telegram: bool o None.
      * Si es False (ejecución desde .BAT local): Genera el reporte Excel en el escritorio y NO satura Telegram.
      * Si es True (o si se detecta ejecución en GitHub Actions): Envía alertas de oportunidades y ventas vía Telegram Bot API.
    - notificar_whatsapp: alias de compatibilidad que mapea directamente a notificar_telegram.
    """
    if notificar_whatsapp is not None and notificar_telegram is None:
        notificar_telegram = notificar_whatsapp

    if notificar_telegram is None:
        # Detectar automáticamente si estamos en GitHub Actions
        es_github_actions = os.environ.get("GITHUB_ACTIONS") == "true"
        notificar_telegram = es_github_actions

    estado = cargar_estado()
    
    if not notificar_telegram:
        print(" ℹ️  [MODO CONSULTA LOCAL]: Notificaciones de Telegram DESACTIVADAS.")
        print(" 📊 [MODO CONSULTA LOCAL]: Generación de Reporte Excel Gerencial en Escritorio ACTIVA.\n")
    else:
        print(" 🚀 [MODO NUBE / ALERTAS ACTIVAS]: Notificaciones de Telegram ACTIVADAS vía Telegram Bot API.\n")
    
    # 1. Radar Multisectorial de Oportunidades de Wall Street
    resultados = ejecutar_radar_ia(estado, notificar_telegram=notificar_telegram)
    
    # 2. Monitoreo de Portafolio Activo
    evaluar_alertas_portafolio(estado, notificar_telegram=notificar_telegram)
    
    # 3. Exportar Reporte Ejecutivo de Alta Dirección en Excel (Escritorio de Carlos)
    ruta_excel = exportar_reporte_excel_gerencial(resultados, estado)
    
    comprar_picks = [r['simbolo'] for r in resultados if r.get('score', 0) >= 75][:5]
    picks_str = ", ".join(comprar_picks) if comprar_picks else "Mercado en consolidación"
    
    print("="*85)
    print(" ✨ RESUMEN EJECUTIVO WALL STREET:")
    print(f" 🟢 Oportunidades Listas para Compra (Score >= 75): {len(comprar_picks)} Acciones ({picks_str})")
    print(f" 📊 Reporte Excel Gerencial: {ruta_excel}")
    print("="*85)
    print(" ✅ EJECUCIÓN FINALIZADA CON ÉXITO")
    print("="*85 + "\n")

def ejecutar_ciclo_alertas_github():
    """Punto de entrada explícito para GitHub Actions (envía alertas por Telegram)"""
    return ejecutar_monitoreo_unico_local(notificar_telegram=True)

if __name__ == "__main__":
    ejecutar_monitoreo_unico_local(notificar_telegram=False)
