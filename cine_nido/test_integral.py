"""Pruebas integrales de Cine Nido, agrupadas por tipo (cada clase = una categoría del informe).
Ejecutar:  python manage.py test cine_nido.test_integral -v 2
"""
import csv
import io
import threading
import time
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from . import pdfs, servicios
from .models import Asiento, Compra, Entrada, Funcion, Pelicula, ProductoConfiteria, Sala, UserProfile

User = get_user_model()
CLAVE = "Clave-segura-123"


def datos_registro(**kw):
    d = {"nombre": "Ana Pérez", "rut": "7.654.321-6", "telefono": "912345678", "correo": "ana@test.cl",
         "clave": CLAVE, "clave2": CLAVE}
    d.update(kw)
    return d


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("poblar_bd", "--sin-usuarios", verbosity=0)
        cls.funcion = Funcion.objects.filter(fecha_hora__gt=timezone.now()).order_by("fecha_hora").first()
        cls.cliente = User.objects.create_user("cliente@test.cl", "cliente@test.cl", CLAVE, first_name="Ana")
        UserProfile.objects.create(usuario=cls.cliente, rut="12345678-5", telefono="912345678")
        cls.otro = User.objects.create_user("otro@test.cl", "otro@test.cl", CLAVE, first_name="Beto")
        cls.staff = User.objects.create_user("staff@test.cl", "staff@test.cl", CLAVE, is_staff=True, is_superuser=True)

    def comprar(self, client=None, asientos=("A1", "A2"), tipo="general", productos=None, correo="destino@test.cl", funcion=None):
        c = client or self.client
        f = funcion or self.funcion
        c.post(reverse("confiteria"), {"funcion_id": f.id, "asientos": list(asientos), "tipo_entrada": tipo})
        c.post(reverse("pago"), {"producto_%d" % pk: str(n) for pk, n in (productos or {}).items()})
        return c.post(reverse("pagar"), {"correo": correo, "medio": "debito"})

    def funcion_hoy(self):
        """Función que ocurre hoy (hora local), para probar la validación de QR."""
        ahora = timezone.now() + timedelta(minutes=1)
        if timezone.localtime(ahora + timedelta(hours=1)).date() == timezone.localdate():
            ahora += timedelta(hours=1)
        sala = Sala.objects.first()
        return Funcion.objects.create(sala=sala, pelicula=Pelicula.objects.first(),
                                      fecha_hora=ahora.replace(second=0, microsecond=0), precio=5000)


# ============================ 1. UNITARIAS ============================
class PruebasUnitarias(TestCase):
    def test_rut_digito_verificador_k(self):
        from .validators import calcular_dv
        self.assertEqual(calcular_dv("6000000"), "K")

    def test_rut_formateado_con_puntos(self):
        from .validators import formatear_rut
        self.assertEqual(formatear_rut("123456785"), "12.345.678-5")

    def test_rut_rechaza_cuerpo_con_letras(self):
        from django.core.exceptions import ValidationError
        from .validators import normalizar_rut
        with self.assertRaises(ValidationError):
            normalizar_rut("12A45678-5")

    def test_rut_rechaza_mas_de_8_digitos(self):
        from django.core.exceptions import ValidationError
        from .validators import normalizar_rut
        with self.assertRaises(ValidationError):
            normalizar_rut("123456789-0")

    def test_telefono_con_prefijo_56(self):
        from .validators import normalizar_telefono
        self.assertEqual(normalizar_telefono("56912345678"), "912345678")

    def test_telefono_rechaza_diez_digitos_y_letras(self):
        from django.core.exceptions import ValidationError
        from .validators import normalizar_telefono
        for malo in ["9123456789", "91234567a", "012345678"]:
            with self.assertRaises(ValidationError, msg=malo):
                normalizar_telefono(malo)

    def test_precios_por_tipo_de_entrada(self):
        f = Funcion(precio=5500)
        self.assertEqual(f.precios, {"general": 5500, "estudiante": 4500, "adulto_mayor": 4000})

    def test_formato_clp(self):
        self.assertEqual(pdfs.clp(20900), "$20.900")
        self.assertEqual(pdfs.clp(0), "$0")

    def test_leer_cantidades_limita_digitos_y_valores(self):
        self.assertEqual(servicios.leer_cantidades({"producto_1": "99", "producto_2": "abc", "producto_3": "-5",
                                                    "producto_4": "0", "otro": "5", "producto_5": "7"}), {1: 20, 5: 7})

    def test_qr_svg_valido(self):
        svg = pdfs.qr_svg("CN-000001-A1")
        self.assertTrue(svg.startswith("<svg"))


