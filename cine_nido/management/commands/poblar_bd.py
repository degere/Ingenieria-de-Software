from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from cine_nido import datos_cartelera as datos
from cine_nido.models import (Asiento, Compra, DetalleConfiteria, Entrada, Funcion, Pelicula,
                              ProductoConfiteria, Sala, UserProfile)

User = get_user_model()


class Command(BaseCommand):
    help = "Puebla la BD con salas, asientos, películas, funciones (próximos 7 días), productos y usuarios de prueba."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Borra antes películas, funciones, salas, productos y compras (los usuarios se mantienen).")
        parser.add_argument("--sin-usuarios", action="store_true", help="No crea las cuentas de prueba.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["reset"]:
            for modelo in (DetalleConfiteria, Entrada, Compra, Funcion, Pelicula, ProductoConfiteria, Asiento, Sala):
                modelo.objects.all().delete()
            self.stdout.write("Datos anteriores eliminados.")

        salas = self._salas()
        peliculas = self._peliculas()
        n_funciones = self._funciones(salas, peliculas)
        n_productos = self._productos()
        if not opts["sin_usuarios"]:
            self._usuarios()
        self.stdout.write(self.style.SUCCESS(
            "Listo: %d salas, %d películas, %d funciones nuevas, %d productos." % (len(salas), len(peliculas), n_funciones, n_productos)))

    def _salas(self):
        resultado = []
        for s in datos.SALAS:
            sala, _ = Sala.objects.get_or_create(nombre_sala=s["nombre"])
            if not sala.asientos.exists():
                Asiento.objects.bulk_create([
                    Asiento(sala=sala, fila=chr(ord("A") + i), numero=n)
                    for i in range(s["filas"]) for n in range(1, s["por_fila"] + 1)])
            resultado.append((sala, s))
        return resultado

    def _peliculas(self):
        hoy = timezone.localdate()
        resultado = []
        for p in datos.PELICULAS:
            pelicula, _ = Pelicula.objects.update_or_create(
                nombre=p["nombre"],
                defaults={"genero": p["genero"], "sinopsis": p["sinopsis"], "duracion": p["duracion"],
                          "clasificacion": p["clasificacion"], "director": p["director"], "activa": True,
                          "fecha_estreno": p.get("fecha") or hoy + timedelta(days=p["dias"])})
            resultado.append((pelicula, p))
        return resultado

    def _funciones(self, salas, peliculas):
        hoy = timezone.localdate()
        ahora = timezone.now()
        en_cartelera = [(pel, p) for pel, p in peliculas if pel.fecha_estreno <= hoy]
        if not en_cartelera:
            return 0
        creadas = 0
        for d in range(datos.DIAS_PROGRAMADOS):
            dia = hoy + timedelta(days=d)
            for i_hora, hora in enumerate(datos.HORARIOS):
                h, m = (int(x) for x in hora.split(":"))
                fecha_hora = timezone.make_aware(datetime.combine(dia, time(h, m)))
                if fecha_hora <= ahora:
                    continue
                usadas = set()
                for i_sala, (sala, cfg) in enumerate(salas):
                    # rota las películas para que cada horario tenga títulos distintos entre salas
                    inicio = d + i_hora * 3 + i_sala
                    for k in range(len(en_cartelera)):
                        pelicula, p = en_cartelera[(inicio + k) % len(en_cartelera)]
                        if pelicula.pk in usadas:
                            continue
                        if pelicula.clasificacion == "TE" and i_hora == 2:
                            continue  # infantiles no en la función de la noche
                        if pelicula.clasificacion == "+18" and i_hora == 0:
                            continue  # +18 no en la función de la tarde
                        break
                    else:
                        continue
                    usadas.add(pelicula.pk)
                    _, nueva = Funcion.objects.get_or_create(
                        sala=sala, fecha_hora=fecha_hora,
                        defaults={"pelicula": pelicula, "precio": datos.PRECIO_BASE + cfg["recargo"],
                                  "formato": p["formato"], "idioma": p["idioma"]})
                    creadas += nueva
        return creadas

    def _productos(self):
        for nombre, categoria, descripcion, precio, stock, minimo in datos.PRODUCTOS:
            ProductoConfiteria.objects.update_or_create(
                nombre=nombre,
                defaults={"categoria": categoria, "descripcion": descripcion, "precio_unitario": precio,
                          "stock": stock, "stock_minimo": minimo, "disponible": True})
        return len(datos.PRODUCTOS)

    def _usuarios(self):
        for correo, clave, nombre, apellido, rut, telefono, admin in datos.USUARIOS_DEMO:
            usuario, creado = User.objects.get_or_create(
                username=correo, defaults={"email": correo, "first_name": nombre, "last_name": apellido,
                                           "is_staff": admin, "is_superuser": admin})
            if creado:
                usuario.set_password(clave)
                usuario.save()
                UserProfile.objects.get_or_create(usuario=usuario, defaults={"rut": rut, "telefono": telefono})
                self.stdout.write("Usuario de prueba creado: %s / %s" % (correo, clave))
