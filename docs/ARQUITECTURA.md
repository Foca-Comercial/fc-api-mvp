# FC API MVP — Documentación Técnica

API REST para gestión comercial de **Foca Comercial** (venta y distribución de hielo/agua),
construida con **FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL**. La arquitectura está
inspirada en **Onion Architecture / N-Capas** (experiencia previa del equipo en .NET/C#),
adaptada a las convenciones idiomáticas de Python y FastAPI.

> Los comandos para instalar, migrar, cargar seeds y levantar la API están en el
> [`README.md`](../README.md) de la raíz.

---

## 1. Stack tecnológico

| Pieza | Tecnología |
|---|---|
| Framework web | FastAPI |
| ORM | SQLAlchemy 2.0 (Declarative Mapping moderno: `Mapped` / `mapped_column`) |
| Migraciones | Alembic |
| Base de datos | PostgreSQL |
| Validación / DTOs | Pydantic v2 |
| Autenticación | JWT (PyJWT) — access + refresh tokens con rotación |
| Hasheo de contraseñas | `pwdlib[argon2]` |
| Generación de PDF | ReportLab |
| Config / variables de entorno | `pydantic-settings` (lee `.env` desde la raíz del proyecto) |
| Seeds | Archivos `.jsonc` leídos con `json5` |
| Archivado mensual | Google Sheets vía `gspread` + `google-auth` (cuenta de servicio) |
| Exportación a Siigo | Excel `.xlsx` generado con `openpyxl` |
| Tiempo real | SSE (`StreamingResponse`) + `LISTEN/NOTIFY` de PostgreSQL (`psycopg2`) |

---

## 2. Estructura del proyecto

```
app/
├── api/
│   ├── dependencies.py          # CurrentUser, get_current_user, require_roles
│   ├── exception_handlers.py    # Traduce excepciones de negocio/BD a respuestas HTTP
│   └── routers/
│       ├── auth/
│       │   ├── auth_router.py   # Login, refresh, logout, logout-all
│       │   └── secured_router.py # APIRouter extendido: rol ADMINISTRADOR por defecto
│       ├── realtime/
│       │   └── realtime_router.py # GET /events/stream (SSE; ver "Tiempo real")
│       ├── securityModule/      # Person, User, Role, UserRole
│       ├── coreModule/          # Client, Product, Order, OrderDetail, etc.
│       └── parametersModule/    # Zone, Neighborhood, Route, Vehicle
├── core/
│   ├── config.py                 # Settings (pydantic-settings), lee .env
│   ├── security.py               # JWT: create/decode access token, refresh token helpers
│   ├── timezone.py               # BOGOTA_TZ, today_bogota() y rangos de día/mes en Bogotá
│   ├── realtime/                 # Tiempo real (transversal, ver sección 10 "Tiempo real")
│   │   ├── events.py             # RealtimeEvent (data para el navegador, scope para el servidor)
│   │   ├── audience.py           # Quién recibe cada tipo de evento (seguro por defecto)
│   │   ├── publisher.py          # publish(db, evento): pg_notify en la transacción del servicio
│   │   ├── listener.py           # PgEventListener: LISTEN en un hilo, reparte al broker
│   │   ├── broker.py             # Reparte a las conexiones SSE abiertas del proceso
│   │   └── sse.py                # event_stream: formato SSE, ping, expiración del token
│   └── strategies/
│       └── deletion_strategy.py  # SoftDeleteStrategy / HardDeleteStrategy
├── db/
│   ├── database.py               # engine, SessionLocal, Base, get_db() (con rollback)
│   ├── custom_types.py           # IntEnumType (TypeDecorator para enums numéricos)
│   └── seeds/                    # Datos iniciales (ver sección 6)
│       ├── __main__.py           # python -m app.db.seeds
│       ├── registry.py           # SEEDS: orden de carga (= orden de dependencias)
│       ├── engine.py             # SeedSpec, seed_entity (valida con el schema Create)
│       ├── loader.py             # Lee los .jsonc con json5
│       └── data/<módulo>/*.jsonc
├── models/                       # Entidades SQLAlchemy, agrupadas por módulo de dominio
│   ├── securityModule/           # Person, User, Role, UserRole, UserSession
│   ├── coreModule/               # Client, Product, SpecialCustomerPrice, Order,
│   │                              # OrderDetail, ShiftClosure, UserVehicle, ClientRoute,
│   │                              # DailyOrderCounter, MonthlyArchive, ArchiveSpreadsheet
│   └── parametersModule/         # Zone, Neighborhood, Route, Vehicle
├── schemas/                      # DTOs Pydantic, mismo agrupamiento que models/
│   ├── auth/                     # Token, TokenPair, SessionCreate/Update
│   ├── common/                   # Page[T] y PageParams (listados paginados)
│   ├── securityModule/
│   ├── coreModule/
│   └── parametersModule/
├── repositories/                  # Acceso a datos (capa Data)
│   ├── base_repository.py        # CRUD genérico + helpers reutilizables
│   ├── time_filters.py           # on_bogota_day / between_bogota_dates / on_db_today
│   ├── pagination.py             # paginate / count_rows (OFFSET/LIMIT + total en SQL)
│   └── <mismos módulos que models/>
├── services/                      # Lógica de negocio (capa Business)
│   ├── base_service.py           # CRUD genérico + hooks de validación declarativa
│   ├── validation.py             # UniqueRule, ReferenceRule, UniqueTogether
│   ├── auth/                     # AuthService (login/refresh/logout)
│   ├── pdf/                      # PdfService (comprobantes de despacho) + assets/logo
│   └── <mismos módulos que models/>   # coreModule incluye además order_events.py
│       # (eventos en tiempo real del pedido),
│       # archive_export.py (tabla del mes para Sheets), sheets_writer.py (SheetsWriter /
│       # GoogleSheetsWriter), closure_consolidation.py (motor del cierre, sin BD) y
│       # closure_export.py (Excel del cierre: 3 hojas)
└── utils/
    ├── schema_types.py               # UpperText / LowerText (strip + cambio de caja)
    ├── exceptions/
    │   └── business_exceptions.py    # Jerarquía BusinessError
    ├── enums/                        # Enums centralizados (los modelos solo los importan)
    │   ├── archive_status.py         # ArchiveStatus (EXPORTED/PURGED)
    │   ├── order_change_action.py    # OrderChangeAction (acción de un evento orders.changed)
    │   ├── realtime_event_type.py    # RealtimeEventType (orders.changed, resync)
    │   ├── role_name.py              # RoleName (ADMINISTRADOR, GESTOR_COMERCIAL, VENDEDOR)
    │   ├── day_week.py               # DayWeek (1 = lunes ... 7 = domingo)
    │   ├── delete_type.py            # DeletionType (SOFT/HARD)
    │   └── order_state.py            # OrderState
    └── helpers/
        ├── password_helper.py        # hash_password / verify_password (pwdlib/argon2)
        ├── schema_helper.py          # partial_model (genera schemas Update automáticamente)
        └── string_helper.py          # comparison_key (normalización para unicidad)
docs/
└── ARQUITECTURA.md                   # Este documento
tests/                                # pytest (ver sección 11)
├── conftest.py                       # BD de pruebas, migraciones, datos base, overrides
├── helpers.py                        # API, item(), FakeSheetsWriter
└── test_*.py
requirements.txt                      # Dependencias de la API (versiones fijadas)
requirements-dev.txt                  # + pytest, httpx
pytest.ini
```

**Convención de organización:** cada capa (`models`, `schemas`, `repositories`, `services`,
`api/routers`) se agrupa en los mismos tres submódulos de dominio
(`securityModule`, `coreModule`, `parametersModule`). Lo que **no** es una entidad del
dominio del negocio (autenticación, generación de PDF, helpers transversales) vive fuera de
esa agrupación, en su propia carpeta temática (`auth/`, `pdf/`, `core/`, `utils/`).

### Variables de entorno (`.env`)

El `.env` vive en la **raíz del proyecto**, no dentro de `app/`, porque `pydantic-settings`
resuelve rutas relativas contra el directorio de ejecución (`cwd`), coincidiendo con cómo se
invoca Alembic y `uvicorn`. **No se versiona** (está en `.gitignore`); cada entorno crea el
suyo con estas variables:

| Variable | Obligatoria | Default |
|---|---|---|
| `DATABASE_URL` | Sí | — (`postgresql+psycopg2://usuario:clave@host:puerto/bd`) |
| `SECRET_KEY` | Sí | — (generar con `python -c "import secrets; print(secrets.token_hex(32))"`) |
| `DEBUG` | No | `False` (en `True`, SQLAlchemy imprime cada SQL) |
| `ALGORITHM` | No | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `60` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | No | `30` |
| `GOOGLE_CREDENTIALS_FILE` | Solo para exportar a Sheets | — (ruta al JSON de la cuenta de servicio de Google) |
| `HISTORY_RETENTION_MONTHS` | No | `2` (meses que se conservan en la BD, incluido el vigente) |
| `DEFAULT_SELLER_CODE` | No | `01` (`user_vehicle.code` que recibe en el cierre los pedidos sin conductor) |
| `COOKIE_SECURE` | No | `false` (`true` en producción con HTTPS) |
| `COOKIE_SAMESITE` | No | `lax` (`none` si front y API quedan en dominios distintos; exige `Secure`) |
| `COOKIE_DOMAIN` | No | — (dominio de la cookie del refresh token) |
| `CORS_ORIGINS` | No | `[]` (sin CORS: el front usa el proxy de desarrollo o el mismo origen). En producción, el dominio del front: el stream del tiempo real va directo a la API |
| `REALTIME_ENABLED` | No | `True` (en `False` no se arranca el oyente `LISTEN`; los tests lo apagan) |
| `REALTIME_HEARTBEAT_SECONDS` | No | `15` (ping del stream SSE sin eventos; 5–60) |

---

## 3. Arquitectura por capas

```
Router (FastAPI)  →  Service (negocio)  →  Repository (datos)  →  Modelo ORM (SQLAlchemy)
                            ↓
                     Schema Pydantic (validación de entrada/salida)
```

- **Router**: delgado — solo recibe el request, llama al service correspondiente, retorna
  el resultado. No contiene lógica de negocio.
- **Service**: orquesta la operación, aplica reglas de negocio y validaciones, decide qué
  repositorios usar. Es donde vive la complejidad real.
- **Repository**: abstrae el acceso a la base de datos vía SQLAlchemy. No contiene reglas
  de negocio — solo consultas y operaciones CRUD.
- **Modelo ORM**: mapea una tabla física. Declarative Mapping moderno de SQLAlchemy 2.0
  fusiona en una sola clase lo que en EF Core estaría separado entre la entidad POCO y su
  `IEntityTypeConfiguration<T>` — no existe un patrón nativo de configuración separada en
  SQLAlchemy, es el diseño idiomático de la librería.
- **Schema Pydantic**: el modelo ORM y el schema son **independientes**, sin herencia ni
  sincronización automática entre ellos — resuelven responsabilidades distintas (estructura
  de tabla vs. contrato de API), aunque a veces compartan validaciones similares
  (`max_length`, etc.) por coincidencia, no por acoplamiento.

### Genéricos reutilizables: `BaseRepository` / `BaseService`

Ambos son clases genéricas (`Generic[ModelType, CreateSchemaType, UpdateSchemaType]`) que
proveen las operaciones CRUD estándar (`get_all`, `get`, `create`, `update`, `remove`) más
utilidades de soporte (`get_by_field`, `exists`, `exists_normalized`, y `add`/`delete` con
`flush()` para operaciones compuestas). Cada entidad define su propio repositorio y servicio
heredando de estas bases:

```python
# repositories/securityModule/user_repository.py
class RepositoryUser(BaseRepository[User, UserCreate, UserUpdate]):
    pass


user_repository = RepositoryUser(User)


# services/securityModule/user_service.py
class UserService(BaseService[User, UserCreate, UserUpdate]):
    unique_rules = (UniqueRule("username", "Nombre de usuario", normalized=False),)

    def __init__(self):
        super().__init__(repository=user_repository, entity_name="Usuario")


user_service = UserService()
```

**`BaseRepository.update`** recibe un schema (`model_dump(exclude_unset=True)`, solo lo
enviado) o un `dict`, y recorre **esos campos** — no `db_obj.__dict__`, que tras un commit
previo en la misma sesión llega sin columnas porque el objeto está expirado. Cada campo se
valida contra las columnas del mapper: uno que no sea columna lanza `ValueError` (error de
programación: schema y modelo desalineados) en vez de ignorarse en silencio.

Cuando una entidad necesita lógica más elaborada que el CRUD genérico (como `Order`), su
servicio sigue heredando `BaseService` para conservar `get`/`get_all`/`update`, pero agrega
métodos propios en vez de forzar la operación dentro de `create()`/`update()` genéricos
(ver sección 10).

**`get_all` y registros inactivos (decisión explícita):** los repositorios de entidades con
`active` (clientes, productos, rutas, barrios, zonas, vehículos, personas, usuarios y roles)
sobrescriben `get_all` para devolver solo los activos: son los que se ofrecen en los
flujos operativos y en los selectores. Ver también los inactivos es tarea de los listados
del panel de administración (`/xxx/admin`, paginados y con filtro de estado) y de las cards
de la vista de Rutas (`/routes/cards`), que tienen sus propias consultas.

### Listados paginados en el servidor (vistas de administración)

Los listados de administración (clientes, productos, domiciliarios, etc.) crecen sin
límite, así que se paginan, filtran y ordenan **en PostgreSQL**, no en el frontend ni con
el `GET /` genérico (`skip`/`limit`, sin total y con tope de 100). Todos responden el
mismo contrato:

```json
{"page": 1, "page_size": 25, "total": 134, "pages": 6, "items": [...]}
```

Piezas (una por capa):

| Capa | Pieza | Qué hace |
|---|---|---|
| Router | `params: PageParams = Depends(get_page_params)` (`api/dependencies.py`) | Valida `page` (≥ 1), `page_size` (1–200, por defecto 25), `sort_by` (solo `a-z` y `_`) y `sort_dir` (`asc` / `desc`) |
| Repository | `order_clause(params, campos, default=..., tiebreak=PK)` y `paginate(db, stmt, params, scalars=..., count_stmt=...)` (`repositories/pagination.py`) | Arma el `ORDER BY` pedido y cuenta el total del filtro y trae solo la página (`OFFSET`/`LIMIT`) |
| Service | `Page[Row].build(items, total=..., params=...)` (`schemas/common/page_schema.py`) | Arma la respuesta y calcula `pages` |

```python
# repositorio
def get_admin_page(self, db, filters, params):
    stmt = (
        select(...)
        .where(...)
        .order_by(
            *order_clause(
                params,
                {"name": Client.name, "routes_count": "routes_count"},  # str = alias
                default=[Client.name],
                tiebreak=Client.id_client,
            )
        )
    )
    return paginate(db, stmt, params)

# servicio
rows, total = client_repository.get_admin_page(db, filters, params)
items = [ClientAdminRow.model_validate(r, from_attributes=True) for r in rows]
return Page[ClientAdminRow].build(items, total=total, params=params)

# router
@router.get("/admin", response_model=Page[ClientAdminRow])
def list_clients_admin(params: PageParams = Depends(get_page_params), ...): ...
```

- El `ORDER BY` termina siempre en una columna única (la PK): con empates, PostgreSQL
  puede repetir u omitir filas entre páginas.
- `paginate` no hace la segunda consulta si no hay registros o la página pedida está más
  allá del final (responde `items: []` con el `total` real, y el frontend vuelve a la
  última página).
- `count_stmt` permite contar sin los joins que solo aportan columnas de visualización.
- **Orden en el servidor:** `sort_by` es el nombre de un campo ordenable que cada
  repositorio declara (lista blanca: el texto recibido nunca se vuelve SQL; uno que no esté
  → 422 `INVALID_SORT_FIELD` con la lista de válidos). El valor de un campo es una columna,
  el alias (str) de una columna calculada del `SELECT` o una tupla para ordenar por varias.
  Nulos al final y la PK como desempate, en la misma dirección. Sin `sort_by`, el orden por
  defecto del listado.

  | Listado | `sort_by` |
  |---|---|
  | `/clients/admin` | `name`, `phone`, `neighborhood_name`, `zone_name`, `active`, `requires_electronic_invoice`, `special_prices_count`, `routes_count` |
  | `/products/admin` | `code`, `name`, `base_price`, `active`, `special_prices_count`, `in_use` |
  | `/drivers/admin` | `name` (nombre + apellido), `phone`, `username`, `active`, `assignments_count` |
  | `/vehicles/admin` | `name`, `active`, `assignments_count` |
  | `/routes/admin` | `name`, `departure_time`, `active`, `clients_count` |
  | `/orders/history` | `date` (por defecto), `purchase_order`, `client_name`, `zone_name`, `route_name`, `total_quantity`, `total`, `driver_name`, `state`, `payment_method`, `invoice_type` |
- El histórico (`OrderHistoryPage`) es anterior y conserva su propio formato (agrega
  `date_from`, `date_to` y `total_sales`), pero usa el mismo `order_clause`.

### Validaciones declarativas (`services/validation.py`)

En vez de escribir validaciones imperativas repetidas en cada servicio, se declaran como
reglas reutilizables a nivel de clase:

```python
class UserRoleService(BaseService[UserRole, UserRoleCreate, UserRoleUpdate]):
    references = (
        ReferenceRule("id_user", "Usuario", user_repository),
        ReferenceRule("id_role", "Rol", role_repository),
    )
    unique_together = (UniqueTogether("Usuario y rol", ("id_user", "id_role")),)
```

- **`UniqueRule`**: un campo no puede repetirse (opcionalmente comparando normalizado:
  mayúsculas/espacios ignorados). Cuenta también los registros inactivos.
- **`ReferenceRule`**: valida que una FK apunte a una entidad existente **y activa**.
  En `on_create` ignora el campo si es `None` (FK opcional no enviada); en `on_update` solo
  revalida si el valor cambió respecto al existente (así un registro cuyo padre se
  desactivó después puede seguir editándose sin tocar esa FK).
- **`UniqueTogether`**: una combinación de campos no puede repetirse (tablas de asociación).

`BaseService._validate_before_create` / `_validate_before_update` recorren automáticamente
las reglas declaradas. Instancias independientes, fuera de este mecanismo
(`ensure_unique`, `ensure_reference`, `ensure_unique_together`), están disponibles como
funciones sueltas para validaciones puntuales dentro de un servicio específico.

### Patrón Strategy para eliminación (soft / hard delete)

```python
class DeletionType(str, enum.Enum):
    SOFT = "SOFT"
    HARD = "HARD"
```

`BaseService.remove()` recibe un `strategy_type: DeletionType = DeletionType.SOFT` y delega
en una de dos estrategias (`app/core/strategies/deletion_strategy.py`):

- **`SoftDeleteStrategy`**: cambia `active = False` (requiere que la entidad tenga ese
  atributo; si no, lanza `BusinessRuleViolationError`).
- **`HardDeleteStrategy`**: `DELETE` físico del registro.

El router expone el tipo de estrategia como query param:
```python
@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_person(id: int, strategy: DeletionType = Query(DeletionType.SOFT), ...):
    ...
```

**`Order` no tiene `DELETE`:** no tiene columna `active`, y un pedido no se borra — se
cancela (transición a `CANCELLED`, pendiente; ver sección 12).

---

## 4. Modelado de entidades — convenciones

### Relaciones y referencias cruzadas

Toda FK se declara dos veces: la columna física (`ForeignKey(...)`) y la navegación Python
(`relationship(...)`), enlazadas en ambos lados con `back_populates` (equivalente a las
navigation properties bidireccionales de EF Core). **Cada `back_populates` debe tener su
pareja exacta** en la clase del otro lado — es el error más común y silencioso al modelar
relaciones; SQLAlchemy lo reporta recién cuando algo toca esa relación en ejecución, no al
arrancar la app.

Para evitar imports circulares entre entidades que se referencian mutuamente:
```python
if TYPE_CHECKING:
    from app.models.parametersModule.zone import Zone


class Neighborhood(Base):
    zone: Mapped["Zone"] = relationship(back_populates="neighborhoods")
```
En tiempo de ejecución, SQLAlchemy resuelve `Mapped["Zone"]` mediante su propio *registry*
interno — no hace falta importar la clase real, siempre que ambas hayan sido importadas en
algún punto (por eso `models/__init__.py` importa todas las entidades, registrándolas en
`Base.metadata`). El bloque `TYPE_CHECKING` es solo para que el editor/type-checker
(Pylance/mypy) tenga autocompletado, sin generar imports reales ni riesgo de ciclo.

### Entidades de asociación (tablas pivote)

Cuando una tabla intermedia tiene **PK propia y/o columnas adicionales** (ej. `UserRole`,
`SpecialCustomerPrice`), se modela como entidad completa, no con el atajo
`relationship(secondary=...)` de SQLAlchemy (que solo aplica a M2M "puros").

### Constraints e índices

Traducidos fielmente desde el DDL original con `__table_args__`:
`UniqueConstraint`, `CheckConstraint`, `Index` (Postgres no indexa automáticamente las FKs,
solo las PKs). Cada `CHECK` se revisa individualmente — los operadores no siempre coinciden
entre columnas similares (`>= 0` vs `> 0` según el caso real de negocio).

### Dinero

Todos los campos monetarios usan `Numeric(12, 2)` a nivel de columna y `Decimal` (de
`decimal.Decimal`) como tipo Python — **nunca `Float`**, para evitar errores de redondeo
binario (IEEE 754) en operaciones financieras.

### Fechas y horas

No todos los campos de fecha/hora se tratan igual — depende de **cuándo se conoce el
valor** y **qué tipo de dato representa**:

| Caso | Tipo de columna | Default | Ejemplo |
|---|---|---|---|
| Instante absoluto, generado por la BD | `DateTime(timezone=True)` | `server_default=func.now()` | `Order.creation_datetime` |
| Hora del día, decisión de negocio al crear | `Time` | Sin default, la aporta quien registra | `Order.estimated_delivery` |
| Día de negocio (fecha local de Bogotá) | `Date` | `server_default` = hoy en Bogotá | `Order.delivery_date` |
| Hora del día, evento posterior (fuera del INSERT) | `Time` | Sin default, asignado explícito en el service | `Order.dispatch_time`, `delivery_time` |

**`default` vs `server_default`:** `default=...` se resuelve en Python, al momento del
INSERT hecho por SQLAlchemy — no aplica si otro sistema inserta directo por SQL.
`server_default=...` se resuelve en PostgreSQL a nivel de columna, se garantiza siempre, y
Alembic lo refleja en el DDL generado. Para timestamps de auditoría, siempre
`server_default`.

**`Time` no necesita zona horaria** — representa una hora del día en el contexto de la
operación ("3:00 PM, hora de Bogotá"), no un instante fijo en la línea temporal universal.
Postgres tiene `TIME WITH TIME ZONE` pero su propia documentación recomienda evitarlo (es
ambiguo, no se sabe a qué fecha corresponde).

**Zona horaria explícita — `app/core/timezone.py` es la única fuente:**

| Necesidad | Cómo |
|---|---|
| Hora actual de Bogotá (Python) | `datetime.now(BOGOTA_TZ).time()` |
| Fecha de hoy en Bogotá (Python) | `today_bogota()` (p. ej. `Query(default_factory=today_bogota)`) |
| Mostrar un `TIMESTAMPTZ` leído de la BD | `valor.astimezone(BOGOTA_TZ)` antes de formatear |
| **Filtrar** por día/rango local en SQL | `on_bogota_day(col, día)` / `between_bogota_dates(col, desde, hasta)` (`repositories/time_filters.py`) |
| Filtrar por "hoy" según la BD | `on_db_today(col)` (ya sin uso en la app; el día de negocio es `Order.delivery_date`) |
| **Día de negocio de un pedido** (tablero, rutas, cierre, archivado, histórico) | `Order.delivery_date == día` (columna `Date`, sin zonas horarias) |
| **Mostrar o agrupar** por fecha u hora local en SQL | `func.timezone(BOGOTA_TZ.key, columna)` y luego `cast(..., Date)` / `func.to_char(...)` |

Nunca `datetime.now()` ni `date.today()` sin zona — dependen de la zona horaria del servidor
(en producción suele ser UTC). Del mismo modo, `func.date(columna_timestamptz)` sin
convertir usa la zona de la **sesión de PostgreSQL**: un pedido creado después de las 7 p. m.
de Bogotá caería en el día siguiente si la BD está en UTC.
**Filtrar siempre por rango, nunca aplicando funciones a la columna:** los helpers de
`time_filters.py` traducen el día de Bogotá a un rango de instantes
(`col >= inicio AND col < fin`), así PostgreSQL usa el índice
`idx_sale_order_creation_datetime`. Un `WHERE date(timezone(..., col)) = día` recorre la
tabla completa. La conversión con `func.timezone` queda solo para el `SELECT`/`GROUP BY`;
al agrupar por esa expresión se agrupa por su **alias** (`.group_by("order_day")`), porque
repetir la expresión duplica el parámetro de la zona y PostgreSQL no la reconoce como la
misma.

Requiere el paquete `tzdata` instalado (`zoneinfo` de la librería estándar no trae los datos
de zonas horarias en Windows por defecto).

### Enums — dos patrones distintos según cómo se persiste el valor

Todos los enums viven centralizados en **`app/utils/enums/`** (`archive_status.py`,
`cancel_reason.py`, `day_week.py`, `delete_type.py`, `invoice_type.py`, `order_state.py`,
`payment_method.py`); los modelos y schemas los importan desde ahí.

`PaymentMethod`, `InvoiceType` y `CancelReason` (pedido) también son de texto, pero con el
`CHECK` de valores **declarado explícito** en `__table_args__` y en la migración
(`create_constraint=False` en el `SQLEnum`): desde SQLAlchemy 1.4 el `Enum` no crea el
`CHECK` por defecto, así que no se confía en el autogenerado.

**A) Enum de texto** (ej. `OrderState`):
```python
class OrderState(str, enum.Enum):
    PENDING = "PENDING"
    DISPATCHED = "DISPATCHED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


state: Mapped[OrderState] = mapped_column(
    SQLEnum(
        OrderState,
        name="chk_order_state",
        native_enum=False,
        length=20,
        values_callable=lambda e: [x.value for x in e],
    ),
    nullable=False,
    default=OrderState.PENDING,
)
```
`native_enum=False` es la decisión clave: la columna física queda como `VARCHAR` + un
`CHECK` autogenerado, **no** un tipo `ENUM` nativo de Postgres (más rígido de modificar:
agregar un valor requiere `ALTER TYPE ... ADD VALUE` con restricciones de transacción).
*(Lección aprendida: una primera versión sin `native_enum=False` creó un ENUM nativo real;
migrar de vuelta a VARCHAR falló por incompatibilidad de operadores entre tipos — la
corrección robusta fue columna temporal + copia de datos + drop del tipo huérfano.)*

