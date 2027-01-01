"""Des propriétés propres : ni identifiant brut, ni colonne d'un autre type.

Deux plaintes de terrain, deux garde-fous : une propriété que la source ne
sait plus nommer arrivait en colonne « 66ed937037b20b3498391d95 », et les
colonnes d'un type atterrissaient sur la collection où l'objet était rangé,
donc sur tous les autres membres de cette collection.
"""
import unittest

from migration import (custom_properties, declared_properties, identifier_properties,
                       internal_property, opaque_identifier, resolved_label)


class OpaqueKeysTests(unittest.TestCase):
    def test_generated_relation_key_is_not_a_label(self):
        self.assertTrue(opaque_identifier('66ed937037b20b3498391d95'))
        self.assertFalse(opaque_identifier('Responsables'))
        self.assertFalse(opaque_identifier('due_date'))

    def test_named_key_keeps_its_value(self):
        doc = {'properties': {'66ed937037b20b3498391d95': 'Ana'}}
        vocabulary = {'66ed937037b20b3498391d95': {'name': 'Responsable', 'format': 'text'}}
        self.assertEqual(resolved_label('66ed937037b20b3498391d95', vocabulary, doc), 'Responsable')
        self.assertEqual(custom_properties(doc, vocabulary),
                         {'66ed937037b20b3498391d95': 'Ana'})
        self.assertEqual(identifier_properties(doc, vocabulary), [])

    def test_unnamed_key_is_dropped_and_reported(self):
        doc = {'properties': {'66ed937037b20b3498391d95': 'Ana', 'Notes': 'texte'}}
        self.assertEqual(custom_properties(doc, {}), {'Notes': 'texte'})
        self.assertEqual(identifier_properties(doc, {}), ['66ed937037b20b3498391d95'])

    def test_alias_to_a_named_relation_survives(self):
        doc = {'properties': {'Responsable': 'Ana'},
               'property_internal_keys': {'Responsable': '66ed937037b20b3498391d95'}}
        self.assertEqual(custom_properties(doc, {}), {'Responsable': 'Ana'})

    def test_declared_property_without_a_name_is_not_mirrored(self):
        detail = {'property_definitions': [
            {'key': '66ed937037b20b3498391d95', 'format': 'text'},
            {'key': 'priority', 'name': 'Priorité', 'format': 'text'}]}
        names = [spec['name'] for spec in declared_properties(detail, {})]
        self.assertEqual(names, ['Priorité'])


class RecordKeysTests(unittest.TestCase):
    def test_camel_case_record_keys_are_system(self):
        for key in ('typeId', 'type_id', 'objectTypeId', 'spaceId', 'lastUsedDate'):
            with self.subTest(key=key):
                self.assertTrue(internal_property(key, {}, {}))

    def test_user_property_named_like_a_record_key_survives(self):
        doc = {'properties': {'Type': 'Rapport'}}
        vocabulary = {'type': {'name': 'Type', 'key': 'rel-type-maison', 'format': 'text'}}
        self.assertEqual(custom_properties(doc, vocabulary), {'Type': 'Rapport'})


if __name__ == '__main__':
    unittest.main()
