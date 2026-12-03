"""Lógica de negocio: compra, anulación, correo con comprobante y reporte diario."""
import logging
import re
from collections import OrderedDict
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from . import pdfs
from .models import Asiento, Compra, DetalleConfiteria, Entrada, Funcion, ProductoConfiteria
from .validators import ASIENTOS_MAX_POR_COMPRA, CANTIDAD_MAX_PRODUCTO

log = logging.getLogger(__name__)
CODIGO_ASIENTO = re.compile(r"^[A-Z]{1,2}\d{1,2}$")


class ErrorCompra(Exception):
    """Error de negocio con mensaje apto para mostrar al usuario."""


# ------------------------------ Asientos ------------------------------

def mapa_sala(funcion):
    """Mapa de asientos de la función con su estado real (disponible / ocupado / movilidad)."""
    ocupados = set(Entrada.objects.filter(funcion=funcion, activa=True).values_list("asiento_id", flat=True))
    asientos = list(funcion.sala.asientos.all())
    if not asientos:
        return []
    por_fila = OrderedDict()
    for a in asientos:
        por_fila.setdefault(a.fila, []).append(a)
    letras = sorted(por_fila)
    ultima = letras[-1]
    mitad = max(a.numero for a in asientos) // 2
    maximo = max(a.numero for a in asientos)
    filas = []
    for letra in letras:
        fila = []
        for a in sorted(por_fila[letra], key=lambda x: x.numero):
            if a.id in ocupados:
                estado = "ocupado"
            elif letra == ultima and (a.numero <= 2 or a.numero > maximo - 2):
                estado = "movilidad"
            else:
                estado = "disponible"
            fila.append({"codigo": a.codigo, "numero": a.numero, "estado": estado, "pasillo": a.numero == mitad})
        filas.append({"letra": letra, "asientos": fila})
    return filas


def validar_seleccion(funcion, codigos, tipo):
    """Devuelve un mensaje de error o None si la selección es válida."""
    if funcion.fecha_hora <= timezone.now():
        return "Esa función ya comenzó o terminó. Elige otro horario."
    codigos = list(dict.fromkeys(codigos))
    if not codigos:
        return "Selecciona al menos un asiento."
    if len(codigos) > ASIENTOS_MAX_POR_COMPRA:
        return "Puedes comprar un máximo de %d asientos por compra." % ASIENTOS_MAX_POR_COMPRA
    if any(not CODIGO_ASIENTO.match(c) for c in codigos):
        return "Hay asientos con un código inválido."
    if tipo not in funcion.precios:
        return "El tipo de entrada no es válido."
    existentes = {a.codigo for a in funcion.sala.asientos.all()}
    if not set(codigos) <= existentes:
        return "Algún asiento no pertenece a la sala de esta función."
    ocupados = {e.asiento.codigo for e in Entrada.objects.filter(funcion=funcion, activa=True).select_related("asiento")}
    tomados = sorted(set(codigos) & ocupados)
    if tomados:
        return "Los asientos %s ya fueron vendidos. Elige otros." % ", ".join(tomados)
    return None


# ------------------------------ Resumen de la compra en curso ------------------------------

def leer_cantidades(post):
    """Lee producto_<id> del formulario, limitando cada cantidad a 0..CANTIDAD_MAX_PRODUCTO."""
    cantidades = {}
    for clave, valor in post.items():
        m = re.match(r"^producto_(\d{1,9})$", clave)
        if not m:
            continue
        texto = (valor or "").strip()
        if not texto.isdigit():  # rechaza negativos, letras y símbolos ("-5", "1a", "abc")
            continue
        n = min(int(texto[:2]), CANTIDAD_MAX_PRODUCTO)  # como máximo 2 dígitos
        if n > 0:
            cantidades[int(m.group(1))] = n
    return cantidades


def resumen(datos):
    """Calcula el resumen económico de la compra guardada en sesión (usa precios actuales de la BD)."""
    funcion = Funcion.objects.select_related("pelicula", "sala").get(pk=datos["funcion_id"])
    precio = funcion.precios[datos["tipo"]]
    entradas = precio * len(datos["asientos"])
    productos = []
    for p in ProductoConfiteria.objects.filter(pk__in=[int(k) for k in datos.get("productos", {})]):
        cant = int(datos["productos"][str(p.pk)])
        productos.append({"producto": p, "cantidad": cant, "subtotal": cant * p.precio_unitario})
    confiteria = sum(x["subtotal"] for x in productos)
    return {
        "funcion": funcion, "pelicula": funcion.pelicula.nombre,
        "funcion_texto": "%s · %s" % (funcion.sala.nombre_sala, funcion.hora),
        "asientos": ", ".join(datos["asientos"]), "tipo": datos["tipo"], "precio_entrada": precio,
        "entradas": entradas, "confiteria": confiteria, "total": entradas + confiteria,
        "base": entradas, "productos": productos,
    }


