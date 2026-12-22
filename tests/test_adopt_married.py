# -*- coding: utf-8 -*-
"""Усыновление женатых/замужних участников без родителей."""
import tempfile
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from fun_commands.family import marriage as m

CHAT = 1


class AdoptMarried(unittest.TestCase):
    def setUp(self):
        self._old = m.DB
        self._tmp = tempfile.TemporaryDirectory()
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def test_married_without_parents_can_be_adopted(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)      # будущие родители
            m.create_marriage(db, CHAT, 10, 11, False)    # женатая пара без родителей
            self.assertIsNone(m.adopt_error(db, CHAT, 1, 2, 10))
            m.create_adoption(db, CHAT, 1, 2, 10)
            par = m.load_parents(db, CHAT)
            self.assertEqual(par[10], {1, 2})
            self.assertIsNotNone(m.spouse_of(db, CHAT, 10))     # брак остался
            self.assertIsNone(m.relation(par, 10, 11))          # супруг не родственник

    def test_married_with_parents_is_still_blocked(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_marriage(db, CHAT, 5, 6, False)
            m.create_marriage(db, CHAT, 10, 11, False)
            m.create_adoption(db, CHAT, 5, 6, 10)
            self.assertIn("уже есть родители", m.adopt_error(db, CHAT, 1, 2, 10))

    def test_adoption_that_makes_marriage_incestuous_is_blocked(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)              # 3 — ребёнок пары 1+2
            m.create_marriage(db, CHAT, 3, 4, False)          # 3 женат на 4
            # 4 усыновить пара 1+2 нельзя: 4 стал бы сестрой/братом собственного супруга
            self.assertIn("родственник", m.adopt_error(db, CHAT, 1, 2, 4))
            # а посторонних можно
            m.create_marriage(db, CHAT, 20, 21, False)
            self.assertIsNone(m.adopt_error(db, CHAT, 1, 2, 20))

    def test_cannot_adopt_own_spouse(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            self.assertIsNotNone(m.adopt_error(db, CHAT, 1, 2, 2))


if __name__ == "__main__":
    unittest.main()
