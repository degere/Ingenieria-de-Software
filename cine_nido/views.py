import csv
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import pdfs, servicios
from .models import Compra, Entrada, Funcion, Pelicula, ProductoConfiteria, Sala, UserProfile
from .validators import normalizar_rut, normalizar_telefono

User = get_user_model()
staff_requerido = user_passes_test(lambda u: u.is_active and u.is_staff, login_url="/cuenta/ingresar/")


# ---------------------------- Público ----------------------------

def cartelera(request):
    q = request.GET.get("q", "").strip()[:60]
    peliculas = Pelicula.objects.filter(activa=True)
    if q:
        from django.db.models import Q
        peliculas = peliculas.filter(Q(nombre__icontains=q) | Q(genero__icontains=q))
    hoy = timezone.localdate()
    return render(request, "cine_nido/cartelera.html", {
        "q": q,
        "en_cartelera": peliculas.filter(fecha_estreno__lte=hoy).order_by("-fecha_estreno"),
        "proximos": peliculas.filter(fecha_estreno__gt=hoy).order_by("fecha_estreno"),
    })


def pelicula_detalle(request, pelicula_id):
    pelicula = get_object_or_404(Pelicula, pk=pelicula_id, activa=True)
    dias = {}
    futuras = pelicula.funciones.filter(fecha_hora__gt=timezone.now()).select_related("sala")
    for f in futuras:
        dias.setdefault(f.fecha, []).append(f)
    return render(request, "cine_nido/pelicula_detalle.html", {
        "pelicula": pelicula, "dias": [{"fecha": d, "funciones": dias[d]} for d in sorted(dias)],
    })


# ---------------------------- Compra (5 pasos) ----------------------------

def asientos(request, funcion_id):
    funcion = get_object_or_404(Funcion.objects.select_related("pelicula", "sala"), pk=funcion_id)
    if funcion.fecha_hora <= timezone.now():
        messages.error(request, "Esa función ya comenzó o terminó.")
        return redirect("pelicula_detalle", funcion.pelicula_id)
    return render(request, "cine_nido/asientos.html", {
        "funcion": funcion, "pelicula": funcion.pelicula, "mapa": servicios.mapa_sala(funcion),
        "precios": funcion.precios, "max_asientos": servicios.ASIENTOS_MAX_POR_COMPRA,
    })


def _compra_en_sesion(request):
    datos = request.session.get("compra")
    if not datos:
        return None
    try:
        return servicios.resumen(datos)
    except Funcion.DoesNotExist:
        request.session.pop("compra", None)
        return None


def confiteria(request):
    if request.method == "POST":  # viene del paso de asientos
        id_txt = request.POST.get("funcion_id", "").strip()
        if not (id_txt.isdigit() and len(id_txt) <= 9):
            raise Http404("Función no encontrada")
        funcion = get_object_or_404(Funcion.objects.select_related("pelicula", "sala"), pk=int(id_txt))
        codigos = request.POST.getlist("asientos")
        tipo = request.POST.get("tipo_entrada", "general")
        error = servicios.validar_seleccion(funcion, codigos, tipo)
        if error:
            messages.error(request, error)
            return redirect("asientos", funcion.id)
        request.session["compra"] = {"funcion_id": funcion.id, "asientos": list(dict.fromkeys(codigos)),
                                     "tipo": tipo, "productos": {}}
        return redirect("confiteria")
    resumen = _compra_en_sesion(request)
    if not resumen:
        messages.info(request, "Primero elige una función y tus asientos.")
        return redirect("cartelera")
    categorias = []
    for nombre, _ in ProductoConfiteria.CATEGORIAS:
        productos = ProductoConfiteria.objects.filter(categoria=nombre, disponible=True, stock__gt=0).order_by("nombre")
        if productos:
            categorias.append({"nombre": nombre, "slug": nombre.lower(), "productos": productos})
    return render(request, "cine_nido/confiteria.html", {"categorias": categorias, "resumen": resumen,
                                                         "max_cantidad": servicios.CANTIDAD_MAX_PRODUCTO})