# ------------------------------ Compra ------------------------------

@transaction.atomic
def crear_compra(usuario, datos, correo, medio):
    """Crea la compra de forma atómica: revalida asientos y stock, descuenta inventario y genera los códigos."""
    if medio not in dict(Compra.MEDIOS) or medio == "efectivo":
        raise ErrorCompra("Elige un medio de pago válido.")
    # Bloquea la función para que dos compras simultáneas no tomen el mismo asiento
    funcion = Funcion.objects.select_for_update().select_related("pelicula", "sala").get(pk=datos["funcion_id"])
    error = validar_seleccion(funcion, datos["asientos"], datos["tipo"])
    if error:
        raise ErrorCompra(error)

    precio = funcion.precios[datos["tipo"]]
    asientos = {a.codigo: a for a in Asiento.objects.filter(sala=funcion.sala)}
    total = precio * len(datos["asientos"])

    lineas = []
    ids = sorted(int(k) for k in datos.get("productos", {}))
    for p in ProductoConfiteria.objects.select_for_update().filter(pk__in=ids).order_by("pk"):
        cant = min(int(datos["productos"][str(p.pk)]), CANTIDAD_MAX_PRODUCTO)
        if not p.disponible:
            raise ErrorCompra("«%s» ya no está disponible." % p.nombre)
        if p.stock < cant:
            raise ErrorCompra("No hay stock suficiente de «%s» (quedan %d)." % (p.nombre, p.stock))
        lineas.append((p, cant))
        total += cant * p.precio_unitario

    compra = Compra.objects.create(usuario=usuario, total=total, correo_envio=correo, medio_pago=medio)
    for codigo in datos["asientos"]:
        Entrada.objects.create(compra=compra, funcion=funcion, asiento=asientos[codigo], precio=precio,
                               tipo=datos["tipo"], codigo="%s-%s" % (compra.numero, codigo))
    for p, cant in lineas:
        DetalleConfiteria.objects.create(compra=compra, producto_confiteria=p, cantidad=cant, precio_unitario=p.precio_unitario)
        p.stock -= cant
        p.save(update_fields=["stock"])
    return compra


@transaction.atomic
def anular_compra(compra, motivo):
    compra = Compra.objects.select_for_update().get(pk=compra.pk)
    if compra.anulada:
        raise ErrorCompra("La venta ya estaba anulada.")
    funcion = compra.funcion_obj
    if funcion and funcion.fecha_hora <= timezone.now():
        raise ErrorCompra("Solo se puede anular antes del inicio de la función.")
    if compra.entradas.filter(usada=True).exists():
        raise ErrorCompra("No se puede anular: hay entradas ya utilizadas.")
    compra.entradas.update(activa=False)  # libera los asientos
    for d in compra.detalles_confiteria.select_related("producto_confiteria"):
        p = ProductoConfiteria.objects.select_for_update().get(pk=d.producto_confiteria_id)
        p.stock += d.cantidad  # devuelve el stock
        p.save(update_fields=["stock"])
    compra.anulada = True
    compra.motivo_anulacion = motivo
    compra.fecha_anulacion = timezone.now()
    compra.save(update_fields=["anulada", "motivo_anulacion", "fecha_anulacion"])
    return compra


# ------------------------------ Correo con comprobante ------------------------------

def _texto_correo(compra):
    lineas = ["Hola %s," % (compra.usuario.first_name or "cliente"), "",
              "¡Gracias por tu compra en Cine Nido! Estos son los datos de tu entrada:", ""]
    entradas = list(compra.entradas.select_related("funcion__pelicula", "funcion__sala", "asiento")
                    .order_by("asiento__fila", "asiento__numero"))
    if entradas:
        f = entradas[0].funcion
        lineas += ["Película:  %s" % f.pelicula.nombre,
                   "Sala:      %s (%s, %s)" % (f.sala.nombre_sala, f.formato, f.idioma),
                   "Fecha:     %s" % f.fecha.strftime("%d/%m/%Y"),
                   "Hora:      %s" % f.hora,
                   "Asientos:  %s" % ", ".join(e.asiento.codigo for e in entradas), ""]
        lineas.append("Códigos de entrada:")
        lineas += ["  - %s (asiento %s)" % (e.codigo, e.asiento.codigo) for e in entradas]
        lineas.append("")
    detalles = list(compra.detalles_confiteria.select_related("producto_confiteria"))
    if detalles:
        lineas.append("Confitería (retiro con el código %s):" % compra.codigo_confiteria)
        lineas += ["  - %d × %s" % (d.cantidad, d.producto_confiteria.nombre) for d in detalles]
        lineas.append("")
    lineas += ["Compra:        %s" % compra.numero,
               "Medio de pago: %s" % compra.get_medio_pago_display(),
               "TOTAL PAGADO:  %s" % pdfs.clp(compra.total), "",
               "Adjuntamos tu comprobante en PDF con los códigos QR. Preséntalos al ingresar.", "",
               "Cine Nido · Eleuterio Ramírez 653, Osorno"]
    return "\n".join(lineas)


