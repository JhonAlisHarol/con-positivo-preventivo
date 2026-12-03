import streamlit as st
import pandas as pd
import folium
from streamlit_folium import st_folium
from datetime import datetime, date, time, timedelta
import pytz
from supabase import create_client
import base64
import os
import re

# --- NUEVAS IMPORTACIONES PARA GOOGLE SHEETS ---
import gspread
from google.oauth2.service_account import Credentials

# --- 1. CONFIGURACIÓN DE SUPABASE (LLAVE ACTUALIZADA Y EN CACHÉ) ---
SUPABASE_URL = "https://easgbmkrafrmvcbzabog.supabase.co"
SUPABASE_KEY = "sb_publishable_g_zDg3CJX5Yn9rIdCAfzGw__Ir2uHuC"

@st.cache_resource
def init_connection():
    return create_client(SUPABASE_URL, SUPABASE_KEY)

supabase = init_connection()

# --- 1.5 CONFIGURACIÓN DE GOOGLE SHEETS EN CACHÉ (MAESTRO + CHAT + ACTIVIDAD) ---
@st.cache_resource
def init_gspread_resources():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    credenciales_secretas = st.secrets["gcp_service_account"]
    credentials = Credentials.from_service_account_info(
        credenciales_secretas,
        scopes=scopes
    )
    gc = gspread.authorize(credentials)
    libro = gc.open("Incidentes Positivos")
    ws_maestro = libro.worksheet("REGISTRO_MAESTRO_C5")

    try:
        ws_chat = libro.worksheet("CHAT_C5")
    except gspread.WorksheetNotFound:
        ws_chat = libro.add_worksheet(title="CHAT_C5", rows=1000, cols=4)
        ws_chat.append_row(["FECHA_HORA", "USUARIO", "MODO", "MENSAJE"])

    try:
        ws_actividad = libro.worksheet("ACTIVIDAD_C5")
    except gspread.WorksheetNotFound:
        ws_actividad = libro.add_worksheet(title="ACTIVIDAD_C5", rows=2000, cols=5)
        ws_actividad.append_row(["FECHA_HORA", "USUARIO", "EVENTO", "MODO", "DETALLE"])

    return libro, ws_maestro, ws_chat, ws_actividad

try:
    libro_excel, hoja_excel, hoja_chat, hoja_actividad = init_gspread_resources()
except Exception as e:
    st.error(f"🚨 ERROR DE CONEXIÓN CON EXCEL: {e}")
    libro_excel = None
    hoja_excel = None
    hoja_chat = None
    hoja_actividad = None

# ==============================================================================
# 2. CONFIGURACIÓN DE PÁGINA Y ESTILOS HUD (VIDEO CACHEADO EN BASE64)
# ==============================================================================
st.set_page_config(page_title="C5 - Registro Maestro", layout="wide", initial_sidebar_state="expanded")

@st.cache_data
def obtener_video_base64(ruta_video):
    if os.path.exists(ruta_video):
        with open(ruta_video, "rb") as f:
            data = f.read()
        return base64.b64encode(data).decode("utf-8")
    return None

video_path = "ESTADISTICA C5.mp4"
video_base64 = obtener_video_base64(video_path)

video_html = f"""
    <div class="video-background">
        <video autoplay loop muted playsinline>
            <source src="data:video/mp4;base64,{video_base64}" type="video/mp4">
            Tu navegador no soporta videos HTML5.
        </video>
    </div>
""" if video_base64 else '<div style="position:fixed; top:0; left:0; width:100vw; height:100vh; background:#0a0e17; z-index:-9999;"></div>'

st.markdown(
    f"""
    <style>
    #MainMenu {{visibility: hidden;}}
    footer {{visibility: hidden;}}
    header {{visibility: hidden;}}

    [data-stale="true"] {{
        opacity: 1 !important;
        transition: none !important;
    }}

    div.stButton > button {{
        background-color: rgba(10, 15, 25, 0.8) !important;
        color: white !important;
        border: 1px solid #00d4ff !important;
    }}
    div.stButton > button p {{
        color: white !important;
    }}
    .video-background {{
        position: fixed;
        top: 0; left: 0;
        width: 100vw; height: 100vh;
        z-index: -9999;
        overflow: hidden;
    }}
    .video-background video {{
        width: 100vw; height: 100vh;
        object-fit: cover;
    }}
    .stApp, .block-container {{
        background-color: transparent !important;
    }}
    [data-testid="stSidebar"], div[data-testid="stVerticalBlock"] {{
        background-color: rgba(10, 15, 25, 0.7) !important;
        border: 2px solid #00d4ff !important;
        border-radius: 20px;
        padding: 20px;
        box-shadow: 0 0 20px rgba(0, 212, 255, 0.5);
    }}
    h1, h2, h3, label, p {{
        color: white !important;
    }}
    </style>
    {video_html}
    """,
    unsafe_allow_html=True
)

# --- 3. ESTADOS, ROLES Y FUNCIONES AUXILIARES ---
if "autenticado" not in st.session_state: st.session_state.autenticado = False
if "rol_actual" not in st.session_state: st.session_state.rol_actual = "INVITADO"
if 'lat_f' not in st.session_state: st.session_state.lat_f = ""
if 'lon_f' not in st.session_state: st.session_state.lon_f = ""
if 'modo_pantalla' not in st.session_state: st.session_state.modo_pantalla = "NUEVO"
if 'caso_editar' not in st.session_state: st.session_state.caso_editar = None
if 'form_key' not in st.session_state: st.session_state.form_key = 0
if 'chat_key' not in st.session_state: st.session_state.chat_key = 0
if 'ultimo_evento_act' not in st.session_state: st.session_state.ultimo_evento_act = ""
if 'tabla_edit_key' not in st.session_state: st.session_state.tabla_edit_key = 0

ROLES_USUARIOS = {
    "CONC5": "ADMINISTRADOR",
    "CORCOLON": "ADMINISTRADOR",
    "COMDA": "ADMINISTRADOR",
    "JAVIER GONZALEZ": "ADMINISTRADOR",
    "ALISJHON": "ADMINISTRADOR",
    "BLANER ARAUZ": "ADMINISTRADOR",
    "ALEXA CABALLERO": "ADMINISTRADOR",
    "EDGAR LARA": "ADMINISTRADOR",
    "JONATHAN GONZALEZ": "ADMINISTRADOR",
    "MERLY ALVAREZ": "ADMINISTRADOR",
    "ROSA ESPINOZA": "ADMINISTRADOR",
    "JONATHAN PINEDA": "ADMINISTRADOR",
    "EINAR VARGAS": "ADMINISTRADOR",
}

def obtener_rol_usuario(usuario):
    rol = ROLES_USUARIOS.get(str(usuario).strip().upper(), "INVITADO")
    return str(rol).strip().upper()

def es_admin():
    return str(st.session_state.get("rol_actual", "")).strip().upper() == "ADMINISTRADOR"

def hora_panama_str():
    return datetime.now(pytz.timezone('America/Panama')).strftime("%Y-%m-%d %H:%M:%S")

def registrar_actividad(usuario, evento, modo="", detalle="", evitar_duplicado=True):
    if not hoja_actividad or not usuario:
        return
    firma = f"{usuario}|{evento}|{modo}|{detalle}"
    if evitar_duplicado and st.session_state.get("ultimo_evento_act") == firma:
        return
    try:
        hoja_actividad.append_row([
            hora_panama_str(),
            usuario,
            evento,
            modo or st.session_state.get("modo_pantalla", "NUEVO"),
            detalle
        ])
        st.session_state.ultimo_evento_act = firma
    except Exception:
        pass

def calcular_minutos(t_inicio, t_evento):
    if not t_inicio or not t_evento: return 0.0
    d1 = datetime.combine(date.today(), t_inicio)
    d2 = datetime.combine(date.today(), t_evento)
    if d2 < d1: # Manejo de casos que cruzan la medianoche
        d2 += timedelta(days=1)
    return round((d2 - d1).total_seconds() / 60, 2)

def obtener_indice(lista, valor):
    try:
        return lista.index(valor)
    except ValueError:
        return 0

def validar_hora(hora_str):
    """Valida formato manual HH:MM estrictamente con los dos puntos"""
    if not hora_str: return False
    if ":" not in hora_str: return False 
    return bool(re.match(r'^([01]\d|2[0-3]):([0-5]\d)$', hora_str.strip()))

def parse_time_safe(val):
    if not val:
        return None
    s = str(val).strip()[:5]
    if validar_hora(s):
        return datetime.strptime(s, "%H:%M").time()
    return None

def time_to_str(time_str):
    """Extrae el formato HH:MM desde la BD y retorna en blanco si no existe."""
    if not time_str or time_str == "None": return ""
    try: return time_str[:5]
    except: return ""

def parse_date(date_str):
    if not date_str or date_str == "None": return date.today()
    try: return datetime.strptime(date_str, "%Y-%m-%d").date()
    except: return date.today()

def cargar_todos_registros_supabase(filtro_modo="TODOS", filtro_id=""):
    todos = []
    paso = 1000
    inicio = 0
    while True:
        q = supabase.table("con_c5_datos_positivos").select("*").order("id", desc=True)
        if filtro_modo != "TODOS":
            q = q.eq("MODO", filtro_modo)
        if filtro_id.strip():
            q = q.eq("id", filtro_id.strip())
        res = q.range(inicio, inicio + paso - 1).execute()
        lote = res.data or []
        todos.extend(lote)
        if len(lote) < paso or filtro_id.strip():
            break
        inicio += paso
    return todos

# --- 4. INTERFAZ DE LOGIN ---
def pantalla_login():
    st.title("🔐 CENTRO DE OPERACION NACIONAL - C5")
    st.markdown('<p class="author">DESARROLLADO POR: [CABO 1° ELMER RODRIGUEZ]</p>', unsafe_allow_html=True)

    usuarios_permitidos = {
        "JAVIER GONZALEZ": "25720",
        "ALISJHON": "199432", "BLANER ARAUZ": "11680", "ALEXA CABALLERO": "26242", "EDGAR LARA": "19321", "JONATHAN GONZALEZ": "22398", "MERLY ALVAREZ": "51244", "ROSA ESPINOZA": "22356", "JONATHAN PINEDA": "47923", "EINAR VARGAS": "18627",
        "CONC5": "CONC505", "CORCOLON": "CORCOLC3", "COMDA": "COMDA2027"
    }

    user = st.text_input("Usuario")
    password = st.text_input("Contraseña", type="password")

    if st.button("Iniciar Sesión"):
        if user in usuarios_permitidos and usuarios_permitidos[user] == password:
            st.session_state.autenticado = True
            st.session_state.usuario_actual = user
            st.session_state.rol_actual = obtener_rol_usuario(user)
            registrar_actividad(user, "INICIO_SESION", "NUEVO", f"Sesión iniciada ({st.session_state.rol_actual})", evitar_duplicado=False)
            st.success(f"Bienvenido {user}")
            st.rerun()
        else:
            st.error("Usuario o contraseña incorrectos")

# --- 5. APLICACIÓN PRINCIPAL ---
if not st.session_state.autenticado:
    pantalla_login()
