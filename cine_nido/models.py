from django.conf import settings
from django.db import models
from django.db.models import Max, Q
from django.utils import timezone

from .validators import formatear_rut, validar_rut, validar_telefono


class UserProfile(models.Model):
    """Perfil extendido del usuario: RUT validado y teléfono (9 dígitos)."""
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    rut = models.CharField(max_length=10, blank=True, unique=True, null=True, validators=[validar_rut],
                           help_text="Formato: 12345678-5 (se valida el dígito verificador)")
    telefono = models.CharField(max_length=9, blank=True, validators=[validar_telefono],
                                help_text="9 dígitos, sin +56 (ej: 912345678)")

    def __str__(self):
        return "Perfil de %s" % self.usuario

    @property
    def rut_formateado(self):
        return formatear_rut(self.rut)


class Sala(models.Model):
    nombre_sala = models.CharField(max_length=50, unique=True)

    def __str__(self):
        return self.nombre_sala

    @property
    def nombre(self):
        return self.nombre_sala

    @property
    def filas(self):
        return self.asientos.values("fila").distinct().count() or 8

    @property
    def por_fila(self):
        return self.asientos.aggregate(m=Max("numero"))["m"] or 12

    @property
    def capacidad(self):
        return self.asientos.count() or self.filas * self.por_fila

    @property
    def accesibles(self):
        return min(4, self.por_fila)

    @property
    def pasillo(self):
        return self.por_fila // 2

    @property
    def estado(self):
        return "activa"


class Asiento(models.Model):
    sala = models.ForeignKey(Sala, on_delete=models.CASCADE, related_name="asientos")
    fila = models.CharField(max_length=5)
    numero = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sala", "fila", "numero"], name="asiento_unico_por_sala")]
        ordering = ["sala", "fila", "numero"]

    def __str__(self):
        return "%s - %s%s" % (self.sala, self.fila, self.numero)

    @property
    def codigo(self):
        return "%s%s" % (self.fila, self.numero)


class Pelicula(models.Model):
    nombre = models.CharField(max_length=150)
    genero = models.CharField(max_length=40, default="Drama")
    portada = models.URLField(max_length=500, blank=True, null=True)
    sinopsis = models.TextField(blank=True)
    fecha_estreno = models.DateField()
    duracion = models.PositiveIntegerField(help_text="Duración en minutos")
    clasificacion = models.CharField(max_length=30)
    director = models.CharField(max_length=100)
    activa = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre

    @property
    def estado(self):
        if not self.activa:
            return "fuera"
        if self.fecha_estreno and self.fecha_estreno > timezone.localdate():
            return "proximo"
        return "en_cartelera"

    @property
    def trailer(self):
        return "#"


class Funcion(models.Model):
    FORMATOS = [("2D", "2D"), ("3D", "3D")]
    IDIOMAS = [("Doblada", "Doblada"), ("Subtitulada", "Subtitulada")]

    sala = models.ForeignKey(Sala, on_delete=models.PROTECT, related_name="funciones")
    pelicula = models.ForeignKey(Pelicula, on_delete=models.PROTECT, related_name="funciones")
    fecha_hora = models.DateTimeField()
    precio = models.PositiveIntegerField(help_text="Precio de la entrada general (CLP)")
    formato = models.CharField(max_length=2, choices=FORMATOS, default="2D")
    idioma = models.CharField(max_length=12, choices=IDIOMAS, default="Subtitulada")

    class Meta:
        ordering = ["fecha_hora"]
        constraints = [models.UniqueConstraint(fields=["sala", "fecha_hora"], name="funcion_unica_por_sala_y_hora")]

    def __str__(self):
        return "%s - %s - %s" % (self.pelicula, self.sala, timezone.localtime(self.fecha_hora).strftime("%d/%m/%Y %H:%M"))

    @property
    def fecha(self):
        return timezone.localtime(self.fecha_hora).date()

    @property
    def hora(self):
        return timezone.localtime(self.fecha_hora).strftime("%H:%M")

    @property
    def precios(self):
        """Precio por tipo de entrada."""
        return {
            "general": self.precio,
            "estudiante": max(self.precio - 1000, 0),
            "adulto_mayor": max(self.precio - 1500, 0),
        }

    @property
    def vendidas(self):
        return self.entradas.filter(activa=True).count()


class ProductoConfiteria(models.Model):
    CATEGORIAS = [("Combos", "Combos"), ("Cabritas", "Cabritas"), ("Bebidas", "Bebidas"), ("Dulces", "Dulces")]
    EMOJIS = {"Combos": "🍿", "Cabritas": "🍿", "Bebidas": "🥤", "Dulces": "🍫"}

    nombre = models.CharField(max_length=100)
    categoria = models.CharField(max_length=20, choices=CATEGORIAS, default="Dulces")
    descripcion = models.CharField(max_length=150, blank=True)
    foto = models.URLField(max_length=500, blank=True, null=True)
    precio_unitario = models.PositiveIntegerField()
    disponible = models.BooleanField(default=True)
    stock = models.PositiveIntegerField(default=0, help_text="Unidades disponibles en inventario")
    stock_minimo = models.PositiveIntegerField(default=10, help_text="Stock mínimo para alerta")

    def __str__(self):
        return self.nombre

    @property
    def precio(self):
        return self.precio_unitario

    @property
    def emoji(self):
        return self.EMOJIS.get(self.categoria, "🍫")

    @property
    def detalle(self):
        return self.descripcion or "Disponible en confitería"

    @property
    def stock_bajo(self):
        return self.stock <= self.stock_minimo


