"""Dardos Eliminatorios: modo local y multijugador LAN usando solo Python estándar.

Reglas de esta variante: hay números 1–20 disponibles. Cada número se puede
seleccionar una sola vez por partida; al elegirlo, desaparece del tablero y
suma su valor al marcador del jugador. Gana quien acumule más puntos cuando
se hayan eliminado todos los números.

Red LAN configurada (máscara 255.255.255.0):
    Servidor (Jugador 1): 192.168.50.10
    Cliente  (Jugador 2): 192.168.50.11

Interfaz gráfica: tablero de dardos (tkinter) con los puntajes en el centro.
Haz clic en un número del tablero para elegirlo.

Uso (sin argumentos se abre el menú gráfico):
    python dardos.py
    python dardos.py local
    python dardos.py servidor [puerto]
    python dardos.py cliente [ip-servidor] [puerto]
    python dardos.py --consola [modo ...]    (versión de texto, sin ventana)
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import math
import queue
import socket
import threading
from dataclasses import dataclass, field
from typing import Any

try:
    import tkinter as tk
except ImportError:  # Python instalado sin Tk: se usa la versión de texto
    tk = None

NUMEROS_INICIALES = tuple(range(1, 21))
PUERTO_PREDETERMINADO = 5000

# Configuración de red LAN (cámbiala aquí si algún día cambian las IP).
IP_SERVIDOR = "192.168.50.10"
IP_CLIENTE = "192.168.50.11"
MASCARA = "255.255.255.0"


def validar_red() -> None:
    """Comprueba que servidor y cliente estén en la misma subred según la máscara."""
    try:
        red = ipaddress.ip_network(f"{IP_SERVIDOR}/{MASCARA}", strict=False)
        ok = ipaddress.ip_address(IP_CLIENTE) in red
    except ValueError as error:
        raise SystemExit(f"Configuración de red inválida: {error}")
    if not ok:
        raise SystemExit(f"{IP_SERVIDOR} y {IP_CLIENTE} no están en la misma red ({red}).")


@dataclass
class Partida:
    """Modelo autoritativo de la partida y reglas de selección."""
    jugadores: tuple[str, str] = ("Jugador 1", "Jugador 2")
    disponibles: list[int] = field(default_factory=lambda: list(NUMEROS_INICIALES))
    puntajes: list[int] = field(default_factory=lambda: [0, 0])
    elegidos: list[list[int]] = field(default_factory=lambda: [[], []])  # números de cada jugador
    turno: int = 0
    estado: str = "en_curso"
    ganador: str | None = None
    mensaje: str = "Comienza la partida."

    def seleccionar(self, jugador: int, numero: Any) -> dict[str, Any]:
        """Valida y aplica una selección. El número se elimina de inmediato."""
        if self.estado != "en_curso":
            raise ValueError("La partida ya terminó.")
        if jugador != self.turno:
            raise ValueError("No es el turno de ese jugador.")
        if isinstance(numero, bool) or not isinstance(numero, int):
            raise ValueError("La selección debe ser un número entero.")
        if numero not in self.disponibles:
            raise ValueError("Ese número ya fue seleccionado o no está disponible.")

        self.disponibles.remove(numero)
        self.puntajes[jugador] += numero
        self.elegidos[jugador].append(numero)
        self.mensaje = f"{self.jugadores[jugador]} eligió {numero}; el número fue eliminado."

        if not self.disponibles:
            self.estado = "finalizada"
            if self.puntajes[0] > self.puntajes[1]:
                self.ganador = self.jugadores[0]
            elif self.puntajes[1] > self.puntajes[0]:
                self.ganador = self.jugadores[1]
            else:
                self.ganador = "Empate"
            self.mensaje = f"Partida finalizada. Resultado: {self.ganador}."
        else:
            self.turno = 1 - jugador

        return self.a_dict()

    def a_dict(self) -> dict[str, Any]:
        """Convierte la partida a datos simples para mostrarlos o enviarlos por JSON."""
        return {
            "jugadores": list(self.jugadores),
            "disponibles": list(self.disponibles),
            "puntajes": list(self.puntajes),
            "elegidos": [list(lista) for lista in self.elegidos],
            "turno": self.turno,
            "estado": self.estado,
            "ganador": self.ganador,
            "mensaje": self.mensaje,
        }


def mostrar(estado: dict[str, Any]) -> None:
    """Imprime el tablero, puntajes, turno y último resultado."""
    print("\n" + "=" * 56)
    print("DARDOS ELIMINATORIOS — Cada número solo puede elegirse una vez")
    print("Números disponibles:")
    print(" ".join(f"[{n:2}]" for n in estado["disponibles"]) or "(ninguno)")
    print("Puntajes:")
    for i, nombre in enumerate(estado["jugadores"]):
        indicador = "  <--- turno" if estado["estado"] == "en_curso" and i == estado["turno"] else ""
        print(f"  {nombre}: {estado['puntajes'][i]} puntos{indicador}")
    print(estado["mensaje"])
    if estado["estado"] == "finalizada":
        print(f"Ganador: {estado['ganador']}")
    print("=" * 56)


def pedir_numero(disponibles: list[int]) -> int:
    """Solicita una selección disponible y repite mientras la entrada sea inválida."""
    while True:
        entrada = input("Elige uno de los números disponibles: ").strip()
        try:
            numero = int(entrada)
        except ValueError:
            print("Entrada inválida: escribe un número entero de la lista.")
            continue
        if numero not in disponibles:
            print("Ese número no está disponible; ya se eligió o no pertenece a la lista.")
            continue
        return numero


def jugar_local() -> None:
    """Ejecuta una partida local para dos jugadores en una misma computadora."""
    nombres: list[str] = []
    for indice in (1, 2):
        nombre = input(f"Nombre del jugador {indice} (Enter para usar el predeterminado): ").strip()
        nombres.append(nombre or f"Jugador {indice}")

    partida = Partida(jugadores=(nombres[0], nombres[1]))
    while partida.estado == "en_curso":
        estado = partida.a_dict()
        mostrar(estado)
        jugador = partida.turno
        numero = pedir_numero(partida.disponibles)
        partida.seleccionar(jugador, numero)

    mostrar(partida.a_dict())


def enviar_json(conexion: socket.socket, datos: dict[str, Any]) -> None:
    """Envía un objeto JSON UTF-8 terminado en salto de línea."""
    carga = json.dumps(datos, ensure_ascii=False) + "\n"
    conexion.sendall(carga.encode("utf-8"))


def recibir_json(lector: Any) -> dict[str, Any]:
    """Lee una línea JSON del socket y comprueba que sea un objeto."""
    linea = lector.readline()
    if not linea:
        raise ConnectionError("El otro jugador cerró la conexión.")
    datos = json.loads(linea)
    if not isinstance(datos, dict):
        raise ValueError("El mensaje recibido no tiene el formato esperado.")
    return datos


def jugar_servidor(puerto: int) -> None:
    """El servidor controla al Jugador 1 y valida todas las jugadas del cliente."""
    partida = Partida()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor:
            servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                servidor.bind((IP_SERVIDOR, puerto))
            except OSError as error:
                print(f"No se pudo abrir {IP_SERVIDOR}:{puerto} ({error}).")
                print(f"Verifica que este computador tenga la IP {IP_SERVIDOR} (máscara {MASCARA}).")
                return
            servidor.listen(1)
            print(f"Servidor listo en {IP_SERVIDOR}:{puerto}; esperando al Jugador 2 ({IP_CLIENTE})...")
            while True:
                conexion, direccion = servidor.accept()
                if direccion[0] == IP_CLIENTE:
                    break
                print(f"Conexión rechazada de {direccion[0]}: solo se permite {IP_CLIENTE}.")
                conexion.close()
            with conexion:
                print(f"Cliente conectado desde {direccion[0]}:{direccion[1]}")
                with conexion.makefile("r", encoding="utf-8") as lector:
                    enviar_json(conexion, {"tipo": "estado", "partida": partida.a_dict()})

                    while partida.estado == "en_curso":
                        if partida.turno == 0:
                            mostrar(partida.a_dict())
                            numero = pedir_numero(partida.disponibles)
                            partida.seleccionar(0, numero)
                            enviar_json(conexion, {"tipo": "estado", "partida": partida.a_dict()})
                        else:
                            print("Esperando selección del Jugador 2...")
                            solicitud = recibir_json(lector)
                            if solicitud.get("tipo") != "seleccion":
                                enviar_json(conexion, {
                                    "tipo": "error",
                                    "mensaje": "Se esperaba un mensaje de selección.",
                                    "partida": partida.a_dict(),
                                })
                                continue
                            try:
                                partida.seleccionar(1, solicitud.get("numero"))
                            except ValueError as error:
                                enviar_json(conexion, {
                                    "tipo": "error",
                                    "mensaje": str(error),
                                    "partida": partida.a_dict(),
                                })
                                continue
                            enviar_json(conexion, {"tipo": "estado", "partida": partida.a_dict()})

                    print(partida.mensaje)
    except (OSError, ConnectionError, json.JSONDecodeError, ValueError) as error:
        print(f"La partida se interrumpió: {error}")


def jugar_cliente(host: str, puerto: int) -> None:
    """Conecta al servidor, muestra el estado y envía las selecciones del Jugador 2."""
    try:
        with socket.create_connection((host, puerto), timeout=10,
                                      source_address=(IP_CLIENTE, 0)) as conexion:
            conexion.settimeout(None)
            print(f"Conectado a {host}:{puerto}")
            with conexion.makefile("r", encoding="utf-8") as lector:
                while True:
                    respuesta = recibir_json(lector)
                    if respuesta.get("tipo") == "error":
                        print(f"Selección rechazada: {respuesta.get('mensaje', 'error')}")
                        estado = respuesta.get("partida")
                        if estado:
                            mostrar(estado)
                            if estado["estado"] == "en_curso" and estado["turno"] == 1:
                                numero = pedir_numero(estado["disponibles"])
                                enviar_json(conexion, {"tipo": "seleccion", "numero": numero})
                        continue

                    if respuesta.get("tipo") != "estado" or "partida" not in respuesta:
                        raise ValueError("El servidor envió un mensaje desconocido.")

                    estado = respuesta["partida"]
                    mostrar(estado)
                    if estado["estado"] == "finalizada":
                        break

                    if estado["turno"] == 1:
                        numero = pedir_numero(estado["disponibles"])
                        enviar_json(conexion, {"tipo": "seleccion", "numero": numero})
    except (OSError, ConnectionError, json.JSONDecodeError, ValueError, KeyError) as error:
        print(f"No se pudo continuar la partida: {error}")
        if isinstance(error, OSError):
            print(f"Verifica que este computador tenga la IP {IP_CLIENTE} (máscara {MASCARA}) "
                  f"y que el servidor {host}:{puerto} esté en ejecución.")


# ---------------------------------------------------------------------------
# Interfaz gráfica (tkinter): tablero de dardos clicable con los puntajes
# en el centro. Usa las mismas reglas (Partida) y el mismo protocolo de red.
# ---------------------------------------------------------------------------
# Orden real de un tablero de dardos, en sentido horario empezando por arriba.
ORDEN_TABLERO = (20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5)
assert sorted(ORDEN_TABLERO) == sorted(NUMEROS_INICIALES)

FUENTE = "Segoe UI"
COLOR_FONDO = "#14161a"
COLOR_ALAMBRE = "#9aa0a6"
COLOR_DESTELLO = "#ffd166"
COLOR_APAGADO = "#3a3f47"
COLORES_JUGADOR = (
    {"vivo": "#4aa3ff", "claro": "#3b6ea5", "oscuro": "#24476d"},  # Jugador 1: azul
    {"vivo": "#ff9f43", "claro": "#c0733a", "oscuro": "#8a4d22"},  # Jugador 2: naranja
)


class JuegoLocal:
    """Dos jugadores en el mismo computador."""
    mi_jugador = None  # None = ambos jugadores usan esta ventana

    def __init__(self, nombres: tuple[str, str], cola: queue.Queue) -> None:
        self.nombres = tuple(nombres)
        self.cola = cola
        self.partida = Partida(jugadores=self.nombres)

    def estado_inicial(self) -> dict[str, Any]:
        return self.partida.a_dict()

    def iniciar(self) -> None:
        pass

    def elegir(self, numero: int) -> str | None:
        try:
            self.partida.seleccionar(self.partida.turno, numero)
        except ValueError as error:
            return str(error)
        self.cola.put(("estado", self.partida.a_dict()))
        return None

    def reiniciar(self) -> None:
        self.partida = Partida(jugadores=self.nombres)
        self.cola.put(("estado", self.partida.a_dict()))

    def cerrar(self) -> None:
        pass


class JuegoServidor:
    """Jugador 1: la ventana es el servidor y la partida vive aquí."""
    mi_jugador = 0

    def __init__(self, puerto: int, cola: queue.Queue) -> None:
        self.puerto = puerto
        self.cola = cola
        self.partida = Partida()
        self.lock = threading.Lock()  # protege la partida y los envíos por el socket
        self.conexion: socket.socket | None = None
        self.detener = threading.Event()

    def estado_inicial(self) -> dict[str, Any]:
        return self.partida.a_dict()

    def iniciar(self) -> None:
        self.cola.put(("bloqueo", f"Esperando al Jugador 2 ({IP_CLIENTE}) en {IP_SERVIDOR}:{self.puerto}..."))
        threading.Thread(target=self._hilo, daemon=True).start()

    def _hilo(self) -> None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor:
                servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    servidor.bind((IP_SERVIDOR, self.puerto))
                except OSError as error:
                    self.cola.put(("fatal", f"No se pudo abrir {IP_SERVIDOR}:{self.puerto} ({error}). "
                                            f"Verifica que este computador tenga la IP {IP_SERVIDOR} "
                                            f"(máscara {MASCARA}) y que el puerto no esté en uso."))
                    return
                servidor.listen(1)
                servidor.settimeout(0.5)
                conexion = None
                while not self.detener.is_set():
                    try:
                        candidato, direccion = servidor.accept()
                    except socket.timeout:
                        continue
                    if direccion[0] == IP_CLIENTE:
                        conexion = candidato
                        break
                    self.cola.put(("aviso", f"Conexión rechazada de {direccion[0]}: solo se permite {IP_CLIENTE}."))
                    candidato.close()
                if conexion is None:
                    return
                conexion.settimeout(None)
                with conexion:
                    with self.lock:
                        self.conexion = conexion
                        estado = self.partida.a_dict()
                        enviar_json(conexion, {"tipo": "estado", "partida": estado})
                    self.cola.put(("bloqueo", None))
                    self.cola.put(("estado", estado))
                    with conexion.makefile("r", encoding="utf-8") as lector:
                        while not self.detener.is_set():
                            self._procesar(recibir_json(lector), conexion)
        except (OSError, ConnectionError, json.JSONDecodeError, ValueError) as error:
            if not self.detener.is_set() and self.partida.estado == "en_curso":
                self.cola.put(("fatal", f"Se perdió la conexión con el Jugador 2: {error}"))

    def _procesar(self, solicitud: dict[str, Any], conexion: socket.socket) -> None:
        """Valida la jugada del cliente (Jugador 2) y responde con el estado."""
        with self.lock:
            if solicitud.get("tipo") != "seleccion":
                enviar_json(conexion, {"tipo": "error", "mensaje": "Se esperaba un mensaje de selección.",
                                       "partida": self.partida.a_dict()})
                return
            try:
                self.partida.seleccionar(1, solicitud.get("numero"))
            except ValueError as error:
                enviar_json(conexion, {"tipo": "error", "mensaje": str(error),
                                       "partida": self.partida.a_dict()})
                return
            estado = self.partida.a_dict()
            enviar_json(conexion, {"tipo": "estado", "partida": estado})
        self.cola.put(("estado", estado))

    def elegir(self, numero: int) -> str | None:
        with self.lock:
            if self.conexion is None:
                return "Todavía no se conecta el Jugador 2."
            try:
                self.partida.seleccionar(0, numero)
            except ValueError as error:
                return str(error)
            estado = self.partida.a_dict()
            try:
                enviar_json(self.conexion, {"tipo": "estado", "partida": estado})
            except OSError as error:
                self.cola.put(("fatal", f"Se perdió la conexión con el Jugador 2: {error}"))
        self.cola.put(("estado", estado))
        return None

    def cerrar(self) -> None:
        self.detener.set()
        if self.conexion is not None:
            try:
                self.conexion.close()
            except OSError:
                pass


class JuegoCliente:
    """Jugador 2: la ventana se conecta al servidor y solo envía selecciones."""
    mi_jugador = 1

    def __init__(self, host: str, puerto: int, cola: queue.Queue) -> None:
        self.host = host
        self.puerto = puerto
        self.cola = cola
        self.conexion: socket.socket | None = None
        self.esperando = False   # hay una selección enviada sin respuesta todavía
        self.finalizada = False
        self.detener = threading.Event()

    def estado_inicial(self) -> dict[str, Any]:
        return Partida().a_dict()

    def iniciar(self) -> None:
        self.cola.put(("bloqueo", f"Conectando con {self.host}:{self.puerto}..."))
        threading.Thread(target=self._hilo, daemon=True).start()

    def _conectar(self) -> socket.socket | None:
        """Reintenta mientras el servidor aún no esté listo."""
        intento = 0
        while not self.detener.is_set():
            intento += 1
            try:
                return socket.create_connection((self.host, self.puerto), timeout=5,
                                                source_address=(IP_CLIENTE, 0))
            except (ConnectionRefusedError, socket.timeout):
                self.cola.put(("bloqueo", f"Esperando al servidor {self.host}:{self.puerto}... (intento {intento})"))
                self.detener.wait(2)
            except OSError as error:
                self.cola.put(("fatal", f"No se pudo conectar ({error}). Verifica que este computador tenga "
                                        f"la IP {IP_CLIENTE} (máscara {MASCARA}) y que {self.host} sea alcanzable."))
                return None
        return None

    def _hilo(self) -> None:
        conexion = self._conectar()
        if conexion is None:
            return
        try:
            with conexion:
                conexion.settimeout(None)
                self.conexion = conexion
                with conexion.makefile("r", encoding="utf-8") as lector:
                    while not self.detener.is_set():
                        respuesta = recibir_json(lector)
                        self.esperando = False
                        estado = respuesta.get("partida")
                        if respuesta.get("tipo") == "error":
                            self.cola.put(("aviso", f"Selección rechazada: {respuesta.get('mensaje', 'error')}"))
                        elif respuesta.get("tipo") != "estado" or estado is None:
                            raise ValueError("El servidor envió un mensaje desconocido.")
                        if estado:
                            self.finalizada = estado.get("estado") == "finalizada"
                            self.cola.put(("bloqueo", None))
                            self.cola.put(("estado", estado))
        except (OSError, ConnectionError, json.JSONDecodeError, ValueError, KeyError) as error:
            if not self.detener.is_set() and not self.finalizada:
                self.cola.put(("fatal", f"Se perdió la conexión con el servidor: {error}"))

    def elegir(self, numero: int) -> str | None:
        if self.conexion is None:
            return "Todavía no estás conectado al servidor."
        if self.esperando:
            return None
        try:
            enviar_json(self.conexion, {"tipo": "seleccion", "numero": numero})
        except OSError as error:
            return f"No se pudo enviar la selección: {error}"
        self.esperando = True
        return None

    def cerrar(self) -> None:
        self.detener.set()
        if self.conexion is not None:
            try:
                self.conexion.close()
            except OSError:
                pass


class TableroDardos:
    """Ventana del juego: tablero de dardos con los puntajes en el centro.

    Funciona igual para los tres modos; solo cambia el objeto `juego`
    (JuegoLocal, JuegoServidor o JuegoCliente). Los hilos de red dejan sus
    mensajes en una cola que esta ventana lee cada 80 ms (tkinter no es
    seguro para usarse desde otros hilos).
    """

    def __init__(self, raiz: Any, juego: Any) -> None:
        self.raiz = raiz
        self.juego = juego
        self.cola = juego.cola
        self.mi = juego.mi_jugador
        self.estado = juego.estado_inicial()
        self.bloqueo: str | None = None   # texto mientras se espera la conexión
        self.fatal: str | None = None     # error de conexión irrecuperable
        self.aviso_texto: str | None = None
        self.hover: int | None = None
        self.flash_numero: int | None = None
        self.flash_jugador: int | None = None
        self._id_flash = None
        self._id_aviso = None
        self._id_sondeo = None

        raiz.title("Dardos Eliminatorios")
        raiz.configure(bg=COLOR_FONDO)
        raiz.minsize(520, 600)
        raiz.protocol("WM_DELETE_WINDOW", self.cerrar)

        self.var_estado = tk.StringVar()
        self.var_mensaje = tk.StringVar()
        self.lbl_estado = tk.Label(raiz, textvariable=self.var_estado, font=(FUENTE, 17, "bold"),
                                   bg=COLOR_FONDO, fg="white", wraplength=680, justify="center")
        self.lbl_estado.pack(pady=(12, 0))
        self.lbl_mensaje = tk.Label(raiz, textvariable=self.var_mensaje, font=(FUENTE, 11),
                                    bg=COLOR_FONDO, fg="#aab0b8", wraplength=680, justify="center")
        self.lbl_mensaje.pack(pady=(2, 0))

        self.canvas = tk.Canvas(raiz, bg=COLOR_FONDO, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=6)

        inferior = tk.Frame(raiz, bg=COLOR_FONDO)
        inferior.pack(fill="x", padx=16, pady=(0, 10))
        inferior.columnconfigure(0, weight=1, uniform="p")
        inferior.columnconfigure(1, weight=1, uniform="p")
        self.lbl_elegidos = []
        for j in (0, 1):
            etiqueta = tk.Label(inferior, font=(FUENTE, 10), bg=COLOR_FONDO, fg=COLORES_JUGADOR[j]["vivo"],
                                anchor="w", justify="left", wraplength=330)
            etiqueta.grid(row=0, column=j, sticky="we", padx=4)
            self.lbl_elegidos.append(etiqueta)
        botones = tk.Frame(inferior, bg=COLOR_FONDO)
        botones.grid(row=1, column=0, columnspan=2, pady=(8, 0))
        if hasattr(juego, "reiniciar"):
            tk.Button(botones, text="Nueva partida", command=self.reiniciar, bg="#2d6cdf", fg="white",
                      activebackground="#4a86f0", activeforeground="white", relief="flat",
                      padx=14, pady=4).pack(side="left", padx=6)
        tk.Button(botones, text="Salir", command=self.cerrar, bg="#3a3f47", fg="white",
                  activebackground="#555b65", activeforeground="white", relief="flat",
                  padx=18, pady=4).pack(side="left", padx=6)

        self.canvas.bind("<Configure>", lambda _evento: self.dibujar())
        self.canvas.bind("<Motion>", self._al_mover)
        self.canvas.bind("<Leave>", self._al_salir)
        self.canvas.bind("<Button-1>", self._al_clic)

        self.juego.iniciar()
        self.refrescar()
        self._sondear()

    # ----- estado y mensajes ------------------------------------------------
    def _activo(self) -> bool:
        """True si quien usa esta ventana puede elegir un número ahora mismo."""
        e = self.estado
        return (self.fatal is None and self.bloqueo is None and e["estado"] == "en_curso"
                and (self.mi is None or e["turno"] == self.mi))

    def _drenar(self) -> None:
        try:
            while True:
                tipo, *datos = self.cola.get_nowait()
                if tipo == "estado":
                    self.actualizar(datos[0])
                elif tipo == "bloqueo":
                    self.bloqueo = datos[0]
                    self.refrescar()
                elif tipo == "aviso":
                    self.aviso(datos[0])
                elif tipo == "fatal":
                    self.fatal = datos[0]
                    self.refrescar()
        except queue.Empty:
            pass

    def _sondear(self) -> None:
        self._drenar()
        self._id_sondeo = self.raiz.after(80, self._sondear)

    def actualizar(self, nuevo: dict[str, Any]) -> None:
        """Recibe un estado nuevo y destaca el número recién elegido."""
        antes = self.estado.get("elegidos", [[], []])
        despues = nuevo.get("elegidos", [[], []])
        for j in (0, 1):
            if len(despues[j]) > len(antes[j]):
                self.flash_numero, self.flash_jugador = despues[j][-1], j
                if self._id_flash:
                    self.raiz.after_cancel(self._id_flash)
                self._id_flash = self.raiz.after(1300, self._apagar_destello)
        self.estado = nuevo
        self.refrescar()

    def _apagar_destello(self) -> None:
        self.flash_numero = self.flash_jugador = None
        self._id_flash = None
        self.dibujar()

    def aviso(self, texto: str) -> None:
        """Mensaje temporal (por ejemplo, jugada no válida)."""
        self.aviso_texto = texto
        if self._id_aviso:
            self.raiz.after_cancel(self._id_aviso)
        self._id_aviso = self.raiz.after(3500, self._quitar_aviso)
        self._actualizar_textos()

    def _quitar_aviso(self) -> None:
        self.aviso_texto = None
        self._id_aviso = None
        self._actualizar_textos()

    def refrescar(self) -> None:
        self._actualizar_textos()
        self.dibujar()

    def _actualizar_textos(self) -> None:
        e = self.estado
        nombres = e["jugadores"]
        if self.fatal:
            titulo, color, detalle = "Sin conexión", "#ff6b6b", self.fatal
        elif self.bloqueo:
            titulo, color, detalle = self.bloqueo, "#cfd3d8", ""
        elif e["estado"] == "finalizada":
            if e["ganador"] == "Empate":
                titulo, color = "¡Empate!", COLOR_DESTELLO
            else:
                gana = nombres.index(e["ganador"]) if e["ganador"] in nombres else 0
                titulo, color = f"¡Ganó {e['ganador']}!", COLORES_JUGADOR[gana]["vivo"]
            detalle = e["mensaje"]
        else:
            turno = e["turno"]
            color = COLORES_JUGADOR[turno]["vivo"]
            if self.mi is None:
                titulo = f"Turno de {nombres[turno]}: elige un número"
            elif turno == self.mi:
                titulo = "Tu turno: elige un número"
            else:
                titulo = f"Esperando a {nombres[turno]}..."
            detalle = e["mensaje"]
        self.var_estado.set(titulo)
        self.lbl_estado.configure(fg=color)
        if self.aviso_texto and not self.fatal:
            self.var_mensaje.set(self.aviso_texto)
            self.lbl_mensaje.configure(fg=COLOR_DESTELLO)
        else:
            self.var_mensaje.set(detalle)
            self.lbl_mensaje.configure(fg="#ff9d9d" if self.fatal else "#aab0b8")
        elegidos = e.get("elegidos", [[], []])
        for j in (0, 1):
            lista = " · ".join(str(n) for n in elegidos[j]) or "—"
            self.lbl_elegidos[j].configure(text=f"{nombres[j]} eligió: {lista}")

    # ----- dibujo del tablero ----------------------------------------------
    def _geometria(self) -> tuple[float, float, float]:
        ancho = max(self.canvas.winfo_width(), 100)
        alto = max(self.canvas.winfo_height(), 100)
        return ancho / 2, alto / 2, min(ancho, alto) / 2 - 8

    def _segmento_en(self, x: float, y: float) -> int | None:
        """Índice del sector (0 = el 20, arriba) bajo el punto, o None si cae fuera."""
        cx, cy, radio = self._geometria()
        dx, dy = x - cx, y - cy
        distancia = math.hypot(dx, dy)
        if distancia > radio or distancia < 0.34 * radio:
            return None
        angulo = (math.degrees(math.atan2(dx, -dy)) + 9) % 360  # horario desde arriba
        return int(angulo // 18)

    def dibujar(self) -> None:
        c = self.canvas
        c.delete("all")
        cx, cy, R = self._geometria()
        e = self.estado
        dueno = {n: j for j, lista in enumerate(e.get("elegidos", [[], []])) for n in lista}
        fuente_num = (FUENTE, max(9, int(R * 0.062)), "bold")

        # Sectores: anillo de números, doble, simple exterior, triple, simple interior.
        for i, n in enumerate(ORDEN_TABLERO):
            j = dueno.get(n)
            if j is None:
                simple = "#16181c" if i % 2 == 0 else "#f1e4bd"
                aro = "#c0392b" if i % 2 == 0 else "#1f8a4c"
                fondo_num, color_num = "#0d0e10", "#ffffff"
            else:  # número eliminado: el sector toma el color de quien lo eligió
                simple, aro = COLORES_JUGADOR[j]["claro"], COLORES_JUGADOR[j]["oscuro"]
                fondo_num, color_num = "#1b1d22", "#7a808a"
            for fraccion, color in ((1.0, fondo_num), (0.87, aro), (0.80, simple), (0.56, aro), (0.49, simple)):
                r = R * fraccion
                c.create_arc(cx - r, cy - r, cx + r, cy + r, start=81 - 18 * i, extent=18,
                             fill=color, outline=COLOR_ALAMBRE, style="pieslice")
            ang = math.radians(18 * i)
            c.create_text(cx + 0.935 * R * math.sin(ang), cy - 0.935 * R * math.cos(ang),
                          text=str(n), fill=color_num, font=fuente_num)
            if j is not None:  # ficha con el número del jugador que lo eligió
                px, py, rc = cx + 0.68 * R * math.sin(ang), cy - 0.68 * R * math.cos(ang), 0.05 * R
                c.create_oval(px - rc, py - rc, px + rc, py + rc, fill=COLORES_JUGADOR[j]["vivo"],
                              outline="#0b0c0e", width=2)
                c.create_text(px, py, text=str(j + 1), fill="#0b0c0e", font=(FUENTE, max(8, int(R * 0.055)), "bold"))

        # Contornos: sector bajo el cursor y último número elegido.
        def contorno(indice: int, color: str, ancho: int) -> None:
            c.create_arc(cx - R, cy - R, cx + R, cy + R, start=81 - 18 * indice, extent=18,
                         fill="", outline=color, width=ancho, style="pieslice")

        if self.hover is not None and self._activo():
            contorno(self.hover, "#ffffff", 3)
        if self.flash_numero in ORDEN_TABLERO:
            contorno(ORDEN_TABLERO.index(self.flash_numero), COLOR_DESTELLO, 4)

        self._dibujar_centro(cx, cy, R)

    def _dibujar_centro(self, cx: float, cy: float, R: float) -> None:
        """Centro del tablero: marcador de los dos jugadores y turno actual."""
        c = self.canvas
        e = self.estado
        rh = 0.34 * R
        c.create_oval(cx - rh, cy - rh, cx + rh, cy + rh, fill="#0f1216", outline=COLOR_ALAMBRE, width=2)

        # Semicírculos: el del jugador con el turno (o el ganador) se enciende.
        encendidos = [False, False]
        colores = [COLOR_APAGADO, COLOR_APAGADO]
        if self.fatal is None and self.bloqueo is None:
            if e["estado"] == "en_curso":
                encendidos[e["turno"]] = True
            elif e["ganador"] == "Empate":
                colores = [COLOR_DESTELLO, COLOR_DESTELLO]
            elif e["ganador"] in e["jugadores"]:
                encendidos[e["jugadores"].index(e["ganador"])] = True
        for j in (0, 1):
            if encendidos[j]:
                colores[j] = COLORES_JUGADOR[j]["vivo"]
        rb = rh - 0.022 * R
        ancho_aro = max(4, int(R * 0.032))
        c.create_arc(cx - rb, cy - rb, cx + rb, cy + rb, start=0, extent=180, style="arc",
                     outline=colores[0], width=ancho_aro)
        c.create_arc(cx - rb, cy - rb, cx + rb, cy + rb, start=180, extent=180, style="arc",
                     outline=colores[1], width=ancho_aro)

        # Nombres y puntajes.
        fuente_nombre = (FUENTE, max(8, int(R * 0.05)), "bold")
        fuente_puntaje = (FUENTE, max(12, int(R * 0.115)), "bold")
        fuente_suma = (FUENTE, max(8, int(R * 0.055)), "bold")
        posiciones = ((-0.205, -0.095), (0.085, 0.195))  # (nombre, puntaje) de cada jugador
        for j in (0, 1):
            nombre = e["jugadores"][j]
            if len(nombre) > 11:
                nombre = nombre[:10] + "…"
            y_nombre, y_puntaje = posiciones[j]
            c.create_text(cx, cy + y_nombre * R, text=nombre, fill=COLORES_JUGADOR[j]["vivo"], font=fuente_nombre)
            destello = self.flash_jugador == j
            c.create_text(cx, cy + y_puntaje * R, text=str(e["puntajes"][j]),
                          fill=COLOR_DESTELLO if destello else "#ffffff", font=fuente_puntaje)
            if destello and self.flash_numero is not None:
                separacion = (0.0415 * len(str(e["puntajes"][j])) + 0.025) * R  # a la derecha del puntaje
                c.create_text(cx + separacion, cy + y_puntaje * R, text=f"+{self.flash_numero}", anchor="w",
                              fill=COLOR_DESTELLO, font=fuente_suma)
        c.create_line(cx - 0.2 * R, cy, cx + 0.2 * R, cy, fill="#2a2f37", width=2)

    # ----- interacción ------------------------------------------------------
    def _al_mover(self, evento: Any) -> None:
        indice = self._segmento_en(evento.x, evento.y)
        valido = (indice is not None and self._activo()
                  and ORDEN_TABLERO[indice] in self.estado["disponibles"])
        nuevo = indice if valido else None
        self.canvas.configure(cursor="hand2" if valido else "")
        if nuevo != self.hover:
            self.hover = nuevo
            self.dibujar()

    def _al_salir(self, _evento: Any) -> None:
        if self.hover is not None:
            self.hover = None
            self.dibujar()

    def _al_clic(self, evento: Any) -> None:
        indice = self._segmento_en(evento.x, evento.y)
        if indice is None or self.fatal:
            return
        numero = ORDEN_TABLERO[indice]
        e = self.estado
        if self.bloqueo:
            self.aviso("Todavía no hay conexión con el otro jugador.")
        elif e["estado"] != "en_curso":
            self.aviso("La partida ya terminó.")
        elif self.mi is not None and e["turno"] != self.mi:
            self.aviso("Todavía no es tu turno.")
        elif numero not in e["disponibles"]:
            self.aviso(f"El {numero} ya fue elegido.")
        else:
            error = self.juego.elegir(numero)
            if error:
                self.aviso(error)
            self._drenar()

    def reiniciar(self) -> None:
        self.flash_numero = self.flash_jugador = None
        self.juego.reiniciar()
        self._drenar()

    def cerrar(self) -> None:
        for identificador in (self._id_sondeo, self._id_flash, self._id_aviso):
            if identificador:
                try:
                    self.raiz.after_cancel(identificador)
                except Exception:
                    pass
        self.juego.cerrar()
        self.raiz.destroy()


class Lanzador:
    """Pantalla inicial: elegir partida local, servidor o cliente."""

    def __init__(self, raiz: Any, al_empezar: Any) -> None:
        self.raiz = raiz
        self.al_empezar = al_empezar
        raiz.title("Dardos Eliminatorios")
        raiz.configure(bg=COLOR_FONDO)
        raiz.geometry("560x660")
        self.marco = tk.Frame(raiz, bg=COLOR_FONDO)
        self.marco.pack(fill="both", expand=True, padx=28, pady=20)

        tk.Label(self.marco, text="DARDOS ELIMINATORIOS", font=(FUENTE, 22, "bold"),
                 fg="white", bg=COLOR_FONDO).pack()
        tk.Label(self.marco, text="Elige un número del tablero: desaparece y suma a tu marcador.\n"
                                  "Gana quien tenga más puntos cuando se acaben los números.",
                 font=(FUENTE, 10), fg="#aab0b8", bg=COLOR_FONDO, justify="center").pack(pady=(4, 14))

        caja = self._caja("Partida local (2 jugadores en este computador)")
        self.var_nombre1 = tk.StringVar(value="Jugador 1")
        self.var_nombre2 = tk.StringVar(value="Jugador 2")
        self._fila(caja, "Jugador 1", self.var_nombre1)
        self._fila(caja, "Jugador 2", self.var_nombre2)
        self._boton(caja, "Jugar local", self._local)

        caja = self._caja(f"Partida en red LAN (máscara {MASCARA})")
        self.var_puerto = tk.StringVar(value=str(PUERTO_PREDETERMINADO))
        self.var_host = tk.StringVar(value=IP_SERVIDOR)
        self._fila(caja, "Puerto", self.var_puerto)
        self._boton(caja, f"Crear partida (servidor {IP_SERVIDOR})", self._servidor)
        self._fila(caja, "IP del servidor", self.var_host)
        self._boton(caja, f"Unirse a partida (cliente {IP_CLIENTE})", self._cliente)

        self.var_error = tk.StringVar()
        tk.Label(self.marco, textvariable=self.var_error, fg="#ff6b6b", bg=COLOR_FONDO,
                 font=(FUENTE, 10), wraplength=480).pack(pady=4)

    def _caja(self, titulo: str) -> Any:
        caja = tk.LabelFrame(self.marco, text=f" {titulo} ", fg="#cfd3d8", bg=COLOR_FONDO,
                             font=(FUENTE, 10, "bold"), padx=12, pady=8)
        caja.pack(fill="x", pady=6)
        return caja

    def _fila(self, padre: Any, texto: str, variable: Any) -> None:
        fila = tk.Frame(padre, bg=COLOR_FONDO)
        fila.pack(fill="x", pady=2)
        tk.Label(fila, text=texto, width=14, anchor="w", fg="white", bg=COLOR_FONDO,
                 font=(FUENTE, 10)).pack(side="left")
        tk.Entry(fila, textvariable=variable, bg="#23262d", fg="white", insertbackground="white",
                 relief="flat", font=(FUENTE, 11)).pack(side="left", fill="x", expand=True, ipady=3)

    def _boton(self, padre: Any, texto: str, comando: Any) -> None:
        tk.Button(padre, text=texto, command=comando, bg="#2d6cdf", fg="white", activebackground="#4a86f0",
                  activeforeground="white", relief="flat", font=(FUENTE, 11, "bold"),
                  pady=6).pack(fill="x", pady=(6, 2))

    def _puerto(self) -> int | None:
        texto = self.var_puerto.get().strip()
        if texto.isdigit() and 1 <= int(texto) <= 65535:
            return int(texto)
        self.var_error.set("El puerto debe ser un número entre 1 y 65535.")
        return None

    def _local(self) -> None:
        nombres = (self.var_nombre1.get().strip() or "Jugador 1", self.var_nombre2.get().strip() or "Jugador 2")
        self.al_empezar("local", IP_SERVIDOR, PUERTO_PREDETERMINADO, nombres)

    def _servidor(self) -> None:
        puerto = self._puerto()
        if puerto is not None:
            self.al_empezar("servidor", IP_SERVIDOR, puerto, ("Jugador 1", "Jugador 2"))

    def _cliente(self) -> None:
        puerto = self._puerto()
        if puerto is not None:
            host = self.var_host.get().strip() or IP_SERVIDOR
            self.al_empezar("cliente", host, puerto, ("Jugador 1", "Jugador 2"))


def _activar_dpi() -> None:
    """En Windows evita que la ventana se vea borrosa en pantallas con escala."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def lanzar_gui(modo: str | None = None, host: str = IP_SERVIDOR, puerto: int = PUERTO_PREDETERMINADO) -> bool:
    """Abre la ventana. Devuelve False si no se pudo abrir (p. ej. sin pantalla)."""
    _activar_dpi()
    try:
        raiz = tk.Tk()
    except tk.TclError as error:
        print(f"No se pudo abrir la ventana gráfica ({error}); se usa la versión de texto.")
        return False

    def empezar(modo_elegido: str, host_elegido: str, puerto_elegido: int, nombres: tuple[str, str]) -> None:
        for hijo in raiz.winfo_children():
            hijo.destroy()
        cola: queue.Queue = queue.Queue()
        if modo_elegido == "local":
            juego: Any = JuegoLocal(nombres, cola)
        elif modo_elegido == "servidor":
            juego = JuegoServidor(puerto_elegido, cola)
        else:
            juego = JuegoCliente(host_elegido, puerto_elegido, cola)
        ancho = min(760, raiz.winfo_screenwidth() - 80)
        alto = min(880, raiz.winfo_screenheight() - 100)
        raiz.geometry(f"{ancho}x{alto}+40+20")
        raiz.tablero = TableroDardos(raiz, juego)  # type: ignore[attr-defined]

    if modo is None:
        Lanzador(raiz, empezar)
    else:
        empezar(modo, host, puerto, ("Jugador 1", "Jugador 2"))
    raiz.mainloop()
    return True


def crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Dardos con números que se eliminan al seleccionarlos.")
    parser.add_argument("--consola", action="store_true",
                        help="usar la versión de texto en vez de la ventana (va antes del modo)")
    subparsers = parser.add_subparsers(dest="modo")

    subparsers.add_parser("local", help="Jugar dos personas en una computadora")

    servidor = subparsers.add_parser("servidor", help="Iniciar servidor LAN como Jugador 1")
    servidor.add_argument("puerto", nargs="?", type=int, default=PUERTO_PREDETERMINADO)

    cliente = subparsers.add_parser("cliente", help=f"Conectarse como Jugador 2 desde {IP_CLIENTE}")
    cliente.add_argument("host", nargs="?", default=IP_SERVIDOR,
                         help=f"IP del servidor (predeterminada: {IP_SERVIDOR})")
    cliente.add_argument("puerto", nargs="?", type=int, default=PUERTO_PREDETERMINADO)
    return parser


def pedir_puerto(texto: str = "Puerto") -> int:
    """Pide un puerto por teclado; Enter usa el predeterminado."""
    while True:
        entrada = input(f"{texto} (Enter = {PUERTO_PREDETERMINADO}): ").strip()
        if not entrada:
            return PUERTO_PREDETERMINADO
        if entrada.isdigit() and 1 <= int(entrada) <= 65535:
            return int(entrada)
        print("El puerto debe ser un número entre 1 y 65535.")