def pago(request):
    datos = request.session.get("compra")
    if request.method == "POST" and datos:  # viene de la confitería
        cantidades = servicios.leer_cantidades(request.POST)
        validos = {p.pk: p for p in ProductoConfiteria.objects.filter(pk__in=cantidades, disponible=True)}
        productos = {}
        for pk, cant in cantidades.items():
            p = validos.get(pk)
            if not p:
                continue
            if cant > p.stock:
                messages.warning(request, "De «%s» solo quedan %d; ajustamos la cantidad." % (p.nombre, p.stock))
                cant = p.stock
            if cant > 0:
                productos[str(pk)] = cant
        datos["productos"] = productos
        request.session["compra"] = datos
        return redirect("pago")
    resumen = _compra_en_sesion(request)
    if not resumen:
        messages.info(request, "Primero elige una función y tus asientos.")
        return redirect("cartelera")
    return render(request, "cine_nido/pago.html", {"resumen": resumen})


@require_POST
def pagar(request):
    """Paso de pago. La pasarela está simulada: aquí se confirma el pago y se registra la compra."""
    if not request.user.is_authenticated:
        messages.info(request, "Ingresa a tu cuenta para pagar.")
        return redirect("%s?next=%s" % (reverse("ingresar"), reverse("pago")))
    datos = request.session.get("compra")
    if not datos:
        messages.info(request, "Tu compra expiró. Elige tus asientos de nuevo.")
        return redirect("cartelera")
    correo = request.POST.get("correo", "").strip()[:100]
    try:
        validate_email(correo)
    except ValidationError:
        messages.error(request, "Ingresa un correo válido para enviarte las entradas.")
        return redirect("pago")
    medio = request.POST.get("medio", "debito")
    try:
        compra = servicios.crear_compra(request.user, datos, correo, medio)
    except servicios.ErrorCompra as e:
        messages.error(request, str(e))
        return redirect("asientos", datos["funcion_id"])
    except IntegrityError:
        messages.error(request, "Alguno de los asientos acaba de ser vendido. Elige otros.")
        return redirect("asientos", datos["funcion_id"])
    request.session.pop("compra", None)
    if servicios.enviar_comprobante(compra):
        if settings.EMAIL_REAL:
            messages.success(request, "Pago realizado. Enviamos tus entradas y el comprobante a %s." % correo)
        else:
            messages.success(request, "Pago realizado. Modo prueba: el correo para %s se guardó en la carpeta "
                                      "«correos_enviados» del proyecto (no sale a internet hasta configurar el correo en .env)." % correo)
    else:
        messages.warning(request, "Pago realizado, pero no pudimos enviar el correo. Descarga tu comprobante aquí abajo.")
    return redirect("entrada", compra.id)


def _compra_visible(request, compra_id):
    compra = get_object_or_404(Compra.objects.select_related("usuario"), pk=compra_id)
    if not request.user.is_authenticated:
        raise Http404()
    if compra.usuario_id != request.user.id and not request.user.is_staff:
        raise Http404()
    return compra


def entrada(request, compra_id):
    compra = _compra_visible(request, compra_id)
    entradas = compra.entradas.select_related("funcion__pelicula", "funcion__sala", "asiento").order_by("asiento__fila", "asiento__numero")
    return render(request, "cine_nido/entrada.html", {
        "compra": compra, "entradas": entradas, "detalles": compra.detalles_confiteria.select_related("producto_confiteria"),
        "qr_confiteria": pdfs.qr_svg(compra.codigo_confiteria),
    })


def comprobante_pdf(request, compra_id):
    compra = _compra_visible(request, compra_id)
    respuesta = HttpResponse(pdfs.comprobante_pdf(compra), content_type="application/pdf")
    respuesta["Content-Disposition"] = 'inline; filename="comprobante-%s.pdf"' % compra.numero
    return respuesta


# ---------------------------- Cuenta ----------------------------

