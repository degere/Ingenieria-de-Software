"""Datos iniciales del cine: películas (títulos de carteleras reales de cadenas como Cinemark/Cinépolis),
salas, productos de confitería y horarios. Las sinopsis están escritas con palabras propias.
Lo usa el comando:  python manage.py poblar_bd
"""
from datetime import date

# Duraciones/clasificaciones/directores según carteleras públicas (colombia.com, Cinépolis, filmaffinity).
# fecha_estreno_dias: días respecto de hoy (negativo = ya estrenada). Las "próximas" llevan fecha real.
PELICULAS = [
    {"nombre": "Moana", "genero": "Aventura", "duracion": 115, "clasificacion": "TE", "director": "Thomas Kail",
     "dias": -12, "idioma": "Doblada", "formato": "3D",
     "sinopsis": "Una joven navegante parte al océano para salvar a su isla y descubre quién es en realidad, ayudada por un semidiós algo vanidoso."},
    {"nombre": "La Odisea", "genero": "Aventura", "duracion": 170, "clasificacion": "+14", "director": "Christopher Nolan",
     "dias": -20, "idioma": "Subtitulada", "formato": "2D",
     "sinopsis": "Tras la guerra de Troya, Odiseo emprende el largo y peligroso viaje de regreso a su hogar en Ítaca."},
    {"nombre": "Spider-Man: Un Nuevo Día", "genero": "Acción", "duracion": 145, "clasificacion": "+14", "director": "Destin Daniel Cretton",
     "dias": -8, "idioma": "Doblada", "formato": "3D",
     "sinopsis": "Peter Parker intenta llevar una vida normal mientras una nueva amenaza pone a prueba sus decisiones."},
    {"nombre": "El Día de la Revelación", "genero": "Ciencia ficción", "duracion": 145, "clasificacion": "+14", "director": "Steven Spielberg",
     "dias": -25, "idioma": "Subtitulada", "formato": "2D",
     "sinopsis": "Un acontecimiento inexplicable obliga a científicos y gobiernos a decidir cómo contarle la verdad al mundo."},
    {"nombre": "Evil Dead: En Llamas", "genero": "Terror", "duracion": 100, "clasificacion": "+18", "director": "Sébastien Vanicek",
     "dias": -6, "idioma": "Subtitulada", "formato": "2D",
     "sinopsis": "Un grupo de sobrevivientes se atrinchera en un edificio mientras una antigua maldición se extiende por la ciudad."},
    {"nombre": "La Noche del Demonio: Están Entre Nosotros", "genero": "Terror", "duracion": 106, "clasificacion": "+18", "director": "Jacob Chase",
     "dias": -14, "idioma": "Doblada", "formato": "2D",
     "sinopsis": "Una familia descubre que los espíritus que creían haber dejado atrás siguen buscándolos."},
    {"nombre": "Ella y su Hijo", "genero": "Drama", "duracion": 131, "clasificacion": "+14", "director": "Saeed Roustayi",
     "dias": -18, "idioma": "Subtitulada", "formato": "2D",
     "sinopsis": "Una madre lo arriesga todo para proteger a su hijo, y su decisión transforma a toda la familia."},
    # Próximos estrenos (fechas reales de estreno; duración aproximada)
    {"nombre": "Dune: Parte Tres", "genero": "Ciencia ficción", "duracion": 165, "clasificacion": "+14", "director": "Denis Villeneuve",
     "fecha": date(2026, 12, 18), "idioma": "Subtitulada", "formato": "2D",
     "sinopsis": "Paul Atreides enfrenta las consecuencias de su ascenso mientras la guerra por Arrakis llega a su punto más alto."},
    {"nombre": "Avengers: Doomsday", "genero": "Acción", "duracion": 150, "clasificacion": "+14", "director": "Anthony y Joe Russo",
     "fecha": date(2026, 12, 18), "idioma": "Doblada", "formato": "3D",
     "sinopsis": "Los héroes más poderosos deben unirse frente a una amenaza capaz de cambiar el destino del universo."},
]

# nombre, filas, asientos por fila, recargo sobre el precio base
SALAS = [
    {"nombre": "Sala 1", "filas": 8, "por_fila": 12, "recargo": 0},
    {"nombre": "Sala 2", "filas": 8, "por_fila": 12, "recargo": 0},
    {"nombre": "Sala 3 Premium", "filas": 6, "por_fila": 10, "recargo": 1500},
]

PRECIO_BASE = 5500
HORARIOS = ["15:00", "18:15", "21:30"]
DIAS_PROGRAMADOS = 7

PRODUCTOS = [
    # nombre, categoria, descripcion, precio, stock, stock_minimo
    ("Combo Nido (2 personas)", "Combos", "Cabritas grandes + 2 bebidas medianas", 9900, 60, 8),
    ("Combo Individual", "Combos", "Cabritas medianas + 1 bebida", 5900, 60, 8),
    ("Combo Familiar (4 personas)", "Combos", "2 cabritas grandes + 4 bebidas", 17900, 30, 5),
    ("Cabritas grandes", "Cabritas", "Saladas o acarameladas", 4500, 120, 15),
    ("Cabritas medianas", "Cabritas", "Saladas o acarameladas", 3500, 120, 15),
    ("Cabritas pequeñas", "Cabritas", "Saladas o acarameladas", 2500, 100, 15),
    ("Bebida 500 ml", "Bebidas", "Variedad a elección", 2500, 150, 20),
    ("Bebida 1 litro", "Bebidas", "Variedad a elección", 3500, 100, 15),
    ("Agua mineral", "Bebidas", "Con o sin gas", 1800, 100, 15),
    ("Jugo en caja", "Bebidas", "Sabores naturales", 1500, 80, 10),
    ("Chocolate", "Dulces", "Barra 40 g", 1500, 90, 12),
    ("Gomitas", "Dulces", "Bolsa 80 g", 1800, 90, 12),
    ("Nachos con queso", "Dulces", "Porción individual", 3200, 60, 8),
    ("Hot dog", "Dulces", "Pan, vienesa y salsas", 3000, 50, 8),
]

USUARIOS_DEMO = [
    # correo, clave, nombre, apellido, rut (válido), teléfono, es_admin
    ("admin@cinenido.cl", "Admin2026!", "Administrador", "Cine Nido", "11111111-1", "912345678", True),
    ("cliente@cinenido.cl", "Cliente2026!", "Ana", "Pérez", "12345678-5", "987654321", False),
]