**B) Enum numérico** (`IntEnumType`): `sqlalchemy.Enum` solo sabe guardar como
texto, así que se creó un `TypeDecorator` propio en `app/db/custom_types.py`:
```python
class IntEnumType(TypeDecorator):
    impl = Integer
    cache_ok = True

    def __init__(self, enum_class, *args, **kwargs): ...
    def process_bind_param(self, value, dialect): ...  # Python -> BD: enum -> int
    def process_result_value(self, value, dialect): ...  # BD -> Python: int -> enum
```
La columna física sigue siendo `INTEGER` (con su `CheckConstraint` de rango como respaldo),
pero el atributo Python devuelve directamente una instancia del enum, no un `int` suelto.
Hoy ningún modelo lo usa (lo usaba `Route.day_week`), pero se conserva porque la migración
inicial lo referencia.

**C) Lista de valores de un enum numérico** (`Route.days_week`): una ruta sale varios días
de la semana, así que se guarda como `SMALLINT[]` de PostgreSQL (`ARRAY(SmallInteger)`)
con un `CHECK` que exige al menos un día y solo valores 1..7. En el schema el campo es
`list[DayWeek]` (`min_length=1`), se normaliza sin repetidos y en orden (`[4, 1, 1]` →
`[1, 4]`) y se serializa como enteros. Al editar se reemplaza la lista completa (SQLAlchemy
no detecta mutaciones en sitio de un `ARRAY`). Para buscar las rutas de un día:
`dia == any_(Route.days_week)` (`ARRAY.any()` está obsoleto desde SQLAlchemy 2.1).

