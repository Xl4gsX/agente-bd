"""Detección de entidades, relaciones y cardinalidades en los ejemplos.

Las pruebas de regresión cubren cardinalidades y relaciones que antes se
detectaban mal (ver COORDINACION.md)."""

from __future__ import annotations

import unittest

from helpers import oriented_cardinality, relation_map, snapshot_of


def entity_keys(name: str) -> set:
    return {e["key"] for e in snapshot_of(name)["entities"]}


class DetectedEntitiesTest(unittest.TestCase):
    def test_ventas(self) -> None:
        self.assertTrue({"cliente", "pedido", "producto", "categoria", "proveedor"} <= entity_keys("ventas"))

    def test_hospital(self) -> None:
        self.assertTrue({"paciente", "medico", "especialidad", "cita", "medicamento", "seguro"} <= entity_keys("hospital"))

    def test_biblioteca(self) -> None:
        self.assertTrue({"libro", "ejemplar", "autor", "socio", "prestamo"} <= entity_keys("biblioteca"))


class CorrectCardinalitiesTest(unittest.TestCase):
    def test_producto_proveedor_is_many_to_many(self) -> None:
        snap = snapshot_of("ventas")
        self.assertEqual(relation_map(snap).get(frozenset({"producto", "proveedor"})), "M:N")


class KnownCardinalityBugsTest(unittest.TestCase):
    def test_categoria_groups_many_productos(self) -> None:
        # Hoy queda invertida: producto 1:N categoria ("un producto puede tener varias categorías").
        self.assertEqual(oriented_cardinality(snapshot_of("ventas"), "categoria", "producto"), "1:N")

    def test_cliente_realiza_varios_pedidos(self) -> None:
        # "cada pedido pertenece a un solo cliente"
        self.assertEqual(oriented_cardinality(snapshot_of("ventas"), "cliente", "pedido"), "1:N")

    def test_paciente_agenda_varias_citas(self) -> None:
        # "cada cita pertenece a un solo paciente"
        self.assertEqual(oriented_cardinality(snapshot_of("hospital"), "paciente", "cita"), "1:N")

    def test_especialidad_tiene_varios_medicos(self) -> None:
        # "Cada medico tiene ... una especialidad; una especialidad puede tener varios medicos"
        self.assertEqual(oriented_cardinality(snapshot_of("hospital"), "especialidad", "medico"), "1:N")

    def test_libro_tiene_varios_ejemplares(self) -> None:
        self.assertEqual(oriented_cardinality(snapshot_of("biblioteca"), "libro", "ejemplar"), "1:N")


class KnownMissingRelationsTest(unittest.TestCase):
    def test_pedido_producto_many_to_many(self) -> None:
        # "Un pedido puede incluir varios productos y un producto puede aparecer en varios pedidos"
        self.assertEqual(relation_map(snapshot_of("ventas")).get(frozenset({"pedido", "producto"})), "M:N")

    def test_medico_atiende_citas(self) -> None:
        # "cada cita atiende a un solo medico"
        self.assertEqual(oriented_cardinality(snapshot_of("hospital"), "medico", "cita"), "1:N")

    def test_no_invented_tienda_producto_relation(self) -> None:
        self.assertNotIn(frozenset({"tienda", "producto"}), relation_map(snapshot_of("ventas")))

    def test_proveedores_is_not_an_attribute_of_tienda(self) -> None:
        tienda = next(e for e in snapshot_of("ventas")["entities"] if e["key"] == "tienda")
        self.assertNotIn("proveedores", {a["key"] for a in tienda["attributes"]})


if __name__ == "__main__":
    unittest.main()