def enviar_comprobante(compra):
    """Envía el correo con el comprobante PDF adjunto. Devuelve True si salió bien (nunca lanza excepción)."""
    destino = compra.correo
    try:
        mensaje = EmailMessage(subject="Tus entradas Cine Nido · compra %s" % compra.numero,
                               body=_texto_correo(compra), from_email=settings.DEFAULT_FROM_EMAIL, to=[destino])
        mensaje.attach("comprobante-%s.pdf" % compra.numero, pdfs.comprobante_pdf(compra), "application/pdf")
        mensaje.send(fail_silently=False)
    except Exception:  # noqa: BLE001 - la compra ya está pagada; solo informamos el fallo del correo
        log.exception("No se pudo enviar el comprobante de %s a %s", compra.numero, destino)
        return False
    Compra.objects.filter(pk=compra.pk).update(correo_enviado=True)
    compra.correo_enviado = True
    return True


# ------------------------------ Reporte diario ------------------------------

def _rango_dia(dia):
    inicio = timezone.make_aware(datetime.combine(dia, time.min))
    return inicio, inicio + timedelta(days=1)


def reporte_diario(dia):
    """Reporte de ventas de un día (hora local). Solo cuenta ventas vigentes; las anuladas se informan aparte."""
    inicio, fin = _rango_dia(dia)
    compras = Compra.objects.filter(fecha_compra__gte=inicio, fecha_compra__lt=fin)
    vigentes = compras.filter(anulada=False)
    anuladas = compras.filter(anulada=True)

    entradas = Entrada.objects.filter(compra__in=vigentes)
    total_entradas = entradas.aggregate(t=Sum("precio"))["t"] or 0
    detalles = DetalleConfiteria.objects.filter(compra__in=vigentes)
    total_conf = sum(d.cantidad * d.precio_unitario for d in detalles)
    total_ventas = vigentes.aggregate(t=Sum("total"))["t"] or 0

    por_pelicula = [{"nombre": x["funcion__pelicula__nombre"], "entradas": x["n"], "total": x["t"]}
                    for x in entradas.values("funcion__pelicula__nombre").annotate(n=Count("id"), t=Sum("precio"))
                    .order_by("-t")]
    prod = OrderedDict()
    for d in detalles.select_related("producto_confiteria"):
        p = prod.setdefault(d.producto_confiteria.nombre, {"nombre": d.producto_confiteria.nombre, "unidades": 0, "total": 0})
        p["unidades"] += d.cantidad
        p["total"] += d.cantidad * d.precio_unitario
    etiquetas = dict(Compra.MEDIOS)
    por_medio = [{"medio": etiquetas.get(x["medio_pago"], x["medio_pago"]), "ventas": x["n"], "total": x["t"]}
                 for x in vigentes.values("medio_pago").annotate(n=Count("id"), t=Sum("total")).order_by("-t")]

    funciones = []
    for f in Funcion.objects.filter(fecha_hora__gte=inicio, fecha_hora__lt=fin).select_related("pelicula", "sala"):
        capacidad = f.sala.capacidad
        vendidas = f.vendidas
        funciones.append({"pelicula": f.pelicula.nombre, "sala": f.sala.nombre_sala, "hora": f.hora, "vendidas": vendidas,
                          "capacidad": capacidad, "ocupacion": round(100 * vendidas / capacidad) if capacidad else 0})

    return {
        "dia": dia, "generado": timezone.localtime(), "num_ventas": vigentes.count(), "num_entradas": entradas.count(),
        "total_entradas": total_entradas, "total_confiteria": total_conf, "total": total_ventas,
        "cuadra": total_entradas + total_conf == total_ventas,
        "num_anuladas": anuladas.count(), "total_anuladas": anuladas.aggregate(t=Sum("total"))["t"] or 0,
        "por_pelicula": por_pelicula, "productos": list(prod.values()), "por_medio": por_medio, "funciones": funciones,
        "stock_bajo": [{"nombre": p.nombre, "stock": p.stock, "minimo": p.stock_minimo}
                       for p in ProductoConfiteria.objects.all().order_by("stock") if p.stock_bajo],
    }
