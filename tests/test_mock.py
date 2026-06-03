import os
import unittest

import httpx

from firefly_mcp import server
from firefly_mcp.server import (
    FireflyClient,
    RetryPolicy,
    Settings,
    create_budget,
    create_budget_limit,
    create_category,
    create_tag,
    create_transaction,
    delete_transaction,
    get_account,
    get_transaction,
    list_attachments,
    list_bills,
    list_piggy_banks,
    list_rules,
    list_subscriptions,
    list_transactions,
    preview_update_transaction,
    run_smoke,
    update_transaction,
)


class FireflyMcpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._old_env = dict(os.environ)
        for key in (
            "FIREFLY_BASE_URL",
            "FIREFLY_PAT",
            "FIREFLY_PAT_FILE",
            "FIREFLY_MCP_MOCK",
            "FIREFLY_MCP_ENABLE_WRITES",
            "FIREFLY_TIMEOUT_SECONDS",
            "FIREFLY_RETRY_ATTEMPTS",
            "FIREFLY_RETRY_BACKOFF_SECONDS",
        ):
            os.environ.pop(key, None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)

    async def test_mock_client_returns_synthetic_accounts(self):
        client = FireflyClient(Settings(mock=True))
        raw = await client.get("accounts", {"type": "asset", "limit": 2})
        self.assertEqual(raw["data"][0]["attributes"]["name"], "Mock Everyday Account")
        self.assertEqual(raw["data"][0]["attributes"]["currency_code"], "AUD")

    async def test_smoke_uses_mock_mode_and_no_token(self):
        result = await run_smoke()
        self.assertTrue(result["status"]["mock_mode"])
        self.assertTrue(result["status"]["read_capable"])
        self.assertTrue(result["status"]["write_tools_available"])
        self.assertEqual(result["status"]["write_mode"], "mock_simulated")
        self.assertFalse(result["status"]["auth_configured"])
        self.assertEqual(result["accounts"]["items"][0]["name"], "Mock Everyday Account")
        self.assertEqual(
            result["transactions"]["items"][0]["transactions"][0]["description"],
            "Mock cafe purchase",
        )
        self.assertTrue(result["mock_write"]["write_simulated"])
        self.assertFalse(result["mock_write"]["write_performed"])

    async def test_invalid_date_is_rejected_before_api_call(self):
        os.environ["FIREFLY_MCP_MOCK"] = "1"
        with self.assertRaises(ValueError):
            await list_transactions(start="2026/06/01", end="2026-06-30")

    async def test_live_mode_without_token_fails_closed_for_reads(self):
        client = FireflyClient(Settings(base_url="http://127.0.0.1:8082", mock=False))
        with self.assertRaisesRegex(RuntimeError, "token is not configured"):
            await client.get("accounts")

    async def test_default_live_write_is_blocked_before_token_or_network(self):
        client = FireflyClient(Settings(base_url="http://127.0.0.1:8082", mock=False))
        with self.assertRaisesRegex(RuntimeError, "Live Firefly writes are disabled"):
            await client.post("categories", {"name": "Blocked"}, confirm_write=True)

    async def test_write_enabled_still_requires_confirm_write(self):
        client = FireflyClient(
            Settings(
                base_url="http://127.0.0.1:8082",
                pat="dummy-test-token-not-used",
                mock=False,
                enable_writes=True,
            )
        )
        with self.assertRaisesRegex(RuntimeError, "confirm_write=True"):
            await client.post("categories", {"name": "Needs confirmation"})

    async def test_mock_write_simulates_success_without_write_env_or_confirm(self):
        os.environ["FIREFLY_MCP_MOCK"] = "1"
        result = await create_category(name="Mock Created Category")
        self.assertTrue(result["write_simulated"])
        self.assertFalse(result["write_performed"])
        self.assertEqual(result["method"], "POST")
        self.assertEqual(result["path"], "categories")
        self.assertEqual(result["result"]["data"]["attributes"]["name"], "Mock Created Category")

    async def test_no_forbidden_generic_write_tools_are_exposed(self):
        tools = await server.mcp.list_tools()
        names = {tool.name for tool in tools}
        self.assertIn("create_transaction", names)
        self.assertIn("update_transaction", names)
        self.assertIn("delete_transaction", names)
        self.assertIn("create_category", names)
        self.assertIn("create_tag", names)
        self.assertIn("create_budget", names)
        self.assertIn("create_budget_limit", names)
        forbidden = {
            "request",
            "firefly_request",
            "write_endpoint",
            "post",
            "put",
            "patch",
            "delete",
            "firefly_post",
            "firefly_put",
            "firefly_delete",
        }
        self.assertFalse(names & forbidden, f"generic write tools exposed: {names & forbidden}")

    async def test_client_write_allow_list_rejects_arbitrary_paths(self):
        client = FireflyClient(Settings(mock=True))
        with self.assertRaisesRegex(ValueError, "allow-list"):
            await client.post("rules", {"title": "not allowed"}, confirm_write=True)

    async def test_path_ids_reject_query_fragment_slash_dot_percent_and_control_chars(self):
        os.environ["FIREFLY_MCP_MOCK"] = "1"
        malicious_ids = ["..", "1?include=foo", "1#frag", "a/b", "%2F", "bad\nid"]
        for bad_id in malicious_ids:
            with self.subTest(bad_id=bad_id):
                with self.assertRaisesRegex(ValueError, "safe Firefly path ID"):
                    await update_transaction(transaction_group_id=bad_id, description="Blocked")
                with self.assertRaisesRegex(ValueError, "safe Firefly path ID"):
                    await delete_transaction(transaction_group_id=bad_id)
                with self.assertRaisesRegex(ValueError, "safe Firefly path ID"):
                    await create_budget_limit(
                        budget_id=bad_id,
                        start="2026-06-01",
                        end="2026-06-30",
                        amount="100.00",
                    )
                with self.assertRaisesRegex(ValueError, "safe Firefly path ID"):
                    await get_account(account_id=bad_id)
                with self.assertRaisesRegex(ValueError, "safe Firefly path ID"):
                    await get_transaction(transaction_group_id=bad_id)
                with self.assertRaisesRegex(ValueError, "safe Firefly path ID"):
                    await list_transactions(
                        start="2026-06-01",
                        end="2026-06-30",
                        account_id=bad_id,
                    )

    async def test_all_named_write_tools_return_mock_contracts(self):
        os.environ["FIREFLY_MCP_MOCK"] = "1"
        cases = [
            (
                "create_transaction",
                await create_transaction(
                    transaction_type="withdrawal",
                    date="2026-06-03",
                    description="Mock purchase",
                    amount="12.34",
                    source_name="Mock Everyday Account",
                    destination_name="Mock Merchant",
                    category_name="Food & Drink",
                    tags=["mock"],
                ),
                "POST",
                "transactions",
            ),
            (
                "update_transaction",
                await update_transaction(transaction_group_id="99", description="Updated mock"),
                "PUT",
                "transactions/99",
            ),
            (
                "delete_transaction",
                await delete_transaction(transaction_group_id="99"),
                "DELETE",
                "transactions/99",
            ),
            (
                "create_category",
                await create_category(name="Mock Category"),
                "POST",
                "categories",
            ),
            (
                "create_tag",
                await create_tag(tag="mock-tag"),
                "POST",
                "tags",
            ),
            (
                "create_budget",
                await create_budget(name="Mock Budget"),
                "POST",
                "budgets",
            ),
            (
                "create_budget_limit",
                await create_budget_limit(
                    budget_id="1",
                    start="2026-06-01",
                    end="2026-06-30",
                    amount="100.00",
                ),
                "POST",
                "budgets/1/limits",
            ),
        ]
        for name, result, method, path in cases:
            with self.subTest(name=name):
                self.assertTrue(result["write_simulated"])
                self.assertFalse(result["write_performed"])
                self.assertEqual(result["method"], method)
                self.assertEqual(result["path"], path)

    async def test_safe_roadmap_read_tools_are_exposed(self):
        tools = await server.mcp.list_tools()
        names = {tool.name for tool in tools}
        self.assertIn("preview_update_transaction", names)
        for name in (
            "list_bills",
            "list_subscriptions",
            "list_piggy_banks",
            "list_rules",
            "list_attachments",
        ):
            with self.subTest(tool=name):
                self.assertIn(name, names)

    async def test_mock_roadmap_read_tools_return_summarized_collections(self):
        os.environ["FIREFLY_MCP_MOCK"] = "1"
        cases = [
            await list_bills(limit=2),
            await list_subscriptions(limit=2),
            await list_piggy_banks(limit=2),
            await list_rules(limit=2),
            await list_attachments(limit=2),
        ]
        for result in cases:
            with self.subTest(result=result):
                self.assertIn("items", result)
                self.assertIn("meta", result)
                self.assertIn("links", result)

    async def test_preview_update_transaction_is_dry_run_only(self):
        result = await preview_update_transaction(
            transaction_group_id="99",
            transaction_type="withdrawal",
            date="2026-06-03",
            description="Preview only",
            amount="12.34",
            category_name="Food & Drink",
        )
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["write_performed"])
        self.assertFalse(result["write_simulated"])
        self.assertEqual(result["method"], "PUT")
        self.assertEqual(result["path"], "transactions/99")
        self.assertEqual(result["payload"]["transactions"][0]["description"], "Preview only")

    async def test_get_retries_transient_read_failures(self):
        calls = {"count": 0}

        def handler(request):
            calls["count"] += 1
            if calls["count"] == 1:
                return httpx.Response(503, json={"message": "retry me"})
            return httpx.Response(200, json={"data": [{"id": "1", "type": "accounts"}]})

        async def no_sleep(_delay):
            return None

        client = FireflyClient(
            Settings(base_url="https://firefly.example.test", pat="dummy-test-token", mock=False),
            transport=httpx.MockTransport(handler),
            retry_policy=RetryPolicy(attempts=2, backoff_seconds=0),
            retry_sleep=no_sleep,
        )
        result = await client.get("accounts")
        self.assertEqual(calls["count"], 2)
        self.assertEqual(result["data"][0]["id"], "1")

    async def test_writes_do_not_retry_transient_failures(self):
        calls = {"count": 0}

        def handler(request):
            calls["count"] += 1
            return httpx.Response(503, json={"message": "do not retry writes"})

        async def no_sleep(_delay):
            return None

        client = FireflyClient(
            Settings(
                base_url="https://firefly.example.test",
                pat="dummy-test-token",
                mock=False,
                enable_writes=True,
            ),
            transport=httpx.MockTransport(handler),
            retry_policy=RetryPolicy(attempts=3, backoff_seconds=0),
            retry_sleep=no_sleep,
        )
        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            await client.post("categories", {"name": "No retry"}, confirm_write=True)
        self.assertEqual(calls["count"], 1)


if __name__ == "__main__":
    unittest.main()
