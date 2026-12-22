import io
import unittest
from PIL import Image
import artwork_thumbs as thumbs


def image(size):
    b = io.BytesIO()
    Image.new('RGB', size, '#552299').save(b, 'PNG')
    return b.getvalue(), 'image/png'


class SeriesPosterRoleTests(unittest.TestCase):
    def test_landscape_episode_still_is_not_a_series_poster(self):
        scope = ('d', 'o', 'r')
        still = 'http://images.example.org:8080/episode.png'
        portrait = 'http://images.example.org:8080/series.png'
        cache = thumbs.ArtworkThumbs(fetch=lambda url: image((1280, 720) if url.path.endswith('episode.png') else (800, 1200)))
        rejected, _ = thumbs.select_playlist_art(cache, [still], scope, series_poster=True, verify=True)
        self.assertEqual(rejected, '')
        ref, state = thumbs.select_playlist_art(cache, [still, portrait], scope, series_poster=True, verify=True)
        self.assertEqual(state, 'playlist')
        grant = cache.grant(ref.removeprefix(thumbs.PREFIX))
        self.assertEqual(grant[0], portrait)
        self.assertEqual(Image.open(io.BytesIO(cache.render(grant))).size, (400, 600))
        # The same still is allowed as a genuine landscape frame for episodes,
        # and must never poison the series-specific failure cache.
        episode = cache.issue(still, scope)
        self.assertTrue(cache.render(cache.grant(episode.removeprefix(thumbs.PREFIX))))

    def test_explicit_series_art_precedes_episode_aliases(self):
        row = {'kind':'series','logo':'https://images.example.org/ep.jpg',
               '_provider_metadata':{'series_poster':'https://images.example.org/show.jpg'}}
        self.assertEqual(thumbs.playlist_candidates(row)[0], row['_provider_metadata']['series_poster'])


from unittest.mock import patch
import server
import test_catalog_api as fixture


class SeriesPosterHttpTests(unittest.TestCase):
    setUp=fixture.ApiTests.setUp
    tearDown=fixture.ApiTests.tearDown
    post=fixture.ApiTests.post

    def test_repeated_episode_image_can_never_override_valid_show_poster(self):
        _, selected, _ = self.post('/api/device/register', {})
        device=selected['code']
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=4000000000 WHERE code=?',(device,))
        raw=b'''#EXTM3U
#EXTINF:-1 group-title="Series" tvg-logo="http://covers.example.org:8080/still.png",Only still S01E01
https://streams.example.org/series/1.mp4
#EXTINF:-1 group-title="Series" tvg-logo="http://covers.example.org:8080/still.png",Only still S01E02
https://streams.example.org/series/2.mp4
#EXTINF:-1 group-title="Series" tvg-logo="http://covers.example.org:8080/still.png" series-cover="http://covers.example.org:8080/portrait.png",Valid Show S01E01
https://streams.example.org/series/3.mp4
'''
        revision=server.CATALOG_V3.store.import_stream(device,io.BytesIO(raw))['version']
        cache=thumbs.ArtworkThumbs(fetch=lambda u: image((1280,720) if u.path=='/still.png' else (800,1200)))
        genuine='https://image.tmdb.org/t/p/w185/exact.jpg'
        request={'token':selected['token'],'version':revision,'artwork_only':True,'parental_filter':True}
        with patch.object(server,'ARTWORK_THUMBS',cache), patch.object(server.MOVIE_METADATA,'poster',return_value=genuine) as lookup:
            status,body,_=self.post('/api/device/msx/series/details',dict(request,seq=3))
            self.assertEqual(status,200,body)
            self.assertEqual(body['poster_source'],'playlist')
            lookup.assert_not_called()
            status,body,_=self.post('/api/device/msx/series/details',dict(request,seq=1))
            self.assertEqual(status,200,body)
            self.assertEqual(body['poster_source'],'tmdb_fallback')
            lookup.assert_called_once()
            self.assertEqual(body['poster'],genuine)