def _destino_seguro(request, defecto="cartelera"):
    from django.utils.http import url_has_allowed_host_and_scheme
    destino = request.POST.get("next") or request.GET.get("next") or ""
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}):
        return destino
    return reverse(defecto)


def ingresar(request):
    if request.method == "POST":
        correo = request.POST.get("correo", "").strip().lower()[:100]
        usuario = authenticate(request, username=correo, password=request.POST.get("clave", "")[:128])
        if usuario is None:
            messages.error(request, "Correo o contraseña incorrectos.")
        else:
            login(request, usuario)
            return redirect(_destino_seguro(request))
    return render(request, "cine_nido/ingresar.html", {"next": request.GET.get("next", "")})


@require_POST
def salir(request):
    logout(request)
    return redirect("cartelera")


def registro(request):
    valores = {}
    errores = {}
    if request.method == "POST":
        valores = {k: request.POST.get(k, "").strip() for k in ("nombre", "rut", "telefono", "correo")}
        clave, clave2 = request.POST.get("clave", ""), request.POST.get("clave2", "")
        nombre = valores["nombre"]
        if not (2 <= len(nombre) <= 80):
            errores["nombre"] = "Ingresa tu nombre completo (máximo 80 caracteres)."
        try:
            rut = normalizar_rut(valores["rut"])
            if UserProfile.objects.filter(rut=rut).exists():
                errores["rut"] = "Ese RUT ya tiene una cuenta."
        except ValidationError as e:
            errores["rut"] = e.messages[0]
        telefono = ""
        if valores["telefono"]:
            try:
                telefono = normalizar_telefono(valores["telefono"])
            except ValidationError as e:
                errores["telefono"] = e.messages[0]
        correo = valores["correo"].lower()
        try:
            validate_email(correo)
            if len(correo) > 100:
                raise ValidationError("El correo es demasiado largo (máximo 100 caracteres).")
            if User.objects.filter(username=correo).exists():
                errores["correo"] = "Ya existe una cuenta con ese correo."
        except ValidationError as e:
            errores["correo"] = e.messages[0]
        if clave != clave2:
            errores["clave2"] = "Las contraseñas no coinciden."
        else:
            try:
                validate_password(clave)
                if len(clave) > 64:
                    raise ValidationError("La contraseña puede tener hasta 64 caracteres.")
            except ValidationError as e:
                errores["clave"] = " ".join(e.messages)
        if not errores:
            partes = nombre.split(None, 1)
            with transaction.atomic():
                usuario = User.objects.create_user(username=correo, email=correo, password=clave,
                                                   first_name=partes[0][:150], last_name=(partes[1] if len(partes) > 1 else "")[:150])
                UserProfile.objects.create(usuario=usuario, rut=rut, telefono=telefono)
            login(request, usuario)
            messages.success(request, "¡Cuenta creada! Ya puedes comprar tus entradas.")
            return redirect("cartelera")
    return render(request, "cine_nido/registro.html", {"errores": errores, "v": valores})


def recuperar(request):
    if request.method == "POST":
        messages.info(request, "Si el correo existe, un administrador te ayudará a restablecer la contraseña.")
        return redirect("ingresar")
    return render(request, "cine_nido/recuperar.html")


@login_required(login_url="/cuenta/ingresar/")
def mis_compras(request):
    return render(request, "cine_nido/mis_compras.html", {"compras": request.user.compras.all()})


# ---------------------------- Panel interno (solo personal) ----------------------------

def _clp(n):
    return pdfs.clp(n)


def _panel(seccion_activa, extra=None):
    ctx = {"seccion_activa": seccion_activa}
    ctx.update(extra or {})
    return ctx


