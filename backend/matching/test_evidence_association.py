from types import SimpleNamespace

from django.test import SimpleTestCase

from matching.services.evidence_association import (
    AssociationRequired,
    group_property_evidence,
)


class EvidenceAssociationTests(SimpleTestCase):

    def setUp(self):

        self.entities = [
            SimpleNamespace(
                pk=1,
                notice_id=100,
                value="24/2",
            ),
            SimpleNamespace(
                pk=2,
                notice_id=100,
                value="Yelahanka",
            ),
            SimpleNamespace(
                pk=3,
                notice_id=100,
                value="55/3",
            ),
            SimpleNamespace(
                pk=4,
                notice_id=100,
                value="Mallathahalli",
            ),
        ]

    def group(self, links):

        return group_property_evidence(
            100,
            self.entities,
            links,
        )

    def test_single_schedule(self):

        result = self.group([
            (1, "A"),
            (2, "A"),
            (3, "A"),
            (4, "A"),
        ])

        self.assertEqual(len(result), 1)
        self.assertEqual(len(result["A"]), 4)

    def test_multiple_schedules(self):

        result = self.group([
            (1, "A"),
            (2, "A"),
            (3, "B"),
            (4, "B"),
        ])

        self.assertEqual(len(result), 2)

        self.assertEqual(
            [item.value for item in result["A"]],
            ["24/2", "Yelahanka"],
        )

        self.assertEqual(
            [item.value for item in result["B"]],
            ["55/3", "Mallathahalli"],
        )

    def test_cross_property_evidence_prevention(self):

        result = self.group([
            (1, "A"),
            (2, "A"),
            (3, "B"),
            (4, "B"),
        ])

        for entities in result.values():

            values = {item.value for item in entities}

            self.assertFalse(
                "24/2" in values
                and "Mallathahalli" in values
            )

    def test_missing_association(self):

        with self.assertRaises(AssociationRequired):
            self.group([(1, "A")])

    def test_empty_associations(self):

        with self.assertRaises(AssociationRequired):
            self.group([])

    def test_duplicate_assignment(self):

        with self.assertRaises(AssociationRequired):
            self.group([
                (1, "A"),
                (1, "B"),
                (2, "A"),
                (3, "B"),
                (4, "B"),
            ])

    def test_unknown_entity(self):

        with self.assertRaises(AssociationRequired):
            self.group([(999, "A")])

    def test_empty_schedule(self):

        with self.assertRaises(AssociationRequired):
            self.group([
                (1, " "),
                (2, "A"),
                (3, "B"),
                (4, "B"),
            ])

    def test_different_notice(self):

        self.entities[0].notice_id = 999

        with self.assertRaises(AssociationRequired):
            self.group([
                (1, "A"),
                (2, "A"),
                (3, "B"),
                (4, "B"),
            ])

    def test_empty_entities(self):

        with self.assertRaises(AssociationRequired):
            group_property_evidence(100, [], [])
