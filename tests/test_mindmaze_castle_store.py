import unittest

from quarry.store import ContentStore


class CastleStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = ContentStore(":memory:")

    def test_add_and_count(self):
        self.store.add_mm_character('jester', 'jester', 'Welcome!', ['nice', 'no'])
        self.store.add_mm_room('atrium', 0, 'atrium', 'jester', False)
        self.store.add_mm_room('throne', 1, 'atrium', 'duke', True)
        self.store.add_mm_door('atrium', 'right', 'throne')
        self.store.commit()
        self.assertEqual(self.store.mm_character_count(), 1)
        self.assertEqual(self.store.mm_room_count(), 2)
        self.assertEqual(self.store.mm_door_count(), 1)

    def test_reingest_is_idempotent(self):
        for _ in range(3):
            self.store.add_mm_character('jester', 'jester', 'Welcome!', ['nice'])
            self.store.add_mm_room('atrium', 0, 'atrium', 'jester', False)
            self.store.add_mm_door('atrium', 'right', 'throne')
        self.store.commit()
        self.assertEqual(self.store.mm_character_count(), 1)
        self.assertEqual(self.store.mm_room_count(), 1)
        self.assertEqual(self.store.mm_door_count(), 1)

    def test_goal_and_banter_roundtrip(self):
        self.store.add_mm_character('duke', 'duke', 'Final test.', ['won', 'lost'])
        self.store.add_mm_room('throne', 1, 'atrium', 'duke', True)
        self.store.commit()
        import json
        row = self.store.db.execute(
            "SELECT is_goal FROM mm_room WHERE id='throne'").fetchone()
        self.assertEqual(row[0], 1)
        b = self.store.db.execute(
            "SELECT banter_json FROM mm_character WHERE id='duke'").fetchone()[0]
        self.assertEqual(json.loads(b), ['won', 'lost'])


if __name__ == '__main__':
    unittest.main()