@staff_requerido
def panel_dashboard(request):
    hoy = timezone.localdate()
    r = servicios.reporte_diario(hoy)
    vendidas = sum(f["vendidas"] for f in r["funciones"])
    capacidad = sum(f["capacidad"] for f in r["funciones"])
    proximas = Funcion.objects.filter(fecha_hora__gt=timezone.now()).select_related("pelicula", "sala")[:6]
    return render(request, "cine_nido/panel/dashboard.html", _panel("dashboard", {
        "reporte": r, "ocupacion": round(100 * vendidas / capacidad) if capacidad else 0, "proximas": proximas,
    }))


def _fecha_param(request):
    try:
        return datetime.strptime(request.GET.get("fecha", ""), "%Y-%m-%d").date()
    except ValueError:
        return timezone.localdate()


@staff_requerido
def panel_reportes(request):
    dia = _fecha_param(request)
    return render(request, "cine_nido/panel/reportes.html", _panel("reportes", {
        "r": servicios.reporte_diario(dia), "fecha": dia.isoformat(), "hoy": timezone.localdate().isoformat(),
    }))


@staff_requerido
def panel_reporte_pdf(request):
    dia = _fecha_param(request)
    respuesta = HttpResponse(pdfs.reporte_diario_pdf(servicios.reporte_diario(dia)), content_type="application/pdf")
    respuesta["Content-Disposition"] = 'inline; filename="reporte-diario-%s.pdf"' % dia.isoformat()
    return respuesta


@staff_requerido
def panel_reporte_csv(request):
    """CSV pensado para Excel (separador ';' y BOM UTF-8)."""
    dia = _fecha_param(request)
    r = servicios.reporte_diario(dia)
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = 'attachment; filename="reporte-diario-%s.csv"' % dia.isoformat()
    respuesta.write("﻿")
    w = csv.writer(respuesta, delimiter=";")
    w.writerow(["Reporte diario Cine Nido", dia.strftime("%d/%m/%Y")])
    w.writerow([])
    w.writerow(["Indicador", "Valor"])
    for etiqueta, valor in [("Ventas vigentes", r["num_ventas"]), ("Entradas vendidas", r["num_entradas"]),
                            ("Ingresos entradas (CLP)", r["total_entradas"]), ("Ingresos confitería (CLP)", r["total_confiteria"]),
                            ("TOTAL DEL DÍA (CLP)", r["total"]), ("Ventas anuladas (no incluidas)", r["num_anuladas"])]:
        w.writerow([etiqueta, valor])
    w.writerow([])
    w.writerow(["Película", "Entradas", "Ingresos (CLP)"])
    for p in r["por_pelicula"]:
        w.writerow([p["nombre"], p["entradas"], p["total"]])
    w.writerow([])
    w.writerow(["Producto", "Unidades", "Ingresos (CLP)"])
    for p in r["productos"]:
        w.writerow([p["nombre"], p["unidades"], p["total"]])
    w.writerow([])
    w.writerow(["Detalle de ventas del día"])
    w.writerow(["N° venta", "Hora", "Cliente", "Medio de pago", "Total (CLP)", "Estado"])
    inicio, fin = servicios._rango_dia(dia)
    for c in Compra.objects.filter(fecha_compra__gte=inicio, fecha_compra__lt=fin).select_related("usuario").order_by("fecha_compra"):
        w.writerow([c.numero, timezone.localtime(c.fecha_compra).strftime("%H:%M"), c.usuario.get_full_name() or c.usuario.username,
                    c.get_medio_pago_display(), c.total, c.estado["texto"]])
    return respuesta


