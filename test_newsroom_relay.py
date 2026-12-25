"""Host tests with simulated Discord and Docker responses."""
import unittest
from unittest.mock import patch

import newsroom_relay as relay


class RelayTests(unittest.TestCase):
    @patch("newsroom_relay.subprocess.CREATE_NO_WINDOW", 0x08000000, create=True)
    @patch("newsroom_relay.subprocess.run")
    def test_headless_docker_poll(self, run):
        run.return_value.stdout = b'{"after": {}}'
        self.assertEqual(relay.local({"action": "cursor"}), {"after": {}})
        self.assertEqual(run.call_args.kwargs["creationflags"], 0x08000000)

    def setUp(self):
        self.channel = "1" * 18
        self.guild = "2" * 18
        self.config = dict(guild=self.guild, channels={"news-tips": self.channel}, token="fixture")

    @patch("newsroom_relay.local")
    @patch("newsroom_relay.discord")
    def test_backfill_and_reaction(self, discord, local):
        first, second = "3" * 18, "4" * 18
        discord.side_effect = [{"flags": 1 << 19}, {"guild_id": self.guild, "type": 0},
                               [dict(id=mid, channel_id=self.channel) for mid in (second, first)], None, None]
        local.side_effect = [{"after": {}, "retry": []}, {first: "imported"}, {second: "duplicate"}]
        self.assertEqual(relay.sync(self.config), 0)
        self.assertTrue(discord.call_args_list[2].args[1].endswith("after="+self.channel))
        self.assertIn(first, discord.call_args_list[3].args[1])
        self.assertIn(second, discord.call_args_list[4].args[1])
        self.assertNotIn(self.config["token"], str(local.call_args_list))

    @patch("newsroom_relay.local", return_value={"after": {}, "retry": []})
    @patch("newsroom_relay.discord")
    def test_wrong_server_never_reads_messages(self, discord, local):
        discord.side_effect = [{"flags": 1 << 18}, {"guild_id": "9"*18, "type": 0}]
        self.assertEqual(relay.sync(self.config), 1)
        self.assertEqual(discord.call_count, 2)
        local.assert_called_once_with({"action": "cursor"})

    def test_rejects_bad_configuration(self):
        for channels in ({}, {"other": self.channel}, {"news-tips": "../messages"},
                         {"news-tips": self.channel, "press-photos": self.channel}):
            with self.assertRaises(ValueError):
                relay.validate(dict(self.config, channels=channels))
