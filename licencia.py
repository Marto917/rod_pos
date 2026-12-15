# Sistema de licencia ROD POS - verificación y activación en el equipo del cliente
import hashlib
import base64
from datetime import datetime
import sys
import os

CLAVE_SECRETA = b"GCNfpGe5KJYzQ8q6h7Kp7bXMtqkEMxi7rbjR6GAI5JE="

if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ARCHIVO_LICENCIA = os.path.join(BASE_DIR, "licencia.dat")
ARCHIVO_HASH = os.path.join(BASE_DIR, "licencia_usada.hash")
# Cache del HWID estable: evita que un cambio de MAC/adaptador invalide la licencia.
ARCHIVO_HWID_ESTABLE = os.path.join(BASE_DIR, "hwid.stable")


def _normalizar_hwid(raw, prefijo=""):
    """Deja solo caracteres alfanuméricos (estable entre reinicios)."""
    s = "".join(ch for ch in str(raw or "") if ch.isalnum())
    if not s:
        return None
    out = (prefijo + s).upper()
    return out


def _leer_hwid_cache():
    try:
        if not os.path.isfile(ARCHIVO_HWID_ESTABLE):
            return None
        with open(ARCHIVO_HWID_ESTABLE, "r", encoding="utf-8") as f:
            valor = f.read().strip()
        return valor or None
    except Exception:
        return None


def _guardar_hwid_cache(hwid):
    """Persiste un HWID estable (MachineGuid / volumen). No usar para MAC."""
    try:
        with open(ARCHIVO_HWID_ESTABLE, "w", encoding="utf-8") as f:
            f.write(str(hwid).strip())
    except Exception:
        pass


def _machine_guid_windows():
    """
    GUID de la instalación de Windows (HKLM\\SOFTWARE\\Microsoft\\Cryptography).
    No cambia al reiniciar ni con MAC aleatoria de Wi‑Fi/VPN.
    """
    if os.name != "nt":
        return None
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
        )
        try:
            value, _regtype = winreg.QueryValueEx(key, "MachineGuid")
        finally:
            winreg.CloseKey(key)
        value = (value or "").strip()
        return value or None
    except Exception:
        return None


def _serial_volumen_sistema_windows():
    """Serial del volumen del SystemDrive (ej. C:\\). Bastante estable."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        root = os.environ.get("SystemDrive", "C:")
        if not root.endswith("\\"):
            root = root + "\\"
        vol_name = ctypes.create_unicode_buffer(1024)
        fs_name = ctypes.create_unicode_buffer(1024)
        serial = wintypes.DWORD()
        max_comp = wintypes.DWORD()
        flags = wintypes.DWORD()
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root),
            vol_name,
            ctypes.sizeof(vol_name),
            ctypes.byref(serial),
            ctypes.byref(max_comp),
            ctypes.byref(flags),
            fs_name,
            ctypes.sizeof(fs_name),
        )
        if ok:
            return "%08X" % int(serial.value)
    except Exception:
        return None
    return None


def obtener_hwid():
    """
    Identificador estable del equipo (para vincular la licencia a esta máquina).

    Prioridad:
      1) Cache local hwid.stable (ya fijado en esta PC)
      2) Windows MachineGuid
      3) Serial del volumen del sistema
      4) uuid.getnode() (MAC — legacy; puede variar, no se cachea)
    """
    cached = _leer_hwid_cache()
    if cached:
        return cached

    guid = _machine_guid_windows()
    if guid:
        hwid = _normalizar_hwid(guid)
        if hwid:
            _guardar_hwid_cache(hwid)
            return hwid

    serial = _serial_volumen_sistema_windows()
    if serial:
        hwid = _normalizar_hwid(serial, prefijo="VOL")
        if hwid:
            _guardar_hwid_cache(hwid)
            return hwid

    # Fallback legacy: MAC. No cachear — en PCs con MAC aleatoria cambia al reiniciar.
    try:
        import uuid

        return str(uuid.getnode())
    except Exception:
        return "no_hw_id"


def verificar_licencia():
    """Comprueba si existe licencia válida, para este equipo (perpetua o por fecha)."""
    if not os.path.exists(ARCHIVO_LICENCIA):
        return False
    try:
        with open(ARCHIVO_LICENCIA, 'r', encoding='utf-8') as f:
            contenido = f.read().strip()
        if not contenido:
            return False
        decodificado = base64.b64decode(contenido.encode()).decode()
        partes = decodificado.split('|')
        if len(partes) != 3:
            return False
        hwid, fecha, firma = partes
        if hwid != obtener_hwid():
            return False
        datos = f"{hwid}|{fecha}|".encode() + CLAVE_SECRETA
        hash_valido = hashlib.sha256(datos).hexdigest()
        if hash_valido != firma:
            return False
        if fecha == "PERPETUA":
            return True
        fecha_exp = datetime.strptime(fecha, "%Y-%m-%d")
        return datetime.now().date() <= fecha_exp.date()
    except Exception as e:
        print("Error al verificar licencia:", e)
        return False


def activar_licencia(codigo):
    """Activa una licencia con el código recibido. Evita reutilizar el mismo código."""
    codigo = (codigo or "").strip()
    if not codigo:
        return False
    try:
        codigo_hash = hashlib.sha256(codigo.encode()).hexdigest()
        if os.path.exists(ARCHIVO_HASH):
            with open(ARCHIVO_HASH, "r", encoding='utf-8') as f:
                if f.read().strip() == codigo_hash:
                    return False  # ya se usó este código en este equipo
        with open(ARCHIVO_LICENCIA, 'w', encoding='utf-8') as f:
            f.write(codigo)
        with open(ARCHIVO_HASH, "w", encoding='utf-8') as f:
            f.write(codigo_hash)
        return verificar_licencia()
    except Exception as e:
        print("Error al activar licencia:", e)
        return False


def obtener_fecha_vencimiento():
    """Devuelve la fecha de vencimiento, PERPETUA o None."""
    if not os.path.exists(ARCHIVO_LICENCIA):
        return None
    try:
        with open(ARCHIVO_LICENCIA, 'r', encoding='utf-8') as f:
            contenido = f.read().strip()
        decodificado = base64.b64decode(contenido.encode()).decode()
        partes = decodificado.split('|')
        if len(partes) != 3:
            return None
        return partes[1]
    except Exception:
        return None


def obtener_dias_restantes():
    """Días restantes (None en licencia perpetua o sin licencia)."""
    fecha_str = obtener_fecha_vencimiento()
    if not fecha_str:
        return None
    if fecha_str == "PERPETUA":
        return None
    try:
        fecha_exp = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        delta = (fecha_exp - datetime.now().date()).days
        return max(0, delta)
    except Exception:
        return None
