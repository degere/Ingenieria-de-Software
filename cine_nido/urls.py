from django.urls import path

from . import views

urlpatterns = [
    # Público
    path("", views.cartelera, name="cartelera"),
    path("pelicula/<int:pelicula_id>/", views.pelicula_detalle, name="pelicula_detalle"),

    # Compra
    path("funcion/<int:funcion_id>/asientos/", views.asientos, name="asientos"),
    path("confiteria/", views.confiteria, name="confiteria"),
    path("pago/", views.pago, name="pago"),
    path("pago/confirmar/", views.pagar, name="pagar"),
    path("entrada/<int:compra_id>/", views.entrada, name="entrada"),
    path("entrada/<int:compra_id>/comprobante.pdf", views.comprobante_pdf, name="comprobante_pdf"),

    # Cuenta
    path("cuenta/ingresar/", views.ingresar, name="ingresar"),
    path("cuenta/salir/", views.salir, name="salir"),
    path("cuenta/registro/", views.registro, name="registro"),
    path("cuenta/recuperar/", views.recuperar, name="recuperar"),
    path("cuenta/mis-compras/", views.mis_compras, name="mis_compras"),

    # Panel interno (solo personal). Las rutas fijas van antes que la genérica.
    path("panel/", views.panel_dashboard, name="panel_dashboard"),
    path("panel/validar/", views.panel_validar, name="panel_validar"),
    path("panel/reportes/", views.panel_reportes, name="panel_reportes"),
    path("panel/reportes/pdf/", views.panel_reporte_pdf, name="panel_reporte_pdf"),
    path("panel/reportes/csv/", views.panel_reporte_csv, name="panel_reporte_csv"),
    path("panel/ventas/<int:pk>/", views.panel_venta_detalle, name="panel_venta_detalle"),
    path("panel/<str:seccion>/", views.panel_listado, name="panel_listado"),
]
