"""Generación de PDF (comprobante de compra y reporte diario) y códigos QR, con reportlab."""
import io
import re

from reportlab.graphics import renderSVG
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

COLOR_MARCA = colors.HexColor("#8a1c2b")
COLOR_SUAVE = colors.HexColor("#f4f1ee")


def clp(n):
    """9900 -> $9.900"""
    return "$" + format(int(n or 0), ",").replace(",", ".")


def _qr_drawing(texto, tamano):
    widget = QrCodeWidget(texto, barLevel="M")
    x0, y0, x1, y1 = widget.getBounds()
    ancho, alto = x1 - x0, y1 - y0
    dibujo = Drawing(tamano, tamano, transform=[tamano / ancho, 0, 0, tamano / alto, 0, 0])
    dibujo.add(widget)
    return dibujo


def qr_svg(texto, tamano=180):
    """QR como <svg> en línea para las páginas HTML."""
    from django.utils.safestring import mark_safe
    svg = renderSVG.drawToString(_qr_drawing(texto, tamano))
    if isinstance(svg, bytes):
        svg = svg.decode("utf-8")
    svg = re.sub(r"<\?xml[^>]*\?>", "", svg)
    svg = re.sub(r"<!DOCTYPE[^>]*>", "", svg)
    return mark_safe(svg.strip())


def _estilos():
    base = getSampleStyleSheet()
    return {
        "titulo": ParagraphStyle("titulo", parent=base["Title"], textColor=COLOR_MARCA, fontSize=20, alignment=0),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], textColor=COLOR_MARCA, fontSize=13, spaceBefore=8),
        "normal": ParagraphStyle("normal", parent=base["Normal"], fontSize=10, leading=14),
        "suave": ParagraphStyle("suave", parent=base["Normal"], fontSize=8.5, textColor=colors.grey, leading=11),
    }


def _tabla(datos, anchos, alinear_derecha=(), encabezado=True, total_final=False):
    tabla = Table(datos, colWidths=anchos, repeatRows=1 if encabezado else 0)
    estilo = [
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d8d2cc")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if encabezado:
        estilo += [("BACKGROUND", (0, 0), (-1, 0), COLOR_MARCA), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                   ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    if total_final:
        estilo += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), COLOR_SUAVE)]
    for col in alinear_derecha:
        estilo.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    tabla.setStyle(TableStyle(estilo))
    return tabla


def _documento(titulo):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm, title=titulo, author="Cine Nido")
    return buffer, doc


def _entrada_flowable(e, estilos):
    """Una entrada con su QR (bloque que no se corta entre páginas)."""
    funcion = e.funcion
    texto = [
        Paragraph("<b>%s</b>" % funcion.pelicula.nombre, estilos["h2"]),
        Paragraph("%s · %s · %s %s" % (funcion.sala.nombre_sala, funcion.fecha.strftime("%d/%m/%Y"), funcion.hora,
                                        funcion.formato), estilos["normal"]),
        Paragraph("Asiento <b>%s</b> · Entrada %s · %s" % (e.asiento.codigo, e.get_tipo_display().lower(),
                                                          clp(e.precio)), estilos["normal"]),
        Paragraph("Código: %s" % e.codigo, estilos["suave"]),
    ]
    celda = Table([[texto, _qr_drawing(e.codigo, 30 * mm)]], colWidths=[125 * mm, 40 * mm])
    celda.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, COLOR_MARCA), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return KeepTogether([celda, Spacer(1, 4 * mm)])


