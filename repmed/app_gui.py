"""
Interfaz grafica del generador de REPMED.

Arrastra el export del SAF-900, captura estrangulamiento / operador /
presion a bateria / observaciones y genera el REPMED (Excel + PDF) y el
reporte escrito de WhatsApp. Pensada para empaquetarse con PyInstaller y
correr en Windows sin instalar Python.

Solo usa tkinter (viene con Python). Si esta instalado tkinterdnd2, el
arrastrar-y-soltar funciona; si no, se elige el archivo con el boton.

    REPMED.exe --cli EXPORT.xlsx [opciones]   corre sin ventana (misma CLI que
                                              generar_repmed.py)
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import nucleo
import rutas

try:  # el arrastrar-y-soltar es opcional
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAY_ARRASTRE = True
except Exception:  # pragma: no cover - depende de la instalacion
    HAY_ARRASTRE = False

TITULO = "Generador de REPMED - R.B. Tec México"
ESTRANGULAMIENTOS = ['1/4"', '3/8"', '1/2"', '5/8"', '3/4"', '7/8"', '1"']
COLOR_ZONA = "#EEF3FA"
COLOR_ZONA_OK = "#E3F5E6"
COLOR_ACENTO = "#1F3864"


def _ruta_preferencias() -> Path:
    return rutas.carpeta_preferencias() / "preferencias.json"


def cargar_preferencias() -> dict:
    try:
        return json.loads(_ruta_preferencias().read_text(encoding="utf-8"))
    except Exception:
        return {}


def guardar_preferencias(prefs: dict) -> None:
    try:
        ruta = _ruta_preferencias()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass  # las preferencias son un extra; no debe fallar por esto


def abrir_carpeta(ruta: Path) -> None:
    try:
        if os.name == "nt":
            os.startfile(str(ruta))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(ruta)])
        else:
            subprocess.Popen(["xdg-open", str(ruta)])
    except Exception as exc:
        messagebox.showwarning(TITULO, f"No pude abrir la carpeta:\n{ruta}\n\n{exc}")


def mensaje_de_error(exc: BaseException) -> str:
    """Texto legible para el usuario a partir de una excepcion."""
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])
    if isinstance(exc, FileNotFoundError):
        return f"No encuentro el archivo: {exc.filename or exc}"
    return str(exc) or exc.__class__.__name__


class Aplicacion:
    def __init__(self, raiz: tk.Tk):
        self.raiz = raiz
        self.raiz.title(TITULO)
        self.raiz.minsize(760, 680)
        self.cola: queue.Queue = queue.Queue()
        self.resultado: nucleo.Resultado | None = None
        self.trabajando = False
        prefs = cargar_preferencias()

        self.var_export = tk.StringVar()
        self.var_operador = tk.StringVar(value=prefs.get("operador", ""))
        self.var_estrang = tk.StringVar(value=prefs.get("estrangulamiento", '5/8"'))
        self.var_presion_bat = tk.StringVar()
        self.var_muestra = tk.StringVar()
        self.var_salida = tk.StringVar(value=prefs.get("salida", str(rutas.carpeta_salidas())))
        self.var_forzar = tk.BooleanVar(value=False)
        self.var_estado = tk.StringVar(value="Listo. Arrastra o elige el export del SAF-900.")

        self._construir()
        self.raiz.after(100, self._vaciar_cola)

    # ------------------------------------------------------------------
    # Construccion de la ventana
    # ------------------------------------------------------------------
    def _construir(self) -> None:
        estilo = ttk.Style(self.raiz)
        try:
            estilo.theme_use("vista" if os.name == "nt" else "clam")
        except tk.TclError:
            pass
        estilo.configure("Acento.TButton", font=("Segoe UI", 10, "bold"))
        estilo.configure("Titulo.TLabel", font=("Segoe UI", 14, "bold"), foreground=COLOR_ACENTO)

        self.cuaderno = ttk.Notebook(self.raiz)
        self.cuaderno.pack(fill="both", expand=True)
        cuerpo = ttk.Frame(self.cuaderno, padding=12)
        self.cuaderno.add(cuerpo, text="  Generar  ")
        historial = ttk.Frame(self.cuaderno, padding=12)
        self.cuaderno.add(historial, text="  Historial (base de datos)  ")
        self._construir_historial(historial)
        cuerpo.columnconfigure(1, weight=1)

        ttk.Label(cuerpo, text="Generador de REPMED", style="Titulo.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(cuerpo, text="Export por minuto del SAF-900  ->  REPMED (Excel + PDF) y reporte de WhatsApp"
                  ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 8))

        # Zona de arrastre
        texto_zona = ("Arrastra aquí el export del SAF-900 (.xlsx)\n"
                      "o haz clic para buscarlo" if HAY_ARRASTRE else
                      "Haz clic aquí para elegir el export del SAF-900 (.xlsx)")
        self.zona = tk.Label(cuerpo, text=texto_zona, bg=COLOR_ZONA, relief="groove", bd=2,
                             height=4, cursor="hand2", font=("Segoe UI", 10),
                             wraplength=600, justify="center")
        self.zona.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, 10))
        self.zona.bind("<Button-1>", lambda _e: self.buscar_export())
        if HAY_ARRASTRE:
            self.zona.drop_target_register(DND_FILES)
            self.zona.dnd_bind("<<Drop>>", self._soltar)

        # Captura manual
        fila = 3
        ttk.Label(cuerpo, text="Operador de medición:").grid(row=fila, column=0, sticky="w", pady=2)
        ttk.Entry(cuerpo, textvariable=self.var_operador).grid(row=fila, column=1, columnspan=2, sticky="ew", pady=2)

        fila += 1
        ttk.Label(cuerpo, text="Estrangulamiento (pulg.):").grid(row=fila, column=0, sticky="w", pady=2)
        ttk.Combobox(cuerpo, textvariable=self.var_estrang, values=ESTRANGULAMIENTOS, width=12
                     ).grid(row=fila, column=1, sticky="w", pady=2)

        fila += 1
        ttk.Label(cuerpo, text="Presión de línea a batería (kg/cm2):").grid(row=fila, column=0, sticky="w", pady=2)
        ttk.Entry(cuerpo, textvariable=self.var_presion_bat, width=14).grid(row=fila, column=1, sticky="w", pady=2)
        ttk.Label(cuerpo, text="(no viene en el export; opcional)", foreground="#666").grid(
            row=fila, column=2, sticky="w")

        fila += 1
        ttk.Label(cuerpo, text="Observaciones:").grid(row=fila, column=0, sticky="nw", pady=2)
        self.txt_obs = tk.Text(cuerpo, height=3, wrap="word", font=("Segoe UI", 9))
        self.txt_obs.grid(row=fila, column=1, columnspan=2, sticky="ew", pady=2)

        fila += 1
        ttk.Label(cuerpo, text="Foto de la muestra (opcional):").grid(row=fila, column=0, sticky="w", pady=2)
        ttk.Entry(cuerpo, textvariable=self.var_muestra).grid(row=fila, column=1, sticky="ew", pady=2)
        ttk.Button(cuerpo, text="Buscar...", command=self.buscar_muestra).grid(row=fila, column=2, sticky="w", padx=(6, 0))

        fila += 1
        ttk.Label(cuerpo, text="Carpeta de salida:").grid(row=fila, column=0, sticky="w", pady=2)
        ttk.Entry(cuerpo, textvariable=self.var_salida).grid(row=fila, column=1, sticky="ew", pady=2)
        ttk.Button(cuerpo, text="Cambiar...", command=self.elegir_salida).grid(row=fila, column=2, sticky="w", padx=(6, 0))

        fila += 1
        ttk.Checkbutton(cuerpo, text="Generar aunque haya validaciones en rojo (forzar)",
                        variable=self.var_forzar).grid(row=fila, column=0, columnspan=3, sticky="w", pady=(4, 8))

        # Botones
        fila += 1
        botones = ttk.Frame(cuerpo)
        botones.grid(row=fila, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        self.btn_generar = ttk.Button(botones, text="Generar REPMED", style="Acento.TButton",
                                      command=self.generar)
        self.btn_generar.pack(side="left")
        self.btn_abrir = ttk.Button(botones, text="Abrir carpeta de salida", command=self.abrir_salida,
                                    state="disabled")
        self.btn_abrir.pack(side="left", padx=(8, 0))
        self.btn_copiar = ttk.Button(botones, text="Copiar reporte de WhatsApp", command=self.copiar_texto,
                                     state="disabled")
        self.btn_copiar.pack(side="left", padx=(8, 0))

        # Bitacora
        fila += 1
        ttk.Label(cuerpo, text="Bitácora:").grid(row=fila, column=0, sticky="w")
        fila += 1
        self.bitacora = ScrolledText(cuerpo, height=14, wrap="word", font=("Consolas", 9),
                                     state="disabled", bg="#FAFAFA")
        self.bitacora.grid(row=fila, column=0, columnspan=3, sticky="nsew")
        cuerpo.rowconfigure(fila, weight=1)
        self.bitacora.tag_configure("rojo", foreground="#B00020")
        self.bitacora.tag_configure("ambar", foreground="#9A6700")
        self.bitacora.tag_configure("verde", foreground="#1B7F3B")

        ttk.Label(self.raiz, textvariable=self.var_estado, anchor="w", relief="sunken",
                  padding=(6, 2)).pack(fill="x", side="bottom")

    # ------------------------------------------------------------------
    # Pestaña Historial: pozos y aforos guardados en la base de datos
    # ------------------------------------------------------------------
    def _construir_historial(self, marco: ttk.Frame) -> None:
        marco.columnconfigure(0, weight=1)
        marco.rowconfigure(1, weight=1)
        marco.rowconfigure(4, weight=2)

        ttk.Label(marco, text=f"Base de datos: {rutas.archivo_bd()}").grid(
            row=0, column=0, sticky="w", pady=(0, 4))

        cols = ("nombre", "macropera", "lugar", "clave_folio", "origen", "aforos", "alias")
        self.tabla_pozos = ttk.Treeview(marco, columns=cols, show="headings", height=7)
        encabezados = {"nombre": "Pozo", "macropera": "Macropera / cabezal", "lugar": "Lugar",
                       "clave_folio": "Clave folio", "origen": "Origen", "aforos": "Aforos",
                       "alias": "Nombres en el SCADA"}
        anchos = {"nombre": 150, "macropera": 190, "lugar": 150, "clave_folio": 80,
                  "origen": 80, "aforos": 55, "alias": 170}
        for c in cols:
            self.tabla_pozos.heading(c, text=encabezados[c])
            self.tabla_pozos.column(c, width=anchos[c], anchor="w", stretch=True)
        self.tabla_pozos.grid(row=1, column=0, sticky="nsew")
        self.tabla_pozos.bind("<<TreeviewSelect>>", lambda _e: self._mostrar_aforos_del_pozo())
        self.tabla_pozos.bind("<Double-1>", lambda _e: self.editar_pozo())
        self.tabla_pozos.tag_configure("automatico", foreground="#9A6700")

        botones = ttk.Frame(marco)
        botones.grid(row=2, column=0, sticky="w", pady=6)
        ttk.Button(botones, text="Actualizar", command=self.refrescar_historial).pack(side="left")
        ttk.Button(botones, text="Editar pozo...", command=self.editar_pozo).pack(side="left", padx=(8, 0))
        ttk.Label(botones, text="Los pozos en ámbar se registraron solos desde el SCADA: "
                                "completa macropera, lugar y clave con 'Editar pozo'.",
                  foreground="#666").pack(side="left", padx=(12, 0))

        ttk.Label(marco, text="Aforos del pozo seleccionado:").grid(row=3, column=0, sticky="w")
        cols_a = ("folio", "inicio", "horas", "qt", "qo", "qw", "gas", "operador", "forzado", "generado_en")
        self.tabla_aforos = ttk.Treeview(marco, columns=cols_a, show="headings", height=9)
        enc_a = {"folio": "Folio", "inicio": "Inicio", "horas": "Hrs", "qt": "Qt (B)", "qo": "Qo (B)",
                 "qw": "Qw (B)", "gas": "Gas (MMpc)", "operador": "Operador", "forzado": "Forzado",
                 "generado_en": "Generado"}
        anc_a = {"folio": 250, "inicio": 120, "horas": 45, "qt": 80, "qo": 80, "qw": 80, "gas": 85,
                 "operador": 160, "forzado": 55, "generado_en": 125}
        for c in cols_a:
            self.tabla_aforos.heading(c, text=enc_a[c])
            self.tabla_aforos.column(c, width=anc_a[c], anchor="w", stretch=True)
        self.tabla_aforos.grid(row=4, column=0, sticky="nsew")
        self.refrescar_historial()

    def _abrir_bd(self):
        import bd
        return bd.BaseDatos(rutas.archivo_bd())

    def refrescar_historial(self) -> None:
        try:
            with self._abrir_bd() as base:
                base.sincronizar_catalogo_csv(rutas.archivo_datos("catalogo_pozos.csv"))
                pozos = base.pozos()
        except Exception as exc:  # noqa: BLE001
            self.var_estado.set(f"No pude leer la base de datos: {mensaje_de_error(exc)}")
            return
        seleccion = self.tabla_pozos.selection()
        actual = self.tabla_pozos.item(seleccion[0], "values")[0] if seleccion else None
        self.tabla_pozos.delete(*self.tabla_pozos.get_children())
        for p in pozos:
            iid = self.tabla_pozos.insert(
                "", "end", iid=str(p["pozo_id"]),
                values=(p["nombre"], p["macropera"], p["lugar"], p["clave_folio"], p["origen"],
                        p["aforos"], p["alias"] or ""),
                tags=(p["origen"],))
            if p["nombre"] == actual:
                self.tabla_pozos.selection_set(iid)
        self._mostrar_aforos_del_pozo()

    def _pozo_seleccionado(self) -> int | None:
        sel = self.tabla_pozos.selection()
        return int(sel[0]) if sel else None

    def _mostrar_aforos_del_pozo(self) -> None:
        self.tabla_aforos.delete(*self.tabla_aforos.get_children())
        pozo_id = self._pozo_seleccionado()
        if pozo_id is None:
            return
        try:
            with self._abrir_bd() as base:
                aforos = base.aforos(pozo_id)
        except Exception:  # noqa: BLE001
            return
        f = lambda v, d=2: "" if v is None else f"{v:,.{d}f}"
        for a in aforos:
            self.tabla_aforos.insert("", "end", values=(
                a["folio"], (a["inicio"] or "")[:16], f(a["horas"], 1), f(a["qt_mezcla"]),
                f(a["qo_aceite"]), f(a["qw_agua"]), f(a["qgas"], 4), a["operador"] or "",
                "sí" if a["forzado"] else "", (a["generado_en"] or "")[:16]))

    def editar_pozo(self) -> None:
        pozo_id = self._pozo_seleccionado()
        if pozo_id is None:
            messagebox.showinfo(TITULO, "Selecciona un pozo de la lista.")
            return
        with self._abrir_bd() as base:
            p = base.pozo(pozo_id)
        dlg = tk.Toplevel(self.raiz)
        dlg.title(f"Editar pozo: {p['nombre']}")
        dlg.transient(self.raiz)
        dlg.grab_set()
        dlg.resizable(False, False)
        marco = ttk.Frame(dlg, padding=12)
        marco.pack(fill="both", expand=True)
        campos = [("Nombre del pozo (como va en el REPMED):", "nombre"),
                  ("Macropera / plataforma / cabezal:", "macropera"),
                  ("Lugar (municipio, estado):", "lugar"),
                  ("Clave de folio (ej. APCE):", "clave_folio")]
        vars_ = {}
        for i, (etiqueta, campo) in enumerate(campos):
            ttk.Label(marco, text=etiqueta).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=p[campo] or "")
            ttk.Entry(marco, textvariable=v, width=42).grid(row=i, column=1, sticky="ew", pady=3, padx=(8, 0))
            vars_[campo] = v
        ttk.Label(marco, text="Nombres con los que llega del SCADA se agregan solos al generar.",
                  foreground="#666").grid(row=len(campos), column=0, columnspan=2, sticky="w", pady=(4, 8))

        def guardar():
            try:
                with self._abrir_bd() as base:
                    base.actualizar_pozo(pozo_id, **{k: v.get() for k, v in vars_.items()})
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror(TITULO, mensaje_de_error(exc), parent=dlg)
                return
            dlg.destroy()
            self.refrescar_historial()
            self.var_estado.set(f"Pozo actualizado: {vars_['nombre'].get()}")

        botones = ttk.Frame(marco)
        botones.grid(row=len(campos) + 1, column=0, columnspan=2, sticky="e")
        ttk.Button(botones, text="Guardar", command=guardar).pack(side="left")
        ttk.Button(botones, text="Cancelar", command=dlg.destroy).pack(side="left", padx=(8, 0))
        dlg.bind("<Return>", lambda _e: guardar())

    # ------------------------------------------------------------------
    # Acciones
    # ------------------------------------------------------------------
    def _soltar(self, evento) -> None:
        rutas_soltadas = self.raiz.tk.splitlist(evento.data)
        if rutas_soltadas:
            self.fijar_export(rutas_soltadas[0])

    def buscar_export(self) -> None:
        ruta = filedialog.askopenfilename(
            title="Elige el export del SAF-900",
            filetypes=[("Excel", "*.xlsx *.xlsm *.xls"), ("Todos", "*.*")])
        if ruta:
            self.fijar_export(ruta)

    def fijar_export(self, ruta: str) -> None:
        ruta = ruta.strip("{}")  # tkinterdnd2 envuelve en llaves las rutas con espacios
        self.var_export.set(ruta)
        self.zona.configure(text=f"Export seleccionado:\n{Path(ruta).name}", bg=COLOR_ZONA_OK)
        self.var_estado.set(f"Export: {ruta}")
        self.resultado = None
        self.btn_abrir.configure(state="disabled")
        self.btn_copiar.configure(state="disabled")

    def buscar_muestra(self) -> None:
        ruta = filedialog.askopenfilename(
            title="Foto de la muestra",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos", "*.*")])
        if ruta:
            self.var_muestra.set(ruta)

    def elegir_salida(self) -> None:
        ruta = filedialog.askdirectory(title="Carpeta donde se guardan los reportes",
                                       initialdir=self.var_salida.get() or None)
        if ruta:
            self.var_salida.set(ruta)

    def abrir_salida(self) -> None:
        carpeta = Path(self.var_salida.get() or rutas.carpeta_salidas())
        carpeta.mkdir(parents=True, exist_ok=True)
        abrir_carpeta(carpeta)

    def copiar_texto(self) -> None:
        if self.resultado and self.resultado.texto:
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(self.resultado.texto)
            self.var_estado.set("Reporte de WhatsApp copiado al portapapeles.")

    def _presion_bateria(self) -> float | None:
        texto = self.var_presion_bat.get().strip().replace(",", ".")
        if not texto:
            return None
        try:
            return float(texto)
        except ValueError:
            raise ValueError(f"La presión de línea a batería debe ser un número (escribiste {texto!r}).")

    def generar(self) -> None:
        if self.trabajando:
            return
        export = self.var_export.get().strip()
        if not export:
            messagebox.showinfo(TITULO, "Primero elige o arrastra el export del SAF-900.")
            return
        if not Path(export).exists():
            messagebox.showerror(TITULO, f"No encuentro el archivo:\n{export}")
            return
        try:
            presion_bat = self._presion_bateria()
        except ValueError as exc:
            messagebox.showerror(TITULO, str(exc))
            return

        manual = {
            "operador": self.var_operador.get().strip(),
            "estrangulamiento": self.var_estrang.get().strip(),
            "observaciones": self.txt_obs.get("1.0", "end").strip(),
            "presion_linea_bateria": presion_bat,
        }
        guardar_preferencias({
            "operador": manual["operador"],
            "estrangulamiento": manual["estrangulamiento"],
            "salida": self.var_salida.get().strip(),
        })
        salida = self.var_salida.get().strip() or None
        muestra = self.var_muestra.get().strip() or None
        forzar = self.var_forzar.get()

        self._limpiar_bitacora()
        self._poner_estado("Generando...", trabajando=True)
        hilo = threading.Thread(
            target=self._trabajo, args=(export, manual, salida, muestra, forzar), daemon=True)
        hilo.start()

    def _trabajo(self, export, manual, salida, muestra, forzar) -> None:
        """Corre en un hilo aparte para no congelar la ventana."""
        try:
            res = nucleo.generar(export, manual, salida=salida, muestra=muestra, forzar=forzar,
                                 log=lambda linea: self.cola.put(("log", linea)))
            self.cola.put(("fin", res))
        except Exception as exc:  # noqa: BLE001 - se muestra al usuario
            self.cola.put(("error", exc, traceback.format_exc()))

    def _vaciar_cola(self) -> None:
        try:
            while True:
                evento = self.cola.get_nowait()
                if evento[0] == "log":
                    self._escribir(evento[1])
                elif evento[0] == "fin":
                    self._terminar(evento[1])
                elif evento[0] == "error":
                    self._fallar(evento[1], evento[2])
        except queue.Empty:
            pass
        self.raiz.after(100, self._vaciar_cola)

    def _terminar(self, res: nucleo.Resultado) -> None:
        self.resultado = res
        if res.generado:
            self._escribir("\nListo.", "verde")
            self._poner_estado(f"Generado: {res.folio}", trabajando=False)
            self.btn_abrir.configure(state="normal")
            self.btn_copiar.configure(state="normal")
            cuerpo = (f"Folio: {res.folio}\n\n{res.resumen}\n\n"
                      f"Archivos en:\n{res.xlsx.parent}")
            if res.problemas:
                cuerpo += "\n\nOJO: se generó con validaciones en rojo (forzado)."
            if res.pozo_nuevo:
                cuerpo += (f"\n\nEl pozo {res.pozo.get('nombre')} no estaba registrado y se dio de "
                           "alta automáticamente.")
            faltan = [c for c in ("macropera", "lugar") if not res.pozo.get(c)]
            if faltan:
                cuerpo += (f"\n\nAl pozo {res.pozo.get('nombre')} le falta {' y '.join(faltan)}: "
                           "complétalo en la pestaña Historial (doble clic en el pozo) y vuelve a "
                           "generar para que salga en el reporte.")
            self.refrescar_historial()
            messagebox.showinfo(TITULO, cuerpo)
        else:
            self._poner_estado("Bloqueado por validaciones. Revisa la bitácora.", trabajando=False)
            messagebox.showwarning(
                TITULO,
                "No generé nada porque hay validaciones en rojo:\n\n- "
                + "\n- ".join(res.problemas)
                + "\n\nRevisa el export o marca 'forzar' para generar de todos modos.")

    def _fallar(self, exc: BaseException, detalle: str) -> None:
        self._escribir(f"\nERROR: {mensaje_de_error(exc)}", "rojo")
        self._escribir(detalle, "rojo")
        self._poner_estado("Error. Revisa la bitácora.", trabajando=False)
        messagebox.showerror(TITULO, mensaje_de_error(exc))

    # ------------------------------------------------------------------
    # Utilerias de la ventana
    # ------------------------------------------------------------------
    def _poner_estado(self, texto: str, trabajando: bool) -> None:
        self.trabajando = trabajando
        self.var_estado.set(texto)
        self.btn_generar.configure(state="disabled" if trabajando else "normal")
        self.raiz.configure(cursor="watch" if trabajando else "")

    def _limpiar_bitacora(self) -> None:
        self.bitacora.configure(state="normal")
        self.bitacora.delete("1.0", "end")
        self.bitacora.configure(state="disabled")

    def _escribir(self, linea: str, etiqueta: str | None = None) -> None:
        if etiqueta is None:
            if "[!]" in linea or "VALIDACIONES EN ROJO" in linea or "ERROR" in linea:
                etiqueta = "rojo"
            elif "[aviso]" in linea or "[saneo]" in linea:
                etiqueta = "ambar"
            elif "[ok]" in linea:
                etiqueta = "verde"
        self.bitacora.configure(state="normal")
        self.bitacora.insert("end", linea + "\n", etiqueta or ())
        self.bitacora.see("end")
        self.bitacora.configure(state="disabled")


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        # REPMED.exe --cli EXPORT.xlsx --operador ... : misma linea de comandos
        # que generar_repmed.py, sin ventana. Sirve para lotes y para probar.
        if sys.stdout is None or sys.stderr is None:
            # El .exe no tiene consola: la salida y los errores van a un archivo
            # junto al programa para poder revisarlos.
            bitacora = open(rutas.carpeta_programa() / "REPMED_cli.log", "a", encoding="utf-8")
            sys.stdout = sys.stderr = bitacora
            print(f"\n=== {' '.join(sys.argv[1:])}")
        import generar_repmed
        try:
            return generar_repmed.main(sys.argv[2:])
        finally:
            sys.stdout.flush()
    if os.name == "nt":
        try:  # texto nitido en pantallas de alta resolucion
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    raiz = TkinterDnD.Tk() if HAY_ARRASTRE else tk.Tk()
    Aplicacion(raiz)
    raiz.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
