"""Relay recarga: authorization, route shape, same source, and old sockets closed."""
import socket
import unittest

from tv_media_relay import HlsSessions, PREFIX


class RelayRenewTests(unittest.TestCase):
    def parts(self, path):
        self.assertTrue(path.startswith(PREFIX))
        return path[len(PREFIX):].split('/')

    def test_ts_rotation_shutdown_and_existing_accounting(self):
        media=HlsSessions(clock=lambda:100)
        source='http://provider.example/live/demo/pass/101.ts'
        old, resource=self.parts(media.issue('tv','digest','owner','revision','xtream',source,kind='live_ts'))
        a,b=socket.socketpair();self.addCleanup(a.close);self.addCleanup(b.close)
        b.settimeout(1)
        with media.lease(old,resource,lambda r:True) as (before,url,manifest):
            self.assertEqual((url,manifest),(source,False))
            media.track_socket(before,a)
            media.charge(before,700)
            # A valid resource is not usable by a different account or after revocation.
            for token,authorize in [('wrong',lambda r:True),('digest',lambda r:False)]:
                with self.assertRaises(PermissionError):media.renew_live(old,resource,token,authorize)
            result=media.renew_live(old,resource,'digest',lambda r:(r.owner,r.revision)==('owner','revision'))
            self.assertEqual(b.recv(1),b'')
        new, ident=self.parts(result['url'])
        self.assertNotEqual(new,old)
        self.assertEqual(result['master'],result['url'])
        with self.assertRaises(PermissionError):
            with media.lease(old,resource,lambda r:True):self.fail('Old relay remained active')
        with media.lease(new,ident,lambda r:True) as (after,url,manifest):
            self.assertEqual((url,manifest),(source,False))
            self.assertEqual((after.used,after.deadline),(700,before.deadline))

    def test_unused_stream_grant_expires_without_shortening_active_relay(self):
        now=[100]
        media=HlsSessions(clock=lambda:now[0])
        url='https://provider.example/live/demo/source.ts'
        unused,resource=self.parts(media.issue('tv','digest','owner','revision','m3u',url,kind='live_ts'))
        now[0]+=40
        refreshed=media.renew_live(unused,resource,'digest',lambda r:True)
        renewed,ident=self.parts(refreshed['url'])
        armed,other=self.parts(media.issue('tv','digest','owner','revision','m3u',url,kind='live_ts'))
        with media.lease(armed,other,lambda r:True):pass
        now[0]=191
        with self.assertRaises(PermissionError):
            with media.lease(renewed,ident,lambda r:True):self.fail('Unused relay exceeded its startup window')
        with media.lease(armed,other,lambda r:True) as (row,_,__):
            now[0]=row.deadline+1
        with self.assertRaises(PermissionError):
            with media.lease(armed,other,lambda r:True):self.fail('Overall relay session limit was bypassed')

    def test_keeps_selected_native_hls_variant_and_master_without_exposing_origin(self):
        media=HlsSessions()
        source='http://provider.example/users/private/master.m3u8'
        variant='http://provider.example/users/private/720.m3u8'
        old, root=self.parts(media.issue('tv','digest','owner','revision','m3u',source))
        with media.lease(old,root,lambda r:True) as (session,_,__):
            _, child=self.parts(media.reference(session,old,variant,True))
            _, segment=self.parts(media.reference(session,old,'http://provider.example/users/private/segment.ts',False))
        with self.assertRaises(PermissionError):media.renew_live(old,segment,'digest',lambda r:True)
        result=media.renew_live(old,child,'digest',lambda r:True)
        self.assertNotIn('private',str(result))
        for field,expected in [('url',variant),('master',source)]:
            new, ident=self.parts(result[field])
            with media.lease(new,ident,lambda r:True) as (_,url,manifest):
                self.assertTrue(manifest)
                self.assertEqual(url,expected)
