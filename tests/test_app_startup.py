import importlib
import os
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash
from sqlalchemy import inspect

import nexus_network
import nexus_worker


class AppStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import the Flask application with test-only auth settings so startup
        # executes exactly as it does in a configured deployment.
        test_env = {
            "APP_SECRET": "startup-test-secret-" + ("x" * 40),
            "DREKXUS_PASSWORD_HASH": generate_password_hash("test-only-owner-password"),
        }
        with patch.dict(os.environ, test_env, clear=False):
            cls.app_module = importlib.import_module("app")

    def test_agent_runtime_registry_exists_before_agent_registration(self):
        app = self.app_module
        self.assertTrue(app.AGENT_RUNTIMES)
        registered = {item["agent_id"] for item in nexus_network.list_agents(app.engine)}
        self.assertEqual(registered, set(app.AGENTS))

    def test_worker_tables_are_initialized_with_application_database(self):
        app = self.app_module
        table_names = set(inspect(app.engine).get_table_names())
        self.assertTrue({
            "nexus_message_attempts",
            "nexus_task_attempts",
            "nexus_worker_heartbeats",
            "nexus_worker_rotation",
        }.issubset(table_names))

    def test_unauthed_status_api_remains_protected(self):
        response = self.app_module.app.test_client().get("/api/status")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
