"""Offline subset. Only run against synthetic fixtures. Production tokenizer excluded."""
import re
import unittest
from unittest.mock import patch


class Tokenizer:
    def encode(self, text, **kwargs):
        return text.split()

    def __call__(self, text, **kwargs):
        return {'offset_mapping':[m.span() for m in re.finditer(r'\S+',text)]}


if __name__ == '__main__':
    names = ['test_app','test_credentials','test_authorization','test_execution',
             'test_quotas','test_ranking','test_recovery','test_rag_indexing','test_staging']
    with patch('parent_retrieval.tokenizer',return_value=Tokenizer()):
        suite = unittest.defaultTestLoader.loadTestsFromNames(names)
        raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
