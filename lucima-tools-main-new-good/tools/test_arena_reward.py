"""Offline protocol/scheduler regressions; no game account or network is used."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

_data = tempfile.TemporaryDirectory(prefix="lucima-arena-reward-")
with patch.dict(os.environ, {"ARK_DATA_DIR": _data.name}):
    from backend import accounts, appcore, arena_reward as reward, config, server, tasks
    from backend.game_client import GameError, GameMessage, DuplicateLoginError
    from backend.updater import service as update_service


def _cleanup():
    logger = logging.getLogger("lucima")
    for handler in list(logger.handlers):
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).is_relative_to(Path(_data.name)):
            logger.removeHandler(handler)
            handler.close()
    _data.cleanup()


unittest.addModuleCleanup(_cleanup)
WEEK = 7 * 24 * 3600_000


def stamp(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=reward.BEIJING).timestamp() * 1000)


def week(claimed=False, field="IsChoosedReward"):
    return {"PVPData": {"PVPWeekInfo": {field: claimed}}}


class ArenaRewardTests(unittest.TestCase):
    def setUp(self):
        self.now = stamp("2026-11-02T07:29:00")  # Monday, Beijing time.
        self.folder = tempfile.TemporaryDirectory(prefix="arena-reward-case-")
        self.addCleanup(self.folder.cleanup)
        self.enterContext(patch.object(config, "_DATA_DIR", Path(self.folder.name)))
        self.enterContext(patch.object(config, "_SETTINGS_FILE", Path(self.folder.name)/'settings.json'))
        self.enterContext(patch.object(reward.time, "time", side_effect=lambda: self.now / 1000))
        self.enterContext(patch.object(config, "get_auto_relogin_config", return_value={"enabled": False}))
        self.enterContext(patch.object(accounts, "_next_daily_state_refresh", side_effect=lambda: self.now / 1000 + 86400))
        self.enterContext(patch.object(accounts.redeem_codes, "next_refresh_delay", return_value=86400))
        self.enterContext(patch.object(update_service, "is_installing", return_value=False))
        self.enterContext(patch("httpx.Client.request", side_effect=AssertionError("Unexpected HTTP")))
        self.client = Mock(account_state={"Info": {"Name": "Offline"}}, aid="aid", session_id="sid")
        self.client._auth_data.return_value = {"AID": "aid", "SessionID": "sid"}
        self.client._auth_data.side_effect=lambda extra=None:{"AID":"aid","SessionID":"sid",**(extra or {})}
        self.client.is_connected.return_value = True
        self.acc = accounts.Account("offline@example.com", self.client, None)
        self.addCleanup(self.acc.stop_scheduler)

    def enable(self, **changes):
        cfg = reward.configure({}, {**reward.DEFAULTS, "enabled": True, **changes}, self.now)
        self.acc.params[reward.TASK_ID] = cfg
        self.acc.toggles[reward.TASK_ID] = True
        return cfg

    def test_defaults_are_monday_0730_disabled_and_yellow_ticket(self):
        self.assertEqual(reward.options(), {"enabled": False, "rewardItem": "6", "weekday": 1, "hour": 7, "minute": 30})
        self.assertTrue(reward.run(self.client)["skipped"])
        self.client.call.assert_not_called()
        self.assertNotIn(reward.TASK_ID, [row["id"] for row in tasks.manual_tasks()])
        self.assertIn(reward.TASK_ID, [row["id"] for row in tasks.toggle_tasks()])

    def test_exact_beijing_minute_and_week_rollover(self):
        exact = self.now + 60_000
        self.assertEqual(reward.next_slot(reward.DEFAULTS, self.now), exact)
        self.assertEqual(reward.next_slot(reward.DEFAULTS, exact), exact)
        self.assertEqual(reward.next_slot(reward.DEFAULTS, exact + 1), exact + WEEK)
        self.assertEqual(reward.next_slot(reward.DEFAULTS, exact, strictly_after=True), exact + WEEK)
        # Sunday UTC becomes Monday in Beijing, independently of host timezone.
        utc = int(datetime.fromisoformat("2026-11-01T23:30:00+00:00").timestamp() * 1000)
        self.assertEqual(utc, exact)
        for weekday in range(1, 8):
            cfg = {**reward.DEFAULTS, "weekday": weekday, "hour": 0, "minute": 0}
            target = datetime.fromtimestamp(reward.next_slot(cfg, self.now) / 1000, reward.BEIJING)
            self.assertEqual((target.isoweekday(), target.hour, target.minute), (weekday, 0, 0))

    def test_new_enable_never_claims_an_elapsed_slot_and_currency_edit_keeps_deadline(self):
        self.now += 120_000
        cfg = self.enable()
        self.assertEqual(cfg["nextRunAtMs"], stamp("2026-11-09T07:30:00"))
        changed = reward.configure(cfg, {**reward.options(cfg), "rewardItem": "2"}, self.now)
        self.assertEqual(changed["nextRunAtMs"], cfg["nextRunAtMs"])
        disabled = reward.configure(changed, {**reward.options(changed), "enabled": False}, self.now)
        self.assertNotIn("nextRunAtMs", disabled)

    def test_both_currency_ids_and_auth_match_local_protocol_evidence(self):
        # postie-analysis/0.6.2/.../p/y.1.smali r(): QueryPVPData,
        # ChoosePVPWeekReward, ItemStaticID='6' (tickets) / '2' (diamonds).
        for currency in ("6", "2"):
            with self.subTest(currency=currency):
                self.client.call.reset_mock()
                self.client.call.side_effect = [week(False), week(True)]
                result = reward.claim(self.client, currency)
                self.assertTrue(result["ok"])
                self.assertEqual(self.client.call.call_args_list[1].args,
                    (reward.CLAIM_ROUTE, {"AID": "aid", "SessionID": "sid", "ItemStaticID": currency}))

    def test_all_known_claimed_flags_skip_the_choice(self):
        for flag in reward.CLAIMED_FIELDS:
            self.client.call.reset_mock()
            self.client.call.side_effect = [week(True, flag)]
            self.assertTrue(reward.claim(self.client, "6")["alreadyClaimed"])
            self.assertEqual(self.client.call.call_count, 1)

    def test_missing_fresh_week_state_never_falls_back_to_stale_login_data(self):
        self.client.account_state.update(week(False))
        for response in ({}, {"PVPWeekInfo": {}}, {"PVPWeekInfo": {"IsChoosedReward": "false"}}):
            self.client.call.reset_mock()
            self.client.call.side_effect = [response]
            with self.assertRaisesRegex(GameError, "缺少领取状态"):
                reward.claim(self.client, "6")
            self.assertEqual(self.client.call.call_count, 1)

    def test_uncertain_receipt_queries_again_and_never_repeats_a_confirmed_claim(self):
        self.client.call.side_effect = [week(False), {}, week(True)]
        self.assertTrue(reward.claim(self.client, "6")["ok"])
        self.assertEqual(self.client.call.call_args_list[-1].args[0], reward.QUERY_ROUTE)
        self.client.call.side_effect = [week(False), {}, week(False)]
        with self.assertRaisesRegex(GameError, "未确认"):
            reward.claim(self.client, "6")
        self.client.call.reset_mock()
        self.client.call.side_effect = [week(True)]
        self.assertTrue(reward.claim(self.client, "6")["alreadyClaimed"])
        self.assertEqual(self.client.call.call_count, 1)

    def test_server_errors_and_duplicate_login_do_not_complete_the_schedule(self):
        for error in (GameMessage("No Reward"), DuplicateLoginError("Duplicate Login"), GameError("timeout")):
            cfg = self.enable()
            self.now = cfg["nextRunAtMs"]
            previous = deepcopy(cfg)
            self.client.call.side_effect = [week(False), error]
            with self.assertRaises(type(error)):
                reward.run(self.client, cfg)
            self.assertEqual(cfg, previous)

    def test_only_specific_already_claimed_messages_are_successful(self):
        self.client.call.side_effect = [week(False), GameMessage("Already Rewarded")]
        self.assertTrue(reward.claim(self.client, "6")["alreadyClaimed"])

    def test_scheduler_runs_at_exact_minute_and_persists_next_week_across_restart(self):
        cfg = self.enable()
        self.now = cfg["nextRunAtMs"] - 1000
        self.assertEqual(self.acc._due_ids(), [])
        self.assertEqual(self.acc._next_wake_delay(), 1)
        self.assertEqual(self.acc.next_fixed_task_at_ms(), cfg["nextRunAtMs"])
        self.assertEqual(self.acc.run_due(), [])
        self.client.call.assert_not_called()
        self.now += 1000
        self.client.call.side_effect = [week(False), week(True)]
        self.assertTrue(self.acc.run_due()[0]["ok"])
        self.assertEqual(cfg["nextRunAtMs"], self.now + WEEK)
        self.assertEqual(self.acc.run_due(), [])
        restored = accounts.Account(self.acc.email, self.client, None)
        self.assertEqual(restored.params[reward.TASK_ID]["nextRunAtMs"], self.now + WEEK)
        self.assertEqual(restored._due_ids(), [])
        other = accounts.Account("other@example.com", self.client, None)
        self.assertNotIn(reward.TASK_ID, other._enabled_ids())

    def test_overdue_restart_catches_up_once_then_moves_to_next_future_slot(self):
        cfg = self.enable()
        self.now = cfg["nextRunAtMs"] + WEEK + 86400_000
        self.client.call.side_effect = [week(False), week(True)]
        self.assertTrue(self.acc.run_due()[0]["ok"])
        self.assertGreater(cfg["nextRunAtMs"], self.now)
        self.assertLess(cfg["nextRunAtMs"] - self.now, WEEK)
        self.assertEqual(self.acc.run_due(), [])

    def test_failed_claim_has_five_minute_backoff_and_requeries_before_retry(self):
        cfg = self.enable()
        self.now = cfg["nextRunAtMs"]
        self.client.call.side_effect = [week(False), GameError("timeout")]
        self.assertFalse(self.acc.run_due()[0]["ok"])
        self.assertTrue(self.acc.next_claims()[reward.TASK_ID]["retrying"])
        count = self.client.call.call_count
        self.now += tasks.TASK_RETRY_MS - 1
        self.assertEqual(self.acc.run_due(), [])
        self.assertEqual(self.client.call.call_count, count)
        self.now += 1
        self.client.call.side_effect = [week(True)]
        self.assertTrue(self.acc.run_due()[0]["alreadyClaimed"])
        self.assertGreater(cfg["nextRunAtMs"], self.now)

    def test_save_api_validates_persists_and_generic_toggle_sync_cannot_overwrite_it(self):
        with patch.object(appcore, "_require", return_value=self.acc):
            out = server._route_api("POST", "/api/arena/reward/config",
                {"account": self.acc.email, "config": {**reward.DEFAULTS, "enabled": True}}, {})
            self.assertTrue(out["arenaReward"]["enabled"])
            saved = deepcopy(self.acc.params[reward.TASK_ID])
            appcore.set_toggles(self.acc.email, {"reactor": False,reward.TASK_ID:True}, {reward.TASK_ID: {"enabled": False}})
            self.assertEqual(self.acc.params[reward.TASK_ID], saved)
            self.assertEqual(config.load_accounts()[self.acc.email]["params"][reward.TASK_ID], saved)
            for changes in ({"rewardItem": "5"}, {"weekday": 0}, {"weekday": 8}, {"hour": 24},
                            {"minute": 60}, {"hour": True}, {"enabled": "true"}):
                with self.subTest(changes=changes), self.assertRaises(appcore.ApiError):
                    appcore.arena_reward_set(self.acc.email, {**reward.DEFAULTS, **changes})
                self.assertEqual(self.acc.params[reward.TASK_ID], saved)


if __name__ == "__main__":
    unittest.main()
