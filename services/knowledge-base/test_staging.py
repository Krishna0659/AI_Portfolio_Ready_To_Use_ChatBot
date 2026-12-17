import unittest
from unittest.mock import Mock
from fastapi import HTTPException
from staging import stage


class StageTest(unittest.TestCase):
    def test_resume_after_lost_ack(self):
        stored = set()
        col, model = Mock(), Mock()
        col.get.side_effect = lambda ids, include: {'ids': list(stored.intersection(ids))}
        model.encode.return_value.tolist.return_value = [[1.0]]
        def write(ids, **kwargs):
            stored.update(ids)
            if len(stored) == 64:
                raise ConnectionResetError()
        col.upsert.side_effect = write
        args = (col, model, list(range(130)), ['doc']*130, [{}]*130, ['same']*130)
        with self.assertRaises(ConnectionResetError):
            stage(*args, False)
        stage(*args, True)
        self.assertEqual(len(stored), 130)
        self.assertEqual(model.encode.call_count, 3)
        self.assertEqual([len(c.kwargs['ids']) for c in col.upsert.call_args_list], [64,64,2])
        col.get.side_effect = lambda **kwargs: {'ids': []}
        col.upsert.side_effect = None
        with self.assertRaises(HTTPException):
            stage(*args, True)
