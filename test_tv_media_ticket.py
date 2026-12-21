"""The relay capability must match this service and its live authorization."""
import unittest

from tv_media_relay import HlsSessions


class MediaTicketTests(unittest.TestCase):
    def test_signed_ticket_bound_to_running_service_and_authorized_revision(self):
        cap=HlsSessions(clock=lambda: 10)
        _,ticket,resource=cap.issue(
            'TEST-DEVICE','session','owner','revision','m3u',
            'https://media.example.invalid/video.m3u8').rsplit('/',2)
        self.assertEqual(len(ticket),43)
        with cap.lease(ticket,resource,lambda row: row.device=='TEST-DEVICE'
                       and row.tokenhash=='session' and row.revision=='revision'):
            pass
        with self.assertRaises(PermissionError):
            cap.lease(ticket,resource,lambda row: False).__enter__()
        # A well-shaped but unrelated capability is not from this process.
        other=HlsSessions(clock=lambda: 10)
        with self.assertRaises(PermissionError):
            other.key(ticket)
        with self.assertRaises(PermissionError):
            cap.key(('B' if ticket[0]=='A' else 'A')+ticket[1:])
