"""Nombres y prefijos de la herramienta, definidos en un único lugar.

Cambiar el nombre de la herramienta es un reemplazo mecánico de estas constantes
y del nombre del paquete.
"""

NAME = "arturito"
INI_FILE_NAME = "arturito.ini"

JS_GLOBAL = "__arturito"
HUD_GLOBAL = "__arturitoHud"
TESTID_ATTRIBUTE = "data-testid"
# Dominios reservados por RFC 2606: ningún correo de estos dominios llega a una persona real.
RESERVED_EMAIL_DOMAINS = ("example.org", "example.com", "example.net", "invalid", "test")

DEFAULT_ENTITY_PREFIX = "[Arturito]"
DEFAULT_ADDRESS_PREFIX = "arturito"

# Destinos de desarrollo: su certificado no lo firma una autoridad reconocida.
UNVERIFIED_CERTIFICATE_HOSTS = ("localhost", "127.0.0.1")
UNVERIFIED_CERTIFICATE_HOST_PREFIX = "desa."

# Dispositivo con que se navega y se captura. El celular emula un teléfono de resolución habitual (390x844 px CSS, la más
# difundida entre los modelos actuales): pantalla táctil, escala 2 para que las capturas no pesen de más y navegador de Android.
DEVICE_DESKTOP = "desktop"
DEVICE_MOBILE = "mobile"
DEVICES = (DEVICE_DESKTOP, DEVICE_MOBILE)
DEFAULT_DESKTOP_VIEWPORT = "1366x900"
DEFAULT_MOBILE_VIEWPORT = "390x844"
MOBILE_DEVICE_SCALE_FACTOR = 2
# Formato reducido del user agent de Chrome para Android: solo la versión mayor, sin el modelo del equipo.
MOBILE_USER_AGENT = "Mozilla/5.0 (Linux; Android 13; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%s.0.0.0 Mobile Safari/537.36"
# Diferencia de ancho (en píxeles CSS) que no se informa como desborde: el redondeo de las fracciones de píxel la produce.
OVERFLOW_TOLERANCE_PIXELS = 1
OVERFLOW_OFFENDERS_SHOWN = 3

DEFAULT_IDLE_TIMEOUT_MS = 30000
DEFAULT_NAVIGATION_TIMEOUT_MS = 60000

# Vigilancia de inactividad: tras estos segundos sin ningún avance se muestra la cuenta regresiva en pantalla
# y, al agotarse, se cierra el navegador y la corrida termina como fallida.
DEFAULT_WATCHDOG_IDLE_SECONDS = 90
DEFAULT_WATCHDOG_COUNTDOWN_SECONDS = 30

DEFAULT_ADAPTER_FOLDER = "adaptador"
# Tras cerrar el navegador, tiempo que se le da al escenario para terminar por sí mismo antes de abandonar el proceso.
WATCHDOG_ABANDON_GRACE_SECONDS = 20
WATCHDOG_ABANDONED_FILE = "abandonada_por_inactividad.json"

# Si un componente no se arma en este tiempo, la corrida sigue y deja constancia: probablemente su script falló.
COMPONENT_READY_TIMEOUT_MS = 5000

# Una acción que tarda más que esto hasta quedar la página en reposo se informa como fricción.
SLOW_ACTION_MS = 3000
# Desde este tiempo la lentitud deja de ser un detalle: la persona espera más de lo que tolera una pantalla.
VERY_SLOW_ACTION_MS = 10000

INSTRUCTIONS_FILE = "Instrucciones_IA.md"

# Metadatos opcionales que el sitio puede emitir en <head>: modo debug y ambiente de la instancia.
META_DEBUG = "arturito:debug"
DEBUG_UNKNOWN_REMEDY = (
    "Si el sitio no emite ese metadato, quitar la línea «debug» de [target] en arturito.ini o ponerla en «any»."
)
META_ENVIRONMENT = "arturito:ambiente"
DEBUG_ON = "on"
DEBUG_OFF = "off"
DEBUG_ANY = "any"
DEBUG_REQUIREMENTS = (DEBUG_ANY, DEBUG_ON, DEBUG_OFF)

# El sitio deja un archivo por cada error que registra en <storage_path>/log/errors/<AAAA-MM>/.
SERVER_ERROR_LOG_FOLDERS = ("log", "errors")
# El reloj del sitio y el de Arturito pueden diferir levemente (otra máquina, recurso compartido de red).
SERVER_ERROR_CLOCK_TOLERANCE_SECONDS = 2
SERVER_ERROR_COPY_FOLDER = "errores_del_servidor"
SERVER_ERROR_FINDING_KIND = "error_del_servidor"