**Alembic y tipos personalizados:** cuando una columna usa un tipo con argumentos
obligatorios (`IntEnumType(DayWeek)`), Alembic no genera automáticamente el argumento al
autogenerar — requiere un hook `render_item` en `env.py` (ver sección 7) para que la
migración autogenerada incluya correctamente el import y el argumento.

**Reutilización en schemas:** los schemas usan el mismo enum que el modelo, sin
redefinirlo — es una excepción deliberada a "modelo y schema son independientes", porque un
`Enum` es una lista cerrada de valores, no una regla de negocio que deba divergir entre
capas.

---

## 5. Schemas (Pydantic) — convenciones

### Patrón estándar por entidad

```
XxxBase (atributos compartidos) → XxxCreate → XxxUpdate → XxxResponse
```

- **`XxxCreate`**: hereda de `Base`. Agrega campos exclusivos de creación (ej. `password`
  en `UserCreate`) y **excluye** campos con `server_default` o valor inicial fijo (ej.
  `state` de `Order` nunca se pide — siempre nace `PENDING`).
- **`XxxUpdate`**: todos los campos opcionales, para soportar `PATCH` (actualización
  parcial). **Generado automáticamente**, no repetido a mano (ver `partial_model` abajo). A
  veces se declara **explícito y acotado**, heredando directo de `BaseModel` en vez de
  `Base`, cuando la regla de negocio exige restringir qué campos son editables: `OrderUpdate`
  solo tiene `id_user_vehicle` (`null` para desasignar); los items se editan por
  `sync_items` y el resto de campos de `Order` no se tocan por esta vía.
- **`XxxResponse`**: hereda de `Base`, agrega el/los identificador(es) y cualquier campo que
  solo tenga sentido en la salida. Declara `model_config = ConfigDict(from_attributes=True)`
  (sintaxis de Pydantic v2; la clase interna `class Config` está obsoleta) para
  construirse directamente desde una instancia ORM.

**Decisión explícita:** a diferencia de un enfoque con un solo DTO para crear y actualizar
(donde la lógica de negocio decide qué hacer con el `Id`), aquí se usan schemas separados,
porque Pydantic necesita campos opcionales para soportar `PATCH` real sin sacrificar
validación estricta al crear.

### `partial_model` — generación automática de `Update`

```python
from app.utils.helpers.schema_helper import partial_model


@partial_model
class PersonUpdate(PersonBase):
    pass
```

Utilidad en `app/utils/helpers/schema_helper.py` que usa `pydantic.create_model` para
generar dinámicamente una versión de cualquier schema con todos los campos opcionales
(`default=None`), **conservando** las validaciones originales (`max_length`, etc.) vía
`copy.deepcopy` de cada `FieldInfo`. Evita repetir cada campo manualmente. Los
`# type: ignore` presentes en la implementación son necesarios porque los *stubs* de tipado
de Pydantic no logran describir con precisión la generación dinámica de modelos — no ocultan
errores reales.

### Texto normalizado — `UpperText` / `LowerText`

`app/utils/schema_types.py` define tipos `Annotated` que hacen `strip` y cambio de caja
**antes** de validar longitudes, así que `"   "` se rechaza como vacío:

- `UpperText`: nombres y direcciones de clientes (`ClientBase` y también `NewClientInput`,
  el cliente que se crea desde el flujo de pedido — ambos caminos guardan igual).
- `LowerText`: `username`.
- `TrimmedText`: texto libre sin cambio de caja (observación del pedido, notas).

Como exigen al menos un carácter, un campo opcional sin valor se envía como `null` u
omitido, no como `""`.

### Validaciones de negocio replicadas en el schema

Los `CHECK` de la base de datos se replican como validaciones Pydantic en la frontera de la
API (`Field(..., ge=0)`, `Field(..., gt=0)`), dando un error 422 claro y temprano en vez de
una excepción de PostgreSQL menos amigable. No reemplazan el `CHECK` de la BD, que sigue
siendo la garantía final.

---

## 6. Seeds — datos iniciales

`python -m app.db.seeds` carga los datos de `app/db/seeds/data/<módulo>/*.jsonc`
(JSON con comentarios, leído con `json5`).

- **Orden:** la tupla `SEEDS` de `registry.py` **es** el orden de dependencias (personas y
  roles antes que usuarios, zonas antes que barrios, etc.). No se debe alterar.
- **Validación:** cada registro pasa por el schema `Create` de su entidad, así que aplican
  las mismas reglas que en la API; un campo desconocido en el `.jsonc` detiene la carga.
  Un `transform` opcional permite preparar datos (p. ej. hashear contraseñas).
- **Idempotente por tabla:** si una tabla ya tiene filas, se omite.
- **IDs esperados:** las referencias entre archivos asumen que el registro N recibe el ID N.
  Si la secuencia no arranca en 1 (tabla vaciada sin reiniciar la identidad), la carga falla
  con un mensaje que indica usar `TRUNCATE ... RESTART IDENTITY`.
- **Todo o nada:** un único `commit()` al final; cualquier error hace `rollback()`.
- **Vendedor por defecto:** los seeds asignan a "HIELO FOCA" (usuario `admin`) el rol
  `VENDEDOR` y un `user_vehicle` con código `01` (ver Vista Cierre). En una BD que ya tenía
  datos se crea desde el panel (Domiciliarios) o con `POST /users_roles` +
  `POST /users_vehicles`.

---

## 7. Alembic — configuración especial

- **`prepend_sys_path = .`** en `alembic.ini`: sin esto, `env.py` no encuentra el paquete
  `app` (Alembic no garantiza que la raíz del proyecto esté en `sys.path` por defecto).
- **Secciones de logging completas** (`[loggers]`, `[handlers]`, `[formatters]`, etc.) en
  `alembic.ini` — si faltan, `fileConfig()` falla con `KeyError`.
- **`import app.models` en `env.py`** antes de `target_metadata = Base.metadata` — sin esto,
  `Base.metadata` queda vacío y `--autogenerate` genera migraciones vacías. Ruff puede
  marcarlo como import no usado (`F401`) y un auto-organize de imports puede borrarlo; se
  protege con `# noqa: F401`.
- **Hook `render_item`** para tipos personalizados (`IntEnumType`):
  ```python
  def render_item(type_, obj, autogen_context):
      if type_ == "type" and isinstance(obj, IntEnumType):
          autogen_context.imports.add(
              f"from {obj.enum_class.__module__} import {obj.enum_class.__name__}"
          )
          return f"app.db.custom_types.IntEnumType({obj.enum_class.__name__})"
      return False


  # en run_migrations_online(): context.configure(..., render_item=render_item)
  ```
  Sin esto, Alembic genera `IntEnumType()` vacío (sin el argumento `enum_class` obligatorio),
  rompiendo la migración al aplicarla.

### Flujo estándar

```bash
alembic revision --autogenerate -m "descripcion"
# revisar el archivo generado antes de aplicar — especialmente cambios de tipo de columna
# (pueden requerir postgresql_using) o columnas con tipos personalizados
alembic upgrade head
```

---

## 8. Autenticación y autorización

### JWT access + refresh con rotación (mismo patrón que Google/grandes corporaciones)

| Token | Vida | Dónde vive | Propósito |
|---|---|---|---|
| **Access token** | Corta (60 min, configurable) | En memoria del frontend | Autoriza cada petición. Stateless — nunca se guarda en BD. |
| **Refresh token** | Larga (30 días, configurable) | Cookie `httpOnly` (ruta `/api/v1/auth`); nunca en el body | Renueva el access token sin re-login. **Con estado**, registrado en `user_session`. |

**Cookie del refresh token (`auth_router.py`):** `login` y `refresh` la ponen
(`httponly`, `secure`/`samesite`/`domain` según `COOKIE_*`, `path=/api/v1/auth`: el
navegador solo la envía a los endpoints de auth); `refresh` y `logout` la leen; `logout` y
`logout-all` la borran con los mismos `path`/`domain`. El body (`Token`) solo trae el
access token (`TokenPair` es interno del servicio). CORS solo se activa con `CORS_ORIGINS`:
orígenes explícitos, `allow_credentials=True` y `expose_headers=["Content-Disposition"]`
para que el front lea el nombre de los archivos descargados.

**Por qué el refresh token necesita tabla propia:** un JWT es stateless por diseño — el
servidor nunca lo "recuerda", solo valida su firma y `exp`. Esto es ideal para el access
token, pero imposibilita revocar un refresh token robado antes de que expire por sí solo. La
tabla `user_session` le da estado (y por tanto, control) al refresh token.

**`user_session`** (una fila = una sesión activa/histórica en un dispositivo):
`refresh_token_hash` (SHA-256, nunca el token en texto plano), `id_user`, `user_agent`,
`ip_address`, `expires_at`, `revoked`, `created_at`.

**Rotación + detección de reutilización** (`AuthService`):
1. **Login** → crea una fila nueva (`revoked=false`).
2. **Refresh** → busca la fila activa por el hash recibido **bloqueándola**
   (`SELECT ... FOR UPDATE`); si existe y no expiró, se marca `revoked=true` y se crea una
   fila nueva con un token distinto (rotación). Revocación y sesión nueva se confirman en
   **un solo `commit()`**, y el bloqueo dura hasta ese momento.
3. **Reutilización detectada**: si el token recibido corresponde a una fila **ya
   revocada**, es señal de robo (el legítimo ya rotó, alguien más tiene una copia vieja) →
   se revocan **todas** las sesiones activas de ese usuario (`revoke_all_for_user`),
   forzando re-login en todos los dispositivos.
4. **Logout** → revoca solo la sesión actual. **Logout-all** → revoca todas las del usuario.

**Dos refresh simultáneos con el mismo token:** el segundo espera el bloqueo y, al
continuar, encuentra la sesión ya revocada → se trata como reutilización (paso 3) y se
cierran todas las sesiones del usuario. Es el comportamiento seguro, pero implica una
regla para el frontend: **un solo refresh en vuelo a la vez** (si varias peticiones
reciben 401 al mismo tiempo, todas esperan la misma promesa de refresh en lugar de lanzar
una cada una).

**Hasheo del refresh token:** SHA-256 (determinístico, para poder *buscar* por hash exacto),
**no** `pwdlib`/Argon2 (que genera un hash distinto cada vez, pensado para que no se pueda
hacer *lookup* — correcto para contraseñas, inútil aquí).

### Roles embebidos en el JWT (equivalente a claims de ASP.NET Core)

Al hacer login, se consultan los roles del usuario (`UserRole` → `Role`) y se embeben en el
payload del access token:
```python
access_token = create_access_token(
    subject=user.id_user, roles=["GESTOR_COMERCIAL", ...]
)
```
Trade-off aceptado: un cambio de rol solo se refleja en el próximo login, no en la sesión
activa (mismo comportamiento que los claims de JWT en cualquier stack). La desactivación de
un usuario, en cambio, sí es inmediata: `get_current_user` recarga el `User` en cada
petición y rechaza con 401 si `active = False`.

