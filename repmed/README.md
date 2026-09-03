# Generador de REPMED — R.B. Tec México

Convierte el export por minuto del SAF-900 en el REPMED de Excel, el mismo
REPMED en PDF y el reporte escrito de WhatsApp, en una sola corrida y con los
mismos números en los tres. Todo lo que genera queda guardado en una base de
datos SQLite (`repmed.sqlite`), aforo por aforo y pozo por pozo.

## Uso

### Interfaz gráfica (Windows, sin instalar Python)

Copia la carpeta `dist\REPMED` a la máquina de campo y abre `REPMED.exe`:

1. Arrastra el export del SAF-900 a la zona punteada (o haz clic para buscarlo).
2. Captura operador, estrangulamiento, presión de línea a batería y observaciones.
3. **Generar REPMED**. Los tres archivos quedan en la carpeta `salidas`
   junto al programa (se puede cambiar). El botón *Copiar reporte de WhatsApp*
   deja el texto listo para pegar.

![Interfaz](docs/captura_interfaz.png)

Si hay validaciones en rojo no genera nada y muestra por qué; la casilla
*forzar* permite generar de todos modos. Recuerda el último operador,
estrangulamiento y carpeta de salida entre corridas.

La pestaña **Historial** muestra los pozos y los aforos guardados en la base.
Los pozos en ámbar se registraron solos desde el SCADA; con doble clic (o
*Editar pozo*) se completan macropera, lugar y clave de folio.

![Historial](docs/captura_historial.png)

El mismo ejecutable corre sin ventana con `REPMED.exe --cli EXPORT.xlsx
--operador ... ` (mismas opciones que `generar_repmed.py`), útil para lotes.
Como el .exe no tiene consola, en ese modo escribe todo lo que diría en
pantalla en `REPMED_cli.log`, junto al programa.