class Compra(models.Model):
    MEDIOS = [("debito", "Tarjeta de débito"), ("credito", "Tarjeta de crédito"), ("efectivo", "Efectivo")]
    CANALES = [("Online", "Online"), ("Boletería", "Boletería")]

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="compras")
    fecha_compra = models.DateTimeField(auto_now_add=True)
    total = models.PositiveIntegerField(default=0)
    correo_envio = models.EmailField(max_length=100, blank=True)
    medio_pago = models.CharField(max_length=10, choices=MEDIOS, default="debito")
    canal = models.CharField(max_length=12, choices=CANALES, default="Online")
    correo_enviado = models.BooleanField(default=False)
    anulada = models.BooleanField(default=False)
    motivo_anulacion = models.TextField(blank=True)
    fecha_anulacion = models.DateTimeField(null=True, blank=True)
    confiteria_retirada = models.BooleanField(default=False)

    class Meta:
        ordering = ["-fecha_compra"]

    def __str__(self):
        return "Compra #%s - %s" % (self.pk, self.usuario)

    @property
    def numero(self):
        return "CN-%06d" % self.pk if self.pk else "CN-000000"

    @property
    def codigo_confiteria(self):
        return "%s-CONF" % self.numero

    @property
    def fecha(self):
        return self.fecha_compra

    @property
    def estado(self):
        if self.anulada:
            return {"texto": "Anulada", "badge": "error"}
        return {"texto": "Pagada", "badge": "ok"}

    def _primera_entrada(self):
        return self.entradas.select_related("funcion__pelicula", "funcion__sala").order_by("id").first()

    @property
    def funcion_obj(self):
        e = self._primera_entrada()
        return e.funcion if e else None

    @property
    def pelicula(self):
        f = self.funcion_obj
        return f.pelicula.nombre if f else "Confitería"

    @property
    def funcion(self):
        f = self.funcion_obj
        return "%s · %s" % (f.sala.nombre_sala, f.hora) if f else "—"

    @property
    def asientos(self):
        codigos = [e.asiento.codigo for e in self.entradas.select_related("asiento").order_by("asiento__fila", "asiento__numero")]
        return ", ".join(codigos) if codigos else "—"

    @property
    def correo(self):
        return self.correo_envio or self.usuario.email or self.usuario.username

    @property
    def total_entradas(self):
        return sum(e.precio for e in self.entradas.all())

    @property
    def total_confiteria(self):
        return sum(d.cantidad * d.precio_unitario for d in self.detalles_confiteria.all())

    @property
    def items(self):
        resultado = []
        por_clave = {}
        for e in self.entradas.select_related("funcion__pelicula"):
            clave = (e.tipo, e.precio)
            por_clave.setdefault(clave, []).append(e)
        for (tipo, precio), lista in por_clave.items():
            resultado.append({
                "nombre": "Entrada %s (%s)" % (lista[0].get_tipo_display().lower(), lista[0].funcion.pelicula.nombre),
                "cantidad": len(lista), "precio": precio, "subtotal": len(lista) * precio,
            })
        for d in self.detalles_confiteria.select_related("producto_confiteria"):
            resultado.append({
                "nombre": d.producto_confiteria.nombre, "cantidad": d.cantidad,
                "precio": d.precio_unitario, "subtotal": d.cantidad * d.precio_unitario,
            })
        return resultado


class Entrada(models.Model):
    TIPOS = [("general", "General"), ("estudiante", "Estudiante"), ("adulto_mayor", "Adulto mayor")]

    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name="entradas")
    funcion = models.ForeignKey(Funcion, on_delete=models.PROTECT, related_name="entradas")
    asiento = models.ForeignKey(Asiento, on_delete=models.PROTECT)
    precio = models.PositiveIntegerField()
    tipo = models.CharField(max_length=12, choices=TIPOS, default="general")
    codigo = models.CharField(max_length=40, unique=True)
    activa = models.BooleanField(default=True)
    usada = models.BooleanField(default=False)
    fecha_uso = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # Un asiento solo puede tener una entrada ACTIVA por función (las anuladas liberan el asiento)
            models.UniqueConstraint(fields=["funcion", "asiento"], condition=Q(activa=True),
                                    name="asiento_unico_por_funcion_activa"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.asiento_id and self.funcion_id and self.asiento.sala_id != self.funcion.sala_id:
            raise ValidationError("El asiento no pertenece a la sala de la función.")

    def __str__(self):
        return self.codigo

    @property
    def qr_svg(self):
        from .pdfs import qr_svg
        return qr_svg(self.codigo)


class DetalleConfiteria(models.Model):
    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name="detalles_confiteria")
    producto_confiteria = models.ForeignKey(ProductoConfiteria, on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField(default=1)
    precio_unitario = models.PositiveIntegerField()

    @property
    def subtotal(self):
        return self.cantidad * self.precio_unitario
