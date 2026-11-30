"""Panel de administración: domiciliarios (usuarios VENDEDOR) y sus asignaciones con
vehículos (/drivers/admin)."""

from itertools import count

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.parametersModule.vehicle import Vehicle
from app.models.securityModule.role import Role
from app.models.securityModule.user import User
from app.models.securityModule.user_role import UserRole
from app.models.securityModule.user_session import UserSession
from app.utils.helpers.password_helper import verify_password
from tests.helpers import API, item

URL = f"{API}/drivers/admin"


@pytest.fixture()
def seller_role(db):
    """El rol VENDEDOR (la BD de pruebas no tiene seeds)."""
    role = db.scalar(select(Role).where(Role.name == "VENDEDOR"))
    if role is None:
        role = Role(name="VENDEDOR")
        db.add(role)
        db.commit()
    return role


@pytest.fixture()
def vehicles(db):
    nhr = Vehicle(name="NHR TEST")
    vans = Vehicle(name="VANS TEST")
    db.add_all([nhr, vans])
    db.commit()
    return nhr, vans


_documents = count(1075000001)


def _driver(api, name="Pedro", last_name="Pérez", **extra) -> dict:
    """Crea un domiciliario; sin `document_number` usa uno nuevo cada vez."""
    extra.setdefault("document_number", str(next(_documents)))
    response = api.post(URL, json={"name": name, "last_name": last_name, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def _assign(api, id_user, id_vehicle, code="45"):
    return api.post(
        f"{URL}/{id_user}/assignments", json={"id_vehicle": id_vehicle, "code": code}
    )


# --- Crear ------------------------------------------------------------------------


def test_crea_persona_usuario_y_rol(admin, db, seller_role):
    body = _driver(
        admin, document_number="1075234567", phone="3001234567", email="p@correo.com"
    )

    assert body["name"] == "PEDRO"
    assert body["last_name"] == "PÉREZ"
    assert body["document_number"] == "1075234567"
    assert body["username"] == "us1075234567"
    assert (body["active"], body["codes"], body["assignments_count"]) == (True, [], 0)
    assert body["protected"] is False
    user = db.get(User, body["id_user"])
    # La contraseña inicial es el documento (con hash: nunca en texto plano)
    assert user.password != "1075234567"
    assert verify_password("1075234567", user.password)
    roles = db.scalars(select(UserRole.id_role).where(UserRole.id_user == user.id_user))
    assert list(roles) == [seller_role.id_role]


def test_el_documento_no_se_repite(admin, seller_role):
    _driver(admin, document_number="1075234567")

    response = admin.post(
        URL, json={"name": "Ana", "last_name": "Gómez", "document_number": "1075234567"}
    )

    assert response.status_code == 409
    assert response.json()["field"] == "document_number"


def test_el_usuario_generado_no_choca_con_otro(admin, db, data, seller_role):
    # Alguien ya tiene el usuario que le tocaría (p. ej. se lo pusieron a mano)
    data.taker.username = "us1075234567"
    db.commit()

    response = admin.post(
        URL, json={"name": "Ana", "last_name": "Gómez", "document_number": "1075234567"}
    )

    assert response.status_code == 409
    assert response.json()["field"] == "username"


def test_sin_rol_vendedor_no_se_crea(admin, db):
    assert db.scalar(select(Role).where(Role.name == "VENDEDOR")) is None

    response = admin.post(
        URL, json={"name": "Pedro", "last_name": "Pérez", "document_number": "12345"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "SELLER_ROLE_MISSING"


@pytest.mark.parametrize(
    "body",
    [
        {"phone": "123"},
        {"email": "no-es-correo"},
        {"name": "   "},
        {"document_number": None},
        {"document_number": "1234"},  # mínimo 5 dígitos
        {"document_number": "10.752.345"},  # solo dígitos
    ],
)
def test_crear_valida_los_campos(admin, seller_role, body):
    payload = {"name": "Pedro", "last_name": "Pérez", "document_number": "12345"}
    payload.update(body)

    assert admin.post(URL, json=payload).status_code == 422


# --- Listado ----------------------------------------------------------------------


def test_lista_solo_vendedores_con_sus_codigos_activos(
    admin, db, seller_role, vehicles
):
    nhr, vans = vehicles
    driver = _driver(admin)
    _assign(admin, driver["id_user"], vans.id_vehicle, "47")
    retired = _assign(admin, driver["id_user"], nhr.id_vehicle, "46").json()
    admin.patch(
        f"{URL}/{driver['id_user']}/assignments/{retired['id_user_vehicle']}",
        json={"active": False},
    )

    page = admin.get(URL).json()

    # El conductor del fixture `data` no tiene el rol VENDEDOR: no aparece
    assert [row["id_user"] for row in page["items"]] == [driver["id_user"]]
    assert page["items"][0]["codes"] == ["47"]
    assert page["items"][0]["assignments_count"] == 1


def test_busca_por_nombre_o_codigo_y_filtra_estado(admin, seller_role, vehicles):
    pedro = _driver(admin)
    ana = _driver(admin, name="Ana", last_name="Gómez")
    _assign(admin, ana["id_user"], vehicles[0].id_vehicle, "61")
    admin.patch(f"{URL}/{pedro['id_user']}", json={"active": False})

    def ids(**params):
        response = admin.get(URL, params=params)
        assert response.status_code == 200, response.text
        return [row["id_user"] for row in response.json()["items"]]

    # Sin tildes: con un locale "C" ILIKE no iguala mayúsculas y minúsculas acentuadas
    assert ids(search="ana g") == [ana["id_user"]]
    assert ids(search="pedro p") == [pedro["id_user"]]
    assert ids(search="6") == [ana["id_user"]]
    assert ids(active="false") == [pedro["id_user"]]
    assert ids(active="true") == [ana["id_user"]]


# --- Editar, desactivar y reactivar ---------------------------------------------


def test_edicion_parcial_de_la_persona(admin, seller_role):
    driver = _driver(admin)

    url = f"{URL}/{driver['id_user']}"

    response = admin.patch(url, json={"phone": "3109998877"})

    assert response.status_code == 200, response.text
    assert response.json()["phone"] == "3109998877"
    assert response.json()["name"] == "PEDRO"
    assert response.json()["username"] == driver["username"]  # no cambia al editar


def test_desactivar_oculta_sus_asignaciones_del_selector(
    admin, db, seller_role, vehicles
):
    driver = _driver(admin)
    assignment = _assign(admin, driver["id_user"], vehicles[0].id_vehicle).json()

    off = admin.patch(f"{URL}/{driver['id_user']}", json={"active": False})
    dropdown = admin.get(f"{API}/users_vehicles/dropdown").json()
    on = admin.patch(f"{URL}/{driver['id_user']}", json={"active": True})

    assert off.status_code == 200, off.text
    assert off.json()["active"] is False
    offered = {d["id_user_vehicle"] for d in dropdown}
    assert assignment["id_user_vehicle"] not in offered
    assert on.json()["active"] is True
    user = db.get(User, driver["id_user"])
    db.refresh(user)
    assert user.active is True and user.person.active is True


def test_no_se_desactiva_un_usuario_con_otro_rol(admin, db, seller_role):
    driver = _driver(admin)
    other = Role(name="ROL_TEST_OTRO")
    db.add(other)
    db.flush()
    db.add(UserRole(id_user=driver["id_user"], id_role=other.id_role))
    db.commit()

    listed = admin.get(URL).json()["items"][0]
    response = admin.patch(f"{URL}/{driver['id_user']}", json={"active": False})

    assert listed["protected"] is True
    assert response.status_code == 422
    assert response.json()["code"] == "DRIVER_PROTECTED"


def test_no_se_vacian_campos_obligatorios(admin, seller_role):
    driver = _driver(admin)

    response = admin.patch(f"{URL}/{driver['id_user']}", json={"name": None})

    assert response.status_code == 422
    assert response.json()["code"] == "REQUIRED_FIELD"


def test_un_usuario_que_no_es_vendedor_no_se_gestiona(admin, data, seller_role):
    url = f"{URL}/{data.taker.id_user}"

    assert admin.patch(url, json={"phone": "3001234567"}).status_code == 404
    assert admin.get(f"{url}/assignments").status_code == 404


# --- Credenciales (usuario y contraseña) -----------------------------------------


def _login(api, username, password):
    return api.post(
        f"{API}/auth/login", data={"username": username, "password": password}
    )


def test_el_domiciliario_inicia_sesion_con_sus_credenciales(admin, seller_role):
    _driver(admin, document_number="1075234567")

    assert _login(admin, "us1075234567", "1075234567").status_code == 200
    assert _login(admin, "us1075234567", "otra").status_code == 401


def test_busca_por_documento(admin, seller_role):
    pedro = _driver(admin, document_number="1075234567")
    _driver(admin, name="Ana", last_name="Gómez", document_number="2075234567")

    items = admin.get(URL, params={"search": "10752"}).json()["items"]

    assert [row["id_user"] for row in items] == [pedro["id_user"]]


def test_editar_usuario_y_documento(admin, db, seller_role):
    driver = _driver(admin, document_number="1075234567")
    url = f"{URL}/{driver['id_user']}"

    response = admin.patch(
        url, json={"username": "  Pedro.Perez ", "document_number": "1075999999"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["username"] == "pedro.perez"  # minúsculas y sin espacios
    assert body["document_number"] == "1075999999"
    # Cambiar el documento no cambia la contraseña
    user = db.get(User, driver["id_user"])
    assert verify_password("1075234567", user.password)


@pytest.mark.parametrize("username", ["ab", "con espacio", "ñandú", None])
def test_usuario_invalido(admin, seller_role, username):
    driver = _driver(admin)

    response = admin.patch(f"{URL}/{driver['id_user']}", json={"username": username})

    assert response.status_code == 422


def test_usuario_y_documento_unicos_al_editar(admin, data, seller_role):
    pedro = _driver(admin, document_number="1075234567")
    ana = _driver(admin, name="Ana", last_name="Gómez")
    url = f"{URL}/{ana['id_user']}"

    taken_user = admin.patch(url, json={"username": data.taker.username})
    taken_doc = admin.patch(url, json={"document_number": "1075234567"})
    same = admin.patch(f"{URL}/{pedro['id_user']}", json={"username": "us1075234567"})

    assert (taken_user.status_code, taken_user.json()["field"]) == (409, "username")
    assert (taken_doc.status_code, taken_doc.json()["field"]) == (
        409,
        "document_number",
    )
    assert same.status_code == 200  # el suyo propio no choca


def test_el_documento_se_puede_quitar(admin, seller_role):
    driver = _driver(admin)

    response = admin.patch(f"{URL}/{driver['id_user']}", json={"document_number": None})

    assert response.status_code == 200, response.text
    assert response.json()["document_number"] is None


def test_restablecer_a_una_contrasena_nueva(admin, db, seller_role):
    driver = _driver(admin, document_number="1075234567")

    response = admin.put(
        f"{URL}/{driver['id_user']}/password", json={"password": "nueva123"}
    )

    assert response.status_code == 204, response.text
    assert _login(admin, "us1075234567", "nueva123").status_code == 200
    assert _login(admin, "us1075234567", "1075234567").status_code == 401


def test_restablecer_al_documento(admin, seller_role):
    driver = _driver(admin, document_number="1075234567")
    url = f"{URL}/{driver['id_user']}/password"
    admin.put(url, json={"password": "nueva123"})

    response = admin.put(url, json={})

    assert response.status_code == 204, response.text
    assert _login(admin, "us1075234567", "1075234567").status_code == 200


def test_restablecer_sin_documento_exige_contrasena(admin, db, seller_role):
    driver = _driver(admin)
    admin.patch(f"{URL}/{driver['id_user']}", json={"document_number": None})

    response = admin.put(f"{URL}/{driver['id_user']}/password", json={})

    assert response.status_code == 422
    assert response.json()["code"] == "DOCUMENT_REQUIRED"


@pytest.mark.parametrize("password", ["1234", "x" * 73])
def test_contrasena_invalida(admin, seller_role, password):
    driver = _driver(admin)

    response = admin.put(
        f"{URL}/{driver['id_user']}/password", json={"password": password}
    )

    assert response.status_code == 422


def test_restablecer_cierra_sus_sesiones(admin, db, seller_role):
    driver = _driver(admin, document_number="1075234567")
    assert _login(admin, "us1075234567", "1075234567").status_code == 200
    admin.cookies.clear()

    admin.put(f"{URL}/{driver['id_user']}/password", json={"password": "nueva123"})

    sessions = db.scalars(
        select(UserSession).where(UserSession.id_user == driver["id_user"])
    ).all()
    assert sessions
    assert all(session.revoked for session in sessions)


def test_no_se_cambian_credenciales_de_un_usuario_con_otro_rol(admin, db, seller_role):
    driver = _driver(admin)
    other = Role(name="ROL_TEST_CREDENCIALES")
    db.add(other)
    db.flush()
    db.add(UserRole(id_user=driver["id_user"], id_role=other.id_role))
    db.commit()
    url = f"{URL}/{driver['id_user']}"

    username = admin.patch(url, json={"username": "otro.usuario"})
    password = admin.put(f"{url}/password", json={"password": "nueva123"})
    phone = admin.patch(url, json={"phone": "3001234567"})

    assert (username.status_code, username.json()["code"]) == (422, "DRIVER_PROTECTED")
    assert (password.status_code, password.json()["code"]) == (422, "DRIVER_PROTECTED")
    assert phone.status_code == 200  # sus datos personales sí


def test_un_usuario_que_no_es_vendedor_no_cambia_de_contrasena(admin, data):
    url = f"{URL}/{data.taker.id_user}/password"

    assert admin.put(url, json={"password": "nueva123"}).status_code == 404


# --- Asignaciones -----------------------------------------------------------------


def test_crea_y_lista_asignaciones(admin, seller_role, vehicles):
    nhr, vans = vehicles
    driver = _driver(admin)

    created = _assign(admin, driver["id_user"], vans.id_vehicle, "47")
    _assign(admin, driver["id_user"], nhr.id_vehicle, "46")
    listed = admin.get(f"{URL}/{driver['id_user']}/assignments").json()

    assert created.status_code == 201, created.text
    assert created.json()["vehicle_name"] == "VANS TEST"
    assert (created.json()["in_use"], created.json()["is_default"]) == (False, False)
    assert [(a["code"], a["vehicle_name"]) for a in listed] == [
        ("46", "NHR TEST"),
        ("47", "VANS TEST"),
    ]


def test_codigo_y_pareja_unicos(admin, data, seller_role, vehicles):
    driver = _driver(admin)
    _assign(admin, driver["id_user"], vehicles[0].id_vehicle, "45")

    # "99" es del conductor del fixture `data`
    taken = _assign(admin, driver["id_user"], vehicles[1].id_vehicle, "99")
    same_pair = _assign(admin, driver["id_user"], vehicles[0].id_vehicle, "46")

    assert taken.status_code == 409
    assert taken.json()["code"] == "SELLER_CODE_TAKEN"
    assert same_pair.status_code == 409
    assert same_pair.json()["code"] == "DUPLICATE_ASSIGNMENT"


@pytest.mark.parametrize("code", ["5", "123", "AB"])
def test_codigo_de_dos_digitos(admin, seller_role, vehicles, code):
    driver = _driver(admin)

    response = _assign(admin, driver["id_user"], vehicles[0].id_vehicle, code)

    assert response.status_code == 422


def test_no_se_asigna_un_vehiculo_inactivo(admin, db, seller_role, vehicles):
    vehicles[0].active = False
    db.commit()
    driver = _driver(admin)

    response = _assign(admin, driver["id_user"], vehicles[0].id_vehicle)

    assert response.status_code == 422
    assert response.json()["code"] == "REFERENCE_INACTIVE"


def test_sin_uso_cambia_codigo_y_vehiculo_y_se_borra(admin, seller_role, vehicles):
    driver = _driver(admin)
    created = _assign(admin, driver["id_user"], vehicles[0].id_vehicle, "45").json()
    url = f"{URL}/{driver['id_user']}/assignments/{created['id_user_vehicle']}"

    edited = admin.patch(url, json={"code": "48", "id_vehicle": vehicles[1].id_vehicle})
    removed = admin.delete(url)

    assert edited.status_code == 200, edited.text
    assert edited.json()["code"] == "48"
    assert edited.json()["vehicle_name"] == "VANS TEST"
    assert removed.status_code == 204
    assert admin.get(f"{URL}/{driver['id_user']}/assignments").json() == []


def test_con_pedidos_solo_cambia_el_estado(admin, seller_role, vehicles, create_order):
    driver = _driver(admin)
    created = _assign(admin, driver["id_user"], vehicles[0].id_vehicle, "45").json()
    create_order(id_user_vehicle=created["id_user_vehicle"])
    url = f"{URL}/{driver['id_user']}/assignments/{created['id_user_vehicle']}"

    code = admin.patch(url, json={"code": "48"})
    vehicle = admin.patch(url, json={"id_vehicle": vehicles[1].id_vehicle})
    removed = admin.delete(url)
    off = admin.patch(url, json={"active": False})

    for response in (code, vehicle, removed):
        assert response.status_code == 422
        assert response.json()["code"] == "ASSIGNMENT_IN_USE"
    assert off.status_code == 200, off.text
    assert (off.json()["active"], off.json()["in_use"]) == (False, True)


def test_una_asignacion_inactiva_no_recibe_pedidos(admin, data, seller_role, vehicles):
    driver = _driver(admin)
    created = _assign(admin, driver["id_user"], vehicles[0].id_vehicle).json()
    admin.patch(
        f"{URL}/{driver['id_user']}/assignments/{created['id_user_vehicle']}",
        json={"active": False},
    )

    response = admin.post(
        f"{API}/orders/existing-client",
        json={
            "id_client": data.client.id_client,
            "id_user_vehicle": created["id_user_vehicle"],
            "items": [item(data.products[0], 1)],
        },
    )
    dropdown = admin.get(f"{API}/users_vehicles/dropdown").json()

    assert response.status_code == 422
    assert response.json()["code"] == "REFERENCE_INACTIVE"
    assert created["id_user_vehicle"] not in {d["id_user_vehicle"] for d in dropdown}


def test_vendedor_por_defecto_protegido(admin, seller_role, vehicles, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT_SELLER_CODE", "09")
    driver = _driver(admin, name="Hielo", last_name="Foca")
    created = _assign(admin, driver["id_user"], vehicles[0].id_vehicle, "09").json()
    url = f"{URL}/{driver['id_user']}/assignments/{created['id_user_vehicle']}"

    responses = [
        admin.patch(url, json={"active": False}),
        admin.patch(url, json={"code": "10"}),
        admin.delete(url),
        admin.patch(f"{URL}/{driver['id_user']}", json={"active": False}),
    ]

    assert created["is_default"] is True
    assert admin.get(URL).json()["items"][0]["protected"] is True
    for response in responses:
        assert response.status_code == 422
        assert response.json()["code"] == "DEFAULT_SELLER_PROTECTED"


def test_asignacion_de_otro_domiciliario(admin, seller_role, vehicles):
    owner = _driver(admin)
    other = _driver(admin, name="Ana", last_name="Gómez")
    created = _assign(admin, owner["id_user"], vehicles[0].id_vehicle).json()
    url = f"{URL}/{other['id_user']}/assignments/{created['id_user_vehicle']}"

    assert admin.patch(url, json={"active": False}).status_code == 404
    assert admin.delete(url).status_code == 404


def test_sugiere_el_siguiente_codigo_libre(admin, db, seller_role, vehicles):
    assert admin.get(f"{URL}/next-code").json() == {"code": "01"}

    driver = _driver(admin)
    _assign(admin, driver["id_user"], vehicles[0].id_vehicle, "01")
    _assign(admin, driver["id_user"], vehicles[1].id_vehicle, "02")

    assert admin.get(f"{URL}/next-code").json() == {"code": "03"}


# --- Roles ------------------------------------------------------------------------


def test_el_gestor_no_accede_al_panel_de_domiciliarios(client, data):
    assert client.get(URL).status_code == 403
    assert client.post(URL, json={"name": "A", "last_name": "B"}).status_code == 403
    assert client.get(f"{URL}/next-code").status_code == 403


# --- Ordenamiento (cambios finales B8) --------------------------------------------------


def test_domiciliarios_por_nombre_en_ambas_direcciones(admin, seller_role):
    _driver(admin, name="Zoe", last_name="Orden")
    _driver(admin, name="Abel", last_name="Orden")

    asc = admin.get(f"{URL}?search=orden&sort_by=name").json()["items"]
    desc = admin.get(f"{URL}?search=orden&sort_by=name&sort_dir=desc").json()["items"]

    assert [d["name"] for d in asc] == ["ABEL", "ZOE"]
    assert [d["name"] for d in desc] == ["ZOE", "ABEL"]
