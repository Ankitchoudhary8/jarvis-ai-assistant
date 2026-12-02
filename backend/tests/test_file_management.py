import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import jarvis_voice_client_v10_1_files as voice


class FileManagementTests(unittest.TestCase):
    def setUp(self):
        workspace = Path(__file__).resolve().parents[2]
        directory = tempfile.TemporaryDirectory(prefix='jarvis-file-test-', dir=workspace)
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        for name in voice.MANAGE_ROOTS.values():
            (self.home / name).mkdir()

    def create(self, utterance):
        action = voice.management_command(utterance)
        return voice.perform_management(action, None, home=self.home)

    def test_natural_language_creates_folder(self):
        self.create('Make me a folder called Project Notes in my Documents.')
        self.assertTrue((self.home / 'Documents' / 'Project Notes').is_dir())

    def test_natural_language_creates_text_file(self):
        self.create('Create a new text file named "Meeting Notes.txt" on my Desktop.')
        self.assertEqual((self.home / 'Desktop' / 'Meeting Notes.txt').read_bytes(), b'')

    def test_default_destination_is_downloads(self):
        self.create('Create a directory named JARVIS Demo on my computer.')
        self.assertTrue((self.home / 'Downloads' / 'JARVIS Demo').is_dir())

    def test_existing_file_is_preserved(self):
        target = self.home / 'Downloads' / 'Demo.txt'
        target.write_text('original', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            self.create('Create file Demo in Downloads')
        self.assertEqual(target.read_text(encoding='utf-8'), 'original')

    def test_rejects_unsafe_or_ambiguous_requests(self):
        for command in (
            'Create a file named ..\\Demo in Downloads',
            'Create a text file named AUX in Documents',
            'Create a file called Demo.exe in Downloads',
            'Create a folder called Demo in OneDrive',
            'Create a folder called Demo in Work',
            'Delete file Demo',
        ):
            with self.subTest(command=command):
                self.assertEqual(voice.management_command(command), ('invalid', None))

    def test_voice_handler_revalidates_session_before_mutation(self):
        api = Mock()
        calls = Mock()
        calls.attach_mock(api.request, 'validate')
        perform = Mock(return_value='Created Demo, sir.')
        calls.attach_mock(perform, 'perform')
        action = voice.management_command('Create folder Demo in Downloads')
        with patch.object(voice.secrets, 'choice', return_value='green'):
            voice.handle_management(api, action, Mock(), lambda: 'confirm green', True, False, None,
                                    enabled=True, desktop=lambda: True, perform=perform)
        self.assertEqual([call[0] for call in calls.mock_calls], ['validate', 'perform'])
        api.request.assert_called_once_with('/auth/me', authenticated=True)

    def test_cancel_and_disabled_controls_prevent_writes(self):
        for local, enabled in ((False, True), (True, False), (True, True)):
            with self.subTest(local=local, enabled=enabled):
                api, perform = Mock(), Mock()
                action = voice.management_command('Create a text file called Demo')
                voice.handle_management(api, action, Mock(), lambda: 'cancel', local, False, None,
                                        enabled=enabled, desktop=lambda: True, perform=perform)
                api.request.assert_not_called()
                perform.assert_not_called()


if __name__ == '__main__':
    unittest.main()
