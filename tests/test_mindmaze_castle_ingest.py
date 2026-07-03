import unittest

from quarry.mindmaze_exe import MmRoom, store_castle
from quarry.store import ContentStore


class StoreCastleTests(unittest.TestCase):
    def test_store_castle_writes_all_tables(self):
        store = ContentStore(":memory:")
        characters = {'jester': ('jester', 'Welcome!', ['nice', 'no']),
                      'duke': ('duke', 'Final.', ['won'])}
        rooms = [
            MmRoom('atrium', 0, 'atrium', 'jester', False, {'right': 'throne'}),
            MmRoom('throne', 1, 'atrium', 'duke', True, {'left': 'atrium'}),
        ]
        store_castle(store, characters, rooms)
        store.commit()
        self.assertEqual(store.mm_character_count(), 2)
        self.assertEqual(store.mm_room_count(), 2)
        self.assertEqual(store.mm_door_count(), 2)
