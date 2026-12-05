"""Check documented paths and steps that must match the local UI."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DocumentationTests(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding='utf-8')

    def test_readmes_list_the_application_source_directories(self):
        for path in ('README.md', 'README.en.md'):
            for directory in ('agent_roundtable/', 'server/', 'web/', 'scripts/'):
                with self.subTest(path=path, directory=directory):
                    self.assertIn(directory, self.read(path))

    def test_readmes_use_current_chat_navigation_labels(self):
        labels = {
            'README.md': ('最近聊天', '归档聊天', '已归档的聊天'),
            'README.en.md': ('Recent chats', 'Archived chats'),
        }
        for path, terms in labels.items():
            for term in terms:
                with self.subTest(path=path, label=term):
                    self.assertIn(term, self.read(path))

    def test_custom_provider_guides_document_discovery_before_saving(self):
        for path, phrase in (
            ('docs/SUBSCRIPTIONS.md', '保存前可点击「读取模型」'),
            ('docs/SUBSCRIPTIONS.en.md', 'Before saving, click **Load models**'),
        ):
            with self.subTest(path=path):
                self.assertIn(phrase, self.read(path))