def comprobante_pdf(compra):
    """Comprobante de compra: datos del cliente, detalle, total pagado y una entrada con QR por asiento."""
    from django.utils import timezone
    estilos = _estilos()
    buffer, doc = _documento("Comprobante %s" % compra.numero)
    fecha = timezone.localtime(compra.fecha_compra).strftime("%d/%m/%Y %H:%M")
    perfil = getattr(compra.usuario, "perfil", None)
    cliente = compra.usuario.get_full_name() or compra.usuario.username

    h = [Paragraph("Cine Nido", estilos["titulo"]),
         Paragraph("Eleuterio Ramírez 653, Osorno, Región de Los Lagos · +569 12345678", estilos["suave"]),
         Spacer(1, 4 * mm),
         Paragraph("Comprobante de compra %s" % compra.numero, estilos["h2"])]
    if compra.anulada:
        h.append(Paragraph("<font color='#b00020'><b>VENTA ANULADA</b></font>", estilos["normal"]))
    filas = [["Fecha", fecha], ["Cliente", cliente]]
    if perfil and perfil.rut:
        filas.append(["RUT", perfil.rut_formateado])
    filas += [["Correo", compra.correo], ["Medio de pago", compra.get_medio_pago_display()],
              ["Canal", compra.canal]]
    h.append(_tabla(filas, [40 * mm, 125 * mm], encabezado=False))
    h.append(Spacer(1, 5 * mm))

    detalle = [["Detalle", "Cant.", "Precio", "Subtotal"]]
    for i in compra.items:
        detalle.append([Paragraph(i["nombre"], estilos["normal"]), i["cantidad"], clp(i["precio"]), clp(i["subtotal"])])
    detalle.append(["TOTAL PAGADO", "", "", clp(compra.total)])
    h.append(_tabla(detalle, [90 * mm, 18 * mm, 28 * mm, 29 * mm], alinear_derecha=(1, 2, 3), total_final=True))
    h.append(Spacer(1, 3 * mm))
    h.append(Paragraph("Valores en pesos chilenos (CLP), IVA incluido. Presenta los códigos QR al ingresar a la sala.",
                       estilos["suave"]))

    entradas = list(compra.entradas.select_related("funcion__pelicula", "funcion__sala", "asiento")
                    .order_by("asiento__fila", "asiento__numero"))
    if entradas:
        h.append(PageBreak())
        h.append(Paragraph("Tus entradas", estilos["titulo"]))
        for e in entradas:
            h.append(_entrada_flowable(e, estilos))
    if compra.detalles_confiteria.exists():
        productos = ", ".join("%d × %s" % (d.cantidad, d.producto_confiteria.nombre)
                              for d in compra.detalles_confiteria.select_related("producto_confiteria"))
        celda = Table([[[Paragraph("<b>Retiro de confitería</b>", estilos["h2"]), Paragraph(productos, estilos["normal"]),
                         Paragraph("Código: %s" % compra.codigo_confiteria, estilos["suave"])],
                        _qr_drawing(compra.codigo_confiteria, 30 * mm)]], colWidths=[125 * mm, 40 * mm])
        celda.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, COLOR_MARCA), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
        h.append(KeepTogether([celda]))
    doc.build(h)
    return buffer.getvalue()


def reporte_diario_pdf(r):
    """r es el diccionario que entrega servicios.reporte_diario()."""
    estilos = _estilos()
    buffer, doc = _documento("Reporte diario %s" % r["dia"].strftime("%d-%m-%Y"))
    h = [Paragraph("Cine Nido · Reporte diario de ventas", estilos["titulo"]),
         Paragraph("Fecha: %s · Generado el %s" % (r["dia"].strftime("%d/%m/%Y"), r["generado"].strftime("%d/%m/%Y %H:%M")),
                   estilos["suave"]), Spacer(1, 4 * mm)]

    h.append(_tabla([["Indicador", "Valor"],
                     ["Ventas vigentes", r["num_ventas"]],
                     ["Entradas vendidas", r["num_entradas"]],
                     ["Ingresos por entradas", clp(r["total_entradas"])],
                     ["Ingresos por confitería", clp(r["total_confiteria"])],
                     ["TOTAL DEL DÍA", clp(r["total"])]],
                    [110 * mm, 55 * mm], alinear_derecha=(1,), total_final=True))
    h.append(Spacer(1, 2 * mm))
    h.append(Paragraph("Ventas anuladas (excluidas del total): %d por %s." % (r["num_anuladas"], clp(r["total_anuladas"])),
                       estilos["suave"]))
    h.append(Paragraph("Control de cuadratura: %s" % ("CORRECTO (entradas + confitería = total de ventas)" if r["cuadra"]
                                                        else "<font color='#b00020'>DIFERENCIA DETECTADA</font>"),
                       estilos["suave"]))

    def seccion(titulo, encabezado, filas, anchos, der):
        h.append(Paragraph(titulo, estilos["h2"]))
        if filas:
            h.append(_tabla([encabezado] + filas, anchos, alinear_derecha=der))
        else:
            h.append(Paragraph("Sin movimientos.", estilos["suave"]))

    seccion("Entradas por película", ["Película", "Entradas", "Ingresos"],
            [[p["nombre"], p["entradas"], clp(p["total"])] for p in r["por_pelicula"]], [100 * mm, 25 * mm, 40 * mm], (1, 2))
    seccion("Confitería vendida", ["Producto", "Unidades", "Ingresos"],
            [[p["nombre"], p["unidades"], clp(p["total"])] for p in r["productos"]], [100 * mm, 25 * mm, 40 * mm], (1, 2))
    seccion("Ventas por medio de pago", ["Medio", "Ventas", "Total"],
            [[m["medio"], m["ventas"], clp(m["total"])] for m in r["por_medio"]], [100 * mm, 25 * mm, 40 * mm], (1, 2))
    seccion("Ocupación de funciones del día", ["Película", "Sala", "Hora", "Vendidas", "Ocupación"],
            [[f["pelicula"], f["sala"], f["hora"], "%d / %d" % (f["vendidas"], f["capacidad"]), "%d%%" % f["ocupacion"]]
             for f in r["funciones"]], [62 * mm, 28 * mm, 20 * mm, 28 * mm, 27 * mm], (3, 4))
    if r["stock_bajo"]:
        seccion("Alertas de stock bajo", ["Producto", "Stock", "Mínimo"],
                [[p["nombre"], p["stock"], p["minimo"]] for p in r["stock_bajo"]], [100 * mm, 30 * mm, 35 * mm], (1, 2))
    doc.build(h)
    return buffer.getvalue()