else:
    st.markdown('<p class="author">DESARROLLADO POR: [CABO 1° ELMER RODRIGUEZ]</p>', unsafe_allow_html=True)  
    st.title("🛡️ REGISTROS DE INCIDENTES DEL C.O.N - C5")
    
    # MENSAJE DE ÉXITO POST-GUARDADO / REINICIO DE FORMULARIO
    if "mensaje_exito" in st.session_state:
        st.success(st.session_state.mensaje_exito)
        del st.session_state.mensaje_exito
    
    # --- LISTAS MAESTRAS COMPLETAS ---
    lista_provincias = ["SELECCIONAR", "BOCAS DEL TORO", "COCLÉ", "COLÓN", "CHIRIQUÍ", "DARIÉN", "HERRERA", "LOS SANTOS", "PANAMÁ", "VERAGUAS", "PANAMÁ OESTE", "COMARCA GUNA YALA", "COMARCA EMBERÁ-WOUNAAN", "COMARCA NGÄBE-BUGLÉ", "COMARCA NASO TJËR DI"]
    lista_distritos = ["SELECCIONAR", "AGUADULCE", "ALANJE", "ALMIRANTE", "ANTÓN", "ARRAIJÁN", "ATALAYA", "BALBOA", "BARÚ", "BESIKÓ", "BOCAS DEL TORO", "BOQUERÓN", "BOQUETE", "BUGABA", "CALOBRE", "CAÑAZAS", "CAPIRA", "CÉMACO", "CHAGRES", "CHAME", "CHANGUINOLA", "CHEPIGANA", "CHEPO", "CHIMÁN", "CHIRIRQUÍ GRANDE", "CHITRÉ", "COLÓN", "DAVID", "DOLEGA", "DONOSO", "GUALACA", "GUARARÉ", "JIRONDAI", "KANKINTÚ", "KUSAPÍN", "LA CHORRERA", "LA MESA", "LA PINTADA", "LAS MINAS", "LAS PALMAS", "LAS TABLAS", "LOS POZOS", "LOS SANTOS", "MACARACAS", "MARIATO", "MIRONÓ", "MONTIJO", "MÜNA", "NASO TJËR DI", "NATÁ", "NOLE DÜIMA", "ÑÜRÜM", "OCÚ", "OLÁ", "OMAR TORRIJOS HERRERA", "PANAMÁ", "PARITA", "PEDASÍ", "PENONOMÉ", "PESÉ", "PINOGANA", "POCRÍ", "PORTOBELO", "REMEDIOS", "RENACIMIENTO", "RÍO DE JESÚS", "SAMBÚ", "SAN CARLOS", "SAN FÉLIX", "SAN FRANCISCO", "SAN LORENZO", "SAN MIGUELITO", "SANTA CATALINA O CALOVÉBORA", "SANTA FE (DARIÉN)", "SANTA FE (VERAGUAS)", "SANTA ISABEL", "SANTA MARÍA", "SANTIAGO", "SONÁ", "TABOGA", "TIERRAS ALTAS", "TOLÉ", "TONOSÍ"]
    
    lista_corregimientos = [
        "SELECCIONAR", "24 DE DICIEMBRE", "ACHIOTE", "AGUA BUENA", "AGUA DE SALUD", "AGUA FRÍA", "AGUADULCE",
        "AILIGANDÍ", "ALANJE", "ALCALDE DÍAZ", "ALMIRANTE", "ALTO BILINGÜE", "ALTO BOQUETE", "ALTO CABALLERO",
        "ALTO DE JESÚS", "ALTOS DE GÜERA", "AMADOR", "AMELIA DENIS DE ICAZA", "ANCÓN", "ANTÓN", "ARENAS",
        "ARNULFO ARIAS", "AROSEMENA", "ARRAIJÁN", "ASERRÍO DE GARICHÉ", "ATALAYA", "BACO", "BAHÍA AZUL",
        "BAHÍA HONDA", "BAJO BOQUETE", "BAJO CEDRO", "BAJO CORRAL", "BAJO CULUBRE", "BAJOS DE GÜERA",
        "BAKAMA", "BARNIZAL", "BARRANCO ADENTRO", "BARRIADA 4 DE ABRIL", "BARRIADA GUAYMÍ", "BARRIO BALBOA",
        "BARRIO COLÓN", "BARRIO FRANCÉS", "BARRIO NORTE", "BARRIO SUR", "BARRIOS UNIDOS", "BASTIMENTOS",
        "BAYANO", "BEJUCO", "BELISARIO FRÍAS", "BELISARIO PORRAS", "BELLA VISTA", "BETANIA", "BIJAGUAL",
        "BISIRA", "BISVALLES", "BOCA CHICA", "BOCA DE BALSA", "BOCA DE CUPE", "BOCA DE TUCUÉ",
        "BOCA DEL DRAGO", "BOCA DEL MONTE", "BOCAS DEL TORO", "BONYIK", "BOQUERÓN", "BORÓ", "BREÑÓN",
        "BRUJAS", "BUENA VISTA", "BUENOS AIRES", "BUGABA", "BURUNGA", "BURÍ", "BÁGALA", "CABALLERO",
        "CABUYA", "CACIQUE", "CAIMITILLO", "CAIMITO", "CALANTE", "CALDERA", "CALIDONIA", "CALOBRE",
        "CALOVÉBORA", "CAMARÓN ARRIBA", "CAMBUTAL", "CAMOGANTÍ", "CAMPANA", "CANDELARIO OVALLE",
        "CANTA GALLO", "CANTO DEL LLANO", "CAPELLANÍA", "CAPIRA", "CARLOS SANTANA ÁVILA", "CASCABEL",
        "CATIVÁ", "CATIVÉ", "CATORCE DE NOVIEMBRE", "CAUCHERO", "CAÑAS", "CAÑAS GORDAS", "CAÑAVERAL",
        "CAÑAZAS", "CAÑITA", "CEIBA", "CERMEÑO", "CERRO BANCO", "CERRO CAÑA", "CERRO DE CASA",
        "CERRO DE PLATA", "CERRO IGLESIAS", "CERRO LARGO", "CERRO PATENA", "CERRO PELADO", "CERRO PUERCO",
        "CERRO PUNTA", "CERRO SILVESTRE", "CERRO VIEJO", "CHAME", "CHANGUINOLA", "CHEPIGANA", "CHEPILLO",
        "CHEPO", "CHICHICA", "CHICÁ", "CHIGUIRÍ ARRIBA", "CHILIBRE", "CHIMÁN", "CHIRIQUÍ",
        "CHIRIQUÍ GRANDE", "CHITRA", "CHITRÉ", "CHUMICAL", "CHUPAMPA", "CHUPÁ", "CIRICITO",
        "CIRILO GUAYNORA", "CIRÍ DE LOS SOTOS", "CIRÍ GRANDE", "COCHEA", "COCHIGRO", "COCLÉ",
        "COCLÉ DEL NORTE", "CORDILLERA", "COROZAL", "CORRAL FALSO", "COSTA HERMOSA", "CRISTÓBAL",
        "CRISTÓBAL ESTE", "CUANGO", "CUCUNATÍ", "CUESTA DE PIEDRA", "CURUNDÚ", "CÉBACO", "DAVID",
        "DAVID ESTE", "DAVID SUR", "DIKERI", "DIKO", "DIVALÁ", "DOLEGA", "DOMINICAL", "DON BOSCO",
        "DOS RÍOS", "EDWIN FÁBREGA", "EL ALTO", "EL ARADO", "EL AROMILLO", "EL BALE", "EL BARRERO",
        "EL BARRITO", "EL BEBEDERO", "EL BONGO", "EL CACAO", "EL CALABACITO", "EL CAPURÍ", "EL CARATE",
        "EL CAÑAFÍSTULO", "EL CAÑO", "EL CEDRO", "EL CHIRÚ", "EL CHORRILLO", "EL CIRUELO", "EL COCAL",
        "EL COCLA", "EL COCO", "EL COPÉ", "EL CORTEZO", "EL CRISTO", "EL CUAY", "EL EJIDO",
        "EL EMPALME", "EL ESPINAL", "EL ESPINO", "EL GUABO", "EL GUÁSIMO", "EL HARINO", "EL HATO",
        "EL HATO DE SAN JUAN DE DIOS", "EL HIGO", "EL LIMÓN", "EL LLANO", "EL LÍBANO", "EL MACANO",
        "EL MANANTIAL", "EL MARAÑÓN", "EL MARÍA", "EL MUÑOZ", "EL NANCITO", "EL PALMAR", "EL PANTANO",
        "EL PAREDÓN", "EL PEDREGOSO", "EL PEÑÓN", "EL PICACHO", "EL PICADOR", "EL PIRO", "EL PIRO N°2",
        "EL PORVENIR", "EL POTRERO", "EL PRADO", "EL PUERTO", "EL PÁJARO", "EL REAL DE SANTA MARÍA",
        "EL RETIRO", "EL RINCÓN", "EL ROBLE", "EL SESTEADERO", "EL SILENCIO", "EL TEJAR", "EL TERIBE",
        "EL TIJERA", "EL TORO", "EL VALLE", "EMPLANADA DE CHORCHA", "ENTRADERO DEL CASTILLO",
        "ERNESTO CÓRDOBA CAMPOS", "ESCOBAL", "ESPINO AMARILLO", "FEUILLET", "FINCA 12", "FINCA 30",
        "FINCA 4", "FINCA 51", "FINCA 6", "FINCA 60", "FINCA 66", "FLORES", "GARACHINÉ", "GARROTE",
        "GATUNCITO", "GOBEA", "GOBERNADORA", "GONZALO VÁSQUEZ", "GUABAL", "GUABITO", "GUACÁ",
        "GUADALUPE", "GUALACA", "GUARARÉ", "GUARARÉ ARRIBA", "GUARIVIARA", "GUARUMAL", "GUAYABAL",
        "GUAYABITO", "GUORONÍ", "GUZMÁN", "GUÁNICO", "GÓMEZ", "GÜIBALE", "HATO CHAMÍ", "HATO COROTÚ",
        "HATO CULANTRO", "HATO JOBO", "HATO JULÍ", "HATO PILÓN", "HERRERA", "HICACO", "HORCONCITOS",
        "HORNITO", "HURTADO", "ISLA DE CAÑAS", "ISLA GRANDE", "ITURRALDE", "JAQUÉ", "JARAMILLO",
        "JINGURUDÓ", "JOSÉ DOMINGO ESPINAR", "JUAN DEMÓSTENES AROSEMENA", "JUAN DÍAZ", "JUAY",
        "JUSTO FIDEL PALACIOS", "JÄDEBERI", "KANKINTÚ", "KIKARI", "KRÜA", "KUSAPÍN", "LA ARENA",
        "LA CARRILLO", "LA COLORADA", "LA CONCEPCIÓN", "LA ENCANTADA", "LA ENEA", "LA ENSENADA",
        "LA ERMITA", "LA ESMERALDA", "LA ESPIGADILLA", "LA ESTRELLA", "LA GARCEANA", "LA GLORIA",
        "LA GUINEA", "LA LAGUNA", "LA LAJA", "LA MESA", "LA MIEL", "LA MONTAÑUELA", "LA PALMA",
        "LA PASERA", "LA PAVA", "LA PEÑA", "LA PINTADA", "LA PITALOZA", "LA RAYA DE CALOBRE",
        "LA RAYA DE SANTA MARÍA", "LA REPRESA", "LA SOLEDAD", "LA TETILLA", "LA TIZA", "LA TRINCHERA",
        "LA TRINIDAD", "LA TRONOSA", "LA VILLA DE LOS SANTOS", "LA YEGUADA", "LAJAMINA",
        "LAJAS ADENTRO", "LAJAS BLANCAS", "LAJAS DE TOLÉ", "LAJERO", "LAS CABRAS", "LAS CRUCES",
        "LAS CUMBRES", "LAS DELICIAS", "LAS GARZAS", "LAS GUABAS", "LAS GUÍAS", "LAS HUACAS",
        "LAS LAJAS", "LAS LLANAS", "LAS LOMAS", "LAS MARGARITAS", "LAS MAÑANITAS", "LAS MINAS",
        "LAS OLLAS ARRIBA", "LAS PALMAS", "LAS PALMITAS", "LAS TABLAS", "LAS TABLAS ABAJO",
        "LAS TRANCAS", "LAS UVAS", "LEONES", "LIMONES", "LIMÓN", "LLANO ABAJO", "LLANO BONITO",
        "LLANO DE LA CRUZ", "LLANO DE PIEDRAS", "LLANO GRANDE", "LLANO LARGO", "LLANO NORTE", "LOLÁ",
        "LOMA YUCA", "LOS ALGARROBOS", "LOS ANASTACIOS", "LOS ASIENTOS", "LOS CANELOS", "LOS CASTILLOS",
        "LOS CERRITOS", "LOS CERROS DE PAJA", "LOS DÍAZ", "LOS HATILLOS", "LOS LLANITOS", "LOS LLANOS",
        "LOS MILAGROS", "LOS NARANJOS", "LOS OLIVOS", "LOS POZOS", "LOS VALLES", "LOS ÁNGELES",
        "LÍDICE", "MACARACAS", "MADUGANDÍ", "MAN CREEK", "MANACA", "MANUEL E. AMADOR TERRERO",
        "MANUEL ORTEGA", "MARACA", "MARIABÉ", "MARIATO", "MARÍA CHIQUITA", "MATEO ITURRALDE",
        "MENCHACA", "MENDOZA", "METETÍ", "MIGUEL DE LA BORDA", "MIRAFLORES", "MIRAMAR", "MOGOLLÓN",
        "MONAGRILLO", "MONJARÁS", "MONTE LIRIO", "MONTIJO", "MREENI", "MÜNÜNÍ", "NANCE DE RISCÓ",
        "NARGANÁ", "NATÁ", "NIBA", "NIBRA", "NOMBRE DE DIOS", "NUARIO", "NUEVA CALIFORNIA",
        "NUEVA ESPERANZA", "NUEVA GORGONA", "NUEVA PROVIDENCIA", "NUEVO CHAGRES", "NUEVO EMPERADOR",
        "NUEVO MÉXICO", "NUEVO SANTIAGO", "NÄMNONÍ", "OBALDÍA", "OCÚ", "OLÁ", "OMAR TORRIJOS",
        "ORIA ARRIBA", "OTOQUE OCCIDENTE", "OTOQUE ORIENTE", "PACORA", "PAJA DE SOMBRERO", "PAJONAL",
        "PALENQUE", "PALMAS BELLAS", "PALMIRA", "PALO GRANDE", "PARAÍSO", "PARITA", "PARITILLA",
        "PARQUE LEFEVRE", "PARÍS", "PASO ANCHO", "PAYA", "PEDASÍ", "PEDREGAL", "PEDRO GONZÁLEZ",
        "PENONOMÉ", "PERALES", "PESÉ", "PEÑA BLANCA", "PEÑAS CHATAS", "PIEDRA ROJA", "PIEDRAS GORDAS",
        "PILÓN", "PINOGANA", "PIXVAE", "PIÑA", "PLAYA CHIQUITA", "PLAYA LEONA", "PLAZA DE CAISÁN",
        "POCRÍ", "PONUGA", "PORTOBELILLO", "PORTOBELO", "POTRERILLOS", "POTRERILLOS ABAJO",
        "POTRERO DE CAÑA", "POTUGA", "PROGRESO", "PUEBLO NUEVO", "PUEBLOS UNIDOS", "PUERTO ARMUELLES",
        "PUERTO CAIMITO", "PUERTO OBALDÍA", "PUERTO PILÓN", "PUERTO PIÑA", "PUERTO VIDAL",
        "PUNTA CHAME", "PUNTA LAUREL", "PUNTA PEÑA", "PUNTA ROBALO", "PURIO", "PÁSIGA", "PÚCURO",
        "QUEBRADA DE LORO", "QUEBRADA DE ORO", "QUEBRADA DE PIEDRA", "QUEBRADA DEL ROSARIO",
        "QUEBRADA EL CIPRIÁN", "QUEBRO", "QUERÉVALO", "RAMBALA", "REMANCE", "REMEDIOS", "RIECITO",
        "RINCÓN", "RINCÓN HONDO", "RODEO VIEJO", "RODOLFO AGUILAR DELGADO", "RODRIGO LUQUE", "ROKA",
        "ROVIRA", "RUBÉN CANTÚ", "RUFINA ALFARO", "RÍO ABAJO", "RÍO CHIRIQUÍ", "RÍO CONGO",
        "RÍO CONGO ARRIBA", "RÍO DE JESÚS", "RÍO GRANDE", "RÍO HATO", "RÍO HONDO", "RÍO IGLESIAS",
        "RÍO INDIO", "RÍO LUIS", "RÍO SABALO", "RÍO SERENO", "SABANAGRANDE", "SABANITAS", "SABOGA",
        "SAJALICES", "SALAMANCA", "SALTO DUPÍ", "SALUD", "SAMBOA", "SAMBÚ", "SAN ANDRÉS",
        "SAN ANTONIO", "SAN BARTOLO", "SAN CARLOS", "SAN CRISTÓBAL", "SAN FELIPE", "SAN FRANCISCO",
        "SAN FÉLIX", "SAN ISIDRO", "SAN JOSÉ", "SAN JOSÉ DEL GENERAL", "SAN JUAN",
        "SAN JUAN BAUTISTA", "SAN JUAN DE DIOS", "SAN JUAN DE TURBE", "SAN LORENZO", "SAN MARCELO",
        "SAN MARTÍN", "SAN MARTÍN DE PORRES", "SAN MIGUEL", "SAN PABLO NUEVO", "SAN PABLO VIEJO",
        "SAN PEDRITO", "SAN PEDRO DEL ESPINO", "SAN SAN DRUI", "SANTA ANA",
        "SANTA CATALINA O CALOVÉBORA", "SANTA CLARA", "SANTA CRUZ", "SANTA CRUZ DE CHININA",
        "SANTA FE", "SANTA ISABEL", "SANTA LUCÍA", "SANTA MARTA", "SANTA MARÍA", "SANTA RITA",
        "SANTA ROSA", "SANTIAGO", "SANTIAGO ESTE", "SANTIAGO SUR", "SANTO DOMINGO", "SANTO TOMÁS",
        "SETEGANTÍ", "SITIO PRADO", "SOLANO", "SOLOY", "SONÁ", "SORTOVÁ", "SORÁ", "SUSAMA", "TABOGA",
        "TAIMATÍ", "TEBARIO", "TIERRA OSCURA", "TIJERAS", "TINAJAS", "TOABRÉ", "TOBOBÉ", "TOCUMEN",
        "TOLOTE", "TOLÉ", "TONOSÍ", "TORTÍ", "TOZA", "TRES QUEBRADAS", "TUBUALÁ", "TUCUTÍ", "TULÚ",
        "TUWAI", "UMANÍ", "UNIÓN DEL NORTE", "UNIÓN SANTEÑA", "URRACÁ", "UTIRA", "VACAMONTE",
        "VALLE BONITO", "VALLE DE AGUAS ARRIBA", "VALLE DE RISCÓ", "VALLE RICO", "VALLERRIQUITO",
        "VELADERO", "VERACRUZ", "VICTORIANO LORENZO", "VIENTO FRÍO", "VIGUÍ", "VILLA CARMEN",
        "VILLA LOURDES", "VILLA ROSARIO", "VILLARREAL", "VIRGEN DEL CARMEN", "VISTA ALEGRE", "VOLCÁN",
        "WARGANDÍ", "YAPE", "YAVIZA", "ZAPALLAL", "ZAPOTILLO"
    ]

    # --- MAPA JERÁRQUICO PROVINCIA -> DISTRITOS -> CORREGIMIENTOS (ACTUALIZADO) ---
    mapa_geografico = {
        "BOCAS DEL TORO": {
            "ALMIRANTE": ["ALMIRANTE", "BAJO CULUBRE", "BARRIADA GUAYMÍ", "BARRIO FRANCÉS", "CAUCHERO", "CEIBA", "MIRAFLORES", "NANCE DE RISCÓ", "VALLE DE AGUAS ARRIBA", "VALLE DE RISCÓ"],
            "BOCAS DEL TORO": ["BASTIMENTOS", "BOCA DEL DRAGO", "BOCAS DEL TORO", "PUNTA LAUREL", "TIERRA OSCURA"],
            "CHANGUINOLA": ["BARRANCO ADENTRO", "BARRIADA 4 DE ABRIL", "CHANGUINOLA", "COCHIGRO", "EL EMPALME", "EL SILENCIO", "EL TERIBE", "FINCA 12", "FINCA 30", "FINCA 4", "FINCA 51", "FINCA 6", "FINCA 60", "FINCA 66", "GUABITO", "LA GLORIA", "LA MESA", "LAS DELICIAS", "LAS TABLAS", "NIBA"],
            "CHIRIRQUÍ GRANDE": ["BAHÍA AZUL", "BAJO CEDRO", "CHIRIQUÍ GRANDE", "MIRAMAR", "PUNTA PEÑA", "PUNTA ROBALO", "RAMBALA"]
        },
        "COCLÉ": {
            "AGUADULCE": ["AGUADULCE", "BARRIOS UNIDOS", "EL CRISTO", "EL HATO DE SAN JUAN DE DIOS", "EL ROBLE", "POCRÍ", "PUEBLOS UNIDOS", "VIRGEN DEL CARMEN"],
            "ANTÓN": ["ANTÓN", "CABALLERO", "CABUYA", "EL CHIRÚ", "EL RETIRO", "EL VALLE", "JUAN DÍAZ", "RÍO HATO", "SAN JUAN DE DIOS", "SANTA RITA"],
            "LA PINTADA": ["EL HARINO", "EL POTRERO", "LA PINTADA", "LAS HUACAS", "LLANO GRANDE", "LLANO NORTE", "PIEDRAS GORDAS"],
            "NATÁ": ["CAPELLANÍA", "EL CAÑO", "GUZMÁN", "LAS HUACAS", "NATÁ", "TOZA", "VILLARREAL"],
            "OLÁ": ["EL COPÉ", "EL PALMAR", "EL PICACHO", "LA PAVA", "OLÁ"],
            "PENONOMÉ": ["BOCA DE TUCUÉ", "CANDELARIO OVALLE", "CAÑAVERAL", "CHIGUIRÍ ARRIBA", "COCLÉ", "EL COCO", "PAJA DE SOMBRERO", "PAJONAL", "PENONOMÉ", "RÍO GRANDE", "RÍO INDIO", "SAN MIGUEL", "TOABRÉ", "TULÚ"]
        },
        "COLÓN": {
            "COLÓN": ["BARRIO NORTE", "BARRIO SUR", "BUENA VISTA", "CATIVÁ", "CIRICITO", "CRISTÓBAL", "CRISTÓBAL ESTE", "ESCOBAL", "LIMÓN", "NUEVA PROVIDENCIA", "PUERTO PILÓN", "SABANITAS", "SALAMANCA", "SAN JUAN", "SANTA ROSA"],
            "CHAGRES": ["ACHIOTE", "EL GUABO", "LA ENCANTADA", "NUEVO CHAGRES", "PALMAS BELLAS", "PIÑA", "SALUD"],
            "DONOSO": ["COCLÉ DEL NORTE", "EL GUÁSIMO", "GOBEA", "MIGUEL DE LA BORDA", "RÍO INDIO"],
            "OMAR TORRIJOS HERRERA": ["NUEVA ESPERANZA", "SAN JOSÉ DEL GENERAL", "SAN JUAN DE TURBE"],
            "PORTOBELO": ["CACIQUE", "GARROTE", "ISLA GRANDE", "MARÍA CHIQUITA", "PORTOBELO"],
            "SANTA ISABEL": ["CUANGO", "MIRAMAR", "NOMBRE DE DIOS", "PALENQUE", "PLAYA CHIQUITA", "SANTA ISABEL", "VIENTO FRÍO"]
        },
        "CHIRIQUÍ": {
            "ALANJE": ["ALANJE", "CANTA GALLO", "DIVALÁ", "EL TEJAR", "GUARUMAL", "NUEVO MÉXICO", "PALO GRANDE", "QUERÉVALO", "SANTO TOMÁS"],
            "BARÚ": ["BACO", "EL PALMAR", "LIMONES", "PROGRESO", "PUERTO ARMUELLES", "RODOLFO AGUILAR DELGADO"],
            "BOQUERÓN": ["BOQUERÓN", "BÁGALA", "CORDILLERA", "GUABAL", "GUAYABAL", "PARAÍSO", "PEDREGAL", "TIJERAS"],
            "BOQUETE": ["ALTO BOQUETE", "BAJO BOQUETE", "CALDERA", "JARAMILLO", "LOS NARANJOS", "PALMIRA"],
            "BUGABA": ["ASERRÍO DE GARICHÉ", "BUGABA", "EL BONGO", "GÓMEZ", "LA CONCEPCIÓN", "LA ESTRELLA", "SAN ANDRÉS", "SAN ISIDRO", "SANTA MARTA", "SANTA ROSA", "SANTO DOMINGO", "SOLANO", "SORTOVÁ"],
            "DAVID": ["BIJAGUAL", "CHIRIQUÍ", "COCHEA", "DAVID", "DAVID ESTE", "DAVID SUR", "GUACÁ", "LAS LOMAS", "PEDREGAL", "SAN CARLOS", "SAN PABLO NUEVO", "SAN PABLO VIEJO"],
            "DOLEGA": ["DOLEGA", "DOS RÍOS", "LOS ALGARROBOS", "LOS ANASTACIOS", "POTRERILLOS", "POTRERILLOS ABAJO", "ROVIRA", "TINAJAS"],
            "GUALACA": ["GUALACA", "HORNITO", "LOS ÁNGELES", "PAJA DE SOMBRERO", "RINCÓN"],
            "REMEDIOS": ["EL NANCITO", "EL PORVENIR", "EL PUERTO", "REMEDIOS", "SANTA LUCÍA"],
            "RENACIMIENTO": ["BREÑÓN", "CAÑAS GORDAS", "DOMINICAL", "MONTE LIRIO", "PLAZA DE CAISÁN", "RÍO SERENO", "SANTA CLARA", "SANTA CRUZ"],
            "SAN FÉLIX": ["JUAY", "LAJAS ADENTRO", "LAS LAJAS", "SAN FÉLIX", "SANTA CRUZ"],
            "SAN LORENZO": ["BOCA CHICA", "BOCA DEL MONTE", "HORCONCITOS", "SAN JUAN", "SAN LORENZO"],
            "TIERRAS ALTAS": ["CERRO PUNTA", "CUESTA DE PIEDRA", "NUEVA CALIFORNIA", "PASO ANCHO", "VOLCÁN"],
            "TOLÉ": ["BELLA VISTA", "CERRO VIEJO", "EL CRISTO", "JUSTO FIDEL PALACIOS", "LAJAS DE TOLÉ", "POTRERO DE CAÑA", "QUEBRADA DE PIEDRA", "TOLÉ", "VELADERO"]
        },
        "DARIÉN": {
            "CHEPIGANA": ["CAMOGANTÍ", "CHEPIGANA", "GARACHINÉ", "JAQUÉ", "LA PALMA", "MOGOLLÓN", "PUERTO PIÑA", "RÍO CONGO", "RÍO CONGO ARRIBA", "RÍO IGLESIAS", "SAMBÚ", "SETEGANTÍ", "TAIMATÍ", "TUCUTÍ"],
            "PINOGANA": ["BOCA DE CUPE", "EL REAL DE SANTA MARÍA", "METETÍ", "PAYA", "PINOGANA", "PÚCURO", "YAPE", "YAVIZA"],
            "SANTA FE (DARIÉN)": ["AGUA FRÍA", "CUCUNATÍ", "RÍO CONGO", "RÍO CONGO ARRIBA", "RÍO SABALO", "SANTA FE", "ZAPALLAL"]
        },
        "HERRERA": {
            "CHITRÉ": ["CHITRÉ", "LA ARENA", "LLANO BONITO", "MONAGRILLO", "SAN JUAN BAUTISTA"],
            "LAS MINAS": ["CHEPO", "CHUMICAL", "EL TORO", "LAS MINAS", "LEONES", "QUEBRADA DEL ROSARIO", "QUEBRADA EL CIPRIÁN"],
            "LOS POZOS": ["EL CALABACITO", "EL CAPURÍ", "EL CEDRO", "LA ARENA", "LA PITALOZA", "LOS CERRITOS", "LOS LLANOS", "LOS POZOS"],
            "OCÚ": ["CERRO LARGO", "EL TIJERA", "ENTRADERO DEL CASTILLO", "LLANO GRANDE", "LOS LLANOS", "MENCHACA", "OCÚ", "PEÑAS CHATAS"],
            "PARITA": ["CABUYA", "LOS CASTILLOS", "LLANO DE LA CRUZ", "PARITA", "PARÍS", "PORTOBELILLO", "POTUGA"],
            "PESÉ": ["EL BARRERO", "EL CIRUELO", "EL PEDREGOSO", "EL PÁJARO", "LAS CABRAS", "PESÉ", "RINCÓN HONDO", "SABANAGRANDE"],
            "SANTA MARÍA": ["CHUPAMPA", "EL LIMÓN", "EL RINCÓN", "LOS CANELOS", "SANTA MARÍA"]
        },
        "LOS SANTOS": {
            "GUARARÉ": ["EL ESPINAL", "EL HATO", "EL MACANO", "GUARARÉ", "GUARARÉ ARRIBA", "LA ENEA", "LA PASERA", "LAS TRANCAS", "LLANO ABAJO", "PERALES"],
            "LOS SANTOS": ["AGUA BUENA", "EL EJIDO", "EL GUÁSIMO", "LA COLORADA", "LA ESPIGADILLA", "LA VILLA DE LOS SANTOS", "LAS CRUCES", "LAS GUABAS", "LLANO LARGO", "LOS OLIVOS", "LOS ÁNGELES", "SABANAGRANDE", "SANTA ANA", "TRES QUEBRADAS", "VILLA LOURDES"],
            "MACARACAS": ["BAHÍA HONDA", "BAJOS DE GÜERA", "CHUPÁ", "COROZAL", "EL CEDRO", "ESPINO AMARILLO", "LA MESA", "LAS PALMAS", "LLANO DE PIEDRAS", "LOS POZOS", "MACARACAS", "MOGOLLÓN"],
            "PEDASÍ": ["LOS ASIENTOS", "MARIABÉ", "ORIA ARRIBA", "PEDASÍ", "PURIO"],
            "POCRÍ": ["EL CAÑAFÍSTULO", "LAJAMINA", "PARAÍSO", "PARITILLA", "POCRÍ"],
            "LAS TABLAS": ["BAJO CORRAL", "BAYANO", "EL CARATE", "EL COCAL", "EL MANANTIAL", "EL MUÑOZ", "EL PEDREGOSO", "EL SESTEADERO", "LA LAJA", "LA MIEL", "LA PALMA", "LA TIZA", "LAS PALMITAS", "LAS TABLAS", "LAS TABLAS ABAJO", "NUARIO", "PALMIRA", "PEÑA BLANCA", "RÍO HONDO", "SAN JOSÉ", "SAN MIGUEL", "SANTO DOMINGO", "VALLE RICO", "VALLERRIQUITO"],
            "TONOSÍ": ["ALTOS DE GÜERA", "CAMBUTAL", "CAÑAS", "EL BEBEDERO", "EL CACAO", "EL CORTEZO", "FLORES", "GUÁNICO", "ISLA DE CAÑAS", "LA TRONOSA", "TONOSÍ"]
        },
        "PANAMÁ": {
            "BALBOA": ["LA ENSENADA", "LA ESMERALDA", "LA GUINEA", "PEDRO GONZÁLEZ", "SABOGA", "SAN MIGUEL"],
            "CHEPO": ["CAÑITA", "CHEPILLO", "CHEPO", "EL LLANO", "LAS MARGARITAS", "MADUGANDÍ", "SANTA CRUZ DE CHININA", "TORTÍ"],
            "CHIMÁN": ["BRUJAS", "CHIMÁN", "GONZALO VÁSQUEZ", "PÁSIGA", "UNIÓN SANTEÑA"],
            "PANAMÁ": ["24 DE DICIEMBRE", "ALCALDE DÍAZ", "ANCÓN", "BELLA VISTA", "BETANIA", "CAIMITILLO", "CALIDONIA", "CHILIBRE", "CURUNDÚ", "DON BOSCO", "EL CHORRILLO", "ERNESTO CÓRDOBA CAMPOS", "JUAN DÍAZ", "LAS CUMBRES", "LAS GARZAS", "LAS MAÑANITAS", "PACORA", "PARQUE LEFEVRE", "PEDREGAL", "PUEBLO NUEVO", "RÍO ABAJO", "SAN FELIPE", "SAN FRANCISCO", "SAN MARTÍN", "SANTA ANA", "TOCUMEN"],
            "SAN MIGUELITO": ["AMELIA DENIS DE ICAZA", "ARNULFO ARIAS", "BELISARIO FRÍAS", "BELISARIO PORRAS", "JOSÉ DOMINGO ESPINAR", "MATEO ITURRALDE", "OMAR TORRIJOS", "RUFINA ALFARO", "VICTORIANO LORENZO"],
            "TABOGA": ["OTOQUE OCCIDENTE", "OTOQUE ORIENTE", "TABOGA"]
        },
        "VERAGUAS": {
            "ATALAYA": ["ATALAYA", "EL BARRITO", "LA CARRILLO", "LA MONTAÑUELA", "SAN ANTONIO"],
            "CALOBRE": ["BARNIZAL", "CALOBRE", "CHITRA", "EL COCLA", "EL POTRERO", "LA LAGUNA", "LA RAYA DE CALOBRE", "LA TETILLA", "LA YEGUADA", "LAS GUÍAS", "MONJARÁS", "SAN JOSÉ"],
            "CAÑAZAS": ["CAÑAZAS", "CERRO DE PLATA", "EL AROMILLO", "EL PICADOR", "LAS CRUCES", "LOS VALLES", "SAN JOSÉ", "SAN MARCELO"],
            "LA MESA": ["BISVALLES", "BORÓ", "EL HIGO", "LA MESA", "LLANO GRANDE", "LOS MILAGROS", "SAN BARTOLO"],
            "LAS PALMAS": ["CERRO DE CASA", "COROZAL", "EL MARÍA", "EL PRADO", "EL RINCÓN", "LAS PALMAS", "LOLÁ", "PIXVAE", "PUERTO VIDAL", "SAN MARTÍN DE PORRES", "VIGUÍ", "ZAPOTILLO"],
            "MARIATO": ["ARENAS", "EL CACAO", "LLANO DE LA CRUZ", "MARIATO", "QUEBRO", "TEBARIO"],
            "MONTIJO": ["CAÑAVERAL", "COSTA HERMOSA", "CÉBACO", "GOBERNADORA", "LA GARCEANA", "LEONES", "MONTIJO", "PILÓN", "UNIÓN DEL NORTE"],
            "RÍO DE JESÚS": ["CATORCE DE NOVIEMBRE", "LAS HUACAS", "LOS CASTILLOS", "RÍO DE JESÚS", "UTIRA"],
            "SAN FRANCISCO": ["CORRAL FALSO", "LOS HATILLOS", "REMANCE", "SAN FRANCISCO", "SAN JUAN", "SAN JOSÉ"],
            "SANTA CATALINA O CALOVÉBORA": ["ALTO BILINGÜE", "CALOVÉBORA", "GUARIVIARA", "LOMA YUCA", "SAN PEDRITO", "SANTA CATALINA O CALOVÉBORA", "TOBOBÉ"],
            "SANTA FE (VERAGUAS)": ["CALOVÉBORA", "EL ALTO", "EL CUAY", "EL PANTANO", "GATUNCITO", "RÍO LUIS", "RUBÉN CANTÚ", "SANTA FE"],
            "SANTIAGO": ["CANTO DEL LLANO", "CARLOS SANTANA ÁVILA", "EDWIN FÁBREGA", "LA COLORADA", "LA PEÑA", "LA RAYA DE SANTA MARÍA", "LOS ALGARROBOS", "NUEVO SANTIAGO", "PONUGA", "RODRIGO LUQUE", "SAN MARTÍN DE PORRES", "SAN PEDRO DEL ESPINO", "SANTIAGO", "SANTIAGO ESTE", "SANTIAGO SUR", "URRACÁ"],
            "SONÁ": ["BAHÍA HONDA", "CALIDONIA", "CATIVÉ", "EL MARAÑÓN", "GUARUMAL", "HICACO", "LA SOLEDAD", "LA TRINCHERA", "QUEBRADA DE ORO", "RODEO VIEJO", "RÍO GRANDE", "SONÁ"]
        },
        "PANAMÁ OESTE": {
            "ARRAIJÁN": ["ARRAIJÁN", "BURUNGA", "CERRO SILVESTRE", "JUAN DEMÓSTENES AROSEMENA", "NUEVO EMPERADOR", "SANTA CLARA", "VACAMONTE", "VERACRUZ", "VISTA ALEGRE"],
            "CAPIRA": ["CAIMITO", "CAMPANA", "CAPIRA", "CERMEÑO", "CIRÍ DE LOS SOTOS", "CIRÍ GRANDE", "EL CACAO", "LA TRINIDAD", "LAS OLLAS ARRIBA", "LÍDICE", "SANTA ROSA", "VILLA CARMEN", "VILLA ROSARIO"],
            "CHAME": ["BEJUCO", "BUENOS AIRES", "CABUYA", "CHAME", "CHICÁ", "EL LÍBANO", "LAS LAJAS", "NUEVA GORGONA", "PUNTA CHAME", "SAJALICES", "SORÁ"],
            "LA CHORRERA": ["AMADOR", "AROSEMENA", "BARRIO BALBOA", "BARRIO COLÓN", "EL ARADO", "EL COCO", "FEUILLET", "GUADALUPE", "HERRERA", "HURTADO", "ITURRALDE", "LA REPRESA", "LOS DÍAZ", "MENDOZA", "OBALDÍA", "PLAYA LEONA", "PUERTO CAIMITO", "SANTA RITA"],
            "SAN CARLOS": ["EL ESPINO", "EL HIGO", "GUAYABITO", "LA ERMITA", "LA LAGUNA", "LAS UVAS", "LOS LLANITOS", "SAN CARLOS", "SAN JOSÉ"]
        },
        "COMARCA GUNA YALA": {
            "COMARCA GUNA YALA": ["AILIGANDÍ", "NARGANÁ", "PUERTO OBALDÍA", "TUBUALÁ"]
        },
        "COMARCA EMBERÁ-WOUNAAN": {
            "CÉMACO": ["CIRILO GUAYNORA", "LAJAS BLANCAS", "MANUEL ORTEGA"],
            "SAMBÚ": ["JINGURUDÓ", "RÍO SABALO", "SAMBÚ"]
        },
        "COMARCA NGÄBE-BUGLÉ": {
            "BESIKÓ": ["BOCA DE BALSA", "CAMARÓN ARRIBA", "CERRO BANCO", "CERRO PATENA", "EMPLANADA DE CHORCHA", "NIBA", "NÄMNONÍ", "SOLOY"],
            "JIRONDAI": ["BURÍ", "GUARIVIARA", "MAN CREEK", "SAMBOA", "TUWAI"],
            "KANKINTÚ": ["BISIRA", "CALANTE", "GUORONÍ", "KANKINTÚ", "MANACA", "MÜNÜNÍ", "PIEDRA ROJA"],
            "KUSAPÍN": ["BAHÍA AZUL", "CAÑAVERAL", "KUSAPÍN", "RÍO CHIRIQUÍ", "TOBOBÉ", "VALLE BONITO"],
            "MIRONÓ": ["CASCABEL", "HATO CHAMÍ", "HATO COROTÚ", "HATO CULANTRO", "HATO JOBO", "HATO JULÍ", "QUEBRADA DE LORO", "SALTO DUPÍ"],
            "MÜNA": ["ALTO CABALLERO", "BAKAMA", "CERRO CAÑA", "CERRO PUERCO", "CHICHICA", "DIKERI", "DIKO", "KIKARI", "KRÜA", "MARACA", "NIBRA", "PEÑA BLANCA", "ROKA", "SITIO PRADO", "UMANÍ"],
            "NOLE DÜIMA": ["CERRO IGLESIAS", "HATO PILÓN", "JÄDEBERI", "LAJERO", "SUSAMA"],
            "ÑÜRÜM": ["AGUA DE SALUD", "ALTO DE JESÚS", "BUENOS AIRES", "CERRO PELADO", "EL BALE", "EL PAREDÓN", "EL PIRO", "EL PIRO N°2", "GUAYABITO", "GÜIBALE", "MREENI"]
        },
        "COMARCA NASO TJËR DI": {
            "NASO TJËR DI": ["BONYIK", "EL TERIBE", "SAN SAN DRUI", "SIEYIC"]
        }
    }

    lista_zp = ["SELECCIONAR", "FUERZA URBANA DE RÁPIDA INTERVENCIÓN - ALFA", "OPERACIONES DE TRÁNSITO", "SERVICIO DE POLICÍA DE NIÑEZ Y ADOLESCENCIA", "SERVICIO POLICIAL DE SEDES DIPLOMÁTICAS", "SERVICIO POLICIAL DE SEGURIDAD PENITENCIARIA", "SERVICIO POLICIAL MOTORIZADO", "UNIDAD DE CONTROL DE MULTITUDES (U.C.M.)", "UNIDAD DE FUERZAS ESPECIALES", "UNIDAD POLICIAL DEL METRO (U.P.M.)", "UNIDAD PREVENTIVA COMUNITARIA (U.P.C.)", "Z P - ARRAIJÁN", "Z P - BOCAS DEL TORO", "Z P - CANAL", "Z P - CHAME - CAPIRA - SAN CARLOS", "Z P - CHILIBRE", "Z P - CHIRIQUÍ", "SERVICIO POLICIAL DE VIOLENCIA DOMÉSTICA Y DE GÉNERO", "Z P - COCLÉ", "Z P - COLÓN", "Z P - COMARCAL OCCIDENTAL", "Z P - DON DOSCO", "Z P - HERRERA", "Z P - LOS SANTOS", "Z P - NORTE", "Z P - OESTE", "Z P - PACORA", "Z P - PANAMÁ OESTE", "Z P - RUFINA ALFARO", "Z P - SAN FRANCISCO", "Z P - SAN MIGUELITO", "Z P - VERAGUAS", "COORDINACIÓN CON ATTT", "COORDINACIÓN CON EMPRESA ELÉCTRICA", "COORDINACIÓN CON EL MUNICIPIO PMA", "COORDINACIÓN CON LA POLICÍA AMBIENTAL", "COORDINACIÓN CON PERSONAL DE NATURGY", "COORDINACIÓN CON POLICIA MUNICIPAL", "COORDINACIÓN CON SENAN", "COORDINACIÓN CON SINAPROC", "COORDINACIÓN CON SPI", "COORDINACIÓN CON UCM", "COORDINACIÓN CON BCBPM", "COORDINACIÓN CON POLICIA DE NIÑEZ Y ADOLESCENCIA", "DIIP", "DIJ", "SENAFRONT CARIBE", "SENAFRONT OCCIDENTAL", "SENAFRONT ORIENTAL", "SENAFRONT PMÁ. ESTE"]
    lista_recursos = ["SELECCIONAR", "AMBULANCIA 911", "AMBULANCIA C. SALUD", "AMBULANCIA CSS", "AMBULANCIA SENAN", "AMBULANCIA SERV. PRIV.", "INSPECTOR DEL DNOT", "LANCHA RÁPIDA", "LINCE PN", "LINCE SENAN", "MOTORIZADO DNOT", "PATRULLA", "PATRULLA DNOT", "PATRULLA SENAN", "PATRULLERA", "RONDA A PIES", "RONDA A PIES SENAN", "INSPECTOR ATTT", "RONDA CICLISTA", "RONDA MOTOCICLISTA", "VEH. DE EXTINCIÓN", "VEH. ESPECIALIZADOS", "RONDA A PIES SENAFRONT", "PATRULLA SENAFRONT", "LINCE SENAFRONT", "AMBULANCIA SENAFRONT"]
    lista_personal = ["SELECCIONAR", "CAPITÁN JORGE RODRÍGUEZ", "CAPITÁN JOSÉ MORALES", "CAPITÁN SANTIAGO SANTOS", "CAPITÁN SERAFÍN TORRES", "TENIENTE ABDIEL RAMOS", "TENIENTE ALCIBIADES ARROYO", "TENIENTE ANIBAL MARTINEZ", "TENIENTE ARIEL RODRÍGUEZ", "TENIENTE BENJAMIN OSES", "TENIENTE CARLOS IBARRA", "TENIENTE CARLOS QUIROS", "TENIENTE EDGAR HERNANDEZ", "TENIENTE EDUARDO SÁNCHEZ", "TENIENTE EDWAR FERNÁNDEZ", "TENIENTE EFREN ARJONA", "TENIENTE EINAR VARGAS", "TENIENTE ELVIS MEDINA", "TENIENTE ERIC SALA", "TENIENTE ERNESTO BOCANEGRA", "TENIENTE EUCLIDES RAMOS", "TENIENTE EUSEBIO MENDOZA", "TENIENTE FRANCISCO VELASQUEZ", "TENIENTE GILBERTO DOMINGUEZ", "TENIENTE HERNÁN DUMASA", "TENIENTE IVY MADRID", "TENIENTE JERRY JORDAN", "TENIENTE JOSE MOSQUERA", "TENIENTE JOSÉ DÍAZ", "TENIENTE JOSÉ QUINTERO", "TENIENTE JUAN LEZCANO", "TENIENTE JUAN RAMOS", "TENIENTE KENNY SANCHEZ", "TENIENTE LUIS NAVARRO", "TENIENTE MANUEL PINILLA", "TENIENTE ORLANDO ARAÚZ", "TENIENTE PABLO GONZÁLEZ", "TENIENTE RAMÓN JAÉN", "TENIENTE REGINO ORTEGA", "TENIENTE RICARDO MAYORGA", "TENIENTE RICARDO SALAS", "TENIENTE RICHARD QUIJADA", "TENIENTE ROGER SÁNCHEZ", "TENIENTE TANISHKA CONEY", "TENIENTE ÁLVARO SÁNCHEZ", "SUBTENIENTE AGAPITO RODRÍGUEZ", "SUBTENIENTE AIMETH GARCIA", "SUBTENIENTE ALBERTO DELGADO", "SUBTENIENTE ANTONIO MUDARRA", "SUBTENIENTE CHARLIE RODRIGUEZ", "SUBTENIENTE CRISTIAN DIAZ", "SUBTENIENTE DIANA RODRIGUEZ", "SUBTENIENTE DIVINIA CARREÑO", "SUBTENIENTE DÍDIMO CABALLERO", "SUBTENIENTE EDGAR CUBILLA", "SUBTENIENTE EDWARD GONZALEZ", "SUBTENIENTE ERIC SALDAÑA", "SUBTENIENTE ERIC TEJADA", "SUBTENIENTE ESTEBAN ORTEGA", "SUBTENIENTE EURIBIADES GONZÁLEZ", "SUBTENIENTE FEDERICO MARTINEZ", "SUBTENIENTE FERNANDO TAMAYO", "SUBTENIENTE FRANK GARCIA", "SUBTENIENTE GLORIA MADRID", "SUBTENIENTE HILARIO CARPINTERO", "SUBTENIENTE IRVING PINILLA", "SUBTENIENTE ISMAEL SAMUDIO", "SUBTENIENTE JAVIER CIANCA", "SUBTENIENTE JEAN GONZÁLEZ", "SUBTENIENTE JEANNETTE FRANCO", "SUBTENIENTE JESUS BATISTA", "SUBTENIENTE JHONY MORALES", "SUBTENIENTE JONATHAN PINEDA", "SUBTENIENTE JOSE BARSALLO", "SUBTENIENTE JOSE CORELLA", "SUBTENIENTE JOSÉ TRUJILLO", "SUBTENIENTE JUAN CHACÓN", "SUBTENIENTE JUAN CORPAS", "SUBTENIENTE LUIS CONTRERAS", "SUBTENIENTE LUIS DOMINGUEZ", "SUBTENIENTE LUIS TUÑON", "SUBTENIENTE MANUEL CAMARENA", "SUBTENIENTE MANUEL LYNCH", "SUBTENIENTE MARIA VERGARA", "SUBTENIENTE MELVIN FARRAGUTA", "SUBTENIENTE MICHAEL MORALES", "SUBTENIENTE MIGUEL CAMACHO", "SUBTENIENTE MOISES BOTACIO", "SUBTENIENTE OSCAR DEGRACIA", "SUBTENIENTE OSCAR MORENO", "SUBTENIENTE OSCAR VALENCIA", "SUBTENIENTE PEDRO TORRES", "SUBTENIENTE REYNALDO DE LEON", "SUBTENIENTE SABI DRAYTON", "SUBTENIENTE VICTOR MONTILLA", "SUBTENIENTE WILSON VILLARREAL", "SUBTENIENTE YARELYS HURTADO", "SUBTENIENTE YARIELA CAMPOS", "SARGENTO 1º ALADINO GALLARDO", "SARGENTO 1º ALBERTO RODRIGUEZ", "SARGENTO 1º AURELIO MARCIAGA", "SARGENTO 1º AXEL MONRROY", "SARGENTO 1º BIENVENIDO SAMANIEGO", "SARGENTO 1º CARLOS CASTILLO", "SARGENTO 1º CATALINA MORALES", "SARGENTO 1º CESAR FUENTES", "SARGENTO 1º DELIA JOVANE", "SARGENTO 1º EDGAR LARA", "SARGENTO 1º EDGAR LOPEZ", "SARGENTO 1º EDILBERTO CASTILLO", "SARGENTO 1º EDISON CEDEÑO", "SARGENTO 1º ERICK SANCHEZ", "SARGENTO 1º FELIX SAMUDIO", "SARGENTO 1º FERNANDO GONZÁLEZ", "SARGENTO 1º FRANCISCO MITRE", "SARGENTO 1º FRANKLIN RODRIGUEZ", "SARGENTO 1º GISELLE ARAUZ", "SARGENTO 1º GLORIA ARBOLEDA", "SARGENTO 1º HECTOR MEREL", "SARGENTO 1º HERMÓGENES SANJUR", "SARGENTO 1º JOAO HARRISON", "SARGENTO 1º LUIS FRÍAS", "SARGENTO 1º LUÍS SAAVEDRA", "SARGENTO 1º MAIKEL SAMUDIO", "SARGENTO 1º MAXIMILIANO PARDO", "SARGENTO 1º MIRNA RIVERA", "SARGENTO 1º NODIER RODRIGUEZ", "SARGENTO 1º OLIVER HURTADO", "SARGENTO 1º RIGOBERTO GONZALEZ", "SARGENTO 1º ROBERTO CABALLERO", "SARGENTO 1º ROSA ESPINOZA", "SARGENTO 1º VICTOR NIETO", "SARGENTO 1º YAHAIRA SALAZAR", "SARGENTO 1º YISSEL RODRIGUEZ", "SARGENTO 1º YORLENIS MOSQUERA", "SARGENTO 2º ABDIEL GOBEA", "SARGENTO 2º ABDIEL QUINTERO", "SARGENTO 2º ADOLFO MAURE", "SARGENTO 2º ALBERTO AYALA", "SARGENTO 2º ALEXANDER JIMÉNEZ", "SARGENTO 2º ALEXIS PEREZ", "SARGENTO 2º ALURIS MESSINA", "SARGENTO 2º AMADO SOLIS", "SARGENTO 2º ANA CAMARENA", "SARGENTO 2º ANAIKA SALAZAR", "SARGENTO 2º ANDRÉS GAITAN", "SARGENTO 2º ANTONINA BETHANCOURTH", "SARGENTO 2º ARQUIMEDES BUY", "SARGENTO 2º AUGUSTO DEGRACIA", "SARGENTO 2º BETZAIDA DE LEON", "SARGENTO 2º BIRON PEREZ", "SARGENTO 2º CARLOS BETHANCOURT", "SARGENTO 2º CARLOS CEDEÑO", "SARGENTO 2º CARLOS GONZALEZ", "SARGENTO 2º CARLOS SOTO", "SARGENTO 2º CELFIDA ARJONA", "SARGENTO 2º CESAR PINEDA", "SARGENTO 2º CHRISTIAN ABREGO", "SARGENTO 2º CIBY CANDANEDO", "SARGENTO 2º CLARIZEL REYES", "SARGENTO 2º CLAUDIO ABREGO", "SARGENTO 2º DANIEL GÓMEZ", "SARGENTO 2º DENIS MARTINEZ", "SARGENTO 2º DIANETH GIL", "SARGENTO 2º DIGNA SANCHEZ", "SARGENTO 2º DIOMEDES MARTÍNEZ", "SARGENTO 2º EBELIN CONCEPCION", "SARGENTO 2º EBEN EZER YEE", "SARGENTO 2º EDUARDO CORONADO", "SARGENTO 2º EINAR CACERES", "SARGENTO 2º ELEYDA PACHECO", "SARGENTO 2º ELSY DE BOZO", "SARGENTO 2º ERIC VEGA", "SARGENTO 2º ERNESTO MACHUCA", "SARGENTO 2º FERNANDO JIMÉNEZ", "SARGENTO 2º GERARDO SANTANA", "SARGENTO 2º GREGORIO CARPINTERO", "SARGENTO 2º GRICELDA MARQUEZ", "SARGENTO 2º HUGO RODRIGUEZ", "SARGENTO 2º HÉCTOR PERALTA", "SARGENTO 2º IRVING MEDINA", "SARGENTO 2º IRVING VALENCIA", "SARGENTO 2º ISAAC SANTOS", "SARGENTO 2º ISRAEL ALONZO", "SARGENTO 2º JANE PINZÓN", "SARGENTO 2º JERSSIRI GRAHAM", "SARGENTO 2º JEYSSIRI GRAHAM", "SARGENTO 2º JHON SERRANO", "SARGENTO 2º JINETTE JAÉN", "SARGENTO 2º JOEL ACOSTA", "SARGENTO 2º JOEL MONTENEGRO", "SARGENTO 2º JOEL PINTO", "SARGENTO 2º JOHANA MENDEZ", "SARGENTO 2º JONATHAN GONZALEZ", "SARGENTO 2º JOSE MIRANDA", "SARGENTO 2º JOSUE AYARZA", "SARGENTO 2º JOSUE RIVERA", "SARGENTO 2º JOSÉ CRISOLO", "SARGENTO 2º JOSÉ LOPEZ", "SARGENTO 2º JULIO VALDEZ", "SARGENTO 2º KEVIN MORALES", "SARGENTO 2º LEIDYS GONZÁLEZ", "SARGENTO 2º LEONARDO GUERRERO", "SARGENTO 2º LESLIE ARAUZ", "SARGENTO 2º LESLIE L. CALDERON", "SARGENTO 2º LIANETH CAMARGO", "SARGENTO 2º LUCIO PALACIOS", "SARGENTO 2º LUIS CAMANÑO", "SARGENTO 2º LUIS FERNANDEZ", "SARGENTO 2º LUIS MENDOZA", "SARGENTO 2º LUIS SÁNCHEZ", "SARGENTO 2º LUIS TUGRI", "SARGENTO 2º MANOLO MEJIAS", "SARGENTO 2º MARCO RODRIGUEZ", "SARGENTO 2º MARCOS CHAVEZ", "SARGENTO 2º MARGARITA SALDAÑA", "SARGENTO 2º MARIBEL SAMANIEGO", "SARGENTO 2º MERLY ÁLVAREZ", "SARGENTO 2º MOISÉS BETHANCOURT", "SARGENTO 2º NATIVIDAD CHIRU", "SARGENTO 2º NELSON MORALES", "SARGENTO 2º NICOLAS COYA", "SARGENTO 2º OLIBER MELÉNDEZ", "SARGENTO 2º PEDRO ORTEGA", "SARGENTO 2º RICHARD MONTERREY", "SARGENTO 2º ROLANDO SAMUDIO", "SARGENTO 2º ROMEL KAYS", "SARGENTO 2º RUBEN SANCHEZ", "SARGENTO 2º SANDRA ALMANZA", "SARGENTO 2º SARINA BLANCO", "SARGENTO 2º TÉOFILO GUERRA", "SARGENTO 2º ULISES GOMEZ", "SARGENTO 2º ULISES GÓMEZ", "SARGENTO 2º WILBER SAMUDIO", "SARGENTO 2º WILMER ORTIZ", "SARGENTO 2º YARIBETH ESCUDERO", "SARGENTO 2º YEIMY PÉREZ", "CABO 1º ALEXIS RIVERA", "CABO 1º ALVIN QUINTERO", "CABO 1º ANASTACIO BUITRAGO", "CABO 1º ANDY COFFRE", "CABO 1º ANGELA CENTENO", "CABO 1º ANTONY ARAÚZ", "CABO 1º ARNULFO ABREGO", "CABO 1º BERNABE BARRIA", "CABO 1º BLADIMIR SANTAMARÍA", "CABO 1º BLANER ARAUZ", "CABO 1º CARLOS ESPINOZA", "CABO 1º CHAYANE MIRANDA", "CABO 1º DAMIÁN NAVARRO", "CABO 1º DANILO SMITH", "CABO 1º DAYVIS SANTAMARIA", "CABO 1º DOMINGO ORTIZ", "CABO 1º DONICA PARKER", "CABO 1º EDGAR ARROCHA", "CABO 1º EDGAR MARQUINEZ", "CABO 1º EDGARDO JIMENEZ", "CABO 1º EDUARDO VIVERO", "CABO 1º EDWIN GONZALEZ", "CABO 1º EIVAR MONTEZUMA", "CABO 1º ELMER RODRÍGUEZ", "CABO 1º ELVIS RODRÍGUEZ", "CABO 1º ENOC NORIEGA", "CABO 1º ERICK VALDEZ", "CABO 1º ESILDA MELENDEZ", "CABO 1º FRANCISCO NUÑEZ", "CABO 1º FRANCISCO PEÑALBA", "CABO 1º GERALDINE GONZÁLEZ", "CABO 1º GUSTAVO CASTILLO", "CABO 1º GUSTAVO CUBILLA", "CABO 1º HENRY CORPAS", "CABO 1º ISMAEL PEÑA", "CABO 1º ITAMAR GONZÁLEZ", "CABO 1º JAIRO VALDEZ", "CABO 1º JAVIER GONZÁLEZ", "CABO 1º JEAN AIZPRUA", "CABO 1º JHON RIVERA", "CABO 1º JOHANA VEGA", "CABO 1º JONATHAN DUANEY", "CABO 1º JONATHAN LEZCANO", "CABO 1º JONATHAN MIRANDA", "CABO 1º JORGE ARAUZ", "CABO 1º JOSE MORAN", "CABO 1º JOSE SANCHEZ", "CABO 1º JOSÈ HERNÁNDEZ", "CABO 1º JOSÉ ROOK", "CABO 1º JUAN VÁSQUEZ", "CABO 1º JULIÁN CAMARGO", "CABO 1º KATHERINE AIZPRUA", "CABO 1º KEVIN QUINTERO", "CABO 1º LEONARDO CASASOLA", "CABO 1º LEONEL QUINTERO", "CABO 1º LEOPOLDO SERRANO", "CABO 1º LEYDA GONZÁLEZ", "CABO 1º LUGDYS VALDESPINO", "CABO 1º LUZ ESPINOZA", "CABO 1º MANUEL BECERRA", "CABO 1º MANUEL RUEDA", "CABO 1º MARIA ARAUZ", "CABO 1º MARIA MIRANDA", "CABO 1º MARÍA ARAÚZ", "CABO 1º MAYELA DE LEON", "CABO 1º MELANIE RODRÍGUEZ", "CABO 1º MICHAEL GIIL", "CABO 1º MOISÉS URRIOLA", "CABO 1º MÁXIMA MARTÍNEZ", "CABO 1º NELSON CAMAÑO", "CABO 1º NIEL GONZÁLEZ", "CABO 1º PLACIDO GONZÁLEZ", "CABO 1º RAUL BULTRON", "CABO 1º REMIGIO URRIOLA", "CABO 1º REY LARA", "CABO 1º REYNALDO CORONADO", "CABO 1º TOMAS ALVEO", "CABO 1º VISITACIÓN CARABALLO", "CABO 1º YADIRA AGUILAR", "CABO 1º YASURI QUIROS", "CABO 1º YISVEL GUADAMUZ", "CABO 1º ÁNGEL BALLESTERO", "CABO 1º ÁNGEL JORDÁN", "CABO 2º AGUSTÍN UREÑA", "CABO 2º ANGEL DE CROZ", "CABO 2º ANGEL JORDAN", "CABO 2º ARTURO SÁNCHEZ", "CABO 2º ASHLEY RODRIGUEZ", "CABO 2º ASUNCIÓN SÁNCHEZ", "CABO 2º BRANDON MONTES", "CABO 2º DIONIS HERNÁNDEZ", "CABO 2º DIVINO GULFO", "CABO 2º EDWIN RAMOS", "CABO 2º EILEEN GUTIÉRREZ", "CABO 2º EMELITZA RICHARDSON", "CABO 2º IRVING CATUY", "CABO 2º JERRY G ALLARDO", "CABO 2º JONATHAN GUERRA", "CABO 2º JOSE DEL VALLE", "CABO 2º JOSHUA CABALLERO", "CABO 2º JOSTIN AGUILAR", "CABO 2º JOSÈ HERNÁNDEZ", "CABO 2º LILIBETH CEDEÑO", "CABO 2º LUIS JIMÉNEZ", "CABO 2º RUGGER KAISAMO", "CABO 2º SIMON LUNA", "CABO 2º VALERY VELASQUEZ", "CABO 2º WALTER QUIEL", "AGENTE ALFREDO CARRASCO", "AGENTE ANA RIVERA", "AGENTE ANAVELKIS RIVERA", "AGENTE ANTHONY LOPEZ", "AGENTE ANTONIO PATRICIO", "AGENTE APOLONIO NAVARRO", "AGENTE ARELIS MENDOZA", "AGENTE ARIEL SANCHEZ", "AGENTE DAVID MARTINEZ", "AGENTE DORIAN GREAVES", "AGENTE HÉCTOR CASTILLO", "AGENTE JOSÉ SUIRA", "AGENTE JUAN AIZPUD", "AGENTE LUIS CABALLERO", "AGENTE NELSON GONZALEZ", "M.N.J. ALANIS GUILLEN", "M.N.J. ALDRIK LEE", "M.N.J. ANA QUIJADA", "M.N.J. ANABELIS ALVAREZ", "M.N.J. ANGELICA RODRIGUEZ", "M.N.J. DALILA TREJOS", "M.N.J. DAYANA RANGEL", "M.N.J. FERMIN BROCK", "M.N.J. GABRIEL MOSQUERA", "M.N.J. GERARDO PRICE", "M.N.J. GERMAN ESPINO", "M.N.J. IVETTE GIERHART", "M.N.J. KIMBERLY ORTIZ", "M.N.J. LAURIN DOMINGUEZ", "M.N.J. LISSETH SANCHEZ", "M.N.J. RAQUEL FOULING", "M.N.J. SUANELY EDWARDS", "M.N.J. XENIA DIAZ"]
    lista_maestra_a = ["SELECCIONAR", "ACCIDENTE DE TRÁNSITO", "ACCIDENTES", "ALERTAS", "AMENAZA NATURAL O ANTROPOGÉNICA", "ASUNTOS REL. CON NIÑOS(AS) Y ADOLESCENTES", "DELITO CONTRA EL ORDEN ECONÓMICO", "DELITO CONTRA LA ADM. PÚBLICA", "DELITO CONTRA LA LIBERTAD", "DELITO-CONTRA EL AMBIENTE", "DELITO-CONTRA EL PATRIMONIO ECONÓMICO", "DELITO-CONTRA LA ADM. DE JUSTICIA", "DELITO-CONTRA LA FE PÚBLICA", "DELITO-CONTRA LA HUMANIDAD", "DELITO-CONTRA LA SEGURIDAD COLECTIVA", "DELITO-HOMICIDIO", "DELITO-HURTO", "DELITO-INTEGRIDAD-SEXUAL", "DELITO-LESIONES CONTRA LA LIBERTAD", "DELITO-LESIONES PERSONALES", "DELITO-ORDEN JUR. FLIAR.", "DELITO-ROBO", "FALTA- BOLETAS-OFICIO", "FALTA-ASUNTOS CIVILES", "FALTA-COMUNITARIA Y VECINALES", "FALTA-MEDIDAS PROVISIONALES", "INFORMACIÓN OBTENIDA", "INFRACCIÓN DE TRÁNSITO", "ORDEN PÚBLICO", "OTRAS ALERTAS", "PERSONAS EXÁNIME", "TENTATIVA DE SUICIDIO"]
    lista_maestra_b = ["SELECCIONAR", "A BANCO CON ARMA DE FUEGO", "A LOCAL COMERCIAL", "A PERSONA CON ARMA BLANCA", "A PERSONA CON ARMA DE FUEGO", "A PROPIEDAD", "A RESIDENCIA", "A TURISTA CON ARMA BLANCA", "A TURISTA CON ARMA DE FUEGO", "ABANDONO DE HOGAR", "ACCESORIO DE VEHÍCULO", "ACCIDENTE FERROVIARIO", "ACCIDENTE FERROVIARIO CON VÍCTIMA FATAL", "ACOSO SEXUAL", "ACTIVIDAD COMERCIAL SIN PERMISO", "ACTIVIDADES DE DIVERSIÓN PÚBLICA SIN PERMISO", "ACTOS CONTRA LA INT. Y SEG. CIUDADANA", "ÁEREO", "AGRESIONES FISICAS", "AGRESIONES VERBALES", "ALARMA ACTIVADA", "ALERTA AMBER", "ALTERACIÓN DE LA CONVIVENCIA PACÍFICA", "ALUD", "ANIMALES DOMÉSTICOS", "ANIMALES EN SOLTURA", "APROPIACIÓN INDEBIDA", "ARBOLADO RURAL Y URBANO", "ARTEFACTOS PIROTÉCNICOS", "ASISTENCIA CIUDADANA", "ASUNTOS RELACIONADOS CON SERVIDUMBRES", "ATROPELLO", "ATROPELLO CON VÍCTIMA FATAL", "AVENIDAS ANEGADAS", "BOTÓN DE PÁNICO", "CAÍDA DE ÁRBOL", "CAÍDA DE PERSONA", "CAÍDA DE POSTE ELÉCTRICO", "CAPTURA", "CHOQUE CON OBJETO FIJO", "CHOQUE CON VÍCTIMA FATAL", "CHOQUE DE ALTO IMPACTO", "CHOQUE Y VUELCO", "CIERRE DE VÍA", "CITACIÓN", "COLISIÓN CON VÍCTIMA FATAL", "COLISIÓN DE ALTO IMPACTO", "COLISIÓN MENOR", "COLISIÓN MULTIPLE", "COLISIÓN Y FUGA", "COLISIÓN Y VUELCO", "CON ARMA BLANCA", "CON FRACTURA A PERSONA", "CON FRACTURA A PROPIEDAD", "CON FRACTURA A TURISTA", "CON FRACTURA ACCESORIO DE VEHÍCULO", "CON OBJETO CONTUNDENTE", "CONATO DE INCENDIO", "CONDUCCIÓN", "CONDUCIR BAJO LOS EFECTOS DE ESTUPEFACIENTES", "CONDUCIR DE FORMA DESORDENADA", "CONDUCIR EN ESTADO DE EMBRIAGUEZ COMPROBADA", "CONDUCIR EN VÍA CONTRARIA O", "CONDUCIR POR EL HOMBRO", "CONSTRUCCIÓN SIN PERMISO", "CONSUMO DE LICOR EN VÍA PÚBLICA", "CONTACTO DE FAUNA Y VIDA SILVESTRE", "CONTRA LA MORAL Y BUENAS COSTUMBRES", "CONTRABANDO", "CORRUPCIÓN DE NIÑOS(AS) - ADOLESCENTES", "DAÑO A LA PROP. PRIVADA", "DAÑO A LA PROP. PÚBLICA", "DAÑOS U OCUPACIÓN DE LA PROPIEDAD", "DE VEHÍCULO", "DE VEHÍCULO", "DE VEHÍCULO CON ARMA BLANCA", "DE VEHÍCULO CON ARMA DE FUEGO", "DECOMISO ACCESORIO DE ARMA DE FUEGO", "DERRAME DE FLUIDO BIOLÓGICO O QUÍMICO", "DERRAPE DE MOTORIZADO", "DERRAPE DE MOTORIZADO CON VÍCTIMA FATAL", "DERRUMBE", "DESATENDER SEÑALES", "DESLIZAMIENTO", "DETONACIONES", "EJERCICIO ILEGAL DE UNA PROFESIÓN", "EMITIR GASES, RUIDOS O SONIDOS EXCESIVOS", "EN CIRCUNSTANCIAS ESPECIALMENTE DIFÍCILES", "ESTAFA", "ESTAFA SIMPLE", "EVASIÓN", "EVASIÓN DE CENTRO PENAL", "EXCESO DE PASAJEROS", "EXTORSIÓN", "FALSIFICACIÓN DE DOCUMENTOS", "FALSIFICACIÓN DE MONEDAS", "FETO ENCONTRADO", "FILTRACIÓN DE AGUA", "FRAUDE", "GIRAR EN FORMA DE U SOBRE LA VÍA", "HACER COMPETENCIA DE VELOCIDAD (REGATAS)", "HALLAZGO DE ARMA DE FUEGO", "HALLAZGO DE CADÁVER", "HALLAZGO DE DROGAS", "INCENDIO", "INCENDIO - DE VEHÍCULO", "INCENDIO - ESTRUCTURA", "INCENDIO DE DESECHOS NO ORGÁNICOS", "INCENDIO DE MASA VEGETAL", "INCUMPLIMIENTO DE PRÉSTAMO O SERVICIO", "INRRESPETO A LA AUTORIDAD", "INTENTO", "INTENTO A PERSONA", "INTENTO DE VEHÍCULO", "INTENTO DE VIOLACIÓN", "INUNDACIÓN", "INVIOLABILIDAD DEL DOMICILIO", "JUEGOS DE AZAR", "LANZAMIENTO POR INTRUSO", "LESIONES AUTOINFRIGIDAS", "LIBERTAD VIGILADA", "LICENCIA INADECUADA", "LUCES INADECUADAS", "MALTRATO AL ADULTO MAYOR", "MALTRATO DE NIÑOS(AS)-ADOLESCENTES", "MANIFESTACIÓN O PIQUETEO", "MARCHA", "MEDIDA CAUTELAR PATRIMONIAL", "MOLESTIAS O DAÑOS POR ANIMALES DOMÉSTICOS", "MUERTE ACCIDENTAL", "MUERTE NATURAL", "MUERTE POR INMERSIÓN", "MUERTE POR SUSPENSIÓN", "NAUFRAGIO", "NEGARSE A DETENER EL VEHÍCULO", "NEGARSE A REALIZAR LA PRUEBA DE ALCOHOLEMIA", "NO PORTAR DOCUMENTO DE IDENTIDAD PERSONAL", "NO PORTAR LICENCIA DE CONDUCIR", "NUNCA HA SACADO LICENCIA", "OBSTRUCCIÓN DE LA LABOR POLICIAL", "OBSTRUCCIÓN DE LA VÍA PÚBLICA", "OTRAS", "PAPEL AHUMADO EN TONO O LUGAR NO AUTORIZADO", "PASTIZALES", "PATRIMONIO HISTÓRICO DE LA NACIÓN", "PECUARIO", "PENSIONES ALIMENTICIAS", "PERSONA CON PROBLEMAS MENTALES", "PERSONA EN ACTITUD INUSUAL", "PERSONA ENCERRADA O ATRAPADA", "PERSONA EXTRAVIADA", "PERSONA O VEHÍCULO CON ARMA DE FUEGO", "PERSONA O VEHÍCULO CON DROGA", "PERSONA SIN TECHO", "PERSONA TENDIDA EN EL PAVIMENTO O HERBAZAL", "POLICÍA INVOLUCRADO EN CASO", "POR ACTO INFRACTOR", "PORNOGRAFÍA NIÑOS(AS) - ADOLESCENTES", "PORTAR PLACA CON DISEÑO DIFERENTE A LA OFICIAL", "PRIVACIÓN DE LIBERTAD", "PROCESOS DE DESALOJO", "PROSTITUCIÓN NIÑOS(AS) - ADOLESCENTES", "PROVOCACIONES O AMAGOS", "PUNTO DE CONTROL", "PUNTO DE OBSERVACIÓN", "QUEBRANTAMIENTO DE BOLETA DE PROTECCIÓN", "QUEMA DE BASURA", "REALIZAR GIRO PROHIBIDO", "REMOLCAR OTRO VEHÍCULO SIN LAS DEBIDAS MEDIDAS DE SEGURIDAD", "RIÑA O PELEA", "SIMPLE", "SIMPLE A PERSONA", "SIMPLE A PROPIEDAD", "SIMPLE DE VEHÍCULO", "SISMO", "SOBORNO-CORRUPCIÓN A SERVIDORES PÚBLICOS", "SUBROGADO PENAL", "SUPUESTA VENTA DE DROGAS", "SUPUESTA VINCULACIÓN A DELITO", "SUPUESTAS DETONACIONES", "SUPUESTO CONSUMO DE DROGAS", "SUPUESTO INTERCAMBIO DE DISPAROS", "SUSTRACCIÓN DE MENORES DE EDAD", "TRÁFICO DE MENORES DE EDAD", "TRÁFICO ILICITO DE INMIGRANTES", "TRÁFICO Y RECESIÓN DE COSAS PROVENIENTE DEL DELITO", "TRANSPORTE EN VEHÍCULO NO AUTORIZADO", "TRASLADO A SALA DE ATENCIÓN CIUDADANA.", "TRATA DE PERSONAS", "TSUNAMI", "TURBA", "URGENCIAS MÉDICAS", "USURPACIÓN", "VEHÍCULO ABANDONADO", "VEHÍCULO DE VALORES CON DESPERFECTO MECÁNICO", "VEHÍCULO MAL ESTACIONADO", "VEHÍCULO SIN PLACA", "VEHÍCULO SOSPECHO", "VENTA DE LICOR", "VENTA DE LICOR A MENORES", "VERIFICACIÓN A HOTELES Y CASINOS", "VERIFICACIÓN DE AERONAVES", "VERIFICACIÓN DE BANCOS Y CAJEROS", "VERIFICACIÓN DE BOMBAS DE COMBUSTIBLES", "VERIFICACIÓN DE CANCHAS Y CAMPOS DEPORTIVOS", "VERIFICACIÓN DE CENTROS EDUCATIVOS", "VERIFICACIÓN DE EMBARCACIONES O LANCHAS", "VERIFICACIÓN DE FAUNA DOMÉSTICA", "VERIFICACIÓN DE FINCAS", "VERIFICACIÓN DE LAVA AUTOS", "VERIFICACIÓN DE MOTOS", "VERIFICACIÓN DE PLAYAS O RÍOS", "VIDA SILVESTRE", "VIOLACIÓN", "VIOLENCIA DOMÉSTICA", "VOLANTEO", "VUELCO", "VUELCO CON VÍCTIMA FATAL"]
    lista_pos = ["SELECCIONAR", "APOYO A VEHICULO DE VALORES DESPERFECTOS", "APOYO AL CIUDADANO", "APOYO AL CIUDADANO BRINDAR SEGURIDAD A UNA PROSECION", "APOYO AL CIUDADANO CRUCE DE PEATÓN", "APOYO AL CIUDADANO PARA REPARAR VEHÍCULO", "APOYO AL CIUDADANO RESCATE DE PERSONA", "APREHENSIÓN DE MENOR POR ALERTA DE CUSTODIA", "ARMA DE FUEGO - DECOMISO - ESCOPETA", "ARMA DE FUEGO - DECOMISO - FUSIL", "ARMA DE FUEGO - DECOMISO - RIFLE", "ARMA DE FUEGO - DECOMISO - PISTOLA", "ARMA DE FUEGO - DECOMISO - REVOLVER", "ARMA DE FUEGO - HALLAZGO - ESCOPETA", "ARMA DE FUEGO - HALLAZGO - FUSIL", "ARMA DE FUEGO - HALLAZGO - PISTOLA", "ARMA DE FUEGO - HALLAZGO - REVOLVER", "ARMA DE FUEGO - REPLICA DECOMISO", "APOYO AL CIUDADANO RESCATE DE EMBARCACION", "ARMA DE FUEGO - REPLICA HALLAZGO", "ARTICULO DE DUDOSA PROCEDENCIA", "ARTICULO RECUPERADOS", "ATENCIÓN DE ATROPELLO", "ATENCIÓN DE ATROPELLO CON VICTIMA FATAL", "ATENCIÓN DE CAIDA DE VEHICULO EN LA CUNETA", "ATENCIÓN DE CHOQUE CON OBJETO FIJO", "ATENCIÓN DE COLISIÓN DE ALTO IMPACTO", "ATENCIÓN DE COLISIÓN CON VÍCTIMA FATAL", "ATENCIÓN DE COLISIÓN MENOR", "ATENCIÓN DE COLISIÓN MULTIPLE", "ATENCIÓN DE COLISION Y VUELCO", "ATENCIÓN DE DERRAME DE COMBUSTIBLE", "ATENCIÓN DE DERRAPE DE MOTORIZADO", "ATENCIÓN DE DERRAPE DE MOTORIZADO CON VÍCTIMA FATAL", "ATENCIÓN DE TRIPLE COLISIÓN", "ATENCIÓN DE VUELCO", "ATENCIÓN PREHOSPITALARIA BCBPA", "ATENCIÓN PREHOSPITALARIA CSS", "ATENCIÓN PREHOSPITALARIA MINSACAPSI", "ATENCIÓN PREHOSPITALARIA PRIVADA", "ATENCIÓN PREHOSPITALARIA POLICÍA NACIONAL", "ATENCIÓN PREHOSPITALARIA SUME 911", "CIUDADANO CAPTURADO POR ALERTA PENITENCIARIA", "CIUDADANO APREHENDIDO", "CIUDADANO APREHENDIDO POR INVIOLABILIDAD DEL DOMICILIO", "CIUDADANO APREHENDIDO POR LIBERTAD VIGILADA", "CIUDADANO APREHENDIDO CON ACCESORIO DE ARMA DE FUEGO", "CIUDADANO APREHENDIDO POR SUPUESTA VINCULACIÓN A DELITO", "CIUDADANO APREHENDIDO POR SUBROGADO PENAL", "CIUDADANO APREHENDIDO POR PRIVACIÓN DE LIBERTAD", "CIUDADANO APREHENDIDO POR ESTAFA SIMPLE", "CIUDADANO APREHENDIDO POR INTENTO DE VIOLACIÓN", "CIUDADANO APREHENDIDO POR MALTRATO DE NIÑOS(AS)-ADOLESCENTES", "CIUDADANO APREHENDIDO POR AGRESIONES FISICAS", "CIUDADANO APREHENDIDO POR AGRESIONES VERBALES", "CIUDADANO APREHENDIDO POR QUEBRANTAMIENTO DE BOLETA DE PROTECCIÓN", "CIUDADANO APREHENDIDO POR LESIONES PERSONALES CON ARMA BLANCA", "CIUDADANO APREHENDIDO POR FALSIFICACIÓN DE DOCUMENTOS", "CIUDADANO APREHENDIDO POR FALSIFICACIÓN DE MONEDAS", "CIUDADANO APREHENDIDO POR NO PORTAR DOCUMENTO DE IDENTIDAD PERSONAL", "CIUDADANO APREHENDIDO POR DAÑO A LA PROP. PRIVADA", "CIUDADANO APREHENDIDO POR ALTERACIÓN DE LA CONVIVENCIA PACÍFICA", "CIUDADANO APREHENDIDO POR RIÑA O PELEA", "CIUDADANO APREHENDIDO POR CONSUMO DE LICOR EN VÍA PÚBLICA", "CIUDADANO APREHENDIDO POR VIOLENCIA DOMÉSTICA", "CIUDADANA APREHENDIDA POR VIOLENCIA DOMÉSTICA", "CIUDADANO APREHENDIDO CON SUSTANCIAS ILÍCITAS", "CIUDADANO APREHENDIDO POR LESIONES PERSONALES", "CIUDADANO APREHENDIDO POR OFICIO DE CAPTURA", "CIUDADANO APREHENDIDO POR OFICIO DE CONDUCCIÓN", "CIUDADANO APREHENDIDO POR HURTO A PROPIEDAD", "CIUDADANO APREHENDIDO POR HURTO", "CIUDADANO APREHENDIDO POR INTENTO DE HURTO", "CIUDADANO APREHENDIDO POR HURTO DE ACCESORIO DE VEHÍCULO", "CIUDADANO APREHENDIDO POR HURTO A LOCAL COMERCIAL", "CIUDADANO APREHENDIDO POR HURTO SIMPLE A PERSONA", "CIUDADANO APREHENDIDO POR HURTO SIMPLE A PROPIEDAD", "CIUDADANO APREHENDIDO POR HURTO A RESIDENCIA", "CIUDADANO APREHENDIDO POR HURTO DE VEHÍCULO", "CIUDADANO APREHENDIDO POR ROBO A PERSONA CON ARMA DE FUEGO", "CIUDADANO APREHENDIDO POR ROBO A PROPIEDAD", "CIUDADANO APREHENDIDO POR ROBO A LOCAL COMERCIAL", "CIUDADANO APREHENDIDO POR ROBO SIMPLE A PERSONA", "CIUDADANO APREHENDIDO POR ROBO SIMPLE (CARTERISTA)", "CIUDADANO APREHENDIDO POR ROBO DE VEHÍCULO (ALERTA TEMPRANA)", "CIUDADANO APREHENDIDO CON ARMA BLANCA", "CIUDADANO APREHENDIDO CON ARMA DE FUEGO", "CIUDADANO NOTIFICADO POR OFICIO DE CITACIÓN", "CIUDADANO APREHENDIDO POR EVASIÓN DE CENTRO PENAL", "COORDINACIÓN CON CASA DE JUSTICIA Y PAZ", "COORDINACIÓN CON ALCALDÍA MUNICIPAL", "COORDINACIÓN CON ATENCIÓN PRIMARIA", "DECOMISO DE ARTICULOS PROHIBIDOS", "DECOMISO DE CAJETILLAS CIGARRILLOS", "HALLAZGO DE SUSTANCIA ILÍCITA", "DECOMISO DE SUSTANCIA ILÍCITA", "EXTINCIÓN DE INCENDIO", "EXTINCIÓN DEL CONATO DE INCENDIO", "INFRACCIÓN POR CEDER EL MANEJO A PERSONA NO AUTORIZADA", "INFRACCIÓN POR CONDUCIR A VELOCIDAD SUPERIOR AL LIMITE", "INFRACCIÓN POR CONDUCIR CON ALIENTO ALCOHÓLICO", "INFRACCIÓN POR CONDUCIR DE FORMA DESORDENADA", "INFRACCIÓN POR CONDUCTOR EN ESTADO DE EMBRIAGUEZ COMPROBADO", "INFRACCIÓN POR CONDUCTOR EN ESTADO ETILICO", "INFRACCIÓN POR EMITIR GASES, RUIDOS O SONIDOS EXCESIVOS", "INFRACCIÓN POR DAÑO A LA PROPIEDAD", "INFRACCIÓN POR DESATENDER LINEAS DE NO PARE, PASO PEATONAL E INDICACIONES DEL", "INFRACCIÓN POR CONDUCIR POR EL CARRIL INDEBIDO", "INFRACCIÓN POR NEGARSE A HACERSE LA PRUEBA DE ALCOHOLEMIA", "INFRACCIÓN POR DESATENDER SEÑALES", "INFRACCIÓN POR HABLAR POR TELÉFONO CELULAR AL CONDUCIR", "INFRACCIÓN POR LICENCIA NO ADECUADA AL VEHICULO", "INFRACCIÓN POR LUCES INADECUADAS", "INFRACCIÓN POR CONDUCIR SIN CHALECO REFLECTIVO", "INFRACCIÓN NUNCA HA SACADO LICENCIA", "INFRACCIÓN POR NO PORTAR LICENCIA DE CONDUCIR", "INFRACCIÓN POR NO UTILIZAR EL CINTURÓN DE SEGURIDAD", "INFRACCIÓN POR PAPEL AHUMADO EN TONO O LUGAR NO AUTORIZADO", "INFRACCIÓN POR PASAR SEMÁFORO EN LUZ ROJA", "INFRACCIÓN POR POLIZA VENCIDA", "INFRACCIÓN POR PORTAR PLACA CON DISEÑO DIFERENTE A LA OFICIAL", "INFRACCIÓN POR PRESTAR EL SERVICIO EN RUTA DISTINTA A LA ESTABLECIDA", "INFRACCIÓN POR PRESTAR SERVICIO DE TRÁNSPORTE PÚBLICO EN VEHÍCULO NO AUTORIZADO", "INFRACCIÓN POR REALIZAR GIROS PROHIBIDOS", "INFRACCIÓN POR SIN CONDICIONES ADECUADAS DE SEGURIDAD", "INFRACCIÓN POR NEGARSE A DETENER EL VEHÍCULO", "INFRACCIÓN POR SIN EQUIPOS DE SEGURIDAD", "INFRACCIÓN POR CIRCULAR EN VÍA CONTRARIA", "INFRACCIÓN POR TRANSPORTAR EXESO DE PASAJERO", "INFRACCIÓN POR VEHÍCULOS DE TRANSPORTE PÚBLICO Y COMERCIAL SIN IDENTIFICACIÓN", "INFRACCIÓN POR VEHICULO CON LUCES NO ADECUADAS", "INFRACCIÓN POR VEHÍCULO SIN CINTA REFLECTIVA", "INFRACCIÓN POR VEHÍCULOS MAL ESTACIONADOS", "INFRACCIÓN POR REMOLCAR OTRO VEHÍCULO SIN LAS DEBIDAS MEDIDAS DE SEGURIDAD", "MENOR INFRACTOR POR HURTO", "MENOR INFRACTOR POR ROBO", "PROVEEDOR", "INFRACCIÓN POR LICENCIA DE CONDUCIR VENCIDA", "VEHÍCULO SOSPECHOSO", "RECUPERACIÓN DE MENOR EVADIDO", "REMOCIÓN DE VEHÍCULO EN GRÚA", "RESCATE DE ANIMAL DOMESTICO", "RESCATE DE MENOR POR ALERTA AMBER", "RESCATE DE MENOR POR RIEGO SOCIAL", "RESCATE DE PERSONA", "RESCATE DE VIDA Y FAUNA SILVESTRE", "RESTABLECIMIENTO DE LA SEGURIDA VÍAL", "RESTITUCIÓN DE PROPIEDAD EXTRAVIADA", "TRASLADO A HOSPITAL", "TRASLADO A HOSPITAL POR SUME 911", "TRASLADO A HOSPITAL POR BCBPA", "TRASLADO A HOSPITAL POR SERV. PRIVADO", "TRASLADO A HOSPITAL POR POLICÍA NACIONAL", "TRASLADO A HOSPITAL POR CSS", "VEHÍCULO RECUPERADO", "VEHÍCULO RECUPERADO POR SECUESTRO JUDICIAL DE BIENES", "VEHÍCULO RECUPERADO POR APROPIACIÓN INDEBIDA", "VEHÍCULO RECUPERADO POR HURTO (ALERTA TEMPRANA)", "VEHÍCULO RECUPERADO POR ROBO (ALERTA TEMPRANA)", "VEHÍCULO RECUPERADO POR OFICIO DE HURTO", "VEHÍCULO RECUPERADO POR OFICIO DE ROBO"]

    # --- 6. BARRA LATERAL (SIDEBAR) ---
    with st.sidebar:
        if st.session_state.get("autenticado", False):
            st.write(f"👤 Usuario: **{st.session_state.get('usuario_actual', 'Usuario')}** (`{st.session_state.get('rol_actual', 'INVITADO')}`)")
            
            st.subheader("🕒 Hora Actual")
            import streamlit.components.v1 as components
            components.html(
                """
                <div id="reloj" style="font-size: 24px; font-weight: bold; color: #F4FF00;"></div>
                <script>
                    function actualizarReloj() {
                        const ahora = new Date();
                        const opciones = { timeZone: 'America/Panama', hour12: false, hour: '2-digit', minute:'2-digit', second:'2-digit' };
                        document.getElementById('reloj').innerText = ahora.toLocaleTimeString('es-PA', opciones);
                    }
                    setInterval(actualizarReloj, 1000);
                    actualizarReloj();
                </script>
                """, height=40
            )
            
            st.divider()
            st.subheader("Modo de Operación")
            
            if st.button("📝 Nuevo", use_container_width=True):
                st.session_state.modo_pantalla = "NUEVO"
                st.session_state.caso_editar = None
                st.session_state.lat_f = ""
                st.session_state.lon_f = ""
                st.session_state.form_key += 1
                registrar_actividad(st.session_state.usuario_actual, "CAMBIO_MODO", "NUEVO", "Modo Nuevo activado", evitar_duplicado=False)
                st.rerun()
                
            if st.button("✏️ Editar", use_container_width=True):
                st.session_state.modo_pantalla = "EDICION"
                registrar_actividad(st.session_state.usuario_actual, "CAMBIO_MODO", "EDICION", "Modo Edición activado", evitar_duplicado=False)
                st.rerun()

            # --- CHAT OPERATIVO Y MONITOR CON BOTÓN ACTUALIZAR MANUAL (DEBAJO DE EDITAR, ARRIBA DE CERRAR SESIÓN) ---
            st.divider()
            st.subheader("💬 Chat Operativo C.O.N - C5")

            @st.fragment
            def monitor_actividad_y_mensajes_manual():
                if st.button("🔄 Actualizar", key="btn_actualizar_manual_sb", use_container_width=True):
                    pass

                sesiones_activas = {}
                llenando_en_otra_maquina = {}

                if hoja_actividad:
                    try:
                        filas_act = hoja_actividad.get_all_values()
                        for fila in filas_act[1:][-120:]:
                            if len(fila) < 3:
                                continue
                            f_hora, f_usr, f_evt = fila[0].strip(), fila[1].strip(), fila[2].strip()
                            f_mod = fila[3].strip() if len(fila) > 3 else ""
                            f_det = fila[4].strip() if len(fila) > 4 else ""
                            if not f_usr:
                                continue

                            if f_evt == "INICIO_SESION":
                                sesiones_activas[f_usr] = f"{f_hora} ({f_mod or 'NUEVO'})"
                                if f_usr in llenando_en_otra_maquina:
                                    del llenando_en_otra_maquina[f_usr]
                            elif f_evt == "CERRAR_SESION":
                                if f_usr in sesiones_activas:
                                    del sesiones_activas[f_usr]
                                if f_usr in llenando_en_otra_maquina:
                                    del llenando_en_otra_maquina[f_usr]
                            elif f_evt == "LLENANDO_DATOS":
                                sesiones_activas[f_usr] = f"{f_hora} ({f_mod})"
                                llenando_en_otra_maquina[f_usr] = f"{f_mod} - {f_det} [{f_hora}]"
                            elif f_evt in ("GUARDADO_NUEVO", "ACTUALIZADO_EDICION"):
                                sesiones_activas[f_usr] = f"{f_hora} ({f_mod})"
                                if f_usr in llenando_en_otra_maquina:
                                    del llenando_en_otra_maquina[f_usr]
                    except Exception:
                        st.caption("⚠️ Cuota de lectura temporal; pulse Actualizar en 1 min.")

                otros_llenando = {
                    u: info for u, info in llenando_en_otra_maquina.items()
                    if u != st.session_state.get("usuario_actual")
                }

                if otros_llenando:
                    items_llenando = "<br>".join([f"• <b>{u}</b>: {info}" for u, info in otros_llenando.items()])
                    st.markdown(
                        f"<div style='padding:8px; margin-bottom:8px; border-radius:8px; border:1px solid #facc15; background:rgba(120,53,15,0.35); font-size:12px; color:#fef08a;'>"
                        f"<b>✍️ Llenando datos en otra máquina:</b><br>{items_llenando}"
                        f"</div>",
                        unsafe_allow_html=True
                    )
                else:
                    st.markdown(
                        "<div style='padding:6px 8px; margin-bottom:8px; border-radius:8px; border:1px solid rgba(0,212,255,0.25); background:rgba(15,23,42,0.45); font-size:12px; color:#94a3b8;'>"
                        "✍️ Sin otro usuario llenando datos en otra máquina."
                        "</div>",
                        unsafe_allow_html=True
                    )

                if sesiones_activas:
                    lista_ses = ", ".join([f"<b>{u}</b>" for u in sesiones_activas.keys()])
                    st.markdown(
                        f"<div style='padding:6px 8px; margin-bottom:8px; border-radius:8px; border:1px solid rgba(56,189,248,0.3); background:rgba(15,23,42,0.45); font-size:12px; color:#e2e8f0;'>"
                        f"🟢 <b>Sesiones iniciadas:</b> {lista_ses}"
                        f"</div>",
                        unsafe_allow_html=True
                    )

                if not hoja_chat:
                    st.warning("No se pudo conectar con CHAT_C5 en Google Sheets.")
                else:
                    try:
                        filas_chat = hoja_chat.get_all_values()
                    except Exception:
                        filas_chat = []

                    mensajes_recientes = filas_chat[1:][-20:] if len(filas_chat) > 1 else []

                    chat_html = ""
                    if mensajes_recientes:
                        for fila in mensajes_recientes:
                            f_hora = fila[0] if len(fila) > 0 else ""
                            f_usr = fila[1] if len(fila) > 1 else "USUARIO"
                            f_mod = fila[2] if len(fila) > 2 else ""
                            f_msg = fila[3] if len(fila) > 3 else ""
                            chat_html += (
                                f"<div style='margin-bottom:6px; padding:6px 8px; border-left:3px solid #00d4ff; background:rgba(15,23,42,0.65); border-radius:4px;'>"
                                f"<span style='color:#38bdf8; font-weight:bold; font-size:11px;'>{f_usr}</span> "
                                f"<span style='color:#94a3b8; font-size:10px;'>[{f_mod} | {f_hora}]</span><br>"
                                f"<span style='color:#f1f5f9; font-size:12px;'>{f_msg}</span>"
                                f"</div>"
                            )
                    else:
                        chat_html = "<span style='color:#64748b; font-size:12px;'>Aún no hay mensajes en CHAT_C5.</span>"

                    st.markdown(
                        f"<div style='height:170px; overflow-y:auto; padding:8px; border:1px solid rgba(0,212,255,0.3); border-radius:8px; background:rgba(10,15,25,0.55); margin-bottom:8px;'>{chat_html}</div>",
                        unsafe_allow_html=True
                    )

            monitor_actividad_y_mensajes_manual()

            if hoja_chat:
                with st.form(f"form_chat_c5_sb_{st.session_state.chat_key}", clear_on_submit=True):
                    nuevo_mensaje = st.text_input("Escribir mensaje al turno / centro de mando:", placeholder="Escribe un reporte o coordinación...")
                    enviar_msg = st.form_submit_button("Enviar Mensaje", use_container_width=True)

                    if enviar_msg:
                        if nuevo_mensaje.strip():
                            try:
                                hoja_chat.append_row([
                                    hora_panama_str(),
                                    st.session_state.get("usuario_actual", "USUARIO"),
                                    st.session_state.get("modo_pantalla", "NUEVO"),
                                    nuevo_mensaje.strip().upper()
                                ])
                                st.session_state.chat_key += 1
                                st.rerun()
                            except Exception as e:
                                st.error(f"Error al enviar mensaje: {e}")
            
            st.divider()
            if st.button("Cerrar Sesión", use_container_width=True):
                registrar_actividad(st.session_state.usuario_actual, "CERRAR_SESION", st.session_state.modo_pantalla, "Sesión cerrada", evitar_duplicado=False)
                st.session_state.autenticado = False
                st.session_state.usuario_actual = None
                st.session_state.rol_actual = "INVITADO"
                st.rerun()

    # --- FUNCIÓN DEL REGISTRO PRINCIPAL ---
    def render_registro_principal():
        datos_cargados = {}
        
        if st.session_state.modo_pantalla == "EDICION":
            st.info("✏️ **MODO EDICIÓN ACTIVADO:** Ingrese el ID y cargue el caso para ver su reporte y editarlo abajo.")
            
            col_busq, col_preview = st.columns([1, 2])
            
            with col_busq:
                id_busqueda = st.text_input("Ingrese el ID del caso a editar:")
                if st.button("🔍 Cargar Datos al Formulario"):
                    if id_busqueda.strip():
                        try:
                            respuesta = supabase.table("con_c5_datos_positivos").select("*").eq("id", id_busqueda).execute()
                            if respuesta.data:
                                st.session_state.caso_editar = respuesta.data[0]
                                st.session_state.form_key += 1
                                registrar_actividad(st.session_state.usuario_actual, "LLENANDO_DATOS", "EDICION", f"Editando ID {id_busqueda}", evitar_duplicado=False)
                                st.success(f"Caso {id_busqueda} cargado.")
                                st.rerun()
                            else:
                                st.error("No encontrado.")
                                st.session_state.caso_editar = None
                        except Exception as e:
                            st.error(f"Error: {e}")
            
            with col_preview:
                st.markdown('<p style="font-size: 14px; font-weight: 600; color: white; margin-bottom: 6px;">📄 Reporte / Narrativa Original del Caso</p>', unsafe_allow_html=True)
                
                narrativa_previa = ""
                if st.session_state.get('caso_editar'):
                    narrativa_previa = st.session_state.caso_editar.get("NARRATIVA", "")
                
                st.markdown(
                    f"""
                    <div style="background-color: rgba(15, 23, 42, 0.6); border: 1px solid rgba(0, 212, 255, 0.3); border-radius: 8px; padding: 10px; color: #cbd5e1; font-size: 13px; height: 110px; overflow-y: auto;">
                        {narrativa_previa if narrativa_previa else '<span style="color: #64748b;">(La narrativa aparecerá aquí al cargar el caso...)</span>'}
                    </div>
                    """, 
                    unsafe_allow_html=True
                )
                        
            if st.session_state.get('caso_editar'):
                datos_cargados = st.session_state.caso_editar
                
        @st.fragment
        def seccion_mapa():
            m = folium.Map(location=[8.9824, -79.5199], zoom_start=12)
            folium.TileLayer(tiles='https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}', attr='Google', name='Hybrid').add_to(m)
            m.add_child(folium.LatLngPopup())

            map_data = st_folium(
                m,
                height=500,
                width=1400,
                key=f"map_{st.session_state.modo_pantalla}_{st.session_state.form_key}",
                returned_objects=["last_clicked"]
            )

            if map_data and map_data.get('last_clicked'):
                lat_click = map_data['last_clicked']['lat']
                lng_click = map_data['last_clicked']['lng']
                if lat_click != 8.9824 and lng_click != -79.5199:
                    st.session_state.lat_f = lat_click
                    st.session_state.lon_f = lng_click
                    registrar_actividad(st.session_state.usuario_actual, "LLENANDO_DATOS", st.session_state.modo_pantalla, "Capturando coordenadas en mapa")

            lat_val = st.session_state.lat_f if st.session_state.lat_f else datos_cargados.get("LATITUD", "")
            lon_val = st.session_state.lon_f if st.session_state.lon_f else datos_cargados.get("LONGITUD", "")

            col_a, col_b = st.columns(2)
            col_a.text_input("Latitud capturada", value=lat_val, disabled=True)
            col_b.text_input("Longitud capturada", value=lon_val, disabled=True)

        seccion_mapa()

        st.divider()
        idx_modo = 0 if datos_cargados.get("MODO", "PREVENTIVO") == "PREVENTIVO" else 1
        modo = st.radio("SELECCIONE EL TIPO DE REGISTRO:", ["PREVENTIVO", "POSITIVO"], index=idx_modo, horizontal=True)
        st.divider()

        @st.fragment
        def seccion_ubicacion_y_tiempos():
            st.subheader("📍 Ubicación Geográfica y Recursos")
            col_loc1, col_loc2, col_loc3 = st.columns(3)

            prov_cargada = datos_cargados.get("PROVINCIA", "SELECCIONAR")
            provincia = col_loc1.selectbox(
                "PROVINCIA",
                lista_provincias,
                index=obtener_indice(lista_provincias, prov_cargada),
                key=f"prov_sel_{st.session_state.form_key}"
            )

            if provincia != "SELECCIONAR" and provincia in mapa_geografico:
                distritos_disponibles = ["SELECCIONAR"] + list(mapa_geografico[provincia].keys())
            else:
                distritos_disponibles = ["SELECCIONAR"]

            dist_cargado = datos_cargados.get("DISTRITO", "SELECCIONAR")
            idx_dist = distritos_disponibles.index(dist_cargado) if dist_cargado in distritos_disponibles else 0

            distrito = col_loc2.selectbox(
                "DISTRITO",
                distritos_disponibles,
                index=idx_dist,
                key=f"dist_sel_{st.session_state.form_key}_{provincia}"
            )

            if provincia != "SELECCIONAR" and distrito != "SELECCIONAR" and distrito in mapa_geografico.get(provincia, {}):
                correg_disponibles = ["SELECCIONAR"] + mapa_geografico[provincia][distrito]
            else:
                correg_disponibles = ["SELECCIONAR"]

            correg_cargado = datos_cargados.get("CORREGIMIENTO", "SELECCIONAR")
            if correg_cargado and correg_cargado != "SELECCIONAR" and correg_cargado not in correg_disponibles:
                correg_disponibles.append(correg_cargado)

            idx_correg = correg_disponibles.index(correg_cargado) if correg_cargado in correg_disponibles else 0

            corregimiento = col_loc3.selectbox(
                "CORREGIMIENTO",
                correg_disponibles,
                index=idx_correg,
                key=f"correg_sel_{st.session_state.form_key}_{provincia}_{distrito}"
            )

            col_loc4, col_loc5, col_loc6 = st.columns(3)
            referencia = col_loc4.text_input(
                "SECTOR/CALLE/AVENIDA",
                value=datos_cargados.get("REFERENCIA", ""),
                key=f"ref_inp_{st.session_state.form_key}"
            ).upper()
            zp_policial = col_loc5.selectbox(
                "ZP POLICIALES / ENLACE",
                lista_zp,
                index=obtener_indice(lista_zp, datos_cargados.get("ZP_POLICIAL")),
                key=f"zp_sel_{st.session_state.form_key}"
            )
            recursos = col_loc6.selectbox(
                "RECURSOS",
                lista_recursos,
                index=obtener_indice(lista_recursos, datos_cargados.get("RECURSOS")),
                key=f"rec_sel_{st.session_state.form_key}"
            )

            st.subheader("⏱️ Tiempos y Varianzas en Vivo")
            th1, th2, th3, th4 = st.columns(4)

            t_inicial_str = th1.text_input(
                "HORA INICIAL",
                value=time_to_str(datos_cargados.get("T_INICIAL")),
                placeholder="HH:MM (Obligatorio)",
                key=f"h_ini_{st.session_state.form_key}"
            )
            h_despacho_str = th2.text_input(
                "HORA DESPACHO",
                value=time_to_str(datos_cargados.get("H_DESPACHO")),
                placeholder="HH:MM (Obligatorio)",
                key=f"h_desp_{st.session_state.form_key}"
            )
            h_atencion_str = th3.text_input(
                "HORA ATENCIÓN",
                value=time_to_str(datos_cargados.get("H_ATENCION")),
                placeholder="HH:MM (Obligatorio)",
                key=f"h_aten_{st.session_state.form_key}"
            )
            h_cierre_str = th4.text_input(
                "HORA CIERRE",
                value=time_to_str(datos_cargados.get("H_CIERRE")),
                placeholder="HH:MM (Obligatorio)",
                key=f"h_cier_{st.session_state.form_key}"
            )

            t_ini_obj = datetime.strptime(t_inicial_str.strip(), "%H:%M").time() if validar_hora(t_inicial_str) else None
            h_desp_obj = datetime.strptime(h_despacho_str.strip(), "%H:%M").time() if validar_hora(h_despacho_str) else None
            h_aten_obj = datetime.strptime(h_atencion_str.strip(), "%H:%M").time() if validar_hora(h_atencion_str) else None
            h_cier_obj = datetime.strptime(h_cierre_str.strip(), "%H:%M").time() if validar_hora(h_cierre_str) else None

            v_desp = calcular_minutos(t_ini_obj, h_desp_obj)
            v_aten = calcular_minutos(h_desp_obj, h_aten_obj)
            v_cier = calcular_minutos(h_aten_obj, h_cier_obj)

            tv1, tv2, tv3 = st.columns(3)
            tv1.metric("V. DESPACHO (min)", f"{v_desp}")
            tv2.metric("V. ATENCIÓN (min)", f"{v_aten}")
            tv3.metric("V. CIERRE (min)", f"{v_cier}")

            hay_captura = any([
                provincia != "SELECCIONAR",
                distrito != "SELECCIONAR",
                corregimiento != "SELECCIONAR",
                bool(referencia.strip()),
                zp_policial != "SELECCIONAR",
                recursos != "SELECCIONAR",
                bool(t_inicial_str.strip()),
                bool(h_despacho_str.strip()),
                bool(h_atencion_str.strip()),
                bool(h_cierre_str.strip()),
                bool(st.session_state.lat_f)
            ])

            partes_estado = []
            if provincia != "SELECCIONAR":
                partes_estado.append(provincia)
            if distrito != "SELECCIONAR":
                partes_estado.append(distrito)
            if corregimiento != "SELECCIONAR":
                partes_estado.append(corregimiento)
            if referencia.strip():
                partes_estado.append(f"REF:{referencia.strip()[:18]}")
            if any([t_inicial_str.strip(), h_despacho_str.strip(), h_atencion_str.strip(), h_cierre_str.strip()]):
                partes_estado.append("HORAS")
            if st.session_state.lat_f:
                partes_estado.append("MAPA")

            if hay_captura or st.session_state.get("caso_editar"):
                desc_cap = " / ".join(partes_estado) if partes_estado else ("Editando caso" if st.session_state.get("caso_editar") else "Llenando formulario")
                registrar_actividad(st.session_state.usuario_actual, "LLENANDO_DATOS", st.session_state.modo_pantalla, desc_cap)
                st.warning(f"✍️ **Capturando / Editando ({st.session_state.usuario_actual}):** Hay datos en curso pendientes de guardar.")
            else:
                st.caption(f"🟢 **Listo para capturar:** Operador activo: {st.session_state.usuario_actual} | Modo: {st.session_state.modo_pantalla}")

            st.session_state.datos_dinamicos = {
                "provincia": provincia,
                "distrito": distrito,
                "corregimiento": corregimiento,
                "referencia": referencia,
                "zp_policial": zp_policial,
                "recursos": recursos,
                "t_inicial_str": t_inicial_str,
                "h_despacho_str": h_despacho_str,
                "h_atencion_str": h_atencion_str,
                "h_cierre_str": h_cierre_str,
                "t_inicial": t_ini_obj,
                "h_despacho": h_desp_obj,
                "h_atencion": h_aten_obj,
                "h_cierre": h_cier_obj,
            }

        seccion_ubicacion_y_tiempos()

        with st.form(f"registro_maestro_total_{st.session_state.form_key}", clear_on_submit=False):
            st.subheader("📡 Unidades y Cámaras")
            c1, c2, c3 = st.columns(3)
            fecha = c1.date_input("FECHA", value=parse_date(datos_cargados.get("FECHA_EVENTO")))
            centro_mando = c1.selectbox("CENTRO DE MANDO", ["SELECCIONAR", "CON-C5", "CORCOL", "COMCH", "COMAR", "COMDA", "COMCHEP", "CEVIBO", "COMSAM"], index=obtener_indice(["SELECCIONAR", "CON-C5", "CORCOL", "COMCH", "COMAR", "COMDA", "COMCHEP", "CEVIBO", "COMSAM"], datos_cargados.get("CENTRO_DE_MANDO")))
            unidad_vv = c1.selectbox("UNIDAD DE VV/104", lista_personal, index=obtener_indice(lista_personal, datos_cargados.get("UNIDAD_VV")))
                
            canal = c2.selectbox("CANAL DE ENTRADA", ["SELECCIONAR", "BOTÓN DE PÁNICO", "CLL-104", "ENLACE BCBPM", "ENLACE DIIP", "ENLACE DIP", "ENLACE DOT", "ENLACE MIBUS", "ENLACE MIGRACIÓN", "ENLACE MUPA", "ENLACE SENAFRONT CARIBE", "ENLACE SENAFRONT OCCIDENTAL", "ENLACE SENAFRONT ORIENTAL", "ENLACE SENAFRONT PMA. ESTE", "ENLACE SENAN", "OTRAS FUENTES", "RADIO FRECUENCIA", "VIDEO VIGILANCIA"], index=obtener_indice(["SELECCIONAR", "BOTÓN DE PÁNICO", "CLL-104", "ENLACE BCBPM", "ENLACE DIIP", "ENLACE DIP", "ENLACE DOT", "ENLACE MIBUS", "ENLACE MIGRACIÓN", "ENLACE MUPA", "ENLACE SENAFRONT CARIBE", "ENLACE SENAFRONT OCCIDENTAL", "ENLACE SENAFRONT ORIENTAL", "ENLACE SENAFRONT PMA. ESTE", "ENLACE SENAN", "OTRAS FUENTES", "RADIO FRECUENCIA", "VIDEO VIGILANCIA"], datos_cargados.get("CANAL_ENTRADA")))
            unidad_despacho = c2.selectbox("UNIDAD DE DESPACHO", lista_personal, index=obtener_indice(lista_personal, datos_cargados.get("UNIDAD_DESPACHO")))
            
            camara_id = c3.text_input("CAMARA/ID", value=datos_cargados.get("CAMARA_ID", "")).upper()

            st.subheader("📋 Registros de Incidentes")
            c8, c9 = st.columns(2)
            tipo_inc = c8.selectbox("TIPO DE INCIDENTES", lista_maestra_a, index=obtener_indice(lista_maestra_a, datos_cargados.get("TIPO_INCIDENTE")))
            subtipo_inc = c9.selectbox("SUBTIPO DE INCIDENTES", lista_maestra_b, index=obtener_indice(lista_maestra_b, datos_cargados.get("SUBTIPO_INCIDENTE")))

            vehiculos_verificados = 0
            personas_verificadas = 0

            if modo == "PREVENTIVO":
                st.subheader("🛡️ Detalles Preventivos")
                col_v, col_p = st.columns(2)
                vehiculos_verificados = col_v.number_input("VEHICULOS VERIFICADOS", min_value=0, step=1, value=int(datos_cargados.get("VEHICULOS_VERIFICADOS", 0)))
                personas_verificadas = col_p.number_input("PERSONAS VERIFICADAS", min_value=0, step=1, value=int(datos_cargados.get("PERSONAS_VERIFICADAS", 0)))

            cierre_tipo, cierre_subtipo = "N/A", "N/A"
            p1, p2, p3, p4, p5, p6 = "N/A", "N/A", "N/A", "N/A", "N/A", "N/A"
            
            if modo == "POSITIVO":
                c_cierre1, c_cierre2 = st.columns(2)
                cierre_tipo = c_cierre1.selectbox("CIERRE TIPO", lista_maestra_a, index=obtener_indice(lista_maestra_a, datos_cargados.get("CIERRE_TIPO")))
                cierre_subtipo = c_cierre2.selectbox("CIERRE SUBTIPO", lista_maestra_b, index=obtener_indice(lista_maestra_b, datos_cargados.get("CIERRE_SUBTIPO")))
                
                st.write("Selección de Categorías:")
                cols_top = st.columns(3)
                p1 = cols_top[0].selectbox("P1", lista_pos, index=obtener_indice(lista_pos, datos_cargados.get("P1")))
                p2 = cols_top[1].selectbox("P2", lista_pos, index=obtener_indice(lista_pos, datos_cargados.get("P2")))
                p3 = cols_top[2].selectbox("P3", lista_pos, index=obtener_indice(lista_pos, datos_cargados.get("P3")))
                
                cols_bottom = st.columns(3)
                p4 = cols_bottom[0].selectbox("P4", lista_pos, index=obtener_indice(lista_pos, datos_cargados.get("P4")))
                p5 = cols_bottom[1].selectbox("P5", lista_pos, index=obtener_indice(lista_pos, datos_cargados.get("P5")))
                p6 = cols_bottom[2].selectbox("P6", lista_pos, index=obtener_indice(lista_pos, datos_cargados.get("P6")))

            narrativa = st.text_input("REPORTE/NARRATIVA", value=datos_cargados.get("NARRATIVA", "")).upper()
            link_video = st.text_input("ENLACE DE VÍDEO", value=datos_cargados.get("LINK_VIDEO", ""))
            
            texto_boton = "💾 Actualizar Cambios" if st.session_state.modo_pantalla == "EDICION" and st.session_state.get('caso_editar') else "Guardar Registro"
            submitted = st.form_submit_button(texto_boton)
            
            if submitted:
                din = st.session_state.get("datos_dinamicos", {})
                provincia = din.get("provincia", "SELECCIONAR")
                distrito = din.get("distrito", "SELECCIONAR")
                corregimiento = din.get("corregimiento", "SELECCIONAR")
                referencia = din.get("referencia", "")
                zp_policial = din.get("zp_policial", "SELECCIONAR")
                recursos = din.get("recursos", "SELECCIONAR")
                t_inicial_str = din.get("t_inicial_str", "")
                h_despacho_str = din.get("h_despacho_str", "")
                h_atencion_str = din.get("h_atencion_str", "")
                h_cierre_str = din.get("h_cierre_str", "")
                t_inicial = din.get("t_inicial")
                h_despacho = din.get("h_despacho")
                h_atencion = din.get("h_atencion")
                h_cierre = din.get("h_cierre")

                latitud_actual = st.session_state.lat_f if st.session_state.lat_f else datos_cargados.get("LATITUD", "")
                longitud_actual = st.session_state.lon_f if st.session_state.lon_f else datos_cargados.get("LONGITUD", "")

                v_despacho_final = calcular_minutos(t_inicial, h_despacho)
                v_atencion_final = calcular_minutos(h_despacho, h_atencion)
                v_cierre_final = calcular_minutos(h_atencion, h_cierre)

                campos_faltantes = []
                if provincia == "SELECCIONAR": campos_faltantes.append("Provincia")
                if distrito == "SELECCIONAR": campos_faltantes.append("Distrito")
                if corregimiento == "SELECCIONAR": campos_faltantes.append("Corregimiento")
                if zp_policial == "SELECCIONAR": campos_faltantes.append("ZP Policial")
                if recursos == "SELECCIONAR": campos_faltantes.append("Recursos")
                if centro_mando == "SELECCIONAR": campos_faltantes.append("Centro de Mando")
                if unidad_vv == "SELECCIONAR": campos_faltantes.append("Unidad VV/104")
                if canal == "SELECCIONAR": campos_faltantes.append("Canal de Entrada")
                if unidad_despacho == "SELECCIONAR": campos_faltantes.append("Unidad de Despacho")
                
                if not validar_hora(t_inicial_str): campos_faltantes.append("Hora Inicial (Obligatorio usar dos puntos ':' Ej: 14:30)")
                if not validar_hora(h_despacho_str): campos_faltantes.append("Hora Despacho (Obligatorio usar dos puntos ':' Ej: 14:30)")
                if not validar_hora(h_atencion_str): campos_faltantes.append("Hora Atención (Obligatorio usar dos puntos ':' Ej: 14:30)")
                if not validar_hora(h_cierre_str): campos_faltantes.append("Hora Cierre (Obligatorio usar dos puntos ':' Ej: 14:30)")
                
                if tipo_inc == "SELECCIONAR": campos_faltantes.append("Tipo de Incidente")
                if subtipo_inc == "SELECCIONAR": campos_faltantes.append("Subtipo de Incidente")
                if not camara_id.strip(): campos_faltantes.append("ID Cámara")
                if not narrativa.strip(): campos_faltantes.append("Narrativa")
                if not link_video.strip(): campos_faltantes.append("Enlace de Video")
                if not latitud_actual: campos_faltantes.append("Ubicación en el Mapa") 

                if modo == "POSITIVO":
                    if cierre_tipo == "SELECCIONAR": campos_faltantes.append("Cierre Tipo")
                    if cierre_subtipo == "SELECCIONAR": campos_faltantes.append("Cierre Subtipo")
                    if p1 == "SELECCIONAR": campos_faltantes.append("P1")
                
                if campos_faltantes:
                    st.error(f"❌ REVISAR: {', '.join(campos_faltantes)}")
                else:
                    paquete_datos = {
                        "MODO": modo, "FECHA_EVENTO": str(fecha),
                        "PROVINCIA": provincia, "DISTRITO": distrito, "CORREGIMIENTO": corregimiento,
                        "REFERENCIA": referencia, "ZP_POLICIAL": zp_policial, "RECURSOS": recursos,
                        "CENTRO_DE_MANDO": centro_mando, "UNIDAD_VV": unidad_vv, "CANAL_ENTRADA": canal,
                        "UNIDAD_DESPACHO": unidad_despacho, "T_INICIAL": str(t_inicial), "H_DESPACHO": str(h_despacho),
                        "CAMARA_ID": camara_id, "H_ATENCION": str(h_atencion), "H_CIERRE": str(h_cierre),
                        "TIPO_INCIDENTE": tipo_inc, "SUBTIPO_INCIDENTE": subtipo_inc, "CIERRE_TIPO": cierre_tipo,
                        "CIERRE_SUBTIPO": cierre_subtipo, "P1": p1, "P2": p2, "P3": p3, "P4": p4, "P5": p5, "P6": p6,
                        "NARRATIVA": narrativa, "LINK_VIDEO": link_video, "LATITUD": str(latitud_actual),
                        "LONGITUD": str(longitud_actual), "VARIANZA_DESPACHO": v_despacho_final,
                        "VARIANZA_ATENCION": v_atencion_final, "VARIANZA_CIERRE": v_cierre_final,
                        "VEHICULOS_VERIFICADOS": vehiculos_verificados,
                        "PERSONAS_VERIFICADAS": personas_verificadas
                    }
                    
                    try:
                        if st.session_state.modo_pantalla == "NUEVO" or not st.session_state.get('caso_editar'):
                            paquete_datos["FECHA_HORA"] = hora_panama_str()
                            
                            respuesta = supabase.table("con_c5_datos_positivos").insert(paquete_datos).execute()
                            nuevo_id = respuesta.data[0]['id']
                            
                            try:
                                datos_excel = [
                                    nuevo_id, paquete_datos["FECHA_HORA"], paquete_datos["MODO"], paquete_datos["FECHA_EVENTO"], 
                                    paquete_datos["PROVINCIA"], paquete_datos["DISTRITO"], paquete_datos["CORREGIMIENTO"], 
                                    paquete_datos["REFERENCIA"], paquete_datos["ZP_POLICIAL"], paquete_datos["RECURSOS"], 
                                    paquete_datos["CENTRO_DE_MANDO"], paquete_datos["UNIDAD_VV"], paquete_datos["CANAL_ENTRADA"], 
                                    paquete_datos["UNIDAD_DESPACHO"], paquete_datos["T_INICIAL"], paquete_datos["H_DESPACHO"], 
                                    paquete_datos["VARIANZA_DESPACHO"], paquete_datos["CAMARA_ID"], paquete_datos["H_ATENCION"], 
                                    paquete_datos["VARIANZA_ATENCION"], paquete_datos["H_CIERRE"], paquete_datos["VARIANZA_CIERRE"], 
                                    paquete_datos["TIPO_INCIDENTE"], paquete_datos["SUBTIPO_INCIDENTE"], paquete_datos["CIERRE_TIPO"], 
                                    paquete_datos["CIERRE_SUBTIPO"], paquete_datos["P1"], paquete_datos["P2"], paquete_datos["P3"], 
                                    paquete_datos["P4"], paquete_datos["P5"], paquete_datos["P6"], paquete_datos["NARRATIVA"], 
                                    paquete_datos["LINK_VIDEO"], paquete_datos["LATITUD"], paquete_datos["LONGITUD"], 
                                    paquete_datos["VEHICULOS_VERIFICADOS"], paquete_datos["PERSONAS_VERIFICADAS"]
                                ]
                                hoja_excel.append_row(datos_excel)
                            except Exception:
                                pass

                            registrar_actividad(st.session_state.usuario_actual, "GUARDADO_NUEVO", modo, f"ID {nuevo_id} - {provincia}", evitar_duplicado=False)
                            st.session_state.ultimo_evento_act = ""
                            st.session_state.mensaje_exito = f"✔️ Registro NUEVO guardado con éxito por {st.session_state.usuario_actual} en Supabase y Google Sheets."
                            st.session_state.lat_f = ""
                            st.session_state.lon_f = ""
                            st.session_state.caso_editar = None
                            st.session_state.form_key += 1
                            st.rerun() 
                        else:
                            id_caso = st.session_state.caso_editar['id']
                            fecha_hora_orig = st.session_state.caso_editar.get('FECHA_HORA', '')
                            
                            supabase.table("con_c5_datos_positivos").update(paquete_datos).eq("id", id_caso).execute()
                            
                            try:
                                celda = hoja_excel.find(str(id_caso), in_column=1)
                                if celda:
                                    fila = celda.row
                                    datos_excel_edit = [
                                        id_caso, fecha_hora_orig, paquete_datos["MODO"], paquete_datos["FECHA_EVENTO"], 
                                        paquete_datos["PROVINCIA"], paquete_datos["DISTRITO"], paquete_datos["CORREGIMIENTO"], 
                                        paquete_datos["REFERENCIA"], paquete_datos["ZP_POLICIAL"], paquete_datos["RECURSOS"], 
                                        paquete_datos["CENTRO_DE_MANDO"], paquete_datos["UNIDAD_VV"], paquete_datos["CANAL_ENTRADA"], 
                                        paquete_datos["UNIDAD_DESPACHO"], paquete_datos["T_INICIAL"], paquete_datos["H_DESPACHO"], 
                                        paquete_datos["VARIANZA_DESPACHO"], paquete_datos["CAMARA_ID"], paquete_datos["H_ATENCION"], 
                                        paquete_datos["VARIANZA_ATENCION"], paquete_datos["H_CIERRE"], paquete_datos["VARIANZA_CIERRE"], 
                                        paquete_datos["TIPO_INCIDENTE"], paquete_datos["SUBTIPO_INCIDENTE"], paquete_datos["CIERRE_TIPO"], 
                                        paquete_datos["CIERRE_SUBTIPO"], paquete_datos["P1"], paquete_datos["P2"], paquete_datos["P3"], 
                                        paquete_datos["P4"], paquete_datos["P5"], paquete_datos["P6"], paquete_datos["NARRATIVA"], 
                                        paquete_datos["LINK_VIDEO"], paquete_datos["LATITUD"], paquete_datos["LONGITUD"], 
                                        paquete_datos["VEHICULOS_VERIFICADOS"], paquete_datos["PERSONAS_VERIFICADAS"]
                                    ]
                                    hoja_excel.update(range_name=f'A{fila}:AL{fila}', values=[datos_excel_edit])
                                    
                                    st.session_state.mensaje_exito = f"✔️ Registro {id_caso} ACTUALIZADO por {st.session_state.usuario_actual} en Supabase y Google Sheets."
                                else:
                                    st.session_state.mensaje_exito = f"✔️ Actualizado en Supabase. (Advertencia: ID {id_caso} no encontrado en Excel)."
                            except Exception as e:
                                st.session_state.mensaje_exito = f"⚠️ Actualizado en Supabase, pero hubo un error en Excel: {e}"

                            registrar_actividad(st.session_state.usuario_actual, "ACTUALIZADO_EDICION", modo, f"ID {id_caso} - {provincia}", evitar_duplicado=False)
                            st.session_state.ultimo_evento_act = ""
                            st.session_state.lat_f = ""
                            st.session_state.lon_f = ""
                            st.session_state.caso_editar = None
                            st.session_state.form_key += 1
                            st.rerun() 
                            
                    except Exception as e:
                        st.error(f"Error al guardar: {e}")

    # --- FUNCIÓN DE EDITAR REGISTRO COMPLETO (SOLO ADMINISTRADOR) ---
    def render_editar_registro_completo():
        st.subheader("📊 Editar Registro Completo")
        st.caption(f"Rol actual: **{st.session_state.rol_actual}** | Los cambios se sincronizan con Supabase (`con_c5_datos_positivos`) y Google Sheets (`REGISTRO_MAESTRO_C5`).")

        col_f1, col_f2, col_f3 = st.columns([1, 1, 1])
        filtro_modo = col_f1.selectbox("Filtrar por MODO:", ["TODOS", "PREVENTIVO", "POSITIVO"], key="flt_modo_tab")
        filtro_id = col_f2.text_input("Buscar por ID exacto:", key="flt_id_tab")
        cantidad_sel = col_f3.selectbox("Cantidad de registros a cargar:", ["TODOS"], index=0, key="flt_lim_tab")

        try:
            filas_db = cargar_todos_registros_supabase(filtro_modo=filtro_modo, filtro_id=filtro_id)
        except Exception as e:
            st.error(f"Error cargando registros desde Supabase: {e}")
            filas_db = []

        if not filas_db:
            st.info("No hay registros encontrados con los filtros seleccionados.")
        else:
            st.caption(f"Mostrando **{len(filas_db)}** registro(s) ({cantidad_sel}). Desplázate en la tabla para ver y editar todos los datos.")
            df_registros = pd.DataFrame(filas_db)

            orden_cols = [
                "id", "FECHA_HORA", "MODO", "FECHA_EVENTO", "PROVINCIA", "DISTRITO",
                "CORREGIMIENTO", "REFERENCIA", "ZP_POLICIAL", "RECURSOS", "CENTRO_DE_MANDO",
                "UNIDAD_VV", "CANAL_ENTRADA", "UNIDAD_DESPACHO", "T_INICIAL", "H_DESPACHO",
                "VARIANZA_DESPACHO", "CAMARA_ID", "H_ATENCION", "VARIANZA_ATENCION",
                "H_CIERRE", "VARIANZA_CIERRE", "TIPO_INCIDENTE", "SUBTIPO_INCIDENTE",
                "CIERRE_TIPO", "CIERRE_SUBTIPO", "P1", "P2", "P3", "P4", "P5", "P6",
                "NARRATIVA", "LINK_VIDEO", "LATITUD", "LONGITUD",
                "VEHICULOS_VERIFICADOS", "PERSONAS_VERIFICADAS"
            ]
            cols_existentes = [c for c in orden_cols if c in df_registros.columns] + [c for c in df_registros.columns if c not in orden_cols]
            df_registros = df_registros[cols_existentes]

            df_editado = st.data_editor(
                df_registros,
                key=f"editor_completo_{st.session_state.tabla_edit_key}",
                use_container_width=True,
                height=520,
                num_rows="fixed",
                disabled=["id", "FECHA_HORA", "VARIANZA_DESPACHO", "VARIANZA_ATENCION", "VARIANZA_CIERRE"],
                column_config={
                    "id": st.column_config.NumberColumn("ID", disabled=True),
                    "FECHA_HORA": st.column_config.TextColumn("FECHA_HORA", disabled=True),
                    "VARIANZA_DESPACHO": st.column_config.NumberColumn("VARIANZA_DESPACHO", disabled=True),
                    "VARIANZA_ATENCION": st.column_config.NumberColumn("VARIANZA_ATENCION", disabled=True),
                    "VARIANZA_CIERRE": st.column_config.NumberColumn("VARIANZA_CIERRE", disabled=True),
                }
            )

            if st.button("💾 Guardar Cambios de la Tabla", type="primary", key="btn_guardar_tabla_completa"):
                actualizados = 0
                errores_fila = []

                for idx, fila_mod in df_editado.iterrows():
                    fila_orig = df_registros.iloc[idx]
                    if not fila_mod.equals(fila_orig):
                        id_reg = fila_mod["id"]
                        t_i = parse_time_safe(fila_mod.get("T_INICIAL"))
                        h_d = parse_time_safe(fila_mod.get("H_DESPACHO"))
                        h_a = parse_time_safe(fila_mod.get("H_ATENCION"))
                        h_c = parse_time_safe(fila_mod.get("H_CIERRE"))

                        v_d = calcular_minutos(t_i, h_d)
                        v_a = calcular_minutos(h_d, h_a)
                        v_c = calcular_minutos(h_a, h_c)

                        ref_val = str(fila_mod.get("REFERENCIA") or "").upper()
                        cam_val = str(fila_mod.get("CAMARA_ID") or "").upper()
                        nar_val = str(fila_mod.get("NARRATIVA") or "").upper()
                        vid_val = str(fila_mod.get("LINK_VIDEO") or "")

                        payload_upd = {
                            "MODO": str(fila_mod.get("MODO") or "PREVENTIVO"),
                            "FECHA_EVENTO": str(fila_mod.get("FECHA_EVENTO") or ""),
                            "PROVINCIA": str(fila_mod.get("PROVINCIA") or "SELECCIONAR"),
                            "DISTRITO": str(fila_mod.get("DISTRITO") or "SELECCIONAR"),
                            "CORREGIMIENTO": str(fila_mod.get("CORREGIMIENTO") or "SELECCIONAR"),
                            "REFERENCIA": ref_val,
                            "ZP_POLICIAL": str(fila_mod.get("ZP_POLICIAL") or "SELECCIONAR"),
                            "RECURSOS": str(fila_mod.get("RECURSOS") or "SELECCIONAR"),
                            "CENTRO_DE_MANDO": str(fila_mod.get("CENTRO_DE_MANDO") or "SELECCIONAR"),
                            "UNIDAD_VV": str(fila_mod.get("UNIDAD_VV") or "SELECCIONAR"),
                            "CANAL_ENTRADA": str(fila_mod.get("CANAL_ENTRADA") or "SELECCIONAR"),
                            "UNIDAD_DESPACHO": str(fila_mod.get("UNIDAD_DESPACHO") or "SELECCIONAR"),
                            "T_INICIAL": str(t_i) if t_i else str(fila_mod.get("T_INICIAL") or ""),
                            "H_DESPACHO": str(h_d) if h_d else str(fila_mod.get("H_DESPACHO") or ""),
                            "CAMARA_ID": cam_val,
                            "H_ATENCION": str(h_a) if h_a else str(fila_mod.get("H_ATENCION") or ""),
                            "H_CIERRE": str(h_c) if h_c else str(fila_mod.get("H_CIERRE") or ""),
                            "TIPO_INCIDENTE": str(fila_mod.get("TIPO_INCIDENTE") or "SELECCIONAR"),
                            "SUBTIPO_INCIDENTE": str(fila_mod.get("SUBTIPO_INCIDENTE") or "SELECCIONAR"),
                            "CIERRE_TIPO": str(fila_mod.get("CIERRE_TIPO") or "N/A"),
                            "CIERRE_SUBTIPO": str(fila_mod.get("CIERRE_SUBTIPO") or "N/A"),
                            "P1": str(fila_mod.get("P1") or "N/A"),
                            "P2": str(fila_mod.get("P2") or "N/A"),
                            "P3": str(fila_mod.get("P3") or "N/A"),
                            "P4": str(fila_mod.get("P4") or "N/A"),
                            "P5": str(fila_mod.get("P5") or "N/A"),
                            "P6": str(fila_mod.get("P6") or "N/A"),
                            "NARRATIVA": nar_val,
                            "LINK_VIDEO": vid_val,
                            "LATITUD": str(fila_mod.get("LATITUD") or ""),
                            "LONGITUD": str(fila_mod.get("LONGITUD") or ""),
                            "VARIANZA_DESPACHO": v_d,
                            "VARIANZA_ATENCION": v_a,
                            "VARIANZA_CIERRE": v_c,
                            "VEHICULOS_VERIFICADOS": int(fila_mod.get("VEHICULOS_VERIFICADOS") or 0),
                            "PERSONAS_VERIFICADAS": int(fila_mod.get("PERSONAS_VERIFICADAS") or 0),
                        }

                        try:
                            supabase.table("con_c5_datos_positivos").update(payload_upd).eq("id", id_reg).execute()
                            if hoja_excel:
                                celda = hoja_excel.find(str(id_reg), in_column=1)
                                if celda:
                                    fila_hoja = celda.row
                                    datos_ex = [
                                        id_reg, str(fila_mod.get("FECHA_HORA") or ""), payload_upd["MODO"], payload_upd["FECHA_EVENTO"],
                                        payload_upd["PROVINCIA"], payload_upd["DISTRITO"], payload_upd["CORREGIMIENTO"],
                                        payload_upd["REFERENCIA"], payload_upd["ZP_POLICIAL"], payload_upd["RECURSOS"],
                                        payload_upd["CENTRO_DE_MANDO"], payload_upd["UNIDAD_VV"], payload_upd["CANAL_ENTRADA"],
                                        payload_upd["UNIDAD_DESPACHO"], payload_upd["T_INICIAL"], payload_upd["H_DESPACHO"],
                                        payload_upd["VARIANZA_DESPACHO"], payload_upd["CAMARA_ID"], payload_upd["H_ATENCION"],
                                        payload_upd["VARIANZA_ATENCION"], payload_upd["H_CIERRE"], payload_upd["VARIANZA_CIERRE"],
                                        payload_upd["TIPO_INCIDENTE"], payload_upd["SUBTIPO_INCIDENTE"], payload_upd["CIERRE_TIPO"],
                                        payload_upd["CIERRE_SUBTIPO"], payload_upd["P1"], payload_upd["P2"], payload_upd["P3"],
                                        payload_upd["P4"], payload_upd["P5"], payload_upd["P6"], payload_upd["NARRATIVA"],
                                        payload_upd["LINK_VIDEO"], payload_upd["LATITUD"], payload_upd["LONGITUD"],
                                        payload_upd["VEHICULOS_VERIFICADOS"], payload_upd["PERSONAS_VERIFICADAS"]
                                    ]
                                    hoja_excel.update(range_name=f'A{fila_hoja}:AL{fila_hoja}', values=[datos_ex])
                            actualizados += 1
                        except Exception as err_f:
                            errores_fila.append(f"ID {id_reg}: {err_f}")

                if actualizados > 0:
                    registrar_actividad(st.session_state.usuario_actual, "ACTUALIZADO_TABLA", st.session_state.modo_pantalla, f"{actualizados} fila(s) editada(s)", evitar_duplicado=False)
                    st.session_state.tabla_edit_key += 1
                    st.success(f"✔️ Se guardaron {actualizados} registro(s) modificado(s) en Supabase y Google Sheets.")
                    st.rerun()
                elif errores_fila:
                    st.error("Errores al guardar: " + " | ".join(errores_fila))
                else:
                    st.info("No detecté cambios en ninguna celda para guardar.")

    # --- PESTAÑAS SUPERIORES SEGÚN ROL ---
    if es_admin():
        tab_registro, tab_tabla_completa = st.tabs(["📝 Registro Principal", "📊 Editar Registro Completo"])
        with tab_registro:
            render_registro_principal()
        with tab_tabla_completa:
            render_editar_registro_completo()
    else:
        render_registro_principal()
