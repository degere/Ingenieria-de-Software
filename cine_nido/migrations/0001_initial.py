import cine_nido.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Sala',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre_sala', models.CharField(max_length=50, unique=True)),
            ],
        ),
        migrations.CreateModel(
            name='Pelicula',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=150)),
                ('genero', models.CharField(default='Drama', max_length=40)),
                ('portada', models.URLField(blank=True, max_length=500, null=True)),
                ('sinopsis', models.TextField(blank=True)),
                ('fecha_estreno', models.DateField()),
                ('duracion', models.PositiveIntegerField(help_text='Duración en minutos')),
                ('clasificacion', models.CharField(max_length=30)),
                ('director', models.CharField(max_length=100)),
                ('activa', models.BooleanField(default=True)),
            ],
        ),
        migrations.CreateModel(
            name='ProductoConfiteria',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=100)),
                ('categoria', models.CharField(choices=[('Combos', 'Combos'), ('Cabritas', 'Cabritas'), ('Bebidas', 'Bebidas'), ('Dulces', 'Dulces')], default='Dulces', max_length=20)),
                ('descripcion', models.CharField(blank=True, max_length=150)),
                ('foto', models.URLField(blank=True, max_length=500, null=True)),
                ('precio_unitario', models.PositiveIntegerField()),
                ('disponible', models.BooleanField(default=True)),
                ('stock', models.PositiveIntegerField(default=0, help_text='Unidades disponibles en inventario')),
                ('stock_minimo', models.PositiveIntegerField(default=10, help_text='Stock mínimo para alerta')),
            ],
        ),
        migrations.CreateModel(
            name='UserProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('rut', models.CharField(blank=True, help_text='Formato: 12345678-5 (se valida el dígito verificador)', max_length=10, null=True, unique=True, validators=[cine_nido.validators.validar_rut])),
                ('telefono', models.CharField(blank=True, help_text='9 dígitos, sin +56 (ej: 912345678)', max_length=9, validators=[cine_nido.validators.validar_telefono])),
                ('usuario', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='perfil', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='Asiento',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fila', models.CharField(max_length=5)),
                ('numero', models.PositiveIntegerField()),
                ('sala', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='asientos', to='cine_nido.sala')),
            ],
            options={
                'ordering': ['sala', 'fila', 'numero'],
            },
        ),
        migrations.AddConstraint(
            model_name='asiento',
            constraint=models.UniqueConstraint(fields=('sala', 'fila', 'numero'), name='asiento_unico_por_sala'),
        ),
        migrations.CreateModel(
            name='Funcion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fecha_hora', models.DateTimeField()),
                ('precio', models.PositiveIntegerField(help_text='Precio de la entrada general (CLP)')),
                ('formato', models.CharField(choices=[('2D', '2D'), ('3D', '3D')], default='2D', max_length=2)),
                ('idioma', models.CharField(choices=[('Doblada', 'Doblada'), ('Subtitulada', 'Subtitulada')], default='Subtitulada', max_length=12)),
                ('pelicula', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='funciones', to='cine_nido.pelicula')),
                ('sala', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='funciones', to='cine_nido.sala')),
            ],
            options={
                'ordering': ['fecha_hora'],
            },
        ),
        migrations.AddConstraint(
            model_name='funcion',
            constraint=models.UniqueConstraint(fields=('sala', 'fecha_hora'), name='funcion_unica_por_sala_y_hora'),
        ),
        migrations.CreateModel(
            name='Compra',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fecha_compra', models.DateTimeField(auto_now_add=True)),
                ('total', models.PositiveIntegerField(default=0)),
                ('correo_envio', models.EmailField(blank=True, max_length=100)),
                ('medio_pago', models.CharField(choices=[('debito', 'Tarjeta de débito'), ('credito', 'Tarjeta de crédito'), ('efectivo', 'Efectivo')], default='debito', max_length=10)),
                ('canal', models.CharField(choices=[('Online', 'Online'), ('Boletería', 'Boletería')], default='Online', max_length=12)),
                ('correo_enviado', models.BooleanField(default=False)),
                ('anulada', models.BooleanField(default=False)),
                ('motivo_anulacion', models.TextField(blank=True)),
                ('fecha_anulacion', models.DateTimeField(blank=True, null=True)),
                ('confiteria_retirada', models.BooleanField(default=False)),
                ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='compras', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-fecha_compra'],
            },
        ),
        migrations.CreateModel(
            name='DetalleConfiteria',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('cantidad', models.PositiveIntegerField(default=1)),
                ('precio_unitario', models.PositiveIntegerField()),
                ('compra', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='detalles_confiteria', to='cine_nido.compra')),
                ('producto_confiteria', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='cine_nido.productoconfiteria')),
            ],
        ),
        migrations.CreateModel(
            name='Entrada',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('precio', models.PositiveIntegerField()),
                ('tipo', models.CharField(choices=[('general', 'General'), ('estudiante', 'Estudiante'), ('adulto_mayor', 'Adulto mayor')], default='general', max_length=12)),
                ('codigo', models.CharField(max_length=40, unique=True)),
                ('activa', models.BooleanField(default=True)),
                ('usada', models.BooleanField(default=False)),
                ('fecha_uso', models.DateTimeField(blank=True, null=True)),
                ('asiento', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='cine_nido.asiento')),
                ('compra', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='entradas', to='cine_nido.compra')),
                ('funcion', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='entradas', to='cine_nido.funcion')),
            ],
        ),
        migrations.AddConstraint(
            model_name='entrada',
            constraint=models.UniqueConstraint(condition=models.Q(('activa', True)), fields=('funcion', 'asiento'), name='asiento_unico_por_funcion_activa'),
        ),
    ]
