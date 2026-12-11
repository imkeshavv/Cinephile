import unittest

from app.services.voice_assistant import CommandRegistry, VoiceAssistant, VoiceCommand, VoiceConfig


class TestVoiceAssistant(unittest.TestCase):
    def test_navigation_and_search_commands_are_allowlisted(self):
        registry = CommandRegistry()
        self.assertEqual(registry.parse("Hey Cinephile, open my movies").parameters["path"], "/movies")
        self.assertEqual(registry.parse("find Interstellar").parameters["query"], "Interstellar")
        self.assertEqual(registry.parse("scroll down").parameters["direction"], "down")
        self.assertIsNone(registry.parse("run a shell command"))


    def test_routes_and_scroll_values_are_validated(self):
        registry = CommandRegistry()
        with self.assertRaises(ValueError):
            registry.validate(VoiceCommand(name="navigate", parameters={"path": "/arbitrary"}))


    def test_voice_audio_cannot_be_configured_for_cloud_processing(self):
        with self.assertRaises(ValueError):
            VoiceConfig(speech_processing="cloud")


    def test_voice_commands_enqueue_real_frontend_actions_and_dedupe(self):
        assistant = VoiceAssistant()
        first = assistant.process_text("show my watchlist")
        self.assertEqual(first["command"]["name"], "navigate")
        self.assertEqual(assistant.poll()[0]["payload"]["parameters"]["path"], "/watchlist")
        self.assertTrue(assistant.process_text("show my watchlist")["duplicate"])

    def test_unmatched_text_uses_existing_agent_and_returns_confirmation(self):
        assistant = VoiceAssistant()
        assistant.agent_handler = lambda message, voice_input: {
            "reply": "Deletion requires approval.", "requires_confirmation": True,
            "confirmation_token": "token-123",
        }
        result = assistant.process_text("delete The Matrix")
        self.assertEqual(result["reply"], "Deletion requires approval.")
        self.assertTrue(result["requires_confirmation"])
        self.assertEqual(result["confirmation_token"], "token-123")