def menu_interactivo() -> argparse.Namespace:
    """Se usa cuando el programa se ejecuta sin argumentos (p. ej. botón Run de VS Code)."""
    print("=" * 56)
    print("DARDOS ELIMINATORIOS")
    print("  1) Jugar local (2 jugadores en este computador)")
    print(f"  2) Crear partida LAN (servidor / Jugador 1, {IP_SERVIDOR})")
    print(f"  3) Unirse a partida LAN (cliente / Jugador 2, {IP_CLIENTE})")
    print("  0) Salir")
    print("=" * 56)
    while True:
        opcion = input("Elige una opción: ").strip()
        if opcion == "1":
            return argparse.Namespace(modo="local")
        if opcion == "2":
            return argparse.Namespace(modo="servidor", puerto=pedir_puerto())
        if opcion == "3":
            host = input(f"IP del servidor (Enter = {IP_SERVIDOR}): ").strip() or IP_SERVIDOR
            return argparse.Namespace(modo="cliente", host=host, puerto=pedir_puerto())
        if opcion == "0":
            raise SystemExit(0)
        print("Opción inválida. Escribe 1, 2, 3 o 0.")


def ejecutar_consola(argumentos: argparse.Namespace) -> None:
    """Versión de texto del juego (la original)."""
    if argumentos.modo is None:
        argumentos = menu_interactivo()
    if argumentos.modo == "local":
        jugar_local()
    elif argumentos.modo == "servidor":
        jugar_servidor(argumentos.puerto)
    elif argumentos.modo == "cliente":
        jugar_cliente(argumentos.host, argumentos.puerto)


def main() -> None:
    validar_red()
    argumentos = crear_parser().parse_args()
    puerto = getattr(argumentos, "puerto", PUERTO_PREDETERMINADO)
    if not 1 <= puerto <= 65535:
        raise SystemExit("El puerto debe estar entre 1 y 65535.")

    if not argumentos.consola:
        if tk is None:
            print("Tkinter no está disponible en este Python; se usa la versión de texto.")
        elif lanzar_gui(argumentos.modo, getattr(argumentos, "host", IP_SERVIDOR), puerto):
            return
    ejecutar_consola(argumentos)


if __name__ == "__main__":
    main()
