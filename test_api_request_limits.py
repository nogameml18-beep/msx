import os
import unittest
from email.message import Message
from unittest.mock import patch

import server


class RequestLimits(unittest.TestCase):
    def setUp(self):
        self.handler=object.__new__(server.Handler)
        self.handler.client_address=('127.0.0.1',1234)
        self.handler.headers=Message()

    def test_only_trusted_socket_peer_can_supply_one_real_ip(self):
        self.handler.headers['X-Forwarded-For']='198.51.100.1'
        self.handler.headers['CF-Connecting-IP']='198.51.100.2'
        self.handler.headers['X-Real-IP']='192.0.2.4'
        with patch.dict(os.environ,{'WV_TRUSTED_EDGE_CIDRS':''}):
            self.assertEqual(self.handler.rate_client_address(),'127.0.0.1')
        with patch.dict(os.environ,{'WV_TRUSTED_EDGE_CIDRS':'127.0.0.1/32'}):
            self.assertEqual(self.handler.rate_client_address(),'192.0.2.4')
            self.handler.headers['X-Real-IP']='192.0.2.5'
            self.assertEqual(self.handler.rate_client_address(),'127.0.0.1')

    def test_actor_and_network_buckets_separate_and_pseudonymous(self):
        with patch.dict(os.environ,{'WV_RATE_ENTRY_SUBJECT':'1','WV_RATE_ENTRY_IP':'1'}), patch.object(server,'ATTEMPTS',{}):
            self.handler.require_api_rate('entry','SYNTHETIC-DEVICE')
            self.handler.require_api_rate('entry','OTHER-DEVICE')
            with self.assertRaises(server.ApiRateLimited) as blocked:
                self.handler.require_api_rate('entry','SYNTHETIC-DEVICE')
            self.assertGreater(blocked.exception.args[0],0)
            self.handler.require_api_rate('entry')
            with self.assertRaises(server.ApiRateLimited):
                self.handler.require_api_rate('entry')
            for secret in ('127.0.0.1','SYNTHETIC-DEVICE','OTHER-DEVICE'):
                self.assertNotIn(secret,repr(server.ATTEMPTS))

    def test_business_burst_and_log_level_defaults(self):
        self.assertEqual(server._API_WINDOWS['panel_activation'],(120,30,60))
        with patch.dict(os.environ,{'LOG_LEVEL':'invalid'}):
            self.assertEqual(server.app_log_level(),30)
        with patch.dict(os.environ,{'LOG_LEVEL':'info'}):
            self.assertEqual(server.app_log_level(),20)