### Doble nivel de protección — `SecuredRouter`

Equivalente a `[Authorize]` de clase + `[Authorize(Roles = "...")]` de acción en ASP.NET
Core, resuelto con un `APIRouter` extendido (`app/api/routers/auth/secured_router.py`) que
intercepta `get/post/put/patch/delete` para inyectar automáticamente una dependencia de rol:

```python
router = SecuredRouter(prefix="/roles", tags=["Roles"])

@router.get("/")                              # sin roles= → requiere ADMINISTRADOR (por defecto)
def get_all_roles(...): ...

@router.post("/", roles=["GESTOR_COMERCIAL"])  # ADMINISTRADOR o GESTOR_COMERCIAL
def create_role(...): ...
```

Roles del sistema: `ADMINISTRADOR`, `GESTOR_COMERCIAL` (opera las vistas de Pedidos,
Rutas, Histórico y Cierre) y `VENDEDOR` (el domiciliario; hoy no usa la API directamente).

`ADMINISTRADOR` siempre hace bypass total, sin importar `roles=[...]`. Sin `roles=[...]`
declarado, el endpoint exige `ADMINISTRADOR` exclusivamente (comportamiento seguro por
defecto — todo nuevo endpoint nace restringido, hay que abrirlo explícitamente). El mensaje
de error 403 incluye siempre `ADMINISTRADOR` en la lista de roles aceptados, aunque no se
haya declarado explícitamente, para que el mensaje sea honesto sobre qué roles realmente
sirven.

**Importante:** nunca mezclar la sintaxis manual (`dependencies=[Depends(require_roles(...))]`)
con `SecuredRouter` en el mismo endpoint — se acumulan ambas dependencias en vez de
reemplazarse, causando bloqueos inesperados. Siempre usar el kwarg `roles=[...]`.

### Contraseñas

`pwdlib[argon2]` (Argon2, ganador de la Password Hashing Competition, recomendado sobre
bcrypt actualmente). El hasheo ocurre en la capa `services` (`_before_create` del
`UserService`), nunca en el schema ni en el modelo.

---

## 9. Manejo de errores

### Jerarquía `BusinessError` (`utils/exceptions/business_exceptions.py`)

Excepciones de negocio desacopladas de HTTP (no conocen status codes):
`EntityNotFoundError`, `BusinessValidationError`, `ConflictError`,
`BusinessRuleViolationError`, `UnauthorizedError`, `ForbiddenError`, `ExternalServiceError`.
Cada una trae `.message`, `.code`, `.field` opcional. Firmas a tener en cuenta:
`BusinessRuleViolationError(message, rule_code=...)` (no `code=`),
`EntityNotFoundError(entity_type, id)` y `ExternalServiceError(service_name, message)`
(→ 502, p. ej. si Google Sheets falla).

### Traducción a HTTP (`api/exception_handlers.py`)

Un `exception_handler` global mapea cada tipo de `BusinessError` a su status code
correspondiente (recorriendo el MRO, así una subclase futura hereda el status de su padre si
no se registra explícitamente), devolviendo siempre el mismo formato:
```json
{"detail": "...", "code": "...", "field": null}
```
Cuando el error abarca varios elementos, el `BusinessError` lleva `details` (lista de
objetos) y la respuesta agrega esa clave; si no, no aparece. Hoy solo lo usa el despacho
múltiple (qué pedidos fallaron y por qué).

Un segundo handler captura `IntegrityError` de SQLAlchemy (violaciones de constraint a nivel
de BD que se escapan de las validaciones de negocio) y las traduce según el código SQLSTATE
de Postgres (`23505` → conflicto de duplicado, `23503` → violación de FK), sin exponer el
detalle técnico de la excepción original al cliente (se loggea, no se retorna).

**Nota conocida:** los errores de validación nativos de Pydantic/FastAPI (`422` por schema
inválido) usan el formato nativo de FastAPI, distinto al formato uniforme de
`BusinessError` — decisión consciente, pendiente de resolver en el frontend con un segundo
handler de errores allá.

---

## 10. Flujos de negocio implementados

### Registro de pedido — operación atómica multi-tabla

**El problema de fondo:** `BaseRepository.create()` hace `commit()` inmediato por cada
llamada — perfecto para una tabla, peligroso para una operación que toca
`Client`/`Order`/`OrderDetail` en conjunto (un fallo a mitad de camino dejaría registros
huérfanos).

**La solución — patrón Unit of Work explícito en el service:**
```python
def add(self, db: Session, *, obj_in_data: dict[str, Any]) -> ModelType:
    """flush() en vez de commit() — reversible hasta el commit final del service."""
    db_obj = self.model(**obj_in_data)
    db.add(db_obj)
    db.flush()
    return db_obj
```
`OrderService` usa `repository.add(...)` (no `create()`) para cada entidad involucrada, y
hace **un único `db.commit()`** al final de toda la operación. Si cualquier validación falla
en el camino (producto inexistente, barrio inválido), nada se compromete — equivalente
conceptual a `DbContext.SaveChanges()` en EF Core.

`get_db()` también se reforzó con `rollback()` en el `except`, como red de seguridad general
ante cualquier excepción no capturada que suba hasta el router sin commit explícito.

**Dos flujos de creación, no genéricos:**
- `POST /orders/new-client` (`create_for_new_client`): recibe datos del cliente inline
  (`NewClientInput`, sin `is_registered`/`active` expuestos — el service fuerza
  `is_registered=False`, ya que clientes nuevos no permanecen indefinidamente en BD) +
  items del pedido. Nombre y dirección se normalizan con `UpperText`, igual que en
  `POST /clients`.
- `POST /orders/existing-client` (`create_for_existing_client`): recibe solo `id_client`
  (no se permite editar datos del cliente desde este flujo — eso es responsabilidad de
  `PATCH /clients/{id}`, por separado). Solo acepta clientes **registrados**
  (`is_registered=True`); un temporal responde 422 `CLIENT_NOT_REGISTERED`.