def _datos_listado(seccion, q):
    q = q.lower()
    adm = lambda modelo, pk: reverse("admin:cine_nido_%s_change" % modelo, args=[pk])
    nuevo = lambda modelo: reverse("admin:cine_nido_%s_add" % modelo)
    if seccion == "peliculas":
        filas = [{"celdas": [p.nombre, p.genero, "%d min" % p.duracion, p.clasificacion,
                             {"texto": "En cartelera", "badge": "ok"} if p.estado == "en_cartelera"
                             else {"texto": "Próximo estreno", "badge": "info"} if p.estado == "proximo"
                             else {"texto": "Fuera", "badge": "aviso"}], "editar": adm("pelicula", p.pk)}
                 for p in Pelicula.objects.all().order_by("nombre")]
        return {"titulo": "Películas", "nuevo": "Nueva película", "url_nuevo": nuevo("pelicula"),
                "columnas": ["Título", "Género", "Duración", "Clasificación", "Estado"], "filas": filas}
    if seccion == "funciones":
        filas = [{"celdas": [f.pelicula.nombre, f.sala.nombre_sala, f.fecha.strftime("%d/%m/%Y"), f.hora,
                             "%d / %d" % (f.vendidas, f.sala.capacidad)], "editar": adm("funcion", f.pk)}
                 for f in Funcion.objects.filter(fecha_hora__gte=timezone.now() - timedelta(days=1))
                 .select_related("pelicula", "sala")[:200]]
        return {"titulo": "Funciones", "nuevo": "Nueva función", "url_nuevo": nuevo("funcion"),
                "columnas": ["Película", "Sala", "Fecha", "Hora", "Vendidas"], "filas": filas}
    if seccion == "salas":
        filas = [{"celdas": [s.nombre_sala, s.capacidad, s.filas, s.accesibles, {"texto": "Activa", "badge": "ok"}],
                  "editar": adm("sala", s.pk)} for s in Sala.objects.all()]
        return {"titulo": "Salas", "nuevo": "Nueva sala", "url_nuevo": nuevo("sala"),
                "columnas": ["Sala", "Capacidad", "Filas", "Asientos accesibles", "Estado"], "filas": filas}
    if seccion == "productos":
        filas = [{"celdas": [p.nombre, p.categoria, _clp(p.precio_unitario),
                             {"texto": str(p.stock), "badge": "aviso"} if p.stock_bajo else str(p.stock)],
                  "editar": adm("productoconfiteria", p.pk)} for p in ProductoConfiteria.objects.all().order_by("categoria", "nombre")]
        return {"titulo": "Productos de confitería", "nuevo": "Nuevo producto", "url_nuevo": nuevo("productoconfiteria"),
                "columnas": ["Producto", "Categoría", "Precio", "Stock"], "filas": filas}
    if seccion == "ventas":
        filas = [{"celdas": [c.numero, timezone.localtime(c.fecha_compra).strftime("%d/%m/%Y %H:%M"), c.pelicula, c.canal,
                             _clp(c.total), c.estado], "detalle": reverse("panel_venta_detalle", args=[c.pk])}
                 for c in Compra.objects.select_related("usuario")[:200]]
        return {"titulo": "Ventas", "nuevo": None, "columnas": ["N° venta", "Fecha", "Película", "Canal", "Total", "Estado"], "filas": filas}
    if seccion == "usuarios":
        filas = [{"celdas": [u.get_full_name() or u.username, u.email, getattr(getattr(u, "perfil", None), "rut_formateado", "—") or "—",
                             "Administrador" if u.is_staff else "Cliente"], "editar": reverse("admin:auth_user_change", args=[u.pk])}
                 for u in User.objects.select_related("perfil").order_by("first_name")]
        return {"titulo": "Usuarios", "nuevo": "Nuevo usuario", "url_nuevo": reverse("admin:auth_user_add"),
                "columnas": ["Nombre", "Correo", "RUT", "Tipo de cuenta"], "filas": filas}
    return None


@staff_requerido
def panel_listado(request, seccion):
    q = request.GET.get("q", "").strip()[:60]
    datos = _datos_listado(seccion, q)
    if not datos:
        raise Http404("Sección no encontrada")
    if q:
        datos["filas"] = [f for f in datos["filas"] if q.lower() in " ".join(str(c.get("texto", c)) if isinstance(c, dict) else str(c) for c in f["celdas"]).lower()]
    return render(request, "cine_nido/panel/listado.html", _panel(seccion, {"datos": datos, "q": q}))