# ============================ 2. FUNCIONALES / INTEGRACIÓN ============================
class PruebasFuncionales(Base):
    def test_paginas_publicas_responden_200(self):
        for url in [reverse("cartelera"), reverse("ingresar"), reverse("registro"), reverse("recuperar"),
                    reverse("asientos", args=[self.funcion.id]),
                    reverse("pelicula_detalle", args=[self.funcion.pelicula_id])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_cartelera_separa_proximos_y_busca(self):
        r = self.client.get(reverse("cartelera"))
        self.assertContains(r, "La Odisea")
        self.assertContains(r, "Dune: Parte Tres")
        self.assertEqual(len(r.context["proximos"]), 2)
        self.assertNotContains(self.client.get(reverse("cartelera"), {"q": "moana"}), "La Odisea")

    def test_pelicula_inexistente_404(self):
        self.assertEqual(self.client.get(reverse("pelicula_detalle", args=[99999])).status_code, 404)

    def test_funcion_inexistente_404(self):
        self.assertEqual(self.client.get(reverse("asientos", args=[99999])).status_code, 404)

    def test_flujo_sin_seleccion_redirige_a_cartelera(self):
        self.assertRedirects(self.client.get(reverse("confiteria")), reverse("cartelera"))
        self.assertRedirects(self.client.get(reverse("pago")), reverse("cartelera"))

    def test_pagar_sin_login_redirige_a_ingresar(self):
        r = self.client.post(reverse("pagar"), {"correo": "a@b.cl", "medio": "debito"})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("ingresar"), r["Location"])

    def test_compra_entrada_estudiante_usa_precio_rebajado(self):
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A5",), tipo="estudiante")
        self.assertEqual(Compra.objects.get().total, self.funcion.precios["estudiante"])

    def test_compra_solo_entradas_sin_confiteria(self):
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1", "A2", "A3"))
        c = Compra.objects.get()
        self.assertEqual(c.total, 3 * self.funcion.precio)
        self.assertEqual(c.detalles_confiteria.count(), 0)

    def test_compra_con_confiteria_y_stock(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Cabritas grandes")
        antes = p.stock
        self.comprar(productos={p.pk: 3})
        p.refresh_from_db()
        self.assertEqual(p.stock, antes - 3)
        self.assertEqual(Compra.objects.get().total, 2 * self.funcion.precio + 3 * p.precio_unitario)

    def test_correo_invalido_no_crea_compra(self):
        self.client.force_login(self.cliente)
        self.comprar(correo="esto-no-es-correo")
        self.assertEqual(Compra.objects.count(), 0)

    def test_asiento_vendido_aparece_ocupado_en_el_mapa(self):
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1",))
        mapa = servicios.mapa_sala(self.funcion)
        a1 = next(a for fila in mapa for a in fila["asientos"] if a["codigo"] == "A1")
        self.assertEqual(a1["estado"], "ocupado")

    def test_asientos_de_movilidad_reducida_en_ultima_fila(self):
        mapa = servicios.mapa_sala(self.funcion)
        estados = {a["codigo"]: a["estado"] for a in mapa[-1]["asientos"]}
        self.assertEqual(sum(1 for e in estados.values() if e == "movilidad"), 4)

    def test_asiento_de_otra_sala_o_codigo_invalido_rechazado(self):
        for codigo in ["Z99", "A1; DROP TABLE", "99", ""]:
            self.assertIsNotNone(servicios.validar_seleccion(self.funcion, [codigo], "general"), codigo)

    def test_tipo_de_entrada_invalido_rechazado(self):
        self.assertIsNotNone(servicios.validar_seleccion(self.funcion, ["A1"], "vip"))

    def test_funcion_pasada_no_se_puede_comprar(self):
        pasada = Funcion.objects.create(sala=Sala.objects.first(), pelicula=Pelicula.objects.first(),
                                        fecha_hora=timezone.now() - timedelta(days=3), precio=5000)
        self.assertIn("ya comenz", servicios.validar_seleccion(pasada, ["A1"], "general"))

    def test_producto_sin_stock_no_se_ofrece(self):
        p = ProductoConfiteria.objects.get(nombre="Gomitas")
        p.stock = 0
        p.save()
        self.client.force_login(self.cliente)
        self.client.post(reverse("confiteria"), {"funcion_id": self.funcion.id, "asientos": ["A1"], "tipo_entrada": "general"})
        self.assertNotContains(self.client.get(reverse("confiteria")), "Gomitas")

    def test_stock_agotado_entre_pasos_cancela_la_compra(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Gomitas")
        self.client.post(reverse("confiteria"), {"funcion_id": self.funcion.id, "asientos": ["A1"], "tipo_entrada": "general"})
        self.client.post(reverse("pago"), {"producto_%d" % p.pk: "5"})
        ProductoConfiteria.objects.filter(pk=p.pk).update(stock=2)  # otro cliente compró antes
        r = self.client.post(reverse("pagar"), {"correo": "a@b.cl", "medio": "debito"})
        self.assertEqual(Compra.objects.count(), 0)
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.stock, 2)

    def test_mis_compras_y_pagina_de_entrada(self):
        self.client.force_login(self.cliente)
        self.comprar()
        c = Compra.objects.get()
        self.assertContains(self.client.get(reverse("mis_compras")), c.numero)
        r = self.client.get(reverse("entrada", args=[c.id]))
        self.assertContains(r, "<svg")
        self.assertContains(r, c.numero + "-A1")

    def test_anular_libera_asientos_y_devuelve_stock(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Chocolate")
        antes = p.stock
        self.comprar(asientos=("B1",), productos={p.pk: 2})
        c = Compra.objects.get()
        servicios.anular_compra(c, "prueba")
        p.refresh_from_db()
        self.assertEqual(p.stock, antes)
        self.assertIsNone(servicios.validar_seleccion(self.funcion, ["B1"], "general"))
        self.assertTrue(Compra.objects.get().anulada)

    def test_no_se_puede_anular_dos_veces(self):
        self.client.force_login(self.cliente)
        self.comprar()
        c = Compra.objects.get()
        servicios.anular_compra(c, "x")
        with self.assertRaises(servicios.ErrorCompra):
            servicios.anular_compra(c, "x")

    def test_validar_qr_entrada_valida_luego_usada(self):
        f = self.funcion_hoy()
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1",), funcion=f)
        codigo = Entrada.objects.get().codigo
        staff = Client()
        staff.force_login(self.staff)
        self.assertContains(staff.post(reverse("panel_validar"), {"codigo": codigo}), "Entrada válida")
        self.assertContains(staff.post(reverse("panel_validar"), {"codigo": codigo}), "ya utilizada")
        self.assertContains(staff.post(reverse("panel_validar"), {"codigo": "CN-999999-A1"}), "no válida")

    def test_validar_retiro_de_confiteria(self):
        f = self.funcion_hoy()
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Hot dog")
        self.comprar(asientos=("A1",), funcion=f, productos={p.pk: 1})
        codigo = Compra.objects.get().codigo_confiteria
        staff = Client()
        staff.force_login(self.staff)
        self.assertContains(staff.post(reverse("panel_validar"), {"codigo": codigo}), "Retiro válido")
        self.assertContains(staff.post(reverse("panel_validar"), {"codigo": codigo}), "Retiro ya realizado")

    def test_entrada_anulada_no_valida(self):
        f = self.funcion_hoy()
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1",), funcion=f)
        servicios.anular_compra(Compra.objects.get(), "x")
        staff = Client()
        staff.force_login(self.staff)
        self.assertContains(staff.post(reverse("panel_validar"), {"codigo": Entrada.objects.get().codigo}), "anulada")

    def test_panel_staff_todas_las_secciones(self):
        self.client.force_login(self.cliente)
        self.comprar()
        staff = Client()
        staff.force_login(self.staff)
        urls = [reverse("panel_dashboard"), reverse("panel_validar"), reverse("panel_reportes"),
                reverse("panel_venta_detalle", args=[Compra.objects.get().pk])]
        urls += [reverse("panel_listado", args=[s]) for s in ("peliculas", "funciones", "salas", "productos", "ventas", "usuarios")]
        for u in urls:
            self.assertEqual(staff.get(u).status_code, 200, u)
        self.assertEqual(staff.get(reverse("panel_listado", args=["inexistente"])).status_code, 404)
        self.assertEqual(staff.get(reverse("admin:index")).status_code, 200)

    def test_panel_anular_y_reenviar_desde_la_web(self):
        self.client.force_login(self.cliente)
        self.comprar()
        c = Compra.objects.get()
        staff = Client()
        staff.force_login(self.staff)
        mail.outbox.clear()
        staff.post(reverse("panel_venta_detalle", args=[c.pk]), {"accion": "reenviar"})
        self.assertEqual(len(mail.outbox), 1)
        staff.post(reverse("panel_venta_detalle", args=[c.pk]), {"accion": "anular", "motivo": "Cliente no asiste"})
        c.refresh_from_db()
        self.assertTrue(c.anulada)

    def test_panel_busqueda_filtra(self):
        staff = Client()
        staff.force_login(self.staff)
        r = staff.get(reverse("panel_listado", args=["peliculas"]), {"q": "moana"})
        self.assertContains(r, "Moana")
        self.assertNotContains(r, "La Odisea")

    def test_reportes_pdf_csv_y_fecha_invalida(self):
        self.client.force_login(self.cliente)
        self.comprar()
        staff = Client()
        staff.force_login(self.staff)
        pdf = staff.get(reverse("panel_reporte_pdf"))
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        csv_resp = staff.get(reverse("panel_reporte_csv"))
        texto = csv_resp.content.decode("utf-8")
        self.assertTrue(texto.startswith("﻿"))
        self.assertIn("TOTAL DEL DÍA", texto)
        self.assertEqual(staff.get(reverse("panel_reportes"), {"fecha": "no-es-fecha"}).status_code, 200)

    def test_reporte_diario_totales(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Gomitas")
        self.comprar(asientos=("A1",), productos={p.pk: 2})
        self.comprar(asientos=("A2", "A3"))
        r = servicios.reporte_diario(timezone.localdate())
        self.assertEqual(r["num_ventas"], 2)
        self.assertEqual(r["num_entradas"], 3)
        self.assertEqual(r["total_entradas"], 3 * self.funcion.precio)
        self.assertEqual(r["total_confiteria"], 2 * p.precio_unitario)
        self.assertEqual(r["total"], r["total_entradas"] + r["total_confiteria"])
        self.assertTrue(r["cuadra"])

    def test_reporte_de_dia_sin_ventas_en_cero(self):
        r = servicios.reporte_diario(timezone.localdate() - timedelta(days=30))
        self.assertEqual((r["total"], r["num_ventas"], r["num_entradas"]), (0, 0, 0))
        self.assertTrue(r["cuadra"])

    def test_registro_y_login_y_logout(self):
        c = Client()
        self.assertEqual(c.post(reverse("registro"), datos_registro()).status_code, 302)
        self.assertEqual(c.post(reverse("salir")).status_code, 302)
        r = c.post(reverse("ingresar"), {"correo": "ana@test.cl", "clave": CLAVE})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Client().post(reverse("ingresar"), {"correo": "ana@test.cl", "clave": "mala"}).status_code, 200)

    def test_registro_rechaza_duplicados_y_claves_distintas(self):
        c = Client()
        c.post(reverse("registro"), datos_registro())
        c.post(reverse("salir"))
        for extra in [{}, {"correo": "otro@x.cl"}, {"rut": "6.000.000-K", "clave2": "distinta"}]:
            r = Client().post(reverse("registro"), datos_registro(**extra))
            self.assertEqual(r.status_code, 200, extra)
        self.assertEqual(User.objects.filter(username="ana@test.cl").count(), 1)

    def test_registro_limites_de_digitos(self):
        casos = {"rut": ["123456789-0", "1234-5", "12.345.678-9"], "telefono": ["9123456789", "91234", "abcdefghi"]}
        for campo, malos in casos.items():
            for malo in malos:
                r = Client().post(reverse("registro"), datos_registro(**{campo: malo}))
                self.assertEqual(r.status_code, 200, (campo, malo))
        self.assertEqual(User.objects.filter(username="ana@test.cl").count(), 0)

    def test_registro_clave_demasiado_larga(self):
        larga = "Aa1-" * 20
        r = Client().post(reverse("registro"), datos_registro(clave=larga, clave2=larga))
        self.assertEqual(r.status_code, 200)

    def test_poblar_bd_es_idempotente_y_reset(self):
        antes = (Pelicula.objects.count(), Funcion.objects.count(), ProductoConfiteria.objects.count(), Asiento.objects.count())
        call_command("poblar_bd", "--sin-usuarios", verbosity=0)
        despues = (Pelicula.objects.count(), Funcion.objects.count(), ProductoConfiteria.objects.count(), Asiento.objects.count())
        self.assertEqual(antes, despues)
        call_command("poblar_bd", "--reset", "--sin-usuarios", verbosity=0)
        self.assertEqual(Pelicula.objects.count(), antes[0])
        self.assertEqual(Sala.objects.count(), 3)

    def test_datos_poblados_son_coherentes(self):
        self.assertEqual(Sala.objects.count(), 3)
        self.assertEqual(Asiento.objects.count(), 96 + 96 + 60)
        self.assertEqual(ProductoConfiteria.objects.count(), 14)
        self.assertEqual(Pelicula.objects.count(), 9)
        self.assertGreater(Funcion.objects.count(), 40)
        for f in Funcion.objects.all():  # nunca la misma película en dos salas a la misma hora
            self.assertEqual(Funcion.objects.filter(fecha_hora=f.fecha_hora, pelicula=f.pelicula).count(), 1)


# ============================ 3. SEGURIDAD ============================
class PruebasSeguridad(Base):
    def test_panel_exige_personal(self):
        for url in [reverse("panel_dashboard"), reverse("panel_reportes"), reverse("panel_reporte_pdf"),
                    reverse("panel_reporte_csv"), reverse("panel_validar"), reverse("panel_listado", args=["ventas"])]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/cuenta/ingresar/", r["Location"])
        self.client.force_login(self.cliente)  # cliente común tampoco entra
        for url in [reverse("panel_dashboard"), reverse("panel_reporte_csv")]:
            self.assertEqual(self.client.get(url).status_code, 302, url)

    def test_admin_django_exige_staff(self):
        self.client.force_login(self.cliente)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)

    def test_no_se_ven_compras_ajenas(self):
        self.client.force_login(self.cliente)
        self.comprar()
        c = Compra.objects.get()
        otro = Client()
        otro.force_login(self.otro)
        self.assertEqual(otro.get(reverse("entrada", args=[c.id])).status_code, 404)
        self.assertEqual(otro.get(reverse("comprobante_pdf", args=[c.id])).status_code, 404)
        self.assertEqual(Client().get(reverse("entrada", args=[c.id])).status_code, 404)
        self.assertNotContains(otro.get(reverse("mis_compras")), c.numero)
        staff = Client()
        staff.force_login(self.staff)
        self.assertEqual(staff.get(reverse("entrada", args=[c.id])).status_code, 200)

    def test_csrf_se_exige_en_el_pago(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.cliente)
        self.assertEqual(c.post(reverse("pagar"), {"correo": "a@b.cl", "medio": "debito"}).status_code, 403)
        self.assertEqual(c.post(reverse("registro"), datos_registro()).status_code, 403)
        self.assertEqual(c.post(reverse("salir")).status_code, 403)

    def test_pagar_y_salir_solo_post(self):
        self.client.force_login(self.cliente)
        self.assertEqual(self.client.get(reverse("pagar")).status_code, 405)
        self.assertEqual(self.client.get(reverse("salir")).status_code, 405)

    def test_inyeccion_sql_en_busqueda_no_rompe(self):
        for payload in ["' OR 1=1 --", "'; DROP TABLE cine_nido_pelicula; --", "%' UNION SELECT 1 --"]:
            self.assertEqual(self.client.get(reverse("cartelera"), {"q": payload}).status_code, 200)
        self.assertEqual(Pelicula.objects.count(), 9)

    def test_xss_nombre_se_escapa(self):
        c = Client()
        c.post(reverse("registro"), datos_registro(nombre="<script>alert(1)</script> X"))
        html = c.get(reverse("cartelera")).content.decode()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_xss_en_busqueda_se_escapa(self):
        html = self.client.get(reverse("cartelera"), {"q": '"><img src=x onerror=alert(1)>'}).content.decode()
        self.assertNotIn("<img src=x onerror", html)

    def test_redireccion_abierta_bloqueada(self):
        r = self.client.post(reverse("ingresar"), {"correo": "cliente@test.cl", "clave": CLAVE, "next": "https://evil.example/robo"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(r["Location"].startswith("http"))
        self.assertNotIn("evil", r["Location"])

    def test_redireccion_interna_permitida(self):
        r = self.client.post(reverse("ingresar"), {"correo": "cliente@test.cl", "clave": CLAVE, "next": reverse("mis_compras")})
        self.assertEqual(r["Location"], reverse("mis_compras"))

    def test_contrasenas_se_guardan_con_hash(self):
        self.assertTrue(self.cliente.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        self.assertNotIn(CLAVE, self.cliente.password)

    def test_manipular_precio_o_total_desde_el_formulario_no_funciona(self):
        self.client.force_login(self.cliente)
        self.client.post(reverse("confiteria"), {"funcion_id": self.funcion.id, "asientos": ["A1"], "tipo_entrada": "general", "total": "1", "precio": "1"})
        self.client.post(reverse("pago"), {})
        self.client.post(reverse("pagar"), {"correo": "a@b.cl", "medio": "debito", "total": "1"})
        self.assertEqual(Compra.objects.get().total, self.funcion.precio)

    def test_medio_efectivo_no_permitido_online(self):
        self.client.force_login(self.cliente)
        self.client.post(reverse("confiteria"), {"funcion_id": self.funcion.id, "asientos": ["A1"], "tipo_entrada": "general"})
        self.client.post(reverse("pago"), {})
        self.client.post(reverse("pagar"), {"correo": "a@b.cl", "medio": "efectivo"})
        self.assertEqual(Compra.objects.count(), 0)

    def test_funcion_id_malicioso_en_confiteria(self):
        for valor in ["abc", "1 OR 1=1", "-1", "99999999999999", ""]:
            r = self.client.post(reverse("confiteria"), {"funcion_id": valor, "asientos": ["A1"]})
            self.assertEqual(r.status_code, 404, valor)

    def test_no_se_puede_usar_codigo_de_cantidad_negativa(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Gomitas")
        antes = p.stock
        self.comprar(productos={p.pk: -5})
        p.refresh_from_db()
        self.assertEqual(p.stock, antes)


# ============================ 4. BASE DE DATOS ============================
class PruebasBaseDatos(Base):
    def test_unicidad_de_asiento_activo_por_funcion(self):
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1",))
        e = Entrada.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Entrada.objects.create(compra=e.compra, funcion=e.funcion, asiento=e.asiento, precio=1, codigo="DUP-1")

    def test_asiento_anulado_puede_revenderse(self):
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1",))
        servicios.anular_compra(Compra.objects.get(), "x")
        otro = Client()
        otro.force_login(self.otro)
        self.comprar(client=otro, asientos=("A1",))
        self.assertEqual(Entrada.objects.filter(activa=True).count(), 1)
        self.assertEqual(Entrada.objects.count(), 2)

    def test_funcion_unica_por_sala_y_hora(self):
        f = self.funcion
        with self.assertRaises(IntegrityError), transaction.atomic():
            Funcion.objects.create(sala=f.sala, pelicula=f.pelicula, fecha_hora=f.fecha_hora, precio=1)

    def test_rut_unico_en_perfiles(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserProfile.objects.create(usuario=self.otro, rut="12345678-5")

    def test_codigo_de_entrada_unico_y_con_formato(self):
        self.client.force_login(self.cliente)
        self.comprar(asientos=("A1", "A2", "A3"))
        codigos = list(Entrada.objects.values_list("codigo", flat=True))
        self.assertEqual(len(codigos), len(set(codigos)))
        self.assertTrue(all(c.startswith("CN-") for c in codigos))

    def test_integridad_referencial_protege_historial(self):
        from django.db.models import ProtectedError
        self.client.force_login(self.cliente)
        self.comprar()
        with self.assertRaises(ProtectedError):
            self.funcion.delete()

    def test_zona_horaria_chile(self):
        from django.conf import settings
        self.assertEqual(settings.TIME_ZONE, "America/Santiago")
        self.assertEqual(connection.vendor, "postgresql")

    def test_total_guardado_coincide_con_detalle(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Combo Nido (2 personas)")
        self.comprar(asientos=("A1", "A2"), productos={p.pk: 2}, tipo="adulto_mayor")
        c = Compra.objects.get()
        self.assertEqual(c.total, c.total_entradas + c.total_confiteria)
        self.assertEqual(c.total, sum(i["subtotal"] for i in c.items))


# ============================ 5. CORREO Y PDF ============================
class PruebasCorreoPDF(Base):
    def test_correo_contiene_datos_de_la_entrada(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Gomitas")
        self.comprar(asientos=("C3", "C4"), productos={p.pk: 1}, correo="cliente.final@test.cl")
        m = mail.outbox[0]
        c = Compra.objects.get()
        self.assertEqual(m.to, ["cliente.final@test.cl"])
        for texto in [self.funcion.pelicula.nombre, "C3", "C4", c.numero, "TOTAL PAGADO", pdfs.clp(c.total), self.funcion.hora, "Gomitas"]:
            self.assertIn(texto, m.body, texto)
        self.assertIn(c.numero, m.subject)

    def test_correo_adjunta_pdf_valido(self):
        self.client.force_login(self.cliente)
        self.comprar()
        nombre, contenido, tipo = mail.outbox[0].attachments[0]
        self.assertTrue(nombre.endswith(".pdf"))
        self.assertEqual(tipo, "application/pdf")
        self.assertTrue(contenido.startswith(b"%PDF"))
        self.assertGreater(len(contenido), 3000)

    def test_un_solo_correo_por_compra_y_marca_enviado(self):
        self.client.force_login(self.cliente)
        self.comprar()
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(Compra.objects.get().correo_enviado)

    def test_fallo_de_correo_no_anula_la_compra(self):
        from unittest import mock
        self.client.force_login(self.cliente)
        with mock.patch("cine_nido.servicios.EmailMessage.send", side_effect=OSError("SMTP caído")):
            r = self.comprar()
        c = Compra.objects.get()
        self.assertFalse(c.correo_enviado)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(self.client.get(reverse("comprobante_pdf", args=[c.id])).content.startswith(b"%PDF"))

    def test_pdf_comprobante_descargable(self):
        self.client.force_login(self.cliente)
        p = ProductoConfiteria.objects.get(nombre="Hot dog")
        self.comprar(asientos=("A1", "A2", "A3"), productos={p.pk: 2})
        r = self.client.get(reverse("comprobante_pdf", args=[Compra.objects.get().id]))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertIn("comprobante-CN-", r["Content-Disposition"])
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn(b"%%EOF", r.content[-20:])

    def test_pdf_de_compra_anulada(self):
        self.client.force_login(self.cliente)
        self.comprar()
        servicios.anular_compra(Compra.objects.get(), "x")
        self.assertTrue(pdfs.comprobante_pdf(Compra.objects.get()).startswith(b"%PDF"))

    def test_pdf_reporte_diario_con_y_sin_datos(self):
        self.assertTrue(pdfs.reporte_diario_pdf(servicios.reporte_diario(timezone.localdate())).startswith(b"%PDF"))
        self.client.force_login(self.cliente)
        self.comprar()
        self.assertTrue(pdfs.reporte_diario_pdf(servicios.reporte_diario(timezone.localdate())).startswith(b"%PDF"))

    def test_csv_del_reporte_es_legible_por_excel(self):
        self.client.force_login(self.cliente)
        self.comprar()
        staff = Client()
        staff.force_login(self.staff)
        texto = staff.get(reverse("panel_reporte_csv")).content.decode("utf-8-sig")
        filas = list(csv.reader(io.StringIO(texto), delimiter=";"))
        total = next(f for f in filas if f and f[0].startswith("TOTAL DEL"))
        self.assertEqual(int(total[1]), 2 * self.funcion.precio)

    def test_remitente_configurado(self):
        self.client.force_login(self.cliente)
        self.comprar()
        self.assertTrue(mail.outbox[0].from_email)


# ============================ 6. RENDIMIENTO ============================
class PruebasRendimiento(Base):
    def test_paginas_principales_menos_de_1_segundo(self):
        for nombre, url in [("cartelera", reverse("cartelera")), ("detalle", reverse("pelicula_detalle", args=[self.funcion.pelicula_id])),
                            ("mapa de asientos", reverse("asientos", args=[self.funcion.id]))]:
            t = time.perf_counter()
            self.assertEqual(self.client.get(url).status_code, 200)
            dt = time.perf_counter() - t
            print("[RENDIMIENTO] %s: %.0f ms" % (nombre, dt * 1000))
            self.assertLess(dt, 1.0, nombre)

    def test_cincuenta_compras_seguidas(self):
        t = time.perf_counter()
        letras = "ABCDEFGH"
        n = 0
        for fila in letras[:5]:
            for num in range(1, 11):
                datos = {"funcion_id": self.funcion.id, "asientos": ["%s%d" % (fila, num)], "tipo": "general", "productos": {}}
                servicios.crear_compra(self.cliente, datos, "a@b.cl", "debito")
                n += 1
        dt = time.perf_counter() - t
        print("[RENDIMIENTO] %d compras: %.2f s (%.0f ms c/u)" % (n, dt, dt / n * 1000))
        self.assertEqual(Compra.objects.count(), 50)
        self.assertLess(dt / n, 0.5)

    def test_reporte_y_pdf_con_50_ventas(self):
        for num in range(1, 51):
            fila, n = divmod(num - 1, 12)
            datos = {"funcion_id": self.funcion.id, "asientos": ["%s%d" % ("ABCDE"[fila], n + 1)], "tipo": "general", "productos": {}}
            servicios.crear_compra(self.cliente, datos, "a@b.cl", "debito")
        t = time.perf_counter()
        r = servicios.reporte_diario(timezone.localdate())
        pdf = pdfs.reporte_diario_pdf(r)
        dt = time.perf_counter() - t
        print("[RENDIMIENTO] reporte + PDF con 50 ventas: %.0f ms" % (dt * 1000))
        self.assertEqual(r["num_ventas"], 50)
        self.assertTrue(r["cuadra"])
        self.assertLess(dt, 3.0)

    def test_numero_de_consultas_de_cartelera_acotado(self):
        from django.db import connection as con
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(con) as q:
            self.client.get(reverse("cartelera"))
        print("[RENDIMIENTO] consultas SQL en cartelera: %d" % len(q))
        self.assertLessEqual(len(q), 10)


# ============================ 7. CONCURRENCIA ============================
class PruebasConcurrencia(TransactionTestCase):
    def setUp(self):
        call_command("poblar_bd", "--sin-usuarios", verbosity=0)
        self.funcion = Funcion.objects.filter(fecha_hora__gt=timezone.now()).order_by("fecha_hora").first()
        self.usuarios = [User.objects.create_user("u%d@t.cl" % i, "u%d@t.cl" % i, CLAVE) for i in range(6)]

    def _correr(self, tareas):
        resultados, barrera = [], threading.Barrier(len(tareas))

        def trabajo(fn):
            try:
                barrera.wait(timeout=10)
                resultados.append(("ok", fn()))
            except Exception as e:  # noqa: BLE001
                resultados.append(("error", e))
            finally:
                connection.close()

        hilos = [threading.Thread(target=trabajo, args=(f,)) for f in tareas]
        [h.start() for h in hilos]
        [h.join(timeout=30) for h in hilos]
        return resultados

    def test_seis_clientes_compran_el_mismo_asiento_a_la_vez(self):
        datos = lambda: {"funcion_id": self.funcion.id, "asientos": ["E5"], "tipo": "general", "productos": {}}
        res = self._correr([lambda u=u: servicios.crear_compra(u, datos(), "a@b.cl", "debito") for u in self.usuarios])
        exitos = [r for r in res if r[0] == "ok"]
        print("[CONCURRENCIA] 6 compradores, 1 asiento: %d éxito, %d rechazados" % (len(exitos), len(res) - len(exitos)))
        self.assertEqual(len(exitos), 1)
        self.assertEqual(Entrada.objects.filter(activa=True).count(), 1)
        self.assertEqual(len(res), 6)

    def test_no_se_vende_mas_stock_del_disponible(self):
        p = ProductoConfiteria.objects.get(nombre="Gomitas")
        p.stock = 5
        p.save()
        datos = lambda i: {"funcion_id": self.funcion.id, "asientos": ["F%d" % (i + 1)], "tipo": "general",
                           "productos": {str(p.pk): 2}}
        res = self._correr([lambda u=u, i=i: servicios.crear_compra(u, datos(i), "a@b.cl", "debito") for i, u in enumerate(self.usuarios)])
        exitos = [r for r in res if r[0] == "ok"]
        p.refresh_from_db()
        print("[CONCURRENCIA] stock 5, pedidos de 2: %d compras OK, stock final %d" % (len(exitos), p.stock))
        self.assertEqual(len(exitos), 2)
        self.assertEqual(p.stock, 1)
        self.assertGreaterEqual(p.stock, 0)