Para construir el ejecutable ver [Ejecutable de Windows](#ejecutable-de-windows).

### Línea de comandos

```bash
pip install -r requirements.txt

python generar_repmed.py MACROPERA_159__POZO_157_PUERTO_CEIBA_051735.xlsx \
    --operador "LUIS ALBERTO CRUZ SOLORZANO" \
    --estrangulamiento '5/8"' \
    --presion-bateria 37.00 \
    --observaciones "Medición concluida sin novedad."
```

Salidas en `./salidas/`: `REPMED_<clave>_<POZO>_<fecha>.xlsx`, `.pdf` y `.txt`.
`--sin-pdf` omite el PDF; `--forzar` genera aunque haya validaciones en rojo.

## Archivos

| Archivo | Qué hace |
|---|---|
| `app_gui.py` | Interfaz gráfica (tkinter; arrastrar-y-soltar con tkinterdnd2 si está) |
| `generar_repmed.py` | Línea de comandos |
| `nucleo.py` | Flujo completo compartido por la interfaz y la línea de comandos |
| `saf900.py` | Lee, ordena, tipa y valida el export; motor de reglas |
| `salidas.py` | Llena la plantilla, arma gráficas nativas, redacta el texto |
| `reporte_pdf.py` | Exporta el REPMED a PDF (reportlab, sin Excel ni LibreOffice) |
| `bd.py` | Base de datos SQLite: catálogo de pozos y todos los aforos |
| `nombre_archivo.py` | Deduce pozo y macropera del nombre del export |
| `rutas.py` | Dónde buscar config/catálogo/plantilla/base cuando corre como .exe |
| `config_reglas.json` | **Aquí se cambian las reglas y las gráficas.** Sin tocar código |
| `catalogo_pozos.csv` | Semilla del catálogo: pozo → macropera, lugar, clave. Se importa a la base |
| `repmed.sqlite` | Se crea sola junto al programa. Aquí vive todo (no va en git) |
| `plantilla_repmed.xlsx` | El FMT_REP-MED vacío |
| `tests/` | Pruebas pytest y la fábrica de exports sintéticos |
| `empaquetado/REPMED.spec`, `construir_windows.bat` | Receta de PyInstaller |

## Decisiones que tomé (cámbialas en config_reglas.json)

1. **% agua/aceite = relación de acumulados** (Qo/Qt y Qw/Qt), no el tag
   instantáneo. El instantáneo brinca entre 30% y 56% de un minuto a otro; no
   es defendible ante PEMEX. Para Puerto Ceiba 157 da 46.60% aceite / 53.40% agua.
2. **Presiones, temperaturas y nivel = promedio aritmético del aforo.** Es lo
   que más se parece a lo que ya reportan a mano (separador: promedio 37.21 vs
   37.13 reportado) y no depende de un solo minuto.
3. **Totalizados = último valor** de `AcumTotalizadoLiquido`, `Tot_aceimedprod`,
   `Tot_aguamedprod`, `Tot_gasmedprod`. Ojo: `Totalizado_mezcla` es otro tag y
   NO sirve para el reporte.
4. **Densidad de mezcla ponderada por volumen acumulado**, no el promedio del tag.
5. **RGA calculada** como pie³ de gas por barril de aceite. **Verificar:** el
   tag `RGA_tot` del SCADA no reconcilia con Qgas/Qo en ninguno de los ejemplos
   que revisé. Si el área técnica dice que el bueno es el del SCADA, cambia la
   regla a `{"tag": "RGA_tot", "regla": "ultimo"}`.
6. **Presión de línea a batería** no existe en el export → se captura a mano.
7. **Las gráficas de tendencia** (hoja "Graficos Principales" del Excel y
   página 2 del PDF) se definen en la sección `graficas` del config: título,
   unidad, fila de la plantilla donde se ancla y los tags de cada serie.

## Lo que el script cuida solo

- **Reordena el export.** Viene desordenado: en el archivo de prueba había 189
  filas fuera de secuencia. Sin ordenar, los totalizadores retroceden y las
  gráficas salen mal. Lo avisa en pantalla cada vez.
- Convierte todo a número (el SAF-900 exporta texto).
- Deduplica timestamps (se queda con la última fila del archivo para cada minuto).
- Corrige el nombre del pozo con el catálogo ("PUETO CEIBA 157" → "PUERTO CEIBA 157").
- Sustituye las 4 capturas de pantalla por gráficas nativas de Excel.

## Validaciones

**Bloquean** (usa `--forzar` o la casilla *forzar*): Qt ≠ Qo+Qw, %aceite+%agua ≠ 100,
duración fuera de 20–26 h, más de 5 minutos faltantes en el aforo, totalizadores
que retroceden aun ordenados.

**Solo avisan:** valores promedio fuera de rango físico. En Puerto Ceiba 157
salta `Temperatura_mezcla: promedio 106.12 °C` contra 67 °C del separador —
probablemente el sensor está en °F o está mal escalado. Vale la pena revisarlo
en campo.

## Base de datos

Cada generación guarda en `repmed.sqlite` (junto al programa; `--bd` para
cambiarla):

| Tabla | Qué guarda |
|---|---|
| `pozo` | Nombre, macropera, lugar, clave de folio y origen (`catalogo`, `automatico`, `manual`) |
| `alias_scada` | Cada nombre con el que el SCADA se refiere a un pozo (incluye los typos) |
| `aforo` | Un renglón por folio: fechas, horas, captura manual, export (nombre y SHA-256), avisos, si fue forzado, rutas de los archivos y el texto de WhatsApp |
| `aforo_valor` | Todos los valores calculados por el motor de reglas (Qt, Qo, %agua, presiones, RGA, placas...) |
| `serie` | La serie minuto a minuto de todos los tags numéricos del export (~4 MB por aforo; `--sin-series` la omite) |
| `v_aforos` | Vista lista para consultar: pozo + folio + totalizados + cortes |

Reglas:

- **Pozo conocido** (por nombre o por alias del SCADA): el aforo se guarda en
  ese pozo y sale con su macropera, lugar y clave de folio.
- **Pozo desconocido**: se registra automáticamente (origen `automatico`)
  con lo que se pueda deducir, y el reporte se genera de todos modos:
  - **Nombre y macropera salen del nombre del archivo del export.**
    `MACROPERA_159__POZO_157_PUERTO_CEIBA_051735.xlsx` da pozo
    `PUERTO CEIBA 157` y macropera `MACROPERA PUERTO CEIBA 159`
    (`CABEZAL_32__POZO_36_CIBIX_...` da `CABEZAL CIBIX 32`). El nombre que trae
    el tag del SCADA (con sus typos) queda como alias. Si el número de pozo del
    archivo no coincide con el del SCADA, manda el SCADA y el archivo se ignora.
    El patrón está en `config_reglas.json` → `nombre_archivo`.
  - **Lugar y clave de folio se heredan de otro pozo del mismo campo** (Puerto
    Ceiba 158 toma "PARAISO, TAB" y `APCE` de Puerto Ceiba 157). Si no hay
    hermano, quedan vacíos con clave `RBTEC` y el programa lo avisa.
  - Lo mismo aplica a un pozo ya registrado al que le falten datos: se rellenan
    los huecos, nunca se pisa lo capturado.
  - Al completar datos en *Historial → Editar pozo*, la siguiente generación ya
    los usa; regenerar el mismo folio reemplaza el aforo (no lo duplica) y
    cuenta las veces.
- **`catalogo_pozos.csv` es semilla.** Lo que agregues ahí entra a la base la
  siguiente vez que se corre; lo que ya editaste en la base no se pisa.
- Sin `Nombre_pozo` en el export no se registra nada: el error lo dice claro.

Consultas de ejemplo (con DB Browser for SQLite o `sqlite3`):

```sql
SELECT pozo, folio, inicio, horas, qt_mezcla, qo_aceite, qw_agua, qgas, pct_agua
FROM v_aforos WHERE pozo = 'PUERTO CEIBA 157';

-- Pozos que se registraron solos y les faltan datos
SELECT nombre, creado_en FROM pozo WHERE origen = 'automatico';

-- Serie de presión de separador de un aforo
SELECT s.minuto, s.valor FROM serie s JOIN tag t USING (tag_id)
WHERE s.aforo_id = 1 AND t.nombre = 'Presion_separador' ORDER BY s.minuto;
```

## PDF

`reporte_pdf.py` dibuja el REPMED con reportlab: página 1 con las mismas
etiquetas, unidades y bloques del FMT_REP-MED (incluye el gráfico de
acumulados y las líneas de firma), página 2 con las cuatro gráficas de
tendencia del config y, si se dio foto de la muestra, una página 3 con la foto.
No necesita Excel ni LibreOffice, por eso funciona dentro del .exe.

## Pruebas

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

Las pruebas usan una base de datos temporal; nunca tocan `repmed.sqlite`.
Como el zip no traía exports crudos, `tests/fabrica_exports.py` fabrica
exports sintéticos con el formato del SAF-900: 77 tags, todos los valores como
texto, fechas `31/08/2026 05:01:00 p. m.` con espacio duro, filas
desordenadas. Cubre: export desordenado (parcial y total), timestamps
duplicados, huecos (grande, chico y dispersos), tag faltante, pozo fuera del
catálogo (se registra solo), aforo de 19/20/27 h, Excel, texto de WhatsApp,
PDF, base de datos (alias, pozo automático, datos deducidos del nombre del
archivo, herencia por campo, regenerar sin duplicar, series, semilla CSV) y la
línea de comandos de punta a punta.

Para generar los escenarios como archivos y correrlos a mano:

```bash
python tests/fabrica_exports.py --salida exports/
python generar_repmed.py exports/05_hueco_8min.xlsx --operador X --estrangulamiento '5/8"'
```

## Ejecutable de Windows

En una máquina Windows con Python 3.11+ instalado:

```bat
construir_windows.bat
```

Corre las pruebas, empaqueta con PyInstaller (`empaquetado/REPMED.spec`) y deja
`dist\REPMED\REPMED.exe` junto con `config_reglas.json`, `catalogo_pozos.csv` y
`plantilla_repmed.xlsx`. **Esos tres archivos se leen de junto al .exe**, así
que las reglas y el catálogo se editan sin recompilar (dentro del .exe viaja
una copia de respaldo por si se borran). La base `repmed.sqlite` se crea en esa
misma carpeta la primera vez; respáldala junto con `salidas\`.

También hay un workflow de GitHub Actions
(`.github/workflows/repmed-windows.yml`) que corre las pruebas en Linux,
compila en `windows-latest` y publica la carpeta lista como artefacto
`REPMED-windows`. No se puede compilar el .exe de Windows desde Linux; en
Linux la receta se validó generando el binario equivalente.

## Hallazgos de la revisión (pendientes de corregir; ver conversación)

Encontrados corriendo el script contra los exports sintéticos y leyendo el
código. No se corrigieron a propósito; solo se documentan aquí.

1. **Tag faltante termina en traceback.** Si al export le falta un tag del
   config (p. ej. `Tot_gasmedprod`) el CLI muere con `KeyError` en vez de un
   mensaje limpio. La interfaz sí lo muestra como mensaje. (El pozo fuera de
   catálogo ya no es error: se registra solo.)
2. ~~Sin `Nombre_pozo` el mensaje engaña~~ **Corregido** al integrar la base:
   ahora el error dice que falta el tag `Nombre_pozo`.
3. **Coma decimal se lee como miles.** `_num` quita las comas antes de
   convertir: `"37,21"` → `3721`. Si el SCADA exporta con configuración
   regional en español, todos los valores se multiplican por 100 sin error;
   solo lo delatan los avisos de rango y los "retrocesos" de totalizadores.
4. **Gráficas de barras duplicadas en la hoja 1.** openpyxl sí conserva las 2
   gráficas de la plantilla y el código agrega otras 2 encima (`B58`, `I58`);
   el archivo generado trae 4.
5. **Fecha de término fija a inicio + 1 día** (`E6 = E4+1`). Sale mal si el
   aforo no cruza de día (p. ej. 00:00 → 23:00). El PDF usa la fecha real del
   último registro.
6. **La regla de huecos cuenta minutos faltantes en total**, no el hueco más
   grande: cinco huecos de 1 minuto bloquean igual que uno de 6. El README
   decía "huecos de más de 5 minutos". Hay que decidir cuál se quiere.
7. **La densidad ponderada ignora la regla de `densidad_aceite`/`densidad_agua`.**
   Como `densidad_mezcla` va antes en el config, el código cae en un fallback
   hardcodeado (`Densidad_aceite` / `Densidad_agua`, último valor). Cambiar la
   regla de esas densidades en el config no cambia la mezcla.
8. **Tags hardcodeados en el código**, contra la regla del proyecto:
   `saf900.validar` (los 3 totalizadores que se revisan por retrocesos),
   `saf900._aplicar` (fallback de densidades), `COL_TIEMPO`/`COL_SECUENCIA`.
   Las series de las gráficas ya se movieron al config.
9. **`LastValue` (secuencia del SCADA) no se usa.** Está declarado como
   `COL_SECUENCIA` pero el orden y la deduplicación se basan solo en el
   timestamp; con dos filas del mismo minuto gana la última del archivo.
10. **Muestreo de las gráficas por índice de fila** (`registros[::5]`), no por
    tiempo; con huecos las muestras se corren.
11. **Uso de API privada de openpyxl** (`ws._images`, `ws._charts`,
    `anchor._from`) para limpiar las capturas de la plantilla; funciona con
    openpyxl 3.1 pero puede romperse al actualizar.

## Pendientes de definir con quien firma

- La celda K20 del formato dice **MMPCD** (gasto) pero contiene un **acumulado**
  (MMpc). Una de las dos cosas está mal en la plantilla. El PDF replica la
  etiqueta de la plantilla.
- Confirmar la regla de % agua/aceite y la de presiones/temperaturas.
- Confirmar el origen de la presión de línea a batería.
- En el reporte escrito de referencia decía inicio 17:00; el dato real arranca
  17:01. El script usa el dato.
- Hallazgos 3, 6 y 7 de arriba cambian números: se corrigen solo con visto bueno.