- `POST /orders/routes/{id_route}`: pedidos en lote desde una ruta (ver "Pedidos por
  ruta").

**Pedidos programados — `delivery_date`:** cada pedido tiene un día de entrega
(`sale_order.delivery_date`, `Date`, hora de Bogotá). Si el cliente no lo envía es hoy;
para programar un pedido se envía `delivery_date` en `POST /orders/existing-client` y
`/new-client` (hoy o posterior, máximo `MAX_SCHEDULE_DAYS` = 60 días; si no, 422
`DELIVERY_DATE_IN_PAST` / `DELIVERY_DATE_TOO_FAR`). `creation_datetime` sigue siendo el
instante real en que se tomó el pedido (auditoría); **el "día" del negocio es
`delivery_date`**: tablero, rutas, consecutivo, cierre, archivado mensual (exportar y
purgar) e histórico lo usan. Así un pedido tomado el 31 para el 2 del mes siguiente
pertenece al mes siguiente y la purga del primero no lo borra. Los pedidos de ruta son
siempre de hoy. Un pedido programado a futuro no se puede despachar
(422 `ORDER_SCHEDULED`). La migración `a9c3e7b1d584` rellenó los pedidos existentes con el
día de Bogotá de su `creation_datetime`.

**`purchase_order` — consecutivo diario:** cada pedido recibe `"001"`, `"002"`, … según su
**día de entrega**; al día siguiente vuelve a `"001"` y los demás días conservan sus
números (así el tablero de un día nunca repite PO). El contador vive en `daily_order_counter` (una fila por día) y se
incrementa con `INSERT ... ON CONFLICT DO UPDATE ... RETURNING` dentro de la misma
transacción del pedido: dos pedidos simultáneos nunca reciben el mismo número y, si el
pedido falla, el incremento se revierte. Al reprogramar un pedido pendiente
(`PATCH` con `delivery_date`) recibe el siguiente número del día de destino. Máximo 999
por día (`DAILY_ORDER_LIMIT`).

Ambos validan referencias (barrio/cliente, productos) **antes** de crear nada, calculan
`subtotal = cant * unit_price` por cada item (nunca se confía en un subtotal enviado por el
cliente) y `order_total` como la suma. Un mismo producto no puede repetirse en dos
renglones del pedido (`_ensure_no_duplicate_products` → 422 con código
`DUPLICATE_PRODUCT`); la cantidad se agrupa en un solo renglón. `id_user_taker` se obtiene del usuario autenticado
(`current.user.id_user`), nunca del body — ya disponible porque `get_current_user` carga el
`User` completo desde el JWT.

**Método de pago, tipo de factura y observación** (cambios finales, migración
`d4f6a8c2e917`, que también agrega la cancelación y la auditoría del pedido, la marca de
factura electrónica del cliente y la huella del cierre): los tres flujos de
creación reciben `payment_method` (`CASH` | `TRANSFER` | `CREDIT`, por defecto `CASH`),
`invoice_type` (`POS` | `ELECTRONIC`) y `observations` (texto libre, máx. 500).

- `invoice_type` sin valor sale del cliente: `ELECTRONIC` si `client.requires_electronic_invoice`,
  si no `POS`. Se **copia al pedido**: cambiar la marca del cliente no altera los pedidos ya
  tomados. Un cliente temporal solo admite `POS` (422 `ELECTRONIC_INVOICE_NOT_ALLOWED`; la BD
  lo respalda con `chk_client_electronic_invoice_registered`).
- En pedidos por ruta van por cliente (efectivo por defecto); la plantilla trae
  `requires_electronic_invoice` de cada cliente.
- **Regla única "lleva CD":** `Order.has_receipt` (hybrid property) = POS + efectivo. Sirve
  en Python y en SQL (`select(Order.has_receipt)`, `.where(Order.has_receipt)`); la usan el
  comprobante, el tablero, el detalle y el cierre. `OrderResponse` la expone.
- Crédito es solo informativo: el sistema no lleva cartera ni saldos.

**`unit_price` (decisión explícita del MVP):** se acepta el precio unitario que envía el
frontend (precargado desde el catálogo y editable por el vendedor), sin compararlo contra
`effective_price` ni auditar diferencias. Validar y auditar desviaciones de precio queda
para una iteración posterior.

**No existe `POST /orders/` genérico** — un `Order` sin `OrderDetail` no tiene sentido de
negocio, así que solo existen los dos flujos especializados.

### Edición de productos de un pedido — sincronización completa (`PUT`, no `PATCH`)

`PUT /orders/{id}/items-order` recibe la **lista final deseada** de items; el backend
calcula qué agregar/editar/eliminar comparando contra lo existente:
```python
class OrderItemSync(BaseModel):
    id_order_detail: (
        int | None
    )  # None = producto nuevo; con valor = edición de ese renglón
    id_product: int
    cant: int
    unit_price: Decimal
```
Cualquier `OrderDetail` existente que **no** aparezca en la lista enviada se elimina. Mismo
patrón de atomicidad (`flush`/`commit` único) que la creación. Solo permitido mientras
`order.state == PENDING`.

**Productos desactivados después de tomar el pedido:** un renglón que el pedido ya tenía
(`id_order_detail` existente y mismo `id_product`) conserva su producto aunque esté
inactivo: se le puede cambiar cantidad o precio, o quitarlo, sin bloquear el resto de la
edición. Solo un producto **nuevo** en el pedido, o un renglón que cambia de producto,
exige producto activo (422 `REFERENCE_INACTIVE`). `GET /orders/{id}/details` trae
`product_active` por renglón para que el editor lo marque. La lista final tampoco puede repetir productos (misma validación
que la creación, aplicada antes de modificar nada). Se valida en el service y no con un
`UniqueConstraint(id_order, id_product)` en BD, porque la sincronización borra y reescribe
renglones dentro de la misma transacción.

**Auditoría de la edición:** si la lista final realmente cambia (cantidad, precio, producto
agregado o quitado), `sync_items` guarda `items_updated_at` e `id_user_items_updater`
(usuario autenticado, que el router le pasa). Reenviar la misma lista no cuenta como
edición; el `PATCH` y la cancelación tampoco tocan estos campos.

**`/orders_details` es solo lectura** (`GET /` y `GET /{id}`, ADMIN): los detalles se
crean, editan y eliminan únicamente por este endpoint de sincronización, que valida el
estado del pedido y recalcula `order_total`.

**Cuidado al eliminar de una colección ya cargada en memoria:** no basta con `db.delete(obj)`
si `obj` sigue referenciado en una relación cargada (`order.order_details`) — hay que
removerlo explícitamente de la colección también (`order.order_details.remove(detail)`)
antes/junto con el `db.delete()`, o SQLAlchemy lanza `InvalidRequestError` al intentar
sincronizar esa colección más adelante (ej. en un `refresh()` posterior).

### Catálogo de productos con precio resuelto

`GET /products/catalog?id_client={opcional}` — `LEFT JOIN` contra `SpecialCustomerPrice`
filtrado por cliente; devuelve `base_price`, `agreed_price` (si existe) y `effective_price`
(el que realmente aplica). Pensado para precargar precios editables en el formulario de
pedido sin una llamada por producto.

### Búsqueda de clientes existentes

`GET /clients/search?name=...` — búsqueda parcial case-insensitive (`ILIKE`), para precargar
datos de un cliente existente en el flujo de registro de pedido. Solo devuelve clientes
**registrados** y activos: los temporales (`is_registered=False`, creados desde
`/orders/new-client`) no aparecen.

### Consultas de pedidos para la UI

- **`GET /orders/dashboard-summary?target_date=AAAA-MM-DD`** (`GESTOR_COMERCIAL`): tabla
  principal del día, con los pedidos por gestionar: `PENDING` y `CANCELLED`.
- **`GET /orders/dispatched-summary?target_date=AAAA-MM-DD`** (`GESTOR_COMERCIAL`): vista de
  los pedidos del día que ya salieron: `DISPATCHED` y `DELIVERED`.

  Ambas comparten la misma consulta (`RepositoryOrder._summary_by_states`) y el mismo
  formato de respuesta (`OrderSummaryResponse`). `target_date` es opcional y por defecto
  toma la fecha de hoy en Bogotá (`today_bogota`); admite días futuros para ver los
  pedidos programados. El filtro es `delivery_date = target_date`; la hora mostrada
  (`creation_time`) sigue siendo la de creación, convertida a hora de Bogotá en SQL.
  Cada fila trae además `id_route` y `route_name` (ruta de la que se generó; `null` en un
  pedido individual), `payment_method`, `invoice_type` y `has_receipt`. Filtro opcional
  `id_route`: solo los pedidos generados desde esa ruta (un pedido individual del mismo
  cliente no entra), así el tablero distingue los de una ruta sin guardar nada en el
  navegador.
- **`GET /orders/{id}/details`** (`GESTOR_COMERCIAL`): detalle completo para el modal —
  items (con `id_order_detail`, para editarlos luego vía `PUT /items-order`), cliente
  (con su `id_client`, para pedir el catálogo con sus precios pactados al editar),
  barrio, zona y conductor. `id_user_vehicle`, `driver_code` y `driver_name` llegan en
  `null` si el pedido no tiene conductor asignado (el `id_user_vehicle` permite preseleccionar
  el conductor al editar). Incluye `dispatch_time` y `delivery_time` (`null` mientras no
  aplique). Es la misma consulta que alimenta el PDF.
  Además (cambios finales): `creation_datetime` en hora de Bogotá, `creation_date` y
  `creation_time` (`HH:MM`) junto a `delivery_date` (así un pedido programado no se
  confunde), `taker_name` (quién lo registró), `items_updater_name` e `items_updated_at`
  (última edición de productos; `null` si nunca), `payment_method`, `invoice_type`,
  `has_receipt`, `observations`, `id_route` y `route_name`, y si está cancelado
  `cancel_reason`, `cancel_note`, `cancelled_at` y `canceller_name`. Cada usuario del
  pedido se carga con su propio `joinedload` (SQLAlchemy los alias distinto).

### Vista de Rutas

Roles: el `GESTOR_COMERCIAL` solo **lee** lo que usa su vista de Rutas
(`GET /routes/`, `/routes/cards`, `/routes/{id}` y `/routes/{id}/clients`). Crear,
editar y desactivar rutas, el selector de clientes disponibles y asignar o quitar
clientes son solo de `ADMINISTRADOR` (panel de administración).

- **`GET /routes/cards?only_active=false`**: una card por ruta con nombre, `days_week`,
  hora de salida, estado y `clients_count` (clientes **activos** asignados), más
  `client_names` y `zones` (nombres y zonas de esos mismos clientes, A-Z, sacados en una
  sola consulta para todas las cards). Incluye las rutas inactivas salvo
  `only_active=true`.
- **`POST /routes/`** y **`PATCH /routes/{id}`**: crear y editar (`days_week` como lista,
  ver sección 4).
- **`GET /routes/{id}/clients`**: clientes asignados, con teléfono, dirección, barrio, zona
  y estado.
- **`GET /routes/{id}/available-clients`**: selector de clientes para asignar —
  registrados, activos y aún no asignados a esa ruta.
- **`POST /routes/{id}/clients`** `{"id_client": ...}`: asigna un cliente (debe existir,
  estar activo y ser **registrado**: 422 `CLIENT_NOT_REGISTERED`; 409 si ya está asignado).
  Se permite aunque la ruta esté inactiva.
- **`DELETE /routes/{id}/clients/{id_client}`**: quita la asignación (borra la fila de
  `client_route`; el cliente no se toca). 404 si no estaba asignado.

El CRUD genérico `/client_routes` se mantiene solo para `ADMINISTRADOR`; la vista usa los
endpoints anidados bajo `/routes/{id}/clients`.

### Pedidos por ruta

Flujo plantilla → formulario → POST (`GESTOR_COMERCIAL`):

1. **`GET /orders/routes-of-day?target_date=`**: rutas activas que salen ese día de la
   semana, con `clients_count` (+ `client_names` y `zones` de esos clientes registrados y
   activos) y cuántos pedidos de ese día salieron de cada una.
2. **`GET /orders/routes/{id}/template`**: precarga del formulario. Por cada cliente de la
   ruta (registrado y activo): sus datos, `existing_order_id` si ya tiene pedido de hoy
   desde esa ruta y **solo sus productos con precio especial** (productos activos de
   `special_customer_price`), cada uno con `unit_price` (el pactado) y `cant` sugerida
   en 1. Un cliente sin precios especiales aparece con `products: []` (no se le puede
   generar pedido desde la ruta). No se envía el catálogo completo.
3. **`POST /orders/routes/{id}`**: crea en **una sola transacción** los pedidos de los
   clientes que vienen con productos (todo o nada). Cada renglón es solo
   `{id_product, cant}` (`cant > 0`): **el precio no viene del frontend**, el backend usa
   el precio especial del cliente (si se envía `unit_price`, se ignora). Bloquea la ruta
   (`FOR UPDATE`) para que dos gestores no la generen dos veces. Rechaza ruta inactiva
   (`ROUTE_INACTIVE`), clientes repetidos (`DUPLICATE_CLIENT`), clientes fuera de la ruta
   (`CLIENT_NOT_IN_ROUTE`), clientes que ya tienen pedido de hoy desde la ruta (409
   `ROUTE_ORDER_EXISTS`), productos repetidos (`DUPLICATE_PRODUCT`) y productos sin precio
   especial para ese cliente o inactivos (`NO_SPECIAL_PRICE`). Los errores de renglón
   indican el cliente. Cada pedido guarda `id_route` (FK opcional en `sale_order`) y
   recibe su consecutivo diario.
4. **Agregar o quitar productos, o cambiar precios** después de generado: se edita cada
   pedido con `PUT /orders/{id}/items-order` (solo en `PENDING`), como cualquier pedido.

### Vista Histórico

**`GET /orders/history`** (`GESTOR_COMERCIAL`): listado paginado de pedidos, **del más
antiguo al más nuevo** por defecto (día de entrega y hora en que se tomó); `sort_by` /
`sort_dir` lo cambian (ver "Listados paginados en el servidor").

- Filtros: `date_from` / `date_to` (por defecto, del 1 del mes anterior a hoy: lo que
  retiene la BD; ambos extremos incluidos; 422 `INVALID_DATE_RANGE` si están invertidos),
  `state`, `id_route`, `id_user_vehicle`, `payment_method`, `invoice_type` y `search`
  (nombre del cliente o N.° de pedido exacto). Paginación `page` / `page_size` (1–200).
- Cada fila: fecha y hora (Bogotá), N.° de pedido, cliente, zona, ruta, productos y
  cantidad, total, conductor, estado, método de pago y tipo de factura. El "N°" de la tabla
  es un contador de fila del frontend (`(page - 1) × page_size + posición`).
- Respuesta con `total`, `pages` y `total_sales` del filtro completo (sin cancelados).
- Los productos se agregan en una subconsulta por pedido, así la paginación es sobre
  pedidos y no sobre renglones de detalle.

### Vista Cierre — facturación y cuadre de caja por vendedor

El cierre del día toma los pedidos **despachados y entregados** de un día (su
`delivery_date`) y, por vendedor (`user_vehicle`), arma tres cosas: la **factura global**
para Siigo, las **otras facturas** que se hacen aparte y el **cuadre de caja** del GESTOR.
Reglas:

- `PENDING` y `CANCELLED` no se facturan; solo aparecen en las cards. Los cancelados
  **después de despacharse** (`dispatch_time` con valor) salen además en un listado
  informativo que no suma.
- Los pedidos **sin conductor** se suman al vendedor por defecto (`DEFAULT_SELLER_CODE`,
  `"01"`, cuantías menores). La asignación ocurre solo en el cierre: el pedido no se
  modifica. Si hay pedidos sin conductor y ese vendedor no existe → 422
  `DEFAULT_SELLER_MISSING`.
- Siigo recibe el código del vendedor como **número** (`"01"` → `1`); un código no
  numérico responde 422 `INVALID_SELLER_CODE`.
- No se puede cerrar una fecha futura (422 `INVALID_CLOSURE_DATE`).

**Categorías.** Cada pedido cae en una de 6 categorías (tipo de factura × método de pago):

| Categoría | Factura global (hoja 1) | Otras facturas (hoja 2) | Efectivo a recibir |
|---|---|---|---|
| POS + efectivo | Sí | No | Sí |
| POS + transferencia / crédito | No | Sí | No |
| FE + efectivo | No | Sí | Sí |
| FE + transferencia / crédito | No | Sí | No |

**Motor (`closure_consolidation.py`, sin BD).** `ShiftClosureService.consolidate` carga los
pedidos facturables del día **con sus renglones en una sola consulta**
(`get_billable_order_lines`), los agrupa por vendedor y todo lo demás se calcula sobre esos
mismos objetos (`SellerClosure`, `ClosureOrder`), así el resumen, las 3 hojas y la huella
cuadran siempre:

- `consolidated_lines`: solo POS + efectivo, un renglón por producto + **precio** (el mismo
  producto a dos precios queda en dos renglones; 9000 y 9000.00 se suman como el mismo).
- `other_orders`: el resto, pedido por pedido (POS transferencia, POS crédito, FE efectivo,
  FE transferencia, FE crédito).
- `totals_by_category`, `total_sales` y `cash_to_collect` (POS efectivo + FE efectivo).
- `signature`: **huella** SHA-256 de los pedidos del vendedor (id, estado, pago, factura,
  total y renglones; independiente del formato del precio y del orden).

Endpoints (`GESTOR_COMERCIAL`), bajo `/shifts_closures`:

- **`GET /shifts_closures/summary?target_date=`**: cards (conteos por estado,
  `cancelled_after_dispatch`, vendedores, `totals` por categoría, `total_income` y
  `cash_to_collect`) y una fila por vendedor, ordenada por código: `products`,
  `total_quantity` y `consolidated_total` de la **factura global**; `orders_count`,
  `other_orders_count`, `unassigned_orders`, `totals`, `total_sales` (todas las categorías)
  y `cash_to_collect`. Por fila, `exported_at` y `export_outdated`; `exported` resume todo
  el día.
- **`POST /shifts_closures/{fecha}/export`**: descarga `cierre_AAAA-MM-DD.xlsx`
  (`closure_export.py`) con 3 hojas:
  1. **Consolidado POS**: `Fecha | Cód. vendedor | Vendedor | Cód. producto | Producto |
     Cantidad | Precio unit. | Subtotal`, "Total vendedor" por vendedor y "TOTAL VENTAS".
  2. **Otras facturas**: un renglón por producto de cada pedido, con PO, tipo de factura,
     método de pago, "Cliente factura" (CUANTÍAS MENORES en POS, el cliente en FE) y el
     cliente real; "Total pedido", "Total vendedor" y "TOTAL OTRAS FACTURAS".
  3. **Cuadre de caja**: por vendedor, pedidos, las 6 categorías, total vendido y efectivo a
     recibir, con fila de totales; debajo, "Pedidos despachados y cancelados (no suman)"
     con motivo, observación, quién canceló y hora.

  Cruces que siempre se cumplen (y prueban los tests): efectivo POS de la hoja 3 = total
  del vendedor en la hoja 1; las demás columnas = su total en la hoja 2; TOTAL VENTAS +
  TOTAL OTRAS FACTURAS = total vendido. 422 `NO_BILLABLE_ORDERS` si el día no tiene ningún
  pedido facturable. Formato provisional hasta que Siigo defina su plantilla.

**Cerrar el día = exportarlo.** No hay otra acción que escriba en `shift_closure`: la
exportación hace un *upsert* (`ON CONFLICT` sobre `uq_shift_closure_date_vehicle`) de un
cierre por vendedor y día con `total_orders`, `total_sales`, `signature`,
`exported_siigo=True` y `exported_at`, y elimina los cierres de ese día de vendedores que
ya no tienen pedidos facturables. Reexportar está permitido. El Excel se genera **antes** de
escribir en la BD. El CRUD `/shifts_closures` (`GET /` y `GET /{id}`) es de solo lectura
para `ADMINISTRADOR`.

**Desactualizado (`_is_outdated`).** Un cierre exportado queda desactualizado si su
`signature` difiere de la actual: cualquier cambio posterior de estado, pago, factura,
productos, cantidades, precios o vendedor. Los cierres exportados antes de la huella
(`signature` nula) se comparan por cantidad de pedidos y total. La misma función la usan el
resumen y `unclosed_days` (purga y Archivo mensual).

### Panel de administración (solo `ADMINISTRADOR`)

Funciones exclusivas del administrador, servidas al módulo `/administracion` del frontend.
Los listados usan la paginación en el servidor de la sección 3.

**Clientes** (`/clients/admin`): solo clientes **registrados** (`is_registered=True`).
Los temporales (creados desde `/orders/new-client`) no se gestionan aquí; los borra la purga
mensual.

- **`GET /clients/admin?search=&active=&id_zone=&electronic_invoice=&page=&page_size=`** → `Page[ClientAdminRow]`,
  por nombre (A-Z). `search` busca en el nombre (contiene) o el teléfono (empieza por), con
  los comodines `%` y `_` tratados como texto (`autoescape`). `active` sin valor trae activos
  e inactivos. Cada fila trae barrio, zona, `special_prices_count` y `routes_count`
  (subconsultas correlacionadas: solo se calculan para las filas de la página; el conteo del
  total usa una consulta sin ellas).
- **`POST /clients/admin`** (`ClientAdminCreate`): crea el cliente con `is_registered=True`
  (lo fija el servicio; no se expone). Nombre y dirección con `UpperText`, teléfono de 10
  dígitos (`^\d{10}$`) y barrio existente y activo.
- **Factura electrónica** (`requires_electronic_invoice`, informativo como los precios
  pactados): se marca al crear o editar (no admite `null`: `REQUIRED_FIELD`), viene en la
  fila del listado y en `GET /clients/search` (para precargar el tipo de factura del pedido),
  y se filtra con `electronic_invoice=true|false`.
- **`PATCH /clients/admin/{id}`** (`ClientAdminUpdate`, parcial): editar, **desactivar**
  (`{"active": false}`) o **reactivar** (`{"active": true}`). Un cliente desactivado deja de
  aparecer al tomar pedidos (búsqueda), en las rutas y en sus plantillas; su historial de
  pedidos se conserva. No hay borrado físico: los pedidos lo referencian (`ON DELETE
  RESTRICT`). Rechaza clientes temporales (422 `CLIENT_NOT_REGISTERED`) y `null` en campos
  obligatorios (422 `REQUIRED_FIELD`).
- Responden con la misma fila del listado (`ClientAdminRow`), así el frontend actualiza la
  tabla sin otra consulta de detalle.

**Precios especiales del cliente** (`/clients/admin/{id}/special-prices`): un precio
pactado por producto (`uq_special_price_client_product`). Solo clientes registrados (422
`CLIENT_NOT_REGISTERED` si es temporal).

- **`GET`** → `list[ClientSpecialPriceRow]` por código de producto: producto (código,
  nombre, si está activo), `base_price` y `agreed_price`. Incluye productos inactivos (que
  no se ofrecen en los pedidos) para que se vean y se puedan quitar.
- **`PUT /{id_product}`** `{"agreed_price": ...}` asigna o cambia el precio (idempotente):
  un *upsert* (`INSERT ... ON CONFLICT DO UPDATE`) en una sola sentencia, así dos
  administradores a la vez no generan duplicados. Un precio **nuevo** exige producto
  existente y activo; el de un producto que se desactivó después sí se puede editar.
- **`DELETE /{id_product}`**: borra el precio (404 si no existía). No hay borrado lógico:
  la tabla no tiene `active`, y los pedidos ya tomados guardan su propio `unit_price` en el
  detalle, así que no se pierde historial.
- Se usan en el catálogo del pedido (`effective_price`) y en la plantilla y creación de
  pedidos por ruta (solo productos con precio especial). Un cambio de precio aplica a los
  pedidos que se tomen después; los ya creados no cambian.
- El CRUD genérico `/specials_customers_prices` sigue siendo solo de `ADMINISTRADOR`.

**Productos** (`/products/admin`):

- **`GET /products/admin?search=&active=&page=&page_size=`** → `Page[ProductAdminRow]`, por
  código. `search` busca el inicio del código o una parte del nombre. Cada fila trae
  `special_prices_count` (clientes con precio pactado) e `in_use` (tiene pedidos; un
  `EXISTS` sobre `idx_order_detail_product`), ambos solo para las filas de la página.
- **`POST /products/admin`** (`ProductCreate`): código de 3 dígitos único, nombre y
  descripción con `UpperText`, precio base ≥ 0 con 2 decimales.
- **`PATCH /products/admin/{id}`** (`ProductUpdate`, parcial): editar, desactivar o
  reactivar. Un producto desactivado deja de ofrecerse en el catálogo del pedido y en las
  rutas; los pedidos ya tomados lo conservan. Un cambio de precio base aplica a los pedidos
  que se tomen después (cada renglón guarda su `unit_price`).
- **El código no cambia si el producto ya tiene pedidos** (422 `PRODUCT_CODE_IN_USE`): el
  cierre, la exportación a Siigo, el histórico y el archivado leen el código **actual** del
  producto, así que cambiarlo reescribiría cómo se ven los pedidos ya tomados. Reenviar el
  mismo código sí se permite. Si hace falta otro código, se crea un producto nuevo y se
  desactiva el anterior.
- No hay borrado físico: los renglones de pedido lo referencian.

**Domiciliarios y asignaciones** (`/drivers/admin`, router `driver_router.py`,
servicio `driver_service.py`, consultas en `driver_repository.py`):

Un domiciliario no es una tabla: es **Person + User + UserRole (rol `VENDEDOR`)**. Cada
**asignación** (`user_vehicle`) es la pareja domiciliario + vehículo con su propio código
de 2 dígitos, que es el **código de vendedor en Siigo**: un domiciliario tiene un código
por cada vehículo que maneja, y un vehículo lo comparten varios domiciliarios. El cierre,
el selector de domiciliarios del pedido y Siigo trabajan con la asignación, no con la
persona.

- **`GET /drivers/admin?search=&active=&page=&page_size=`** → `Page[DriverAdminRow]`, por
  nombre. `search` busca en nombre + apellido (contiene) o en el inicio de cualquiera de sus
  códigos o de su número de documento. Cada fila trae `document_number`, `codes` (de sus
  asignaciones activas), `assignments_count` y `protected` (ver abajo).
- **`POST /drivers/admin`** (`DriverCreate`: nombre, apellido, **número de documento**
  obligatorio —solo dígitos, 5 a 15, sin tipo—, teléfono de 10 dígitos y correo
  opcionales): crea persona, usuario y rol `VENDEDOR` en una sola transacción. **El usuario
  es `us` + documento** (`us1075234567`) **y la contraseña inicial es el documento** (con
  hash): el personal de esta área cambia seguido y el ADMINISTRADOR le entrega sus
  credenciales. 409 si el documento ya es de otra persona (`field: document_number`) o el
  usuario ya existe (`field: username`); 422 `SELLER_ROLE_MISSING` si no existe el rol.
- **`PATCH /drivers/admin/{id_user}`**: datos de la persona (el documento puede quedar
  vacío), `username` (único; se normaliza a minúsculas; 3 a 50 de `a-z 0-9 . _ -`) y
  `active` (desactiva o reactiva usuario y persona). Sus asignaciones dejan de ofrecerse;
  sus pedidos y cierres se conservan. Cambiar el documento **no** cambia el usuario ni la
  contraseña (eso es explícito). **Protegido** (422): un usuario con otro rol, p. ej.
  ADMINISTRADOR (`DRIVER_PROTECTED`: desactivarlo o cambiar su usuario le quitaría o
  cambiaría el acceso), o dueño del vendedor por defecto (`DEFAULT_SELLER_PROTECTED`, solo
  para desactivar).
- **`PUT /drivers/admin/{id_user}/password`** (`DriverPasswordReset`) → 204: restablece la
  contraseña a la enviada (5 a 72 caracteres) o, sin ella, al número de documento (422
  `DOCUMENT_REQUIRED` si no lo tiene). **Cierra todas sus sesiones** (revoca sus refresh
  tokens) en el mismo commit. Las contraseñas se guardan con Argon2: **no se pueden
  consultar**, solo restablecer; el formulario muestra en ese momento la que quedó. 422
  `DRIVER_PROTECTED` para un usuario con otro rol. Los domiciliarios creados antes (usuario
  `nombre.apellido`, contraseña de la data inicial) siguen funcionando: el administrador
  les registra el documento, cambia su usuario si quiere y restablece su contraseña.
- **Asignaciones** — `GET/POST /drivers/admin/{id_user}/assignments` y
  `PATCH/DELETE .../assignments/{id_user_vehicle}`:
  - Código de 2 dígitos único (409 `SELLER_CODE_TAKEN`), vehículo existente y activo, y una
    sola asignación por pareja domiciliario-vehículo (409 `DUPLICATE_ASSIGNMENT`: si está
    inactiva, se reactiva).
  - **Con pedidos o cierres (`in_use`) solo cambia `active`** (422 `ASSIGNMENT_IN_USE`): el
    cierre y Siigo usan el código actual, así que cambiar el código o el vehículo
    reescribiría lo ya facturado. Se desactiva y se crea otra.
  - `DELETE` solo de una asignación que nunca se usó (p. ej. creada por error).
  - La del **vendedor por defecto** (`DEFAULT_SELLER_CODE`) no se desactiva, cambia ni borra
    (`DEFAULT_SELLER_PROTECTED`): el cierre le suma los pedidos sin conductor.
  - **`GET /drivers/admin/next-code`**: primer código libre de 01 a 99 (sugerencia). Con 2
    dígitos hay como máximo 99 asignaciones, contando las inactivas.
- **`user_vehicle.active`** (migración `b7e2f4a9c1d3`; las existentes quedan activas): una
  asignación inactiva no aparece en `/users_vehicles/dropdown` y `ReferenceRule` /
  `ensure_reference` la rechazan al asignar o reasignar pedidos (422 `REFERENCE_INACTIVE`).
  Un pedido que ya la tenía la conserva: se despacha y se factura igual.

**Vehículos** (`/vehicles/admin`):

- **`GET /vehicles/admin?search=&active=&page=&page_size=`** → `Page[VehicleAdminRow]`, por
  nombre, con `assignments_count` (asignaciones activas con ese vehículo).
- **`POST /vehicles/admin`** y **`PATCH /vehicles/admin/{id}`**: nombre único (ignora
  mayúsculas y espacios) y estado. El nombre se puede cambiar siempre: el cierre y Siigo
  usan el código de la asignación, no el vehículo.
- **Desactivar un vehículo** oculta todas sus asignaciones del selector de domiciliarios del
  pedido (`/users_vehicles/dropdown` filtra `Vehicle.active`); los pedidos que ya las
  tienen las conservan. Reactivarlo las vuelve a ofrecer. No hay borrado físico: las
  asignaciones lo referencian.

**Rutas** (`/routes/admin` y los endpoints de la Vista de Rutas, que ya son solo de
`ADMINISTRADOR` para escribir):

- **`GET /routes/admin?search=&active=&day=&page=&page_size=`** → `Page[RouteAdminRow]`, por
  nombre: días, hora de salida, estado y `clients_count` (clientes activos asignados).
  `day` (1 = lunes … 7 = domingo) filtra las rutas que salen ese día
  (`día == any_(days_week)`).
- Crear y editar usan `POST /routes/` y `PATCH /routes/{id}` (nombre único, al menos un
  día, hora de salida). El `PATCH` rechaza `null` en columnas obligatorias (422
  `REQUIRED_FIELD`). Un cambio de días u hora aplica de inmediato a «Rutas del día»; los
  pedidos ya generados no cambian.
- Desactivar (`PATCH {"active": false}`) saca la ruta de `/orders/routes-of-day`: ya no se
  generan pedidos desde ella. Sus pedidos conservan `id_route`. No hay borrado físico.
- `GET /routes/{id}/clients` y `/available-clients` traen `special_prices_count`
  (productos **activos** con precio especial del cliente): sin ellos el cliente aparece en
  la plantilla de la ruta pero no se le puede generar pedido.

**Domiciliario de un pedido (blindaje):** al crear un pedido (individual o por ruta) o al
reasignarlo (`PATCH /orders/{id}` con un `id_user_vehicle` distinto), la asignación, su
vehículo y su domiciliario (usuario y persona) deben estar activos (422
`REFERENCE_INACTIVE`, `field: "id_user_vehicle"`; `OrderService._ensure_vehicle` con
`user_vehicle_repository.get_assignment_status`). Un pedido que ya lo tenía lo conserva:
reenviar el mismo `id_user_vehicle` no se valida de nuevo, y se despacha y factura igual.

### Archivado mensual — Google Sheets y purga

Para que la BD no crezca sin límite, se conservan `HISTORY_RETENTION_MONTHS` meses (2: el
vigente y el anterior). Los meses más viejos se exportan a Google Sheets y se borran.
Todo es manual y solo de `ADMINISTRADOR` (`/archive`):

- **Configuración:** un spreadsheet por año (`archive_spreadsheet`),
  `PUT /archive/spreadsheets/{año}` con el ID o la URL; `GET /archive/spreadsheets`. La API
  escribe con una **cuenta de servicio** (`GOOGLE_CREDENTIALS_FILE`); el spreadsheet debe
  estar compartido como editor con su `client_email`.
- **`POST /archive/{AAAA-MM}/export`**: escribe (o reescribe) la pestaña del mes con **una
  fila por producto vendido** de todos los pedidos del mes, en cualquier estado
  (`archive_export.py`; al final, método de pago, tipo de factura, observación y motivo de
  cancelación), verifica leyendo de vuelta cuántas filas quedaron y registra la
  bitácora `monthly_archive` como `EXPORTED`. Los pedidos no se borran.
- **`POST /archive/{AAAA-MM}/purge`**: solo meses fuera de la retención
  (`MONTH_WITHIN_RETENTION`). Reexporta el estado final, verifica y, en **la misma
  transacción**, borra exactamente los pedidos exportados (sus detalles caen por
  `ON DELETE CASCADE`), los clientes temporales que quedaron sin pedidos, los contadores
  diarios viejos y las sesiones vencidas; la bitácora pasa a `PURGED`. Si Google o la
  verificación fallan, no se borra nada (502). Un mes con días facturables **sin cierre
  exportado o con cambios posteriores a la exportación** se rechaza con 422
  `MONTH_NOT_CLOSED` (lista los días), porque sin los pedidos ya no se podría generar su
  cierre. Los días los calcula `ShiftClosureService.unclosed_days`: por cada día con pedidos
  facturables consolida con el mismo motor del cierre y compara la huella, así la purga y
  la vista Cierre nunca discrepan; un día que no se puede consolidar (p. ej. falta el
  vendedor por defecto) cuenta como sin cerrar. Los `shift_closure` no se borran: quedan como registro de lo enviado a Siigo.
- **`GET /archive/`**: bitácora de meses exportados y purgados.
- **`GET /archive/months`** (vista Archivo mensual del panel): `current_month`,
  `first_retained_month`, `retention_months` y una fila por mes hasta el vigente (del más
  reciente al más antiguo): los que tienen pedidos en la BD (por `delivery_date`, agrupados
  en SQL) y los ya archivados (los purgados quedan con `orders_count = 0`). Cada fila trae
  pedidos y ventas en la BD (sin cancelados), estado y fechas del archivado, la URL del
  spreadsheet del año (null si no está registrado), `retained`, `unclosed_days` (solo fuera
  de la retención: días facturables sin cierre exportado o con cambios posteriores) y los
  permisos ya resueltos: `can_export` (tiene pedidos, no está purgado y hay spreadsheet) y
  `can_purge` (además, fuera de la retención y sin días sin cierre). Las mismas reglas las
  vuelven a validar `export` y `purge`.

Exportación y purga se serializan con un `pg_advisory_xact_lock`: una a la vez. El servicio
depende del protocolo `SheetsWriter`, inyectado con `Depends(get_sheets_writer)`; en los
tests se reemplaza por `FakeSheetsWriter` y nunca se llama a Google.

### Tiempo real — SSE + LISTEN/NOTIFY

Los cambios de un usuario se reflejan al instante en los demás. Hoy lo usa el
**tablero de despachos** (reemplaza el polling de 60 s); está hecho como pieza común
(`app/core/realtime/`) para que otras vistas (p. ej. la futura de domiciliarios) solo
declaren sus eventos y su regla de audiencia.

```
OrderService ──publish(db, evento)──> pg_notify (en SU transacción) ──commit──> PostgreSQL
                                                                                    │ NOTIFY
navegador <──SSE── event_stream <── cola por conexión <── broker <── PgEventListener (LISTEN, hilo)
```

**Por qué SSE:** el tablero solo necesita servidor → navegador (las acciones ya viajan
por REST); SSE es HTTP normal, con reconexión y sin protocolo propio. WebSocket agrega
complejidad que no se usa y Render no lo soporta por el rewrite del static site; los
webhooks son servidor → servidor.

**Publicar (`publisher.publish`).** `pg_notify` se ejecuta **en la misma transacción**
del cambio, después de las validaciones y antes del `commit`: PostgreSQL solo entrega el
aviso si la transacción se confirma, así que un rollback no avisa nada y nunca llega un
evento de algo que no quedó guardado. Funciona igual con varios workers o instancias
(todos los oyentes reciben el NOTIFY). Payload máx. ~7500 bytes: si no cabe, se envía sin
`ids` (el navegador recarga igual). Se llama como `publisher.publish(...)` para que los
tests lo reemplacen.

**Evento (`RealtimeEvent`).** `type` (`RealtimeEventType`), `data` (lo único que llega al
navegador) y `scope` (solo para decidir la audiencia; nunca se envía). Los eventos
**no llevan datos del negocio** (clientes, montos): el navegador vuelve a pedir su vista a
los endpoints de siempre, con sus filtros y permisos. Así no se duplica lógica.

**`orders.changed`** (`services/coreModule/order_events.py`):
`{"action": "...", "ids": [...], "dates": ["AAAA-MM-DD"]}`. Lo publican la creación
(individual y por ruta: un evento con todos los pedidos), `dispatch` y `dispatch-batch`,
`deliver`, `cancel`, el `PATCH` (con el día de origen y el de destino si se reprograma) y
`PUT /items-order` (solo si la lista cambió). Una operación que falla no publica. Su
`scope` lleva `driver_user_ids`: el `id_user` de los domiciliarios de esos pedidos (una
consulta por evento), incluido el anterior si el `PATCH` lo reasignó o lo quitó.

**Audiencia (`audience.py`), seguro por defecto como `SecuredRouter`:** el navegador no
elige qué escuchar. ADMINISTRADOR recibe todo, `resync` le llega a todos y un tipo sin
regla en `AUDIENCE_RULES` solo le llega al ADMINISTRADOR. `orders.changed` →
`GESTOR_COMERCIAL` (todos) o `VENDEDOR` **solo si su `id_user` está en
`scope.driver_user_ids`** (`own_driver_events`): cada domiciliario recibe únicamente los
eventos de sus pedidos. Una regla recibe el suscriptor y el evento, así puede filtrar por
el `scope`; se combinan con `any_of`. El filtro se aplica en el broker, antes de encolar.

**Oyente (`listener.py`).** Uno por proceso, en un hilo, con una conexión `psycopg2`
dedicada (fuera del pool, con keepalives). Se arranca y detiene en el `lifespan` de
`main.py` si `REALTIME_ENABLED`. Si la conexión se cae reintenta (1, 2, 5, 10, 30 s) y al
volver manda `resync` a todos (los avisos de mientras estuvo caída se perdieron).

**Broker (`broker.py`).** Una cola acotada (100) por conexión, entregada desde el hilo
del oyente con `loop.call_soon_threadsafe`. Si una conexión no lee y su cola se llena, se
vacía y recibe `resync`: la memoria no crece por una red lenta.

**Stream (`GET /events/stream`, `sse.py`).** Al conectar: `retry: 3000` y
`event: ready` (el navegador recarga: pudo perderse algo mientras estaba desconectado).
Luego un evento por cambio, `: ping` cada `REALTIME_HEARTBEAT_SECONDS` sin eventos (evita
cortes por inactividad y detecta desconexiones) y, cuando vence el access token,
`event: reconnect` y cierra: el navegador renueva el token y se reconecta. Cada 5 min se
revisa que el usuario siga activo (sesión corta, en un hilo); si no, se cierra y la
reconexión responde 401.

- **Autenticación sin `SecuredRouter` (excepción consciente):** sus dependencias pasan por
  `get_db`, y una dependencia con `yield` vive lo que dure la respuesta: un stream de hasta
  60 min dejaría una conexión del pool ocupada por pestaña. `authenticate_stream` aplica
  las mismas reglas (JWT válido, usuario existente y activo, roles del token) con una
  sesión corta (`get_session_factory`, que los tests reemplazan) cerrada antes de
  transmitir.
- **Bearer en el header, no en la URL:** el front lee el stream con `fetch` (EventSource
  no permite headers; un token en la URL queda en los logs).
- **En producción el front se conecta directo a la API**, no por el rewrite del static
  site de Render (que agrupa la respuesta en bloques): requiere `CORS_ORIGINS`. Render
  corta respuestas HTTP a los 100 min; el token (60 min) cierra antes.
- **Apagado:** uvicorn espera a que terminen las conexiones abiertas antes de apagarse (o
  recargar con `--reload`), y un stream no termina solo: el comando de arranque lleva
  `--timeout-graceful-shutdown` (ver README). Los navegadores se reconectan.

### Vista del domiciliario — `/drivers/me/orders`

El domiciliario (rol `VENDEDOR`) inicia sesión con sus credenciales (ver "Domiciliarios y
asignaciones") y solo tiene esta vista. Router `driver_orders_router.py`, servicio
`driver_orders_service.py`, consulta `order_repository.get_driver_day_orders`, schemas
`driver_order_schema.py`.

- **`GET /drivers/me/orders`** → `list[DriverOrderRow]`: sus pedidos **de hoy** (Bogotá)
  asignados a cualquiera de sus asignaciones (vehículos), en `DISPATCHED` (por entregar) o
  `DELIVERED`. Los pendientes siguen en la empresa y los cancelados no salen. Cada fila trae
  lo necesario para entregar: cliente (nombre, dirección, teléfono, barrio, zona),
  productos en texto (`"2 × BOLSA HIELO 2KG, …"`), cantidad total, total, método de pago,
  tipo de factura, observación y horas (estimada, despacho, entrega). Sin auditoría ni
  datos de otros domiciliarios. Buscar por cliente y filtrar por zona se hace en el
  navegador (lista corta).
- **`GET /drivers/me/orders/{id_order}`** → `DriverOrderDetail` (lo mismo + `items`).
- **`POST /drivers/me/orders/{id_order}/deliver`** → `DriverOrderDetail`: reutiliza
  `OrderService.deliver_order(..., id_user_driver=)` (misma transición `DISPATCHED →
  DELIVERED`, hora de Bogotá y evento en tiempo real). La propiedad se valida **con la fila
  ya bloqueada** (`get_for_update`), así una reasignación simultánea no se cuela.
- **Un pedido ajeno, de otro día o inexistente responde 404** (no se revela). Otros roles:
  403 (`roles=["VENDEDOR"]`; el ADMINISTRADOR pasa por el bypass pero solo vería los
  asignados a él).
- **Tiempo real:** el mismo stream `GET /events/stream`; la regla `own_driver_events` le
  manda solo los eventos de sus pedidos (asignados, reasignados, despachados, editados).

### Ciclo de vida del pedido — máquina de estados

```
PENDING ──(/dispatch)──> DISPATCHED ──(/deliver)──> DELIVERED
   │                          │
   └──────── (reasignar conductor: PATCH, mientras no sea estado final) ────────┘

PENDING / DISPATCHED ──(/cancel, con motivo)──> CANCELLED (terminal; DELIVERED no se cancela)
```

- **`PATCH /orders/{id}`** (`GESTOR_COMERCIAL`): PATCH parcial, solo se modifica lo enviado.
  Campos editables: `id_user_vehicle` (asignar, reasignar o desasignar conductor; `null`
  desasigna), `estimated_delivery` (hora estimada; `null` la quita) y `delivery_date` (día
  de entrega; no admite `null`, hoy o posterior, máx. 60 días; recibe un consecutivo nuevo
  del día de destino), y `payment_method`, `invoice_type` y `observations` (editables en
  `PENDING` y `DISPATCHED`, p. ej. el cliente decide pagar por transferencia al recibir; pago
  y factura no admiten `null`: `REQUIRED_FIELD`; un cliente temporal no pasa a factura
  electrónica). Bloqueado por completo
  si el pedido está en `DELIVERED` o `CANCELLED` (estados finales). La hora estimada y el
  día de entrega solo se pueden cambiar en `PENDING` (422 con `field: "estimated_delivery"`
  o `"delivery_date"` si ya fue despachado);
  el conductor sí se puede cambiar estando `DISPATCHED`.
- **`POST /orders/{id}/dispatch`** (`GESTOR_COMERCIAL`): valida `state == PENDING`, cambia a
  `DISPATCHED`, registra `dispatch_time` (hora de Bogotá). Rechaza (422 `ORDER_SCHEDULED`)
  un pedido programado para un día futuro. No valida que haya conductor
  asignado — decisión de negocio explícita del cliente (empresa).
- **`POST /orders/dispatch-batch`** (`GESTOR_COMERCIAL`): despacho múltiple con
  `{"ids": [...]}` (1 a 100, sin repetidos). Bloquea todos los pedidos con `FOR UPDATE` en
  orden de `id_order` (dos despachos simultáneos no se interbloquean), valida cada uno con la
  misma regla del despacho individual (`OrderService._ensure_dispatchable`: `PENDING` y no
  programado a futuro) y aplica **todo o nada**: si alguno falla responde 422
  `ORDER_BATCH_NOT_DISPATCHABLE` con `details` = `[{id_order, purchase_order, reason}]` y no
  despacha ninguno. Todos reciben el mismo `dispatch_time`; responde
  `{"dispatched": n, "orders": [...]}`. Que sean de una sola ruta y un solo domiciliario lo
  resuelve el frontend al filtrar. Los pedidos sin CD se despachan igual y no hay impresión
  múltiple (los CD se sacan uno por uno).
- **`POST /orders/{id}/cancel`** (`GESTOR_COMERCIAL`): `{"cancel_reason": "CLIENT_ABSENT",
  "cancel_note": "..."}` (motivo de `CancelReason`, nota opcional, máx. 300). Solo `PENDING`
  o `DISPATCHED`; si no, 422 `ORDER_NOT_CANCELLABLE`. Guarda `cancel_reason`, `cancel_note`,
  `cancelled_at` e `id_user_canceller` (usuario autenticado). No borra nada: conserva PO,
  productos, `id_route` y `dispatch_time` (con valor = se canceló después de despachar, lo
  que usa el listado de cancelados del cierre). Un pedido de ruta cancelado se puede volver a
  generar desde la ruta; si el día ya tenía cierre exportado, la huella lo marca
  desactualizado.
- **`GET /orders/{id}/receipt`** (`GESTOR_COMERCIAL`): genera el
  comprobante PDF de despacho (`PdfService.generate_dispatch_receipt`, formato tirilla 80mm
  con alto dinámico). Separado del endpoint de despacho para permitir **reimpresión** sin
  reejecutar la transición de estado. Solo existe para pedidos POS + efectivo
  (`has_receipt`; si no, 422 `RECEIPT_NOT_AVAILABLE`) y ya despachados (sin `dispatch_time`,
  422). Encabezado: Fecha de entrega, Generado (fecha y hora de creación, siempre con fecha
  por los programados), Hora de despacho y Conductor ("SIN ASIGNAR" si no hay). Sección
  "DATOS DE ENTREGA" para el domiciliario: cliente, dirección, barrio, zona y teléfono
  (dirección y teléfono vacíos salen "NO REGISTRA"); los valores largos parten línea. Fechas
  y horas en hora de Bogotá; usa la misma consulta del detalle.
- **`POST /orders/{id}/deliver`** (solo `GESTOR_COMERCIAL`): valida `state == DISPATCHED`,
  cambia a `DELIVERED`, registra `delivery_time` (hora de Bogotá). Decisión explícita: por
  ahora confirma la entrega el mismo usuario que gestiona el pedido; roadmap: que el propio
  domiciliario lo ejecute desde una futura app móvil (requeriría validar que el
  `id_user_vehicle` del pedido corresponda al usuario autenticado).
- **Sin `DELETE /orders/{id}`**: un pedido no se elimina; se cancela (`POST /orders/{id}/cancel`).

### Concurrencia — bloqueo de fila en transiciones de estado

Las operaciones que **validan el estado del pedido y luego lo cambian** leen el pedido con
`OrderService.get_for_update()` (→ `BaseRepository.get_for_update()`, un
`SELECT ... FOR UPDATE` con `populate_existing=True`): `dispatch_order`, `deliver_order`,
`cancel_order`, `sync_items` y el `PATCH` de reasignación de conductor (`OrderService.update`).
El despacho múltiple bloquea todos sus pedidos a la vez
(`RepositoryOrder.get_many_for_update`, en orden de `id_order`).

La fila queda bloqueada hasta el `commit()`/`rollback()` de esa petición. Si llegan dos
peticiones sobre el mismo pedido, la segunda **espera** y luego valida contra el estado ya
actualizado; por ejemplo, dos `/dispatch` simultáneos dan un 200 y un 422 ("Solo se pueden
despachar pedidos en estado 'PENDING'"), nunca dos despachos.

Se bloquea solo la fila de `sale_order` (sin joins en la consulta del bloqueo). Los
detalles quedan protegidos porque toda escritura sobre ellos pasa por `sync_items`, que
bloquea primero el pedido.

---

## 11. Pruebas automatizadas

`pytest` + `TestClient` de FastAPI contra una **BD PostgreSQL de pruebas** (no SQLite: el
código usa `func.timezone`, `string_agg`, `to_char` y `FOR UPDATE`, propios de Postgres).
Cómo ejecutarlas: ver `README.md`.

- **`tests/conftest.py`**: exige `TEST_DATABASE_URL` (y que el nombre de la BD contenga
  `test`), la inyecta como `DATABASE_URL` antes de importar `app`, aplica
  `alembic upgrade head` al iniciar la suite y crea los datos base de cada test.
- **Aislamiento:** cada test abre una transacción externa y usa una `Session` con
  `join_transaction_mode="create_savepoint"`; los `commit()` de los services solo liberan
  un SAVEPOINT y todo se revierte al final del test. Los overrides de `get_db` replican el
  `rollback()` ante error del `get_db` real.
- **Autenticación:** `get_current_user` se reemplaza por un usuario `GESTOR_COMERCIAL`;
  los flujos se prueban sin pasar por JWT.
- **Fixtures** (`conftest.py`): `db`, `data` (zona, barrio, 3 productos, cliente registrado,
  gestor y conductor con código `99`), `client` (GESTOR), `admin` (ADMINISTRADOR),
  `create_order`, `writer` (`FakeSheetsWriter`) y `default_seller` (vendedor por defecto
  `09`, con `DEFAULT_SELLER_CODE` parcheado).
- **Cobertura:** registro de pedidos (cliente nuevo/existente, totales, productos
  repetidos o inexistentes), máquina de estados (dispatch/deliver), `PATCH` de conductor,
  `sync_items`, detalle y PDF sin conductor, dashboards por estado, día y hora de Bogotá,
  endpoints retirados (`DELETE /orders`, escritura en `/orders_details`) y
  `BaseRepository.update` sobre objetos expirados, rutas (gestión solo de ADMINISTRADOR,
  lectura del GESTOR) y pedidos por ruta, paginación en el servidor, panel de clientes
  (listado, filtros, crear, editar, desactivar/reactivar y roles) y sus precios especiales
  (asignar, editar, quitar, productos inactivos, plantilla de ruta), panel de productos
  (listado, código único y bloqueado con pedidos, desactivar/reactivar), domiciliarios y
  asignaciones (usuario automático, protecciones, códigos, uso, vendedor por defecto),
  vehículos (conteo de asignaciones, nombre único, desactivar oculta del selector),
  rutas del panel (filtros por estado y día, precios especiales de sus clientes), el
  blindaje del domiciliario de un pedido, productos desactivados en pedidos pendientes y
  el resumen de meses del archivado, consecutivo
  diario, filtros por rango de fechas, histórico, archivado (exportación, verificación y
  purga) y cierre (resumen, Excel, reexportación y bloqueo de la purga) — incluye la
  regresión de cada bug corregido.
- **Cambios finales:** columnas y restricciones nuevas (`test_order_billing_columns.py`),
  pago, factura y observación (`test_order_billing.py`), detalle y auditoría
  (`test_order_detail_audit.py`), orden en el servidor (`test_admin_sorting.py`), motor del
  cierre sin BD (`test_closure_consolidation.py`) y el Excel de 3 hojas con cruces entre
  hojas, la huella y los días sin cerrar (`test_shift_closure.py`). Para cancelar un pedido
  directo en la BD en un test: `mark_cancelled(db, id)` de `tests/helpers.py` (pone el
  motivo que exige `chk_order_cancel_reason`).
- **Tiempo real:** núcleo sin BD — evento, audiencia, broker y stream SSE
  (`test_realtime_core.py`); eventos de cada operación del pedido y ninguno si falla, con
  el fixture `realtime_events` (`test_realtime_orders.py`); NOTIFY que solo llega al
  confirmar y el oyente real (`test_realtime_notify.py`, los únicos que hacen `commit`:
  solo de `pg_notify`); autenticación del stream (`test_realtime_stream.py`).
- **Vista del domiciliario:** solo sus pedidos de hoy despachados o entregados, 404 para
  los ajenos, entregar (y no dos veces, ni pendientes, ni reasignados), en
  `test_driver_orders.py`; el `scope` con los domiciliarios afectados en
  `test_realtime_orders.py`. La suite
  corre con `REALTIME_ENABLED=false` (sin oyente en cada `TestClient`).

---

## 12. Pendientes / Roadmap

- **Plantilla definitiva de Siigo**: el Excel del cierre usa un formato provisional; ajustar
  `closure_export.py` cuando Siigo defina columnas y códigos.
- **Cancelación de pedido**: no existe aún un endpoint `CANCELLED` explícito con sus propias
  reglas de transición.
- **Unificar formato de error 422 de Pydantic** con el formato uniforme de `BusinessError`
  (o resolverlo del lado del frontend con un segundo handler).
- **Validación y auditoría de `unit_price`** frente a `effective_price`.

---

## 13. Estándares para nuevas funcionalidades

1. Un archivo por entidad en `models/`, `schemas/`, `repositories/`, `services/`,
   `api/routers/`, agrupado por el mismo módulo de dominio
   (`securityModule` / `coreModule` / `parametersModule`). Lo transversal (no-entidad) va
   fuera de esa agrupación, en su propia carpeta temática.
2. Toda FK: columna `ForeignKey` + `relationship` con `back_populates` verificado en ambos
   lados + referencia cruzada dentro de `if TYPE_CHECKING:`.
3. Dinero → `Numeric(12, 2)` / `Decimal`. Nunca `Float`.
4. Timestamps de auditoría → `server_default=func.now()` + `DateTime(timezone=True)`.
   Horas de eventos de negocio → `Time`, sin default, asignadas explícitamente en el
   service usando `BOGOTA_TZ`. Todo cálculo de "hoy"/"ahora" o de fecha local en SQL pasa
   por `app/core/timezone.py` (ver tabla en sección 4).
5. Enums nuevos → en `app/utils/enums/`. De texto → `Enum(EnumClass, native_enum=False,
   values_callable=...)`. Numéricos → `IntEnumType(EnumClass)`.
6. Cada nueva entidad se agrega a su `__init__.py` de módulo en `models/` (y, si necesita
   datos iniciales, a `SEEDS` en `app/db/seeds/registry.py` respetando el orden).
7. Schemas: patrón `Base → Create → Update (@partial_model o explícito si hay que
   restringir campos editables) → Response`, excluyendo de `Create` cualquier campo con
   `server_default` o valor inicial fijo. Texto que se normaliza → `UpperText`/`LowerText`
   en **todos** los schemas de entrada que lo reciban.
8. Antes de aplicar una migración autogenerada: revisarla siempre. Tipos personalizados
   requieren que `render_item` en `env.py` los conozca; cambios de tipo de columna pueden
   requerir `postgresql_using` o el patrón columna-temporal. Las migraciones importan
   enums y tipos desde `app/utils/enums` o `app/db/custom_types`, **nunca desde
   `app/models`**: los modelos cambian y una migración vieja debe seguir cargando tal como
   se escribió (Alembic carga todos los archivos de `versions/` en cada comando).
9. Cualquier operación que toque más de una tabla en una sola unidad de negocio (como el
   registro de pedido) usa `repository.add()` (flush, no commit) en cada paso, con un único
   `db.commit()` al final del método de service — nunca el `create()`/`update()` genérico
   de `BaseRepository` para este tipo de operación compuesta.
10. Todo router nuevo hereda de `SecuredRouter`; todo endpoint nuevo nace restringido a
    `ADMINISTRADOR` por defecto — se abre explícitamente con `roles=[...]` según la regla de
    negocio real. No exponer `DELETE` en entidades sin `active` ni regla de borrado clara.
11. Toda operación que valide el estado actual de un registro antes de cambiarlo (máquina
    de estados, sincronizaciones) lo lee con `get_for_update()` en el service, no con
    `get()`.
12. Rutas literales (`/catalog`, `/search`, `/dashboard-summary`, `/history`, `/summary`)
    siempre declaradas antes que rutas con parámetro de posición equivalente (`/{id}`) en el mismo archivo de router
    — el *routing* de FastAPI/Starlette evalúa en orden y se queda con la primera
    coincidencia.
13. Todo flujo nuevo o bug corregido llega con su test en `tests/` (los bugs, como
    regresión que reproduce el caso que fallaba).
14. Filtros por fecha sobre `TIMESTAMPTZ` → helpers de `repositories/time_filters.py`
    (rango de instantes), nunca funciones aplicadas a la columna en el `WHERE`.
15. Servicios externos (Google Sheets) detrás de un `Protocol` inyectado con `Depends`,
    para reemplazarlos en los tests; sus fallas se traducen a `ExternalServiceError` (502).
16. Operaciones que no deben correr dos a la vez sobre el mismo recurso global (archivado)
    → `pg_advisory_xact_lock`; sobre una fila → `get_for_update()`.
17. Listados que crecen sin límite (administración) → paginados en el servidor con
    `get_page_params` + `paginate` + `Page[Row]` (sección 3), con filtros y orden en SQL y
    el `ORDER BY` terminado en la PK. Nunca traer la tabla completa al frontend.
18. Reglas de negocio que varias piezas consultan (p. ej. "lleva CD") → un solo lugar
    (`hybrid_property` del modelo o un módulo de cálculo sin BD), nunca reescritas en cada
    servicio. Reportes que deben cuadrar entre sí (cierre) → una sola carga de datos y todo
    calculado sobre los mismos objetos, con tests que crucen los totales.
19. Toda operación que cambie algo que otra pantalla muestre en tiempo real publica su
    evento con `publisher.publish(db, ...)` **después de validar y antes del commit**, con
    datos mínimos (ids, días; nunca datos del negocio). Un tipo de evento nuevo va en
    `RealtimeEventType` y declara su regla en `AUDIENCE_RULES` (sin regla, solo
    ADMINISTRADOR).
