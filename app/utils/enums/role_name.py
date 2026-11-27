import enum


class RoleName(str, enum.Enum):
    """Roles del sistema (mismos nombres que la tabla `role` y el claim `roles`
    del JWT). ADMINISTRADOR hace bypass total en la API y en el tiempo real."""

    ADMIN = "ADMINISTRADOR"
    COMMERCIAL_MANAGER = "GESTOR_COMERCIAL"
    SELLER = "VENDEDOR"  # el domiciliario
