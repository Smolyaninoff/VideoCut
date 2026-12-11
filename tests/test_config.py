import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from kidscut.config import load_dotenv

class ConfigTests(unittest.TestCase):
    def test_values_quotes_and_existing_environment(self):
        with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, {'EXISTING':'original'}, clear=True):
            p=Path(work)/'.env';p.write_text('export PIXABAY_API_KEY="value with spaces"\nEXISTING=other\nINVALID LINE\nEMPTY=\n')
            load_dotenv(p)
            self.assertEqual(os.environ['PIXABAY_API_KEY'],'value with spaces')
            self.assertEqual(os.environ['EXISTING'],'original')
            self.assertEqual(os.environ['EMPTY'],'')
