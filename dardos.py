#!/usr/bin/env python3
"""Dardos 301: juego local para dos jugadores, hecho con Python y Tkinter."""
import math
import tkinter as tk
from tkinter import messagebox

ANCHO, ALTO = 900, 700
CX, CY, RADIO = 450, 340, 260
NUMEROS = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]

class Dardos301:
    def __init__(self, root):
        self.root = root
        root.title("Dardos 301 — Python")
        root.resizable(False, False)
        self.canvas = tk.Canvas(root, width=ANCHO, height=ALTO, bg="#111827", highlightthickness=0)
        self.canvas.pack()
        self.puntuaciones = [301, 301]
        self.jugadores = ["Jugador 1", "Jugador 2"]
        self.turno = 0
        self.tiros_turno = 0
        self.puntos_turno = 0
        self.terminado = False
        self.historial = []
        self.dibujar()
        self.canvas.bind("<Button-1>", self.lanzar)

    def texto(self, x, y, texto, size=16, color="white", bold=False, anchor="center"):
        self.canvas.create_text(x, y, text=texto, fill=color, font=("Arial", size, "bold" if bold else "normal"), anchor=anchor)

    def dibujar_tablero(self):
        c = self.canvas
        c.create_oval(CX-RADIO-5, CY-RADIO-5, CX+RADIO+5, CY+RADIO+5, fill="#e5e7eb", outline="#9ca3af", width=3)
        # Sectores de puntuación, de fuera hacia dentro.
        for i, numero in enumerate(NUMEROS):
            inicio = -9 + i*18
            for r1, r2, color in [(218, 260, "#166534" if i%2==0 else "#b91c1c"),
                                   (135, 218, "#f3f4f6" if i%2==0 else "#1f2937"),
                                   (125, 135, "#b91c1c" if i%2==0 else "#166534"),
                                   (14, 125, "#f3f4f6" if i%2==0 else "#1f2937")]:
                c.create_arc(CX-r2, CY-r2, CX+r2, CY+r2, start=inicio, extent=18,
                             style="pieslice", fill=color, outline="#d1d5db", width=1)
            ang = math.radians(i*18)
            tx, ty = CX + 239*math.sin(ang), CY - 239*math.cos(ang)
            self.text(tx, ty, str(numero), 15, "#111827", True)
        # Centro y anillos de bull.
        c.create_oval(CX-14, CY-14, CX+14, CY+14, fill="#b91c1c", outline="white", width=1)
        c.create_oval(CX-5, CY-5, CX+5, CY+5, fill="#166534", outline="white", width=1)

    def dibujar(self):
        self.canvas.delete("all")
        self.text(ANCHO//2, 32, "DARDOS 301", 27, "#fbbf24", True)
        self.text(ANCHO//2, 65, "Haz clic en el tablero para lanzar · Hay que llegar exactamente a 0", 12, "#cbd5e1")
        # Marcador
        for i, x in enumerate([165, 735]):
            activo = i == self.turno and not self.terminado
            color = "#fbbf24" if activo else "#94a3b8"
            self.text(x, 112, self.jugadores[i], 18, color, True)
            self.text(x, 151, str(self.puntuaciones[i]), 34, "white", True)
            if activo:
                self.text(x, 179, "TU TURNO", 10, "#34d399", True)
        self.dibujar_tablero()
        self.text(CX, 625, f"Dardos de este turno: {self.tiros_turno}/3     ·     Puntos del turno: {self.puntos_turno}", 14, "#e2e8f0")
        reciente = "  |  ".join(self.historial[-3:])
        self.text(CX, 650, reciente or "¡Empieza el Jugador 1!", 11, "#94a3b8")
        # Botones
        self.canvas.create_rectangle(765, 605, 875, 646, fill="#334155", outline="#64748b", tags="reiniciar")
        self.text(820, 625, "Reiniciar", 12, "white", True)
        self.canvas.tag_bind("reiniciar", "<Button-1>", lambda _e: self.reiniciar())

    def puntuar(self, x, y):
        dx, dy = x-CX, CY-y
        r = math.hypot(dx, dy)
        if r > RADIO:
            return 0, "Falló" 
        if r <= 5:
            return 50, "Bullseye (50)"
        if r <= 14:
            return 25, "Bull (25)"
        # Sectores numerados: el 20 está arriba y el sentido es horario.
        ang = math.degrees(math.atan2(dx, dy)) % 360
        indice = int(((ang + 9) % 360) // 18)
        numero = NUMEROS[indice]
        if 125 <= r <= 135:
            return numero*3, f"Triple {numero} ({numero*3})"
        if 218 <= r <= 228:
            return numero*2, f"Doble {numero} ({numero*2})"
        return numero, f"{numero}"

    def lanzar(self, event):
        if self.terminado:
            return
        puntos, descripcion = self.puntuar(event.x, event.y)
        jugador = self.turno
        restante = self.puntuaciones[jugador] - puntos
        self.tiros_turno += 1
        self.puntos_turno += puntos
        if restante < 0 or restante == 1:
            self.historial.append(f"{self.jugadores[jugador]}: {descripcion} — bust, turno perdido")
            self.cambiar_turno()
        elif restante == 0:
            self.puntuaciones[jugador] = 0
            self.historial.append(f"¡{self.jugadores[jugador]} gana con {descripcion}!")
            self.terminado = True
            self.dibujar()
            messagebox.showinfo("¡Victoria!", f"¡{self.jugadores[jugador]} gana la partida!")
            return
        else:
            self.puntuaciones[jugador] = restante
            self.historial.append(f"{self.jugadores[jugador]}: {descripcion} — quedan {restante}")
            if self.tiros_turno == 3:
                self.cambiar_turno()
        self.dibujar()

    def cambiar_turno(self):
        self.turno = 1 - self.turno
        self.tiros_turno = 0
        self.puntos_turno = 0

    def reiniciar(self):
        self.puntuaciones = [301, 301]
        self.turno = self.tiros_turno = self.puntos_turno = 0
        self.terminado = False
        self.historial.clear()
        self.dibujar()

if __name__ == "__main__":
    ventana = tk.Tk()
    Dardos301(ventana)
    ventana.mainloop()
