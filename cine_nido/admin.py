from django.contrib import admin

from .models import (Asiento, Compra, DetalleConfiteria, Entrada, Funcion, Pelicula,
                     ProductoConfiteria, Sala, UserProfile)


@admin.register(Pelicula)
class PeliculaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "genero", "duracion", "clasificacion", "fecha_estreno", "activa")
    list_filter = ("activa", "genero", "clasificacion")
    search_fields = ("nombre", "director")


@admin.register(Funcion)
class FuncionAdmin(admin.ModelAdmin):
    list_display = ("pelicula", "sala", "fecha_hora", "formato", "idioma", "precio")
    list_filter = ("sala", "formato", "idioma")
    date_hierarchy = "fecha_hora"


@admin.register(ProductoConfiteria)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "categoria", "precio_unitario", "stock", "stock_minimo", "disponible")
    list_filter = ("categoria", "disponible")


class EntradaInline(admin.TabularInline):
    model = Entrada
    extra = 0


class DetalleInline(admin.TabularInline):
    model = DetalleConfiteria
    extra = 0


@admin.register(Compra)
class CompraAdmin(admin.ModelAdmin):
    list_display = ("id", "usuario", "fecha_compra", "total", "medio_pago", "anulada", "correo_enviado")
    list_filter = ("anulada", "medio_pago", "canal")
    inlines = [EntradaInline, DetalleInline]


admin.site.register(Sala)
admin.site.register(Asiento)
admin.site.register(UserProfile)
