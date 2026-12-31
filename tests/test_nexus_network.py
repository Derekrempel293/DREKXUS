import json, os, time, unittest
from unittest.mock import patch
from nexus_network import sign_payload, verify_signature, configured_peers

class NetworkBridgeTests(unittest.TestCase):
    def test_signature_round_trip(self):
        body=b'{"id":"test"}'; stamp=str(int(time.time()))
        self.assertTrue(verify_signature("secret",stamp,body,sign_payload("secret",stamp,body)))
    def test_modified_body_rejected(self):
        stamp=str(int(time.time())); sig=sign_payload("secret",stamp,b'{"a":1}')
        self.assertFalse(verify_signature("secret",stamp,b'{"a":2}',sig))
    def test_expired_signature_rejected(self):
        stamp=str(int(time.time())-1000); sig=sign_payload("secret",stamp,b'{}')
        self.assertFalse(verify_signature("secret",stamp,b'{}',sig))
    def test_only_https_secret_backed_peers_loaded(self):
        peers=[{"id":"muse","url":"https://muse.example","secret":"s"},{"id":"bad","url":"http://bad.example","secret":"s"},{"id":"empty","url":"https://empty.example"}]
        with patch.dict(os.environ,{"NEXUS_PEERS_JSON":json.dumps(peers)}):
            self.assertEqual(set(configured_peers()),{"muse"})

if __name__=="__main__": unittest.main()