@staff_requerido
def panel_venta_detalle(request, pk):
    compra = get_object_or_404(Compra.objects.select_related("usuario"), pk=pk)
    if request.method == "POST":
        accion = request.POST.get("accion", "anular")
        if accion == "reenviar":
            if servicios.enviar_comprobante(compra):
                messages.success(request, ("Comprobante reenviado a %s." % compra.correo) if settings.EMAIL_REAL
                                 else "Modo prueba: el correo se guardó en la carpeta «correos_enviados» (configura .env para enviarlo de verdad).")
            else:
                messages.error(request, "No se pudo enviar el correo. Revisa la configuración de correo.")
            return redirect("panel_venta_detalle", pk)
        motivo = request.POST.get("motivo", "").strip()[:200]
        if not motivo:
            messages.error(request, "Indica el motivo de la anulación.")
            return redirect("panel_venta_detalle", pk)
        try:
            servicios.anular_compra(compra, motivo)
            messages.warning(request, "Venta anulada: los asientos quedaron libres y el stock se devolvió.")
        except servicios.ErrorCompra as e:
            messages.error(request, str(e))
        return redirect("panel_venta_detalle", pk)
    return render(request, "cine_nido/panel/venta_detalle.html", _panel("ventas", {"compra": compra}))


@staff_requerido
def panel_validar(request):
    resultado = None
    if request.method == "POST":
        codigo = request.POST.get("codigo", "").strip().upper()[:40]
        resultado = _validar_codigo(codigo)
    return render(request, "cine_nido/panel/validar.html", _panel("validar", {"resultado": resultado}))


def _validar_codigo(codigo):
    """Valida y marca como usada una entrada (CN-000123-D5) o un retiro de confitería (CN-000123-CONF)."""
    if codigo.endswith("-CONF"):
        numero = codigo[:-5]
        compra = Compra.objects.filter(pk=int(numero[3:]) if numero.startswith("CN-") and numero[3:].isdigit() else 0).first()
        if not compra or not compra.detalles_confiteria.exists():
            return {"tipo": "error", "titulo": "Código no válido", "detalle": "No existe un retiro de confitería con ese código."}
        if compra.anulada:
            return {"tipo": "error", "titulo": "Venta anulada", "detalle": "Esa compra fue anulada."}
        if compra.confiteria_retirada:
            return {"tipo": "aviso", "titulo": "Retiro ya realizado", "detalle": "Los productos de %s ya fueron entregados." % compra.numero}
        compra.confiteria_retirada = True
        compra.save(update_fields=["confiteria_retirada"])
        productos = ", ".join("%d × %s" % (d.cantidad, d.producto_confiteria.nombre) for d in compra.detalles_confiteria.select_related("producto_confiteria"))
        return {"tipo": "ok", "titulo": "Retiro válido", "detalle": productos}
    with transaction.atomic():
        e = Entrada.objects.select_for_update().select_related("funcion__pelicula", "funcion__sala", "asiento", "compra").filter(codigo=codigo).first()
        if not e:
            return {"tipo": "error", "titulo": "Entrada no válida", "detalle": "No existe una entrada con ese código."}
        info = "%s · %s · %s %s · Asiento %s" % (e.funcion.pelicula.nombre, e.funcion.sala.nombre_sala,
                                                e.funcion.fecha.strftime("%d/%m"), e.funcion.hora, e.asiento.codigo)
        if not e.activa or e.compra.anulada:
            return {"tipo": "error", "titulo": "Entrada anulada", "detalle": info}
        if e.usada:
            return {"tipo": "aviso", "titulo": "Entrada ya utilizada",
                    "detalle": "%s — escaneada el %s" % (info, timezone.localtime(e.fecha_uso).strftime("%d/%m a las %H:%M"))}
        if e.funcion.fecha != timezone.localdate():
            return {"tipo": "error", "titulo": "Entrada de otro día", "detalle": info}
        e.usada, e.fecha_uso = True, timezone.now()
        e.save(update_fields=["usada", "fecha_uso"])
        return {"tipo": "ok", "titulo": "Entrada válida", "detalle": info}
